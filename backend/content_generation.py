"""Offline editorial generation service. No public endpoint or database writes."""
from datetime import datetime, timezone
from pydantic import ValidationError
from ai import chat_model
from content_models import Brief, Topic, TopicBatch, AuthoredLesson, ordered_cards, validate_grounding
from content_prompts import EDITORIAL_RULES, TOPIC_PROMPT, LESSON_PROMPT, PROMPT_VERSION


class GenerationError(RuntimeError):
    def __init__(self,message,code='validation'):
        super().__init__(message);self.code=code


def _check_scope(value, brief):
    # Optional editorial guardrails, not a substitute for verifying factual support.
    text = value.model_dump_json()
    if any(term in text for term in brief.excluded_terms):
        raise GenerationError('Output included an editorially excluded subject; no draft saved')


def _invoke(schema, system, payload, budget):
    # One bounded request. No hidden retry/repair loop spending the school quota.
    try:
        result = chat_model(budget, timeout=120).with_structured_output(schema, include_raw=True).invoke([
            ('system', system), ('human', payload.model_dump_json() if hasattr(payload, 'model_dump_json') else payload)
        ])
    except Exception as exc:
        status=getattr(exc,'status_code',None)
        code='quota' if status==429 else 'credentials' if status in (401,403) else 'timeout' if 'Timeout' in type(exc).__name__ else 'provider'
        raise GenerationError('Model request failed',code) from None
    raw = result.get('raw')
    if getattr(raw, 'response_metadata', {}).get('stop_reason') == 'max_tokens':
        raise GenerationError('Model output was truncated; no draft saved','truncated')
    if result.get('parsing_error') or result.get('parsed') is None:
        error = result.get('parsing_error')
        if isinstance(error, ValidationError):
            issues = '; '.join('.'.join(map(str,e['loc']))+': '+e['msg']
                               for e in error.errors(include_input=False, include_url=False)[:6])
        else:
            issues = type(error).__name__
        raise GenerationError('Model output failed schema validation; no draft saved. '+issues)
    try:
        parsed = schema.model_validate(result['parsed'])
    except ValidationError:
        raise GenerationError('Model output failed schema validation; no draft saved') from None
    return parsed, getattr(raw, 'usage_metadata', None)


def propose_topics(brief: Brief):
    batch, usage = _invoke(TopicBatch, TOPIC_PROMPT, brief, 2000)
    known = {s.id for s in brief.sources}
    if any(set(t.source_ids)-known for t in batch.candidates):
        raise GenerationError('Topic referenced an unknown source; no draft saved')
    if len({t.title for t in batch.candidates}) != 3:
        raise GenerationError('Topic candidates must be distinct; no draft saved')
    _check_scope(batch, brief)
    return batch, usage


def generate_lesson(brief: Brief, topic: Topic, repair_hint=None):
    import json
    if set(topic.source_ids)-{s.id for s in brief.sources}:
        raise GenerationError('Selected topic references an unknown source')
    _check_scope(topic, brief)
    payload = json.dumps({'brief': brief.model_dump(mode='json'), 'selected_topic': topic.model_dump()}, ensure_ascii=False)
    authored, usage = _invoke(AuthoredLesson, LESSON_PROMPT + ('\n이전 출력에서 형식 검사를 통과하지 못했다. 본문은 100~170자, panels는 꼭 필요한 카드에만 0~2개. 모든 문자열을 길이 상한보다 여유 있게 짧게 쓴다. '+repair_hint if repair_hint else ''), payload, 6000)
    try:
        content = authored.to_content()
    except ValidationError as exc:
        issues = '; '.join(e['msg'] for e in exc.errors(include_input=False, include_url=False)[:6])
        raise GenerationError('Draft consistency check failed; no draft saved. '+issues) from None
    _check_scope(content, brief)
    try:
        validate_grounding(content, brief)
    except ValueError as exc:
        raise GenerationError(str(exc)) from None
    return {
        'schema_version': 'sambite-card-draft-v1', 'prompt_version': PROMPT_VERSION,
        'status': 'needs_editorial_review', 'created_at': datetime.now(timezone.utc).isoformat(),
        'kind': brief.kind, 'selected_topic': topic.model_dump(),
        'content': content.model_dump(), 'cards': balanced_quizzes(ordered_cards(content)),
        'sources': [s.model_dump(mode='json') for s in brief.sources], 'usage': usage,
        'review_required': ['근거가 실제 주장과 일치하는지', '집단·상황을 질문보다 먼저 소개했는지',
                            '비전공자가 쉽게 읽는지', '퀴즈 정답이 하나인지', '토론의 가치 판단을 정답으로 강요하지 않는지'],
        'discussion_chat_connected': False,
    }


def balanced_quizzes(cards, rng=None):
    """Shuffle once before persistence, preserving correct text; never shuffle on reads."""
    import copy,random
    rng=rng or random.SystemRandom();cards=copy.deepcopy(cards)
    targets=[0,1,2];rng.shuffle(targets)
    quizzes=[c for c in cards if c['type']=='quiz']
    for card,target in zip(quizzes,targets):
        correct=card['options'][card['answer']]
        wrong=[text for i,text in enumerate(card['options']) if i!=card['answer']]
        rng.shuffle(wrong);wrong.insert(target,correct)
        card['options']=wrong;card['answer']=target
    return cards
