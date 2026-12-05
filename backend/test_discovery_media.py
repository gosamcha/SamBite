import random
from copy import deepcopy
from unittest.mock import Mock
from fastapi.testclient import TestClient
import app
from discovery import pick_slots,CATALOG
from content_generation import balanced_quizzes,GenerationError,_invoke
from media_search import image_record,attach_images

def test_daily_selection_fixed_and_diverse():
    a=pick_slots(['과학'],['과학'],[],'one-user-day')
    assert a==pick_slots(['과학'],['과학'],[],'one-user-day')
    assert {s['kind'] for s in a}=={'interest','discussion','fusion'}
    assert len({s['query'] for s in a})==3
    unseen=next(s for s in a if s['reason']=='unexplored')
    assert set(unseen['domains'])-{'과학'}
    assert all(any(c[0]==s['query'] and s['kind'] in c[3] for c in CATALOG) for s in a)

def test_all_seen_is_not_falsely_marked_unexplored():
    all_domains={d for c in CATALOG for d in c[2]}
    slots=pick_slots(['과학'],all_domains,[],'all-seen')
    assert 'unexplored' not in [s['reason'] for s in slots]

def test_type_is_not_permanently_tied_to_field_reason():
    assert len({next(s['kind'] for s in pick_slots(['과학'],[],[],str(i)) if s['reason']=='unexplored') for i in range(20)})==3

def test_quiz_balancing_preserves_correct_text_and_original():
    cards=[{'id':f'q{i}','type':'quiz','options':['오답 하나','정답 내용','오답 둘'],'answer':1,'explanation':'정답 내용의 이유'} for i in range(3)]
    before=deepcopy(cards);result=balanced_quizzes(cards,random.Random(17))
    assert cards==before
    assert sorted(c['answer'] for c in result)==[0,1,2]
    assert all(c['options'][c['answer']]=='정답 내용' for c in result)

def sample_image():
    return {'title':'File:Example.jpg','imageinfo':[{'url':'https://upload.wikimedia.org/a.jpg',
       'descriptionurl':'https://commons.wikimedia.org/wiki/File:Example.jpg','width':800,'height':600,'mime':'image/jpeg',
       'extmetadata':{'LicenseShortName':{'value':'CC BY-SA 4.0'},'Artist':{'value':'<a>Author &amp; team</a>'},'LicenseUrl':{'value':'https://creativecommons.org/licenses/by-sa/4.0/'}}}]}

def test_image_metadata_is_plain_text_and_reusable():
    result=image_record(sample_image(),'s1','관련 개념')
    assert result['artist']=='Author & team'
    assert result['license']=='CC BY-SA 4.0'

def test_nonfree_or_external_media_is_rejected():
    page=sample_image();page['imageinfo'][0]['extmetadata']['LicenseShortName']['value']='Fair use'
    assert image_record(page,'s1','개념') is None
    page=sample_image();page['imageinfo'][0]['url']='https://example.com/file.jpg'
    assert image_record(page,'s1','개념') is None

def test_images_do_not_repeat_on_every_card_or_mismatch_sources():
    draft={'cards':[{'id':f'r{i}','type':'reading','source_ids':['s1']} for i in range(1,7)]}
    a=image_record(sample_image(),'s1','개념');b={**a,'url':'https://upload.wikimedia.org/b.jpg','source_id':'s2'}
    attach_images(draft,[a,b]);cards=[c for c in draft['cards'] if c.get('image')]
    assert len(cards)==1 and cards[0]['id']=='r2'

def test_discovery_endpoints_require_authentication():
    client=TestClient(app.app)
    assert client.get('/api/discovery/today').status_code==401
    assert client.post('/api/discovery/preview').status_code==401


def test_cover_only_uses_sources_relevant_to_selected_topic():
    draft={'selected_topic':{'source_ids':['s2']},'cards':[{'id':'r2','type':'reading','source_ids':['s2']}]}
    unrelated=image_record(sample_image(),'s1','열기관')
    attach_images(draft,[unrelated])
    assert draft['cover_image'] is None and not draft['cards'][0].get('image')

def test_daily_creation_quota_is_enforced():
    from uuid import uuid4
    from fastapi import FastAPI
    from content_jobs import create_router
    class Connection:
        def execute(self,sql,params=None):
            if 'INSERT INTO' in sql:raise AssertionError('Quota exceeded: must not insert')
            result=Mock()
            result.fetchone.return_value=({'slots':[{'query':'카그라스 증후군','kind':'interest'}]} if 'SELECT slots' in sql else {'total':6,'own':6} if 'count(*)' in sql else None)
            return result
    connection=Connection();testapp=FastAPI()
    testapp.include_router(create_router(lambda:uuid4(),lambda:connection,lambda *a,**kw:{'id':1}))
    response=TestClient(testapp).post('/api/content/jobs',json={'request_id':str(uuid4()),'query':'카그라스 증후군','kind':'interest'})
    assert response.status_code==429
