BEGIN;
ALTER TABLE public.learning_sessions ADD COLUMN IF NOT EXISTS card_position integer NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS public.card_attempts (
 session_id bigint REFERENCES public.learning_sessions ON DELETE CASCADE,
 card_id text NOT NULL, choice integer NOT NULL CHECK(choice BETWEEN 0 AND 2),
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(session_id,card_id)
);
CREATE TABLE IF NOT EXISTS public.content_jobs (
 id uuid PRIMARY KEY, user_id bigint NOT NULL REFERENCES public.users ON DELETE CASCADE,
 kind text NOT NULL CHECK(kind IN ('interest','fusion','discussion')), query text NOT NULL,
 stage text NOT NULL DEFAULT 'search', running boolean NOT NULL DEFAULT false,
 data jsonb NOT NULL DEFAULT '{}', topic_id bigint REFERENCES public.topics,
 error text, run_token uuid, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.discussion_turns (
 request_id uuid PRIMARY KEY, session_id bigint NOT NULL REFERENCES public.learning_sessions ON DELETE CASCADE,
 user_text text NOT NULL, status text NOT NULL CHECK(status IN ('pending','sent','failed')),
 reply text, citations jsonb NOT NULL DEFAULT '[]', run_token uuid,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_discussion ON public.discussion_turns(session_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS jobs_by_owner ON public.content_jobs(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS turns_by_session ON public.discussion_turns(session_id,created_at);
CREATE TABLE IF NOT EXISTS public.ai_calls (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,user_id bigint NOT NULL REFERENCES public.users ON DELETE CASCADE,
 purpose text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.card_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.content_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_turns ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.card_attempts,public.content_jobs,public.discussion_turns FROM anon,authenticated;
ALTER TABLE public.ai_calls ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.ai_calls FROM anon,authenticated;
COMMIT;
