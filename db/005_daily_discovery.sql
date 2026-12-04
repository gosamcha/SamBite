BEGIN;
CREATE TABLE IF NOT EXISTS public.discovery_days(
 user_id bigint REFERENCES public.users ON DELETE CASCADE,
 local_date date NOT NULL, slots jsonb NOT NULL,
 PRIMARY KEY(user_id,local_date)
);
ALTER TABLE public.discovery_days ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.discovery_days FROM anon,authenticated;
COMMIT;
