from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
import app as server
import grounding
from content_models import Topic
from live_learning import public_cards,result_for,discussion_reply
from retrieval import retrieve_passages


def test_answers_are_not_exposed_in_learning_payload():
    cards=[{'id':'q1','type':'quiz','prompt':'왜일까요?','options':['가','나','다'],'answer':1,'explanation':'정답의 이유','evidence_readings':[1,2]}]
    assert 'answer' not in public_cards(cards)[0]
    assert 'explanation' not in public_cards(cards)[0]
    assert result_for(cards[0],1)['correct'] is True


def test_retrieval_prefers_matching_paragraphs():
    first='우주 탐사를 떠올려 보세요. '*15
    match='심슨의 역설은 집단 구성이 평균에 미치는 영향을 보여준다. '*10
    assert retrieve_passages(first+'\n\n'+match,'심슨의 역설',1)[0].startswith('심슨')


@pytest.mark.parametrize('path,body',[
    ('/api/content/jobs',{'request_id':'00000000-0000-0000-0000-000000000001','query':'빛공해','kind':'discussion'}),
    ('/api/sessions/1/discussion',{'request_id':'00000000-0000-0000-0000-000000000001','message':'내 생각'}),
    ('/api/sessions/1/answers',{'card_id':'q1','choice':0}),
])
def test_expensive_endpoints_require_login_before_db(path,body,monkeypatch):
    connect=Mock(side_effect=AssertionError('no database without identity'))
    monkeypatch.setattr(server.psycopg,'connect',connect)
    with TestClient(server.app) as client:assert client.post(path,json=body).status_code==401
    connect.assert_not_called()


def test_grounding_downgrades_fabricated_quotes(monkeypatch):
    checks=[grounding.CardReview(card_id=id,verdict='supported',reason='자료가 설명을 뒷받침해요.',
               evidence=[grounding.EvidenceQuote(source_id='s1',quote='원문에 없는 문장을 만들어서 인용했어요.')]) for id in ['intro',*[f'c{i}' for i in range(9)]]]
    monkeypatch.setattr(grounding,'_invoke',lambda *args:(grounding.Review(checks=checks),None))
    draft={'content':{'title':'제목','hook':'도입'},'cards':[{'id':f'c{i}'} for i in range(9)],'sources':[{'id':'s1','summary':'실제 원문은 다른 내용을 담고 있어요.'}]}
    review=grounding.check_grounding(draft)
    assert review['status']=='partial'
    assert all(c['verdict']=='uncertain' and c['evidence']==[] for c in review['checks'])


def test_grounding_rejects_missing_cards(monkeypatch):
    checks=[grounding.CardReview(card_id='intro',verdict='uncertain',reason='근거가 부족해요.',evidence=[]) for _ in range(10)]
    monkeypatch.setattr(grounding,'_invoke',lambda *args:(grounding.Review(checks=checks),None))
    with pytest.raises(Exception,match='모든 카드'):
        grounding.check_grounding({'content':{'title':'제목','hook':'도입'},'cards':[{'id':f'c{i}'} for i in range(9)],'sources':[]})


def test_discussion_rejects_made_up_citation(monkeypatch):
    import live_learning as live
    answer=live.Dialogue(response='당신의 의견을 이해했어요. 다른 관점도 살펴볼 수 있어요.',follow_up='이 경우에는 어떻게 생각하세요?',
        evidence=[grounding.EvidenceQuote(source_id='s1',quote='자료에는 없는 내용을 근거라고 제시했어요.')])
    monkeypatch.setattr(live,'_invoke',lambda *args:(answer,None))
    with pytest.raises(ValueError,match='출처'):
        discussion_reply({'body':{'cards':[]}},[{'title':'원문','url':'https://example.org','evidence_excerpt':'원문 내용은 다른 내용입니다.'}],[],'내 의견')
