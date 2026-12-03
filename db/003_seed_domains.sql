-- Existing tables and records are preserved. Run once or repeat safely.
BEGIN;
INSERT INTO public.domains(name)
VALUES ('과학'),('심리'),('사회'),('역사'),('예술'),('언어'),('기술'),('생태')
ON CONFLICT(name) DO NOTHING;
COMMIT;
