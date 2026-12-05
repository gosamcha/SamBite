"""Durable, request-driven generation stages; no in-memory background worker."""
from uuid import UUID,uuid4
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from psycopg.types.json import Jsonb
from content_models import Brief,Topic,Kind
from content_generation import propose_topics,generate_lesson,GenerationError
from media_search import find_images,attach_images
from discovery import CATALOG
from retrieval import search_evidence
from admin_access import is_admin,require_admin
from shared_cache import find_exact,semantic_candidates,register,alias_done,add_alias
from embeddings import normalize_query,cache_key,embed,configured,EmbeddingError,confirm_equivalence
from datetime import datetime
from zoneinfo import ZoneInfo
from grounding import check_grounding


def job_view(row):
    data=row['data']
    return {k:row.get(k) for k in ('id','kind','query','stage','running','topic_id','error','updated_at')} | {
        'candidates':data.get('candidates',[]),'sources':data.get('sources',[]),
        'cache_hit':data.get('cache_hit'),'embedding_status':data.get('embedding_status'),'verification':data.get('verification'), 'error_code':data.get('error_code'), 'stale':row.get('stale',False)}


def reserve_call(connection,user_id,purpose):
    if purpose.startswith('generation:') and is_admin(connection,user_id):
        connection.execute('INSERT INTO public.ai_calls(user_id,purpose) VALUES(%s,%s)',(user_id,purpose));return
    connection.execute('SELECT pg_advisory_xact_lock(807124)')
    counts=connection.execute('''SELECT count(*) AS total,count(*) FILTER(WHERE user_id=%s) AS own
      FROM public.ai_calls c WHERE created_at>now()-interval '24 hours' AND NOT (purpose LIKE 'generation:%%' AND EXISTS(SELECT 1 FROM public.app_admins ad WHERE ad.user_id=c.user_id)) ''',(user_id,)).fetchone()
    if counts['own']>=30 or counts['total']>=100:
        raise HTTPException(429,'오늘의 AI 사용량을 모두 사용했어요. 내일 다시 시도해 주세요.')
    connection.execute('INSERT INTO public.ai_calls(user_id,purpose) VALUES(%s,%s)',(user_id,purpose))


def check_creation_quota(connection,user_id):
    if is_admin(connection,user_id):return
    connection.execute('SELECT pg_advisory_xact_lock(807125)')
    count=connection.execute("""SELECT count(*) AS total,count(*) FILTER(WHERE user_id=%s) AS own FROM public.content_jobs j
      WHERE created_at>now()-interval '24 hours' AND coalesce(data->>'cache_role','producer')='producer'
      AND NOT EXISTS(SELECT 1 FROM public.app_admins a WHERE a.user_id=j.user_id)""",(user_id,)).fetchone()
    if count['own']>=6 or count['total']>=15:raise HTTPException(429,'오늘의 새 콘텐츠 생성 한도에 도달했어요. 저장된 글은 계속 읽을 수 있어요.')


def publish(connection,draft,kind):
    topic=draft['selected_topic']
    row=connection.execute('''INSERT INTO public.topics(kind,title,core_question,learning_goal,status)
      VALUES(%s,%s,%s,%s,'draft') RETURNING id''',(kind,draft['content']['title'],topic['core_question'],topic['surprising_point'])).fetchone()
    body={'schema_version':'cards-v1','hook':draft['content']['hook'],'cards':draft['cards'],
          'discussion':draft['content']['discussion'],'verification':draft['verification'],
          'prompt_version':draft['prompt_version'],'origin':'generated', 'cover_image':draft.get('cover_image'), 'media_status':draft.get('media_status')}
    article=connection.execute('''INSERT INTO public.articles(topic_id,version,body,reading_minutes,generation_status)
      VALUES(%s,1,%s,5,'ready') RETURNING id''',(row['id'],Jsonb(body))).fetchone()
    for source in draft['sources']:
        connection.execute('''INSERT INTO public.sources(article_id,url,title,accessed_at,evidence_excerpt)
          VALUES(%s,%s,%s,now(),%s)''',(article['id'],source['url'],source['title'],source['summary']))
    return row['id']


