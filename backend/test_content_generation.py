"""Contract tests use fake model output: no credentials, network, or quota."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from pydantic import ValidationError
import content_generation as service
from content_models import Brief, Topic, LessonContent, AuthoredLesson, ordered_cards, validate_grounding


@pytest.fixture
def brief():
    return Brief.model_validate_json((Path(__file__).parent/'examples/lighting-brief.json').read_text(encoding='utf-8'))


@pytest.fixture
def topic():
    return Topic.model_validate_json((Path(__file__).parent/'examples/lighting-topic.json').read_text(encoding='utf-8'))


@pytest.fixture
def payload():
    return {
        'title': '공원 불빛은 어떻게 정할까요?', 'hook': '빛이 필요한 곳과 시간을 함께 생각해 봐요.',
        'readings': [{'title': '동네 공원의 두 목소리', 'body': '가상의 동네 공원에서 산책하는 사람과 눈부심을 느끼는 사람이 만났어요. 모두가 편하게 걸으려면 빛이 어디로 향하는지 함께 살펴봐야 해요.',
                      'panels': [{'label':'산책하는 사람','text':'발밑을 보고 싶어요'},{'label':'눈부신 사람','text':'빛이 눈에 들어와요'}],
                      'source_ids':['s1'], 'fictional_example':True} for _ in range(6)],
        'questions': [{'after_reading':n, 'prompt':'서로 다른 의견을 들을 때 무엇을 살펴보면 좋을까요?',
                       'options':['빛이 향하는 곳을 살핀다','항상 가장 밝게 켠다','모든 불을 항상 끈다'],
                       'answer':0, 'explanation':'밝기뿐 아니라 빛이 필요한 곳과 시간을 함께 살피면 더 구체적인 선택을 할 수 있어요.',
                       'evidence_readings':[n-1,n]} for n in [2,4,6]],
        'terms':[], 'discussion':{'opening_question':'당신이라면 공원 조명을 어떻게 정할까요?',
                                  'perspectives':['밤에 걷는 사람에게 필요한 시야를 확보한다','눈으로 직접 들어오는 불빛을 줄인다'],
                                  'follow_up_angles':['사람이 없는 시간에도 같은 밝기가 필요할까요?','빛의 방향을 바꾸면 어떤 차이가 있을까요?']}}


def test_cards_are_interleaved(payload):
    cards=ordered_cards(LessonContent.model_validate(payload))
    assert [i+1 for i,c in enumerate(cards) if c['type']=='quiz']==[3,6,9]
    assert len({c['id'] for c in cards})==9


@pytest.mark.parametrize('change', ['late_quiz','future_material','calculation','duplicate_options','bad_answer','equation','long_body','term_before_definition'])
def test_rejects_unapproved_reading_patterns(payload, change):
    if change=='late_quiz': payload['questions'][0]['after_reading']=6
    if change=='future_material': payload['questions'][0]['evidence_readings']=[3]
    if change=='calculation': payload['questions'][0]['options'][0]='50%'
    if change=='duplicate_options': payload['questions'][0]['options'][1]=payload['questions'][0]['options'][0]
    if change=='bad_answer': payload['questions'][0]['answer']=3
    if change=='equation': payload['readings'][2]['body']+=' Q = kT ln 2'
    if change=='long_body': payload['readings'][0]['body']='가'*241
    if change=='term_before_definition':
        payload['terms']=[{'term':'오탐률','plain_definition':'멀쩡한 글을 잘못 의심하는 비율'}]
        payload['questions'][0]['prompt']='오탐률을 같게 맞추면 모든 문제가 해결될까요?'
        payload['readings'][3]['body']+=' 멀쩡한 글을 잘못 의심하는 비율을 오탐률이라고 해요.'
    with pytest.raises(ValidationError): LessonContent.model_validate(payload)


def test_unknown_source_is_rejected(payload, brief):
    payload['readings'][0]['source_ids']=['s2']
    with pytest.raises(ValueError, match='Unknown source'): validate_grounding(LessonContent.model_validate(payload),brief)


def test_discussion_requires_conversation_brief(payload, brief):
    payload['discussion']=None
    with pytest.raises(ValueError, match='Discussion brief'): validate_grounding(LessonContent.model_validate(payload),brief)


def test_success_is_draft_not_published(payload,brief,topic,monkeypatch):
    authored = {k:payload[k] for k in ['title','hook','terms','discussion']}
    authored['blocks']=[{'readings':payload['readings'][i*2:i*2+2],
                         'question':{k:v for k,v in payload['questions'][i].items() if k not in ['after_reading','evidence_readings']}} for i in range(3)]
    invoke=Mock(return_value={'parsed':AuthoredLesson.model_validate(authored),'parsing_error':None,
                              'raw':SimpleNamespace(usage_metadata={'input_tokens':10,'output_tokens':20}, response_metadata={'stop_reason':'end_turn'})})
    model=Mock();model.with_structured_output.return_value.invoke=invoke
    factory=Mock(return_value=model);monkeypatch.setattr(service,'chat_model',factory)
    result=service.generate_lesson(brief,topic)
    assert result['status']=='needs_editorial_review'
    assert result['discussion_chat_connected'] is False
    assert result['usage']['output_tokens']==20
    assert result['sources'][0]['url']==str(brief.sources[0].url)
    factory.assert_called_once_with(6000, timeout=120)
    invoke.assert_called_once()


def test_failure_does_not_retry_or_leak_credentials(brief,topic,monkeypatch):
    model=Mock(); model.with_structured_output.return_value.invoke.side_effect=RuntimeError('fake-secret-not-for-output')
    factory=Mock(return_value=model);monkeypatch.setattr(service,'chat_model',factory)
    with pytest.raises(service.GenerationError) as err: service.generate_lesson(brief,topic)
    assert 'fake-secret' not in str(err.value)
    model.with_structured_output.return_value.invoke.assert_called_once()


@pytest.mark.parametrize('response', [
    {'parsed':None,'parsing_error':'invalid','raw':None},
    {'parsed':{},'parsing_error':None,'raw':SimpleNamespace(response_metadata={'stop_reason':'max_tokens'})}
])
def test_invalid_or_truncated_response_rejected(brief,topic,monkeypatch,response):
    model=Mock();model.with_structured_output.return_value.invoke.return_value=response
    monkeypatch.setattr(service,'chat_model',Mock(return_value=model))
    with pytest.raises(service.GenerationError):service.generate_lesson(brief,topic)


def test_topic_candidates_must_use_supplied_sources(brief,topic,monkeypatch):
    from content_models import TopicBatch
    items=[topic.model_copy(update={'title':f'후보 {i}','source_ids':['s2']}) for i in range(3)]
    monkeypatch.setattr(service,'_invoke',lambda *args:(TopicBatch(candidates=items),None))
    with pytest.raises(service.GenerationError,match='unknown source'):service.propose_topics(brief)


def test_editorial_exclusions_reject_out_of_scope_hook(brief,topic,monkeypatch):
    from content_models import TopicBatch
    items=[topic.model_copy(update={'title':f'후보 {i}'}) for i in range(3)]
    items[0].hook='불을 더 켜면 범죄가 줄어들까요?'
    monkeypatch.setattr(service,'_invoke',lambda *args:(TopicBatch(candidates=items),None))
    with pytest.raises(service.GenerationError,match='excluded subject'):service.propose_topics(brief)


def test_plain_definition_is_attached_to_intro_card(payload):
    payload['readings'][1]['body']+=' 눈부심을 글레어라고도 해요.'
    payload['terms']=[{'term':'글레어','plain_definition':'눈에 들어온 빛 때문에 보기 불편한 현상'}]
    cards=ordered_cards(LessonContent.model_validate(payload))
    assert cards[0]['term_definitions']==[]
    assert cards[1]['term_definitions'][0]['term']=='글레어'


def test_calculation_word_in_a_misconception_is_not_a_math_exercise(payload):
    payload['questions'][0]['options'][2]='공식 하나로 모든 상황을 판단한다'
    assert LessonContent.model_validate(payload)


def test_definition_follows_actual_first_mention_in_title(payload):
    payload['readings'][0]['title']='눈부심, 글레어를 살펴봐요'
    payload['terms']=[{'term':'글레어','plain_definition':'눈에 들어온 빛 때문에 보기 불편한 현상'}]
    cards=ordered_cards(LessonContent.model_validate(payload))
    assert cards[0]['term_definitions'][0]['term']=='글레어'


def test_spacing_does_not_detach_definition(payload):
    payload['readings'][0]['body']+=' 하향조명을 떠올려 보세요.'
    payload['terms']=[{'term':'하향 조명','plain_definition':'빛을 아래쪽으로 향하게 하는 조명'}]
    assert ordered_cards(LessonContent.model_validate(payload))[0]['term_definitions']
