"""Versioned draft contract. Structural checks are not a factual/editorial review."""
import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

Kind = Literal['interest', 'fusion', 'discussion']
Short = Annotated[str, Field(min_length=1, max_length=90)]
SourceId = Annotated[str, Field(pattern=r'^s[1-6]$')]


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Evidence(Model):
    id: SourceId
    title: Annotated[str, Field(min_length=1, max_length=160)]
    url: HttpUrl
    summary: Annotated[str, Field(min_length=30, max_length=2000)]
    checked_on: Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$')]


class Brief(Model):
    kind: Kind
    interests: list[Short] = Field(min_length=1, max_length=3)
    sources: list[Evidence] = Field(min_length=1, max_length=6)
    excluded_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def unique_sources(self):
        if len({s.id for s in self.sources}) != len(self.sources):
            raise ValueError('Duplicate evidence IDs')
        return self


class Topic(Model):
    title: Short
    hook: Annotated[str, Field(min_length=10, max_length=100)]
    core_question: Short
    everyday_entry: Annotated[str, Field(min_length=10, max_length=180)]
    surprising_point: Annotated[str, Field(min_length=10, max_length=180)]
    source_ids: list[SourceId] = Field(min_length=1, max_length=6)


class TopicBatch(Model):
    candidates: list[Topic] = Field(min_length=3, max_length=3)


class Panel(Model):
    label: Annotated[str, Field(min_length=1, max_length=24)]
    text: Annotated[str, Field(min_length=1, max_length=70)]


class Reading(Model):
    title: Annotated[str, Field(min_length=1, max_length=55)]
    body: Annotated[str, Field(min_length=50, max_length=240)]
    panels: list[Panel] = Field(default_factory=list, max_length=3)
    source_ids: list[SourceId] = Field(min_length=1, max_length=6)
    fictional_example: bool


class QuestionText(Model):
    prompt: Annotated[str, Field(min_length=10, max_length=100)]
    options: list[Annotated[str, Field(min_length=1, max_length=75)]] = Field(min_length=3, max_length=3)
    answer: Annotated[int, Field(strict=True, ge=0, le=2)]
    explanation: Annotated[str, Field(min_length=20, max_length=200)]

    @model_validator(mode='after')
    def answerable_without_calculation(self):
        if len(set(self.options)) != 3:
            raise ValueError('Quiz options must be distinct')
        text = ' '.join([self.prompt, *self.options])
        if re.search(r'\d|[=≥≤∑×÷]|\\frac', text) or re.search(r'계산해|계산하|몇\s*(?:퍼센트|%|명|개)|분모', self.prompt):
            raise ValueError('Use a qualitative question, not a numerical/formula exercise')
        return self


class Question(QuestionText):
    after_reading: Literal[2, 4, 6]
    evidence_readings: list[Annotated[int, Field(strict=True, ge=1, le=6)]] = Field(min_length=1, max_length=6)

    @model_validator(mode='after')
    def prior_material_only(self):
        if max(self.evidence_readings) > self.after_reading:
            raise ValueError('Quiz depends on unread material')
        return self


class Term(Model):
    term: Annotated[str, Field(min_length=2, max_length=30)]
    plain_definition: Annotated[str, Field(min_length=5, max_length=100)]


class DiscussionBrief(Model):
    # This prepares a later conversational service; it is NOT an AI reply.
    opening_question: Annotated[str, Field(min_length=10, max_length=120)]
    perspectives: list[Annotated[str, Field(min_length=10, max_length=150)]] = Field(min_length=2, max_length=3)
    follow_up_angles: list[Annotated[str, Field(min_length=10, max_length=120)]] = Field(min_length=2, max_length=3)


class LessonContent(Model):
    title: Short
    hook: Annotated[str, Field(min_length=10, max_length=100)]
    readings: list[Reading] = Field(min_length=6, max_length=6)
    questions: list[Question] = Field(min_length=3, max_length=3)
    terms: list[Term] = Field(max_length=3)
    discussion: DiscussionBrief | None

    @model_validator(mode='after')
    def enforce_reading_flow(self):
        if [q.after_reading for q in self.questions] != [2, 4, 6]:
            raise ValueError('Questions must follow readings 2, 4 and 6')
        displayed = ' '.join([self.title, self.hook, *[r.body + r.title + ' '.join(p.label+p.text for p in r.panels) for r in self.readings], *[q.explanation for q in self.questions]])
        if re.search(r'\\(?:frac|sum|begin)|\$\$|[∑÷]|[A-Za-z0-9]\s*[=≥≤×]|\b(?:ln|log)\b|\d\s*\^', displayed):
            raise ValueError('Equations do not belong in the general-audience reading flow')
        for term in self.terms:
            first = first_reading_for_term(self, term.term)
            for question in self.questions:
                text = question.prompt+' '.join(question.options)+question.explanation
                if term.term.replace(' ','') in text.replace(' ','') and (first is None or question.after_reading < first):
                    raise ValueError('Quiz uses a technical term before any reading introduces it')
        return self


class ReadingBlock(Model):
    readings: list[Reading] = Field(min_length=2, max_length=2)
    question: QuestionText


class AuthoredLesson(Model):
    title: Short
    hook: Annotated[str, Field(min_length=10, max_length=100)]
    blocks: list[ReadingBlock] = Field(min_length=3, max_length=3)
    terms: list[Term] = Field(max_length=3)
    discussion: DiscussionBrief | None

    def to_content(self):
        # Ask the model to author pairs, not count interleaved UI positions.
        return LessonContent.model_validate({
            'title':self.title, 'hook':self.hook,
            'readings':[r.model_dump() for b in self.blocks for r in b.readings],
            'questions':[dict(**b.question.model_dump(), after_reading=(i+1)*2,
                              evidence_readings=[i*2+1,i*2+2]) for i,b in enumerate(self.blocks)],
            'terms':[t.model_dump() for t in self.terms],
            'discussion':self.discussion.model_dump() if self.discussion else None,
        })


def first_reading_for_term(content, term):
    needle = re.sub(r'\s+', '', term)
    for number, reading in enumerate(content.readings, 1):
        text = reading.title+reading.body+' '.join(p.label+p.text for p in reading.panels)
        if needle in re.sub(r'\s+', '', text):
            return number
    return None


def validate_grounding(content: LessonContent, brief: Brief):
    known = {s.id for s in brief.sources}
    if any(set(r.source_ids)-known for r in content.readings):
        raise ValueError('Unknown source reference')
    if (brief.kind == 'discussion') != (content.discussion is not None):
        raise ValueError('Discussion brief is required only for discussion lessons')


def ordered_cards(content: LessonContent):
    """The server controls order; the model cannot put three quizzes at the end."""
    result = []
    by_reading = {q.after_reading: q for q in content.questions}
    for number, reading in enumerate(content.readings, 1):
        result.append({'id': f'r{number}', 'type': 'reading', **reading.model_dump(),
                       'term_definitions': [t.model_dump() for t in content.terms if first_reading_for_term(content, t.term) == number]})
        if number in by_reading:
            result.append({'id': f'q{number//2}', 'type': 'quiz', **by_reading[number].model_dump()})
    return result
