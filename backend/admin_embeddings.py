from fastapi import APIRouter,Depends,HTTPException
from admin_access import require_admin
from embeddings import embed,configured,model_key,EmbeddingError
from content_jobs import reserve_call

def create_router(identity,database,profile):
    router=APIRouter(prefix='/api/admin/embeddings')
    def stats(connection):
        row=connection.execute('''SELECT count(*) AS total,count(*) FILTER(WHERE e.topic_id IS NULL) AS missing
          FROM public.shared_topics s JOIN public.topics t ON t.id=s.topic_id
          LEFT JOIN public.topic_embeddings e ON e.topic_id=s.topic_id AND e.model=%s WHERE t.status<>'hidden' ''',(model_key(),)).fetchone()
        return {**row,'configured':configured(),'model':model_key()}
    @router.get('')
    def status(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject);require_admin(connection,user['id']);return stats(connection)
    @router.post('/index')
    def index(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject);require_admin(connection,user['id'])
        if not configured():raise HTTPException(503,'서버 환경변수 VOYAGE_API_KEY를 설정해 주세요.')
        rows=connection.execute('''SELECT s.topic_id,s.embedding_text FROM public.shared_topics s JOIN public.topics t ON t.id=s.topic_id
          LEFT JOIN public.topic_embeddings e ON e.topic_id=s.topic_id AND e.model=%s
          WHERE e.topic_id IS NULL AND t.status<>'hidden' ORDER BY s.topic_id LIMIT 3''',(model_key(),)).fetchall()
        for row in rows:
            reserve_call(connection,user['id'],'generation:embedding-index');connection.commit()
            try:vector=embed(row['embedding_text'])
            except EmbeddingError as exc:raise HTTPException(502,str(exc)) from None
            connection.execute('''INSERT INTO public.topic_embeddings(topic_id,model,embedding) VALUES(%s,%s,%s)
              ON CONFLICT(topic_id,model) DO NOTHING''',(row['topic_id'],model_key(),vector));connection.commit()
        return stats(connection)
    return router