def create_router(identity,database,profile):
    router=APIRouter(prefix='/api/content')
    def owned(connection,subject,job_id,lock=False):
        user=profile(connection,subject)
        row=connection.execute('''SELECT *, (running AND updated_at<now()-interval '180 seconds') AS stale
          FROM public.content_jobs WHERE id=%s AND user_id=%s'''+(' FOR UPDATE' if lock else ''),(job_id,user['id'])).fetchone()
        if not row:raise HTTPException(404,'생성 작업을 찾을 수 없어요.')
        return row,user

    class NewJob(BaseModel):
        request_id:UUID
        query:str=Field(min_length=2,max_length=90)
        kind:Kind
        reuse:bool=False
        force_new:bool=False
    @router.post('/jobs')
    def create(body:NewJob,subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject,lock=True);admin=is_admin(connection,user['id'])
        query=body.query.strip()
        if len(query)<2 or not normalize_query(query):raise HTTPException(422,'검색 개념을 두 글자 이상 적어 주세요.')
        if body.force_new and not admin:raise HTTPException(403,'새로 생성하기는 관리자 전용이에요.')
        if not admin:
            day=datetime.now(ZoneInfo(user.get('timezone') or 'Asia/Seoul')).date()
            plan=connection.execute('SELECT slots FROM public.discovery_days WHERE user_id=%s AND local_date=%s',(user['id'],day)).fetchone()
            if not plan or not any(s['query']==query and s['kind']==body.kind for s in plan['slots']):
                raise HTTPException(403,'오늘의 추천 주제에서 학습을 시작해 주세요.')
        old=connection.execute('SELECT * FROM public.content_jobs WHERE id=%s',(body.request_id,)).fetchone()
        if old:
            if old['user_id']!=user['id'] or old['query']!=query or old['kind']!=body.kind or bool(old['data'].get('force_new'))!=body.force_new:raise HTTPException(409,'다른 요청에 사용된 번호예요.')
            return job_view(old)
        connection.execute('SELECT pg_advisory_xact_lock(807123)')
        hit=None if body.force_new else find_exact(connection,query,body.kind)
        key=cache_key(query,body.kind)+((':'+str(body.request_id)) if body.force_new else '')
        cached=connection.execute("""SELECT g.*,j.stage,j.updated_at<now()-interval '180 seconds' AS stale
          FROM public.shared_generation g LEFT JOIN public.content_jobs j ON j.id=g.job_id WHERE g.cache_key=%s FOR UPDATE OF g""",(key,)).fetchone()
        waiting=bool(not hit and cached and not cached['topic_id'] and not cached['stale'] and cached['stage'] not in ('failed','blocked','done'))
        role='reuse' if hit else 'waiting' if waiting else 'producer'
        if role=='producer':check_creation_quota(connection,user['id'])
        data={'cache_key':key,'cache_role':role,'force_new':body.force_new}
        if hit:data['cache_hit']='exact'
        row=connection.execute("""INSERT INTO public.content_jobs(id,user_id,kind,query,stage,data,topic_id)
          VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",(body.request_id,user['id'],body.kind,query,'done' if hit else 'waiting' if waiting else 'lookup',Jsonb(data),hit['id'] if hit else None)).fetchone()
        if role=='producer':connection.execute("""INSERT INTO public.shared_generation(cache_key,job_id) VALUES(%s,%s)
          ON CONFLICT(cache_key) DO UPDATE SET job_id=EXCLUDED.job_id,topic_id=NULL,updated_at=now()""",(key,row['id']))
        return job_view(row)

    @router.get('/jobs')
    def recent(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject)
        return [job_view(r) for r in connection.execute("SELECT *, (running AND updated_at<now()-interval '180 seconds') AS stale FROM public.content_jobs WHERE user_id=%s ORDER BY created_at DESC LIMIT 10",(user['id'],)).fetchall()]

    @router.get('/jobs/{job_id}')
    def get(job_id:UUID,subject=Depends(identity),connection=Depends(database)):
        row,_=owned(connection,subject,job_id);return job_view(row)

    class Select(BaseModel):index:int=Field(ge=0,le=2)
    @router.post('/jobs/{job_id}/select')
    def select(job_id:UUID,body:Select,subject=Depends(identity),connection=Depends(database)):
        row,_=owned(connection,subject,job_id,True)
        if row['stage']!='selection' or row['running']:raise HTTPException(409,'주제를 선택할 수 있는 단계가 아니에요.')
        candidates=row['data'].get('candidates',[])
        if body.index>=len(candidates):raise HTTPException(422,'후보를 확인해 주세요.')
        data={**row['data'],'selected_topic':candidates[body.index]}
        updated=connection.execute("UPDATE public.content_jobs SET data=%s,stage='generate',updated_at=now() WHERE id=%s RETURNING *",(Jsonb(data),job_id)).fetchone()
        return job_view(updated)

    @router.post('/jobs/{job_id}/retry')
    def retry(job_id:UUID,subject=Depends(identity),connection=Depends(database)):
        row,_=owned(connection,subject,job_id,True)
        if not (row['stage']=='failed' or row['stale']):raise HTTPException(409,'아직 진행 중이에요. 잠시 후 다시 확인해 주세요.')
        data=row['data']; retries=data.get('retries',0)
        if retries>=2:raise HTTPException(429,'이 작업의 재시도 횟수를 모두 사용했어요. 다른 주제로 시작해 주세요.')
        stage=data.get('retry_stage') if row['stage']=='failed' else row['stage']
        if stage not in ('lookup','waiting','search','media','candidates','generate','repair','verify','publish'):raise HTTPException(409,'이 결과는 자동으로 다시 게시할 수 없어요.')
        data={**data,'retries':retries+1}
        return job_view(connection.execute('''UPDATE public.content_jobs SET stage=%s,running=false,run_token=NULL,error=NULL,data=%s,updated_at=now()
          WHERE id=%s RETURNING *''',(stage,Jsonb(data),job_id)).fetchone())

    @router.post('/jobs/{job_id}/advance')
    def advance(job_id:UUID,subject=Depends(identity),connection=Depends(database)):
        row,user=owned(connection,subject,job_id,True)
        stage=row['stage']
        key=row['data'].get('cache_key')
        if key and stage!='done':
            shared=connection.execute("""SELECT g.*,j.updated_at<now()-interval '180 seconds' AS stale,j.stage AS leader_stage
              FROM public.shared_generation g LEFT JOIN public.content_jobs j ON j.id=g.job_id
              WHERE g.cache_key=%s FOR UPDATE OF g""",(key,)).fetchone()
            if shared and shared['topic_id']:return job_view(alias_done(connection,row,shared['topic_id'],'concurrent'))
            if shared and shared['job_id']!=job_id:
                if shared['stale'] or shared['leader_stage'] in ('failed','blocked'):
                    check_creation_quota(connection,user['id'])
                    connection.execute('UPDATE public.shared_generation SET job_id=%s,updated_at=now() WHERE cache_key=%s',(job_id,key))
                    row=connection.execute("UPDATE public.content_jobs SET stage='lookup',data=jsonb_set(data,'{cache_role}','\"producer\"'),running=false,updated_at=now() WHERE id=%s RETURNING *",(job_id,)).fetchone();stage='lookup'
                else:
                    row=connection.execute("UPDATE public.content_jobs SET stage='waiting',running=false,updated_at=now() WHERE id=%s RETURNING *",(job_id,)).fetchone()
                    return job_view(row)
        if row['running']:raise HTTPException(409,'이 작업은 이미 진행 중이에요. 상태를 새로고침해 주세요.')
        if stage not in ('lookup','waiting','search','media','candidates','generate','repair','verify','publish'):return job_view(row)
        token=uuid4();data=dict(row['data'])
        if stage in ('candidates','generate','repair','verify'):reserve_call(connection,user['id'],'generation:'+stage)
        connection.execute('UPDATE public.content_jobs SET running=true,run_token=%s,error=NULL,updated_at=now() WHERE id=%s',(token,job_id))
        connection.commit()
        try:
            if stage=='lookup':
                next_stage='search';data['embedding_status']='not_configured'
                if configured():
                    try:
                        reserve_call(connection,user['id'],'generation:embedding');connection.commit()
                        data['query_embedding']=embed(row['query']);data['embedding_status']='ready'
                        candidates=[] if data.get('force_new') else semantic_candidates(connection,data['query_embedding'],row['kind'])
                        for candidate in candidates[:1]:
                            reserve_call(connection,user['id'],'generation:dedup');connection.commit()
                            if confirm_equivalence(row['query'],row['kind'],candidate):
                                data['matched_topic_id']=candidate['id'];data['cache_hit']='semantic';next_stage='done';break
                    except EmbeddingError:
                        data['embedding_status']='unavailable'
            elif stage=='search':data.update(search_evidence(row['query'],row['kind']));next_stage='media'
            elif stage=='media':
                data['images']=find_images(data['sources'],row['query']);next_stage='candidates'
            elif stage=='candidates':
                batch,usage=propose_topics(Brief.model_validate(data['brief']))
                data.update(candidates=batch.model_dump()['candidates'],topic_usage=usage);next_stage='selection'
            elif stage in ('generate','repair'):
                args=(Brief.model_validate(data['brief']),Topic.model_validate(data['selected_topic']))
                try:
                    data['draft']=generate_lesson(*args,repair_hint=data.get('repair_hint')) if stage=='repair' else generate_lesson(*args)
                    attach_images(data['draft'],data.get('images',[]));next_stage='verify'
                except GenerationError as exc:
                    if stage!='generate' or exc.code not in ('validation','truncated') or data.get('auto_repair_used'):raise
                    # Persist a separate bounded request, so 2 x 120s cannot exceed Vercel's 180s limit.
                    data['auto_repair_used']=True;data['repair_hint']=str(exc)[:600];next_stage='repair'
            elif stage=='verify':
                data['verification']=check_grounding(data['draft'])
                data['draft']['verification']=data['verification']
                next_stage='blocked' if data['verification']['status']=='blocked' else 'publish'
            else:next_stage='done'
            current,_=owned(connection,subject,job_id,True)
            if current['run_token']!=token:raise HTTPException(409,'작업 상태가 변경됐어요. 새로고침해 주세요.')
            if key:
                shared=connection.execute('SELECT job_id FROM public.shared_generation WHERE cache_key=%s FOR UPDATE',(key,)).fetchone()
                if not shared or shared['job_id']!=job_id:
                    return job_view(connection.execute("UPDATE public.content_jobs SET stage='waiting',running=false,updated_at=now() WHERE id=%s RETURNING *",(job_id,)).fetchone())
            topic_id=publish(connection,data['draft'],row['kind']) if stage=='publish' else data.get('matched_topic_id') or current['topic_id']
            if topic_id and data.get('matched_topic_id'):add_alias(connection,topic_id,row['query'],row['kind'])
            if topic_id and stage=='publish':register(connection,topic_id,row['query'],row['kind'],data.get('query_embedding'))
            if topic_id and key:connection.execute('UPDATE public.shared_generation SET topic_id=%s,updated_at=now() WHERE cache_key=%s',(topic_id,key))
            if topic_id and stage=='publish':
                domain_names=next((x[2] for x in CATALOG if x[0]==row['query']),[])
                connection.execute('''INSERT INTO public.topic_domains(topic_id,domain_id) SELECT %s,id FROM public.domains
                  WHERE name=ANY(%s) ON CONFLICT DO NOTHING''',(topic_id,domain_names))
            result=connection.execute('''UPDATE public.content_jobs SET stage=%s,data=%s,topic_id=%s,running=false,updated_at=now()
              WHERE id=%s RETURNING *''',(next_stage,Jsonb(data),topic_id,job_id)).fetchone()
            return job_view(result)
        except HTTPException as exc:
            # A quota failure during repair must release the running lease as well.
            data['retry_stage']=stage
            connection.execute("UPDATE public.content_jobs SET stage='failed',running=false,data=%s,error=%s,updated_at=now() WHERE id=%s AND run_token=%s",(Jsonb(data),str(exc.detail),job_id,token))
            connection.commit()
            raise
        except Exception as exc:
            connection.rollback()
            code=exc.code if isinstance(exc,GenerationError) else 'search' if stage=='search' else 'processing'
            messages={'quota':'AI 제공사의 사용 한도에 도달했어요. 잠시 후 다시 시도하거나 API 예산을 확인해 주세요.',
              'credentials':'서버의 AI API 키 설정을 확인해야 해요.', 'timeout':'AI 응답 시간이 길어졌어요. 저장된 단계에서 다시 시도해 주세요.',
              'provider':'AI 제공사에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.',
              'truncated':'본문 응답이 길이 한도에서 끊겼어요. 다시 시도할 수 있어요.',
              'validation':'AI 응답의 형식이나 길이가 기준에 맞지 않았어요. 저장된 단계에서 다시 시도할 수 있어요.',
              'search':'읽을 자료를 찾지 못했어요. 다른 주제로 다시 시도해 주세요.'}
            message=messages.get(code,'처리를 완료하지 못했어요. 저장된 단계에서 다시 시도해 주세요.')
            data['error_code']=code
            data['retry_stage']=stage
            connection.execute('''UPDATE public.content_jobs SET stage='failed',running=false,data=%s,error=%s,updated_at=now()
              WHERE id=%s AND run_token=%s''',(Jsonb(data),message,job_id,token))
            connection.commit()
            raise HTTPException(502,message) from None
    return router
