BEGIN;
CREATE TABLE IF NOT EXISTS public.app_admins(
 user_id bigint PRIMARY KEY REFERENCES public.users ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.shared_topics(
 topic_id bigint PRIMARY KEY REFERENCES public.topics,
 normalized_query text NOT NULL, kind text NOT NULL,
 embedding_text text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS shared_query_kind ON public.shared_topics(normalized_query,kind);
CREATE TABLE IF NOT EXISTS public.shared_query_aliases(
 normalized_query text NOT NULL,kind text NOT NULL,topic_id bigint NOT NULL REFERENCES public.shared_topics(topic_id),
 PRIMARY KEY(normalized_query,kind)
);
CREATE TABLE IF NOT EXISTS public.shared_generation(
 cache_key text PRIMARY KEY, job_id uuid REFERENCES public.content_jobs,
 topic_id bigint REFERENCES public.topics, updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.error_reports ADD COLUMN IF NOT EXISTS request_id uuid;
CREATE UNIQUE INDEX IF NOT EXISTS reports_request ON public.error_reports(request_id) WHERE request_id IS NOT NULL;
ALTER TABLE public.error_reports ADD COLUMN IF NOT EXISTS resolution_note text;
ALTER TABLE public.app_admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shared_topics ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shared_generation ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shared_query_aliases ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.app_admins,public.shared_topics,public.shared_generation,public.shared_query_aliases FROM anon,authenticated;
COMMIT;
