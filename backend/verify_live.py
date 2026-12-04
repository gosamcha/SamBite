"""Real PostgreSQL integration with fake external AI; all test rows roll back."""
import os,json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from fastapi.testclient import TestClient
import app as server
import content_jobs
from content_models import TopicBatch,Topic


class RollbackOnly:
    def __init__(self,connection):self.connection=connection
    def execute(self,*args,**kwargs):return self.connection.execute(*args,**kwargs)
    def commit(self):pass
    def rollback(self):pass


def main():
    load_dotenv(Path(__file__).with_name('.env'))
    conn=psycopg.connect(os.environ['DATABASE_URL'],sslmode='require',row_factory=dict_row,connect_timeout=10)
    conn.execute("SELECT set_config('sambite.test_email',%s,true)",(os.environ['SAMBITE_TEST_EMAIL'],))
    wrapper=RollbackOnly(conn)
    user=conn.execute("SELECT u.auth_subject FROM public.users u JOIN auth.users a ON a.id::text=u.auth_subject::text WHERE a.email=current_setting('sambite.test_email')").fetchone()
    assert user,'Existing account required'
    server.app.dependency_overrides[server.identity]=lambda:user['auth_subject']
    server.app.dependency_overrides[server.database]=lambda:wrapper
    try:
        with TestClient(server.app) as client:
            def ok(response):
                assert response.status_code==200,(response.status_code,response.text[:300])
                return response.json()
            daily=ok(client.get('/api/discovery/today'))
            assert len(daily['slots'])==3 and len({x['kind'] for x in daily['slots']})==3
            preview=ok(client.post('/api/discovery/preview'))
            assert len(preview['slots'])==3
            assert daily==ok(client.get('/api/discovery/today'))
            with patch('discovery.pick_slots',side_effect=AssertionError('Must reuse persisted day')):
                assert daily==ok(client.get('/api/discovery/today'))
            print('PASS: three daily types, persistent day, preview does not overwrite day')
            topics=ok(client.get('/api/topics'))
            discussion=next(t for t in topics if t['kind']=='discussion')
            article=ok(client.get(f"/api/topics/{discussion['id']}"))
            assert len(article['cards'])==9
            assert not any('answer' in c or 'explanation' in c for c in article['cards'])
            fresh=conn.execute("INSERT INTO public.learning_sessions(user_id,topic_id,article_id) SELECT id,%s,%s FROM public.users WHERE auth_subject=%s RETURNING id",(discussion['id'],article['article_id'],user['auth_subject'])).fetchone()
            session=ok(client.post('/api/sessions',json={'article_id':article['article_id']}))
            assert session['id']==fresh['id']
            sid=session['id']
            assert client.post(f'/api/sessions/{sid}/read').status_code==409
            assert client.put(f'/api/sessions/{sid}/progress',json={'position':3}).status_code==409
            assert client.post(f'/api/sessions/{sid}/answers',json={'card_id':'q3','choice':0}).status_code==409
            for q in ['q1','q2','q3']:
                first=ok(client.post(f'/api/sessions/{sid}/answers',json={'card_id':q,'choice':0}))
                again=ok(client.post(f'/api/sessions/{sid}/answers',json={'card_id':q,'choice':1}))
                assert first==again
            ok(client.post(f'/api/sessions/{sid}/read'))
            assert client.post(f'/api/sessions/{sid}/complete').status_code==409
            with patch('live_learning.discussion_reply',return_value=('당신의 의견과 다른 관점도 생각해 봐요. 어떤 피해를 먼저 줄일까요?',[])) as reply:
                for _ in range(2):
                    body={'request_id':str(uuid4()),'message':'잘못 의심받는 사람을 먼저 보호하고 싶어요.'}
                    ok(client.post(f'/api/sessions/{sid}/discussion',json=body))
                    ok(client.post(f'/api/sessions/{sid}/discussion',json=body))
                assert reply.call_count==2
            assert len(ok(client.get(f'/api/sessions/{sid}/discussion'))['turns'])==2
            ok(client.post(f'/api/sessions/{sid}/complete'))
            assert any(h['id']==sid for h in ok(client.get('/api/history')))
            unknown=uuid4();server.app.dependency_overrides[server.identity]=lambda:unknown
            # Missing profile cannot get another user's conversation.
            assert client.get(f'/api/sessions/{sid}/discussion').status_code==409
            server.app.dependency_overrides[server.identity]=lambda:user['auth_subject']
            print('PASS: 9 cards, hidden answers, ordered quizzes, idempotent answers/chat, 2-turn completion, history, authentication')
            # External generation is replaced only in this test process.
            base=Path(__file__).parent
            brief=json.loads((base/'examples/lighting-brief.json').read_text(encoding='utf-8'))
            topic=Topic.model_validate_json((base/'examples/lighting-topic.json').read_text(encoding='utf-8'))
            draft=json.loads((base/'drafts/lighting-lesson-v1.json').read_text(encoding='utf-8'))
            report={'status':'partial','notice':'테스트 원문 대조','checks':[]}
            with patch('content_jobs.find_images',return_value=[]), patch('content_jobs.search_evidence',return_value={'brief':brief,'sources':brief['sources']}),\
                 patch('content_jobs.propose_topics',return_value=(TopicBatch(candidates=[topic]*3),None)),\
                 patch('content_jobs.generate_lesson',side_effect=[content_jobs.GenerationError('invalid structure'),draft]) as generator,\
                 patch('content_jobs.check_grounding',return_value=report):
                job=ok(client.post('/api/content/jobs',json={'request_id':str(uuid4()),'query':'테스트 조명','kind':'discussion'}));jid=job['id']
                for expected in ['media','candidates','selection']:
                    assert ok(client.post(f'/api/content/jobs/{jid}/advance'))['stage']==expected
                ok(client.post(f'/api/content/jobs/{jid}/select',json={'index':0}))
                for expected in ['repair','verify','publish','done']:
                    job=ok(client.post(f'/api/content/jobs/{jid}/advance'));assert job['stage']==expected
                assert generator.call_count==2 and generator.call_args.kwargs.get('repair_hint')
                generated=ok(client.get(f"/api/topics/{job['topic_id']}"))
                assert len(generated['cards'])==9 and generated['verification']['status']=='partial'
                assert not any('answer' in c for c in generated['cards'])
                assert ok(client.post(f'/api/content/jobs/{jid}/advance'))['topic_id']==job['topic_id']
            # Same daily request must reuse an existing job without charging another quota slot.
                reused=ok(client.post('/api/content/jobs',json={'request_id':str(uuid4()),'query':'테스트 조명','kind':'discussion','reuse':True}))
                assert reused['id']==jid
            print('PASS: durable search -> candidates -> selection -> generation -> verification -> publish, no double publish')
    finally:
        server.app.dependency_overrides.clear();conn.rollback();conn.close()
        print('Test writes rolled back; user history unchanged.')


if __name__=='__main__':main()
