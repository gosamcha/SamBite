"""Shared lesson registry; no personal session, rating or discussion is stored here."""
from uuid import uuid4
from psycopg.types.json import Jsonb
from embeddings import normalize_query,cache_key,model_key,cosine

def find_exact(connection,query,kind):
    return connection.execute('''SELECT t.id,t.title,a.body FROM public.shared_query_aliases s
      JOIN public.shared_topics st ON st.topic_id=s.topic_id JOIN public.topics t ON t.id=s.topic_id
      JOIN LATERAL(SELECT body FROM public.articles WHERE topic_id=t.id AND generation_status='ready' ORDER BY version DESC LIMIT 1)a ON true
      WHERE s.normalized_query=%s AND s.kind=%s AND t.status<>'hidden' LIMIT 1''',(normalize_query(query),kind)).fetchone()

def semantic_candidates(connection,vector,kind):
    rows=connection.execute('''SELECT t.id,t.title,t.core_question,t.learning_goal,s.embedding_text,e.embedding
      FROM public.shared_topics s JOIN public.topics t ON t.id=s.topic_id
      JOIN public.topic_embeddings e ON e.topic_id=t.id AND e.model=%s
      WHERE s.kind=%s AND t.status<>'hidden' AND EXISTS(SELECT 1 FROM public.articles a WHERE a.topic_id=t.id AND a.generation_status='ready')
      ORDER BY s.created_at DESC LIMIT 1000''',(model_key(),kind)).fetchall()
    ranked=sorted([(cosine(vector,r['embedding']),r) for r in rows],key=lambda p:p[0],reverse=True)
    return [{**{k:v for k,v in r.items() if k!='embedding'},'similarity':score} for score,r in ranked[:3] if score>=0.88]

def register(connection,topic_id,query,kind,vector=None):
    connection.execute('''INSERT INTO public.shared_topics(topic_id,normalized_query,kind,embedding_text)
      VALUES(%s,%s,%s,%s) ON CONFLICT(topic_id) DO NOTHING''',(topic_id,normalize_query(query),kind,query))
    add_alias(connection,topic_id,query,kind)
    if vector:
        connection.execute('''INSERT INTO public.topic_embeddings(topic_id,model,embedding) VALUES(%s,%s,%s)
          ON CONFLICT(topic_id,model) DO UPDATE SET embedding=EXCLUDED.embedding,created_at=now()''',(topic_id,model_key(),vector))

def add_alias(connection,topic_id,query,kind):
    connection.execute('''INSERT INTO public.shared_query_aliases(normalized_query,kind,topic_id) VALUES(%s,%s,%s)
       ON CONFLICT(normalized_query,kind) DO UPDATE SET topic_id=EXCLUDED.topic_id''',(normalize_query(query),kind,topic_id))

def alias_done(connection,row,topic_id,reason):
    data={**row['data'],'cache_hit':reason}
    return connection.execute("UPDATE public.content_jobs SET stage='done',running=false,topic_id=%s,data=%s,error=NULL,updated_at=now() WHERE id=%s RETURNING *",(topic_id,Jsonb(data),row['id'])).fetchone()
