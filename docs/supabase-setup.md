# Supabase 로그인 및 DB 초기화

## 이번 구현
이메일/비밀번호 가입·로그인·로그아웃·비밀번호 재설정. 비밀번호는 Supabase Auth에서 관리하며 public.users에는 저장하지 않는다. 가입 시 트리거가 public.users에 프로필을 만든다. 기존 bigint 사용자 ID를 유지하고 auth_subject UUID로 auth.users와 연결한다.

학습 데이터는 아직 브라우저 공용 시연 저장소다. 로그인 계정의 실제 학습 이력이라고 해석하면 안 된다. 계정별 기록·추천·채점 API는 다음 FastAPI 단계에서 구현한다.

## 1. SQL Editor
새 프로젝트에 기존 테이블이 없다면 db/001_supabase_initial.sql 전체를 한 번 실행한다. 기존 schema.sql은 별도로 실행하지 않는다. 001은 트랜잭션으로 테이블·인증 연결·RLS를 함께 적용한다. 반복 실행용이 아니며 실패 시 삭제하거나 덮어쓰지 말고 오류를 확인한다.

기존 schema.sql을 이미 실행했다면 001을 실행하지 않는다. 기존 users.auth_subject 값이 모두 실제 auth.users.id UUID인지 먼저 확인한다. 그 조건을 만족하고 아직 인증 정책을 적용하지 않았다면 db/002_existing_schema_auth.sql을 한 번 실행한다. 테스트 문자열 등이 있으면 자동 삭제하지 말고 데이터 매핑 후 진행한다.

모든 앱 테이블에 RLS를 활성화하고 anon/authenticated의 직접 권한을 철회한다. authenticated는 자기 프로필만 SELECT할 수 있다. 향후 개인 데이터는 JWT 검증과 소유권 검사를 수행하는 FastAPI를 통해 접근한다. 이는 브라우저가 정답·완료 상태를 임의 변경하지 못하도록 하는 구조다. DB 관리자 연결은 RLS를 우회할 수 있으므로 서버 소유권 검사는 필수다.

## 2. Supabase Auth 설정
Authentication → Sign In / Providers에서 Email을 활성화하고 이메일 확인을 유지한다. 비밀번호 최소 길이는 8 이상으로 설정한다. URL Configuration의 Site URL을 Vercel 사이트 주소로 설정한다. Redirect URLs에 실제 사이트 루트 URL과 http://localhost:5173/ 를 추가한다. URL은 정확한 실제 값을 사용한다.

기본 메일 발송 서비스는 테스트용으로 수신자/발송량에 제한이 있다. 공개 회원가입과 비밀번호 재설정 메일은 Authentication의 SMTP 설정에 외부 발송 서비스를 연결한 뒤 검증한다. 개발 테스트는 Authentication → Users → Add user에서 테스트 계정을 생성하고 이메일을 확인 처리해 로그인할 수도 있다. 이 방법은 실제 이메일 전달 테스트를 대신하지 않는다.

## 3. 프런트 설정
프로젝트 Connect 또는 Settings → API Keys에서 프로젝트 URL과 Publishable key를 확인한다. secret/service_role 키와 DB 비밀번호는 프런트에 넣지 않는다.
로컬 .env.local을 .env.example 형식으로 작성한다. Vercel → Settings → Environment Variables에도 동일한 두 변수를 Production에 추가한다. Preview/Development를 사용하면 해당 환경에도 추가한다. 변경 후 재배포한다.

VITE_SUPABASE_URL / VITE_SUPABASE_PUBLISHABLE_KEY

npm install 후 npm run dev. 내 정보에서 가입·로그인한다. 회원가입 후 Authentication → Users 및 Table Editor → users에 각각 계정과 프로필이 생성되는지 확인한다. 환경변수 미설정 상태에서는 설정 안내가 표시된다.

## 4. 검증
- 이메일 확인/로그인/로그아웃/새로고침 후 세션 유지.
- 비밀번호 재설정 링크를 열면 새 비밀번호 폼이 표시된다.
- 서로 다른 두 테스트 사용자 토큰으로 GET /rest/v1/users를 호출하면 본인 행만 반환된다.
- 비로그인 요청은 users/learning_sessions/quiz_options를 읽거나 쓸 수 없어야 한다.
- 메일 전달, 실제 인증, DB 정책 실행은 원격 설정 이후 검증해야 한다. 로컬 빌드 성공은 이를 검증하지 않는다.

## 5. 다음 개발 및 배포
지금은 브라우저 → Supabase Auth 연결이며 DATABASE_URL은 필요 없다. FastAPI에서 학습 데이터 저장을 구현할 때 Supabase Connect의 Session pooler 연결 문자열을 서버 전용 DATABASE_URL로 등록한다. 공개 VITE_ 변수로 등록하지 않는다.

FastAPI 구현: JWT 검증 → auth_subject로 사용자 조회 → 콘텐츠 초기 데이터 → 주제 조회 → 퀴즈 제출 → 필수 활동 검증 → 완료 및 기록. 예시 콘텐츠는 검증 전 출처를 사실처럼 저장하지 않는다.

현재 Vercel 배포는 Vite 정적 화면이다. FastAPI도 Vercel에 별도 프로젝트로 배포할 수 있으므로 Render 가입은 필수가 아니다. 이후 같은 저장소의 backend 폴더를 Root Directory로 하는 FastAPI 프로젝트를 생성하고, 프런트의 VITE_API_BASE_URL에 서버 URL을 등록한다. 서버 CORS에는 실제 프런트 Origin을 허용한다. AI와 긴 작업의 실행 제한은 도입할 때 검토한다.
