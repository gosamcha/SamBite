BEGIN;
-- App tables are backend-owned. The browser may only read its own profile.
ALTER TABLE public.users ALTER COLUMN auth_subject TYPE uuid USING auth_subject::uuid;
ALTER TABLE public.users ADD CONSTRAINT users_auth_subject_fk FOREIGN KEY(auth_subject) REFERENCES auth.users(id) ON DELETE CASCADE;
CREATE FUNCTION public.sambite_create_profile() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
 INSERT INTO public.users(auth_subject,display_name)
 VALUES(NEW.id, coalesce(nullif(left(trim(NEW.raw_user_meta_data->>'display_name'),40),''),'학습자'))
 ON CONFLICT(auth_subject) DO NOTHING;
 RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.sambite_create_profile() FROM PUBLIC,anon,authenticated;
CREATE TRIGGER sambite_auth_user_created AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION public.sambite_create_profile();
INSERT INTO public.users(auth_subject,display_name)
SELECT id,coalesce(nullif(left(trim(raw_user_meta_data->>'display_name'),40),''),'학습자') FROM auth.users ON CONFLICT(auth_subject) DO NOTHING;
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['users','domains','user_interests','domain_connections','topics','topic_domains','tags','topic_tags','articles','sources','media','daily_sets','daily_items','quizzes','quiz_options','learning_sessions','quiz_attempts','discussion_messages','bookmarks','error_reports','topic_embeddings'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon, authenticated',t);
 END LOOP;
END $$;
GRANT SELECT ON public.users TO authenticated;
CREATE POLICY own_profile_read ON public.users FOR SELECT TO authenticated USING(auth_subject=(select auth.uid()));
-- No browser write policy for completion, quiz answers or assistant messages.
-- Future FastAPI must verify JWT, map auth_subject, enforce ownership and activities.

COMMIT;
