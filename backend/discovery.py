"""Persisted daily recommendations. Topic catalog is editorial, ordering is personalized."""
import hashlib,random
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4
from fastapi import APIRouter,Depends,HTTPException
from psycopg.types.json import Jsonb
from admin_access import require_admin
from shared_cache import find_exact

# Explicit cross-domain links; no invented semantic similarity scores.
LINKS={'과학':['기술','생태','심리'],'심리':['과학','예술','사회'],'사회':['역사','기술','심리'],
 '역사':['사회','언어','예술'],'예술':['심리','역사','언어'],'언어':['역사','심리','예술'],
 '기술':['과학','사회','생태'],'생태':['과학','기술','사회']}
CATALOG=[
 ('카그라스 증후군','익숙한 얼굴이 낯선 사람처럼 느껴진다면?',['심리','과학'],['interest','fusion']),
 ('변화맹','눈앞에서 바뀌었는데 왜 못 알아챌까?',['심리','예술'],['interest','fusion']),
 ('공감각','소리에서 색을 느끼는 사람들의 세계',['심리','예술'],['interest','fusion']),
 ('인지부조화','내 선택을 지키려고 생각까지 바꿀까?',['심리','사회'],['interest','discussion']),
 ('심슨의 역설','각각 이겼는데 합치면 지는 이유',['과학','사회'],['interest','fusion']),
 ('맥스웰의 도깨비','정보를 지우는 일에도 에너지가 필요할까?',['과학','기술'],['interest','fusion']),
 ('엔트로피','시간은 왜 거꾸로 흐르지 않을까?',['과학','기술'],['interest','fusion']),
 ('군집 지능','지휘자 없이도 함께 움직일 수 있을까?',['생태','기술'],['interest','fusion']),
 ('점균','뇌 없는 생명체가 길을 찾는 방법',['생태','과학'],['interest','fusion']),
 ('진화적 군비 경쟁','함께 진화해도 경쟁은 끝나지 않을까?',['생태','과학'],['interest','fusion']),
 ('빛공해','우리의 밝은 밤은 누구의 밤을 바꿀까?',['생태','사회'],['discussion','fusion']),
 ('생태 통로','동물에게 길을 돌려주려면 무엇을 바꿔야 할까?',['생태','기술'],['discussion','fusion']),
 ('공유지의 비극','모두의 자원은 누구의 책임일까?',['사회','생태'],['discussion','fusion']),
 ('알고리즘 편향','같은 규칙을 적용하면 공정해질까?',['기술','사회'],['discussion','fusion']),
 ('잊힐 권리','잊힐 권리와 기억할 권리가 충돌한다면?',['사회','기술'],['discussion','fusion']),
 ('죄수의 딜레마','서로 합리적으로 골랐는데 왜 모두 손해일까?',['사회','과학'],['interest','discussion','fusion']),
 ('문화재 반환','박물관의 유물은 어디로 돌아가야 할까?',['역사','예술'],['discussion','fusion']),
 ('로제타석','사라진 문자를 다시 읽게 된 단서',['언어','역사'],['interest','fusion']),
 ('보이콧','한 사람의 이름이 저항의 말이 되기까지',['언어','역사'],['interest','fusion']),
 ('언어 상대성','우리가 쓰는 말이 보는 세계를 바꿀까?',['언어','심리'],['interest','discussion','fusion']),
 ('오리엔탈리즘','그림 속 이국적인 풍경은 누구의 시선일까?',['예술','역사'],['discussion','fusion']),
 ('원근법','평평한 그림에 깊이가 생기는 이유',['예술','과학'],['interest','fusion']),
 ('사진 저작권','기록한 장면은 누구의 것이 될까?',['예술','사회'],['discussion','fusion']),
 ('활판 인쇄','글자를 복제하는 기술이 사회를 바꾼 방법',['역사','기술'],['interest','fusion']),
]

def pick_slots(interests,completed,recent,seed,ratings=None):
    rng=random.Random(seed); kinds=['interest','discussion','fusion'];rng.shuffle(kinds)
    reasons=['unexplored','interest','connected'];used=set();slots=[]
    connected={d for i in interests for d in LINKS.get(i,[])}-set(interests)
    for kind,reason in zip(kinds,reasons):
        pool=[x for x in CATALOG if kind in x[3] and x[0] not in used]
        def score(x):
            ds=set(x[2]); preferred=bool(ds-set(completed)) if reason=='unexplored' else bool(ds&set(interests)) if reason=='interest' else bool(ds&connected)
            return (preferred,x[0] not in recent,rng.random()+sum((ratings or {}).get(d,0) for d in ds)*0.12)
        selected=max(pool,key=score);used.add(selected[0])
        actual=reason
        if reason=='unexplored' and not set(selected[2])-set(completed):actual='rediscovery'
        slots.append({'kind':kind,'query':selected[0],'title':selected[1],'domains':selected[2],
                      'reason':actual,'topic_id':None,'job_id':None,'image':None})
    return sorted(slots,key=lambda s:['interest','discussion','fusion'].index(s['kind']))

