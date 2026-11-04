-- PostgreSQL 15+ / initial design. Run in an empty database.
BEGIN;
CREATE TABLE users(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, auth_subject text UNIQUE NOT NULL, display_name text NOT NULL, timezone text NOT NULL DEFAULT 'Asia/Seoul', created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE domains(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text UNIQUE NOT NULL);
CREATE TABLE user_interests(user_id bigint REFERENCES users ON DELETE CASCADE, domain_id bigint REFERENCES domains, PRIMARY KEY(user_id,domain_id));
CREATE TABLE domain_connections(domain_a bigint REFERENCES domains,domain_b bigint REFERENCES domains,PRIMARY KEY(domain_a,domain_b),CHECK(domain_a<domain_b));
CREATE TABLE topics(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('interest','discussion','fusion')),title text NOT NULL, core_question text NOT NULL, learning_goal text NOT NULL, status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','hidden')), UNIQUE(id,kind));
CREATE TABLE topic_domains(topic_id bigint REFERENCES topics,domain_id bigint REFERENCES domains,PRIMARY KEY(topic_id,domain_id));
CREATE TABLE tags(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,name text UNIQUE NOT NULL);
CREATE TABLE topic_tags(topic_id bigint REFERENCES topics,tag_id bigint REFERENCES tags,PRIMARY KEY(topic_id,tag_id));
CREATE TABLE articles(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,topic_id bigint NOT NULL REFERENCES topics,version integer NOT NULL CHECK(version>0), body jsonb NOT NULL, reading_minutes integer NOT NULL CHECK(reading_minutes>0), generation_status text NOT NULL CHECK(generation_status IN ('pending','ready','failed')), created_at timestamptz NOT NULL DEFAULT now(),UNIQUE(topic_id,version),UNIQUE(id,topic_id));
CREATE UNIQUE INDEX one_pending_article ON articles(topic_id) WHERE generation_status='pending';
CREATE TABLE sources(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,article_id bigint NOT NULL REFERENCES articles,url text NOT NULL,title text NOT NULL,published_at date,accessed_at timestamptz NOT NULL, evidence_excerpt text);
CREATE TABLE media(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,article_id bigint NOT NULL REFERENCES articles,url text NOT NULL,alt_text text NOT NULL,license text NOT NULL, attribution text);
CREATE TABLE daily_sets(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,local_date date NOT NULL,UNIQUE(user_id,local_date));
CREATE TABLE daily_items(set_id bigint REFERENCES daily_sets ON DELETE CASCADE,topic_id bigint NOT NULL,kind text NOT NULL,reason text NOT NULL CHECK(reason IN ('interest','unexplored','connected')),PRIMARY KEY(set_id,kind),UNIQUE(set_id,topic_id),FOREIGN KEY(topic_id,kind) REFERENCES topics(id,kind));
CREATE TABLE quizzes(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,article_id bigint UNIQUE NOT NULL REFERENCES articles,question text NOT NULL,explanation text NOT NULL);
CREATE TABLE quiz_options(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,quiz_id bigint NOT NULL REFERENCES quizzes,label text NOT NULL,position integer NOT NULL CHECK(position>=0),is_correct boolean NOT NULL DEFAULT false,UNIQUE(quiz_id,position),UNIQUE(id,quiz_id));
CREATE UNIQUE INDEX at_most_one_correct ON quiz_options(quiz_id) WHERE is_correct;
CREATE TABLE learning_sessions(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,topic_id bigint NOT NULL REFERENCES topics,article_id bigint NOT NULL,started_at timestamptz NOT NULL DEFAULT now(),read_at timestamptz,completed_at timestamptz,completion_local_date date,mode text NOT NULL DEFAULT 'live' CHECK(mode IN ('live','demo')),rating smallint CHECK(rating BETWEEN 1 AND 5),FOREIGN KEY(article_id,topic_id) REFERENCES articles(id,topic_id),CHECK((completed_at IS NULL)=(completion_local_date IS NULL)),CHECK(completed_at IS NULL OR read_at IS NOT NULL));
CREATE TABLE quiz_attempts(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,session_id bigint NOT NULL REFERENCES learning_sessions ON DELETE CASCADE,quiz_id bigint NOT NULL REFERENCES quizzes,option_id bigint NOT NULL,submitted_at timestamptz NOT NULL DEFAULT now(),FOREIGN KEY(option_id,quiz_id) REFERENCES quiz_options(id,quiz_id));
CREATE TABLE discussion_messages(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,session_id bigint NOT NULL REFERENCES learning_sessions ON DELETE CASCADE,role text NOT NULL CHECK(role IN ('user','assistant')),body text NOT NULL CHECK(length(trim(body)) BETWEEN 1 AND 10000),status text NOT NULL CHECK(status IN ('pending','sent','failed')),is_mock boolean NOT NULL DEFAULT false,created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE bookmarks(user_id bigint REFERENCES users ON DELETE CASCADE,topic_id bigint REFERENCES topics,created_at timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(user_id,topic_id));
CREATE TABLE error_reports(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,user_id bigint REFERENCES users ON DELETE SET NULL,article_id bigint NOT NULL REFERENCES articles,reason text NOT NULL CHECK(length(trim(reason))>=5),status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','resolved','dismissed')),created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE topic_embeddings(topic_id bigint REFERENCES topics,model text NOT NULL,embedding double precision[] NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(topic_id,model));
CREATE INDEX history_by_user ON learning_sessions(user_id,completed_at DESC) WHERE completed_at IS NOT NULL;
CREATE INDEX conversation_order ON discussion_messages(session_id,created_at,id);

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

