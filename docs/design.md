# SamBite 화면 및 데이터 설계

## 구현 범위
React + TypeScript 모바일 웹 UI. 서버 없이 예시 콘텐츠와 localStorage로 동작한다. 본문/출처는 기획서의 시연 내용을 재구성한 것으로, 원문 검증이 끝난 출판 콘텐츠가 아니다. AI, RAG, 인증, 실제 DB 연결은 미구현이다. 시연 토론 응답은 고정 문구다.

## 화면 흐름
오늘 → 주제 상세 → 퀴즈(흥미형/융합형) 또는 토론 → 완료·선택 별점 → 오늘/기록.
하단 탭은 오늘, 기록, 내 정보. 내 정보에서 관심 분야 선택, 상세에서 북마크와 오류 신고를 제공한다. 기록은 유형 필터와 저장 목록을 제공한다. 최초 온보딩은 내 정보의 관심 분야 화면을 재사용할 예정이며 현재 강제하지 않는다.

## DB 관계
```mermaid
erDiagram
 users ||--o{ user_interests : selects
 domains ||--o{ user_interests : contains
 users ||--o{ daily_sets : receives
 daily_sets ||--|{ daily_items : contains
 topics ||--o{ daily_items : recommends
 topics ||--o{ articles : versions
 articles ||--o{ sources : cites
 articles ||--o| quizzes : checks
 quizzes ||--|{ quiz_options : offers
 users ||--o{ learning_sessions : learns
 articles ||--o{ learning_sessions : preserves
 learning_sessions ||--o{ quiz_attempts : submits
 learning_sessions ||--o{ discussion_messages : discusses
```

공통 콘텐츠와 개인 대화는 분리한다. 본문 수정은 새 articles.version을 만들며 학습 기록은 당시 article_id를 보존한다. 별점 NULL은 미평가이고 0점이 아니다. source의 발행일을 모르면 NULL로 두고 조회일은 필수다. 미디어는 이용 조건·대체 텍스트를 저장한다.

## 서버에서 보장할 규칙
스키마의 UNIQUE/FK 외에 아래 검증을 FastAPI 서비스 계층의 트랜잭션으로 구현한다.
- 일일 추천은 사용자 현지 날짜별 한 세트. 유형별 정확히 1개, 총 3개를 한 트랜잭션으로 생성한다. 동일 날짜 요청 경쟁 시 UNIQUE 충돌 후 기존 세트를 반환한다.
- 미탐색 분야는 실서비스 완료 이력이 없는 분야다. 최소 하나 포함한다. 모든 분야를 완료했거나 후보가 부족하면 가장 오래 학습하지 않은 분야로 대체하고 추천 사유를 기록한다.
- 공개 시 퀴즈 선택지가 2개 이상이고 정답이 정확히 하나인지 검증한다. DB 인덱스는 최대 하나만 보장한다.
- 퀴즈 제출 시 session.article_id와 quiz.article_id가 같은지 확인한다. 정답은 제출 전 API에서 제외한다. 오답도 제출 및 해설 확인으로 완료 가능하다.
- 토론 완료는 본문 읽음 + 사용자 sent 메시지 1개 + 그 뒤의 assistant sent 응답 1개가 필요하다. is_mock=true 메시지는 실서비스 완료에 포함하지 않는다.
- 완료 API는 행 잠금으로 멱등 처리한다. 일일 달성은 mode=live인 완료 기록이 1건 이상인지로 계산한다. 별점은 완료 후 별도 수정한다.
- 모든 개인 데이터 요청에 인증 사용자의 소유권을 확인한다. 프런트에 DB 자격증명이나 AI 키를 넣지 않는다.

## 예정 API
| 메서드·경로 | 역할 |
|---|---|
| GET /api/today | 서버 날짜 기준 당일 고정 추천 및 목표 |
| PUT /api/me/interests | 관심 분야 저장 |
| GET /api/topics/{id} | 게시된 본문·이미지·출처·정답 없는 퀴즈 |
| POST /api/sessions | 해당 본문 버전 학습 시작 |
| POST /api/sessions/{id}/read | 본문 읽음 기록 |
| POST /api/sessions/{id}/quiz | 선택지 검증 후 정답·해설 반환 |
| POST /api/sessions/{id}/messages | 사용자 의견 저장 및 AI 응답 요청 |
| POST /api/sessions/{id}/complete | 필수 활동 검증 후 완료 |
| PUT /api/sessions/{id}/rating | 선택 별점 1~5 또는 null |
| GET /api/history?kind=&cursor= | 과거 본문 버전과 활동 기록 |
| PUT, DELETE /api/bookmarks/{topicId} | 북마크 관리 |
| POST /api/reports | 본문 버전과 사유 저장 |

오류 응답은 {code,message,retryable}. AI 실패 시 사용자 입력을 유지하고 재시도 요청 키로 중복 응답을 막는다. AI 미연결 상태에서는 503 AI_NOT_CONFIGURED를 반환하도록 구현할 예정이다.

## 다음 단계
FastAPI 및 PostgreSQL 연결 → 예시 데이터 삽입 → 인증/소유권 → 추천 트랜잭션 → 출처 검증 → Gemini/RAG 어댑터. 모델명은 서버 환경변수로 관리하며 기획서의 예정 모델을 하드코딩하지 않는다.