def context(connection,user_id):
    interests=[r['name'] for r in connection.execute('SELECT d.name FROM public.domains d JOIN public.user_interests i ON d.id=i.domain_id WHERE i.user_id=%s',(user_id,)).fetchall()]
    completed=[r['name'] for r in connection.execute('SELECT DISTINCT d.name FROM public.domains d JOIN public.topic_domains td ON td.domain_id=d.id JOIN public.learning_sessions s ON s.topic_id=td.topic_id WHERE s.user_id=%s AND s.completed_at IS NOT NULL',(user_id,)).fetchall()]
    recent=[s['query'] for r in connection.execute("SELECT slots FROM public.discovery_days WHERE user_id=%s AND local_date>=CURRENT_DATE-14",(user_id,)).fetchall() for s in r['slots']]
    return interests,completed,recent

def hydrate(connection,user_id,slots):
    for slot in slots:
        row=find_exact(connection,slot['query'],slot['kind'])
        if row:slot.update(topic_id=row['id'],title=row['title'],image=row['body'].get('cover_image') or slot.get('image'))
    return slots

def rating_preferences(connection,user_id):
    rows=connection.execute("""SELECT d.name,avg(s.rating)-3 AS preference FROM public.learning_sessions s
      JOIN public.topic_domains td ON td.topic_id=s.topic_id JOIN public.domains d ON d.id=td.domain_id
      WHERE s.user_id=%s AND s.completed_at IS NOT NULL AND s.rating IS NOT NULL GROUP BY d.name""",(user_id,)).fetchall()
    return {r['name']:float(r['preference']) for r in rows}

def create_router(identity,database,profile):
    router=APIRouter(prefix='/api/discovery')
    @router.get('/today')
    def today(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject,lock=True)
        day=datetime.now(ZoneInfo(user.get('timezone') or 'Asia/Seoul')).date()
        row=connection.execute('SELECT slots FROM public.discovery_days WHERE user_id=%s AND local_date=%s',(user['id'],day)).fetchone()
        slots=row['slots'] if row else pick_slots(*context(connection,user['id']),hashlib.sha256(f'{user["id"]}:{day}'.encode()).hexdigest(),rating_preferences(connection,user['id']))
        slots=hydrate(connection,user['id'],slots)
        connection.execute('''INSERT INTO public.discovery_days(user_id,local_date,slots) VALUES(%s,%s,%s)
          ON CONFLICT(user_id,local_date) DO UPDATE SET slots=EXCLUDED.slots''',(user['id'],day,Jsonb(slots)))
        achieved=connection.execute('SELECT EXISTS(SELECT 1 FROM public.learning_sessions WHERE user_id=%s AND completion_local_date=%s AND mode=\'live\') AS yes',(user['id'],day)).fetchone()['yes']
        return {'date':str(day),'slots':slots,'achieved':achieved}

    @router.post('/preview')
    def preview(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject)
        require_admin(connection,user['id'])
        return {'slots':hydrate(connection,user['id'],pick_slots(*context(connection,user['id']),str(uuid4()),rating_preferences(connection,user['id'])))}

    @router.post('/today/media/{kind}')
    def media(kind:str,subject=Depends(identity),connection=Depends(database)):
        from media_search import find_images
        user=profile(connection,subject)
        day=datetime.now(ZoneInfo(user.get('timezone') or 'Asia/Seoul')).date()
        row=connection.execute('SELECT slots FROM public.discovery_days WHERE user_id=%s AND local_date=%s',(user['id'],day)).fetchone()
        if not row:raise HTTPException(404,'오늘의 주제를 먼저 불러와 주세요.')
        index=next((i for i,s in enumerate(row['slots']) if s['kind']==kind),None)
        if index is None:raise HTTPException(404,'추천 유형을 찾을 수 없어요.')
        slot=row['slots'][index]
        if slot.get('media_checked') or slot.get('image'):return {'kind':kind,'image':slot.get('image')}
        # Release the DB transaction before network access. No user-provided URLs.
        connection.commit()
        images=find_images([{'id':'s1','title':slot['query'],'url':'https://ko.wikipedia.org/'}],slot['query'])
        image=images[0] if images else None
        connection.execute('''UPDATE public.discovery_days SET slots=jsonb_set(jsonb_set(slots,%s,%s),%s,'true'::jsonb)
            WHERE user_id=%s AND local_date=%s''',([str(index),'image'],Jsonb(image),[str(index),'media_checked'],user['id'],day))
        return {'kind':kind,'image':image}
    return router
