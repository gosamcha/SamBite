from uuid import UUID
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from admin_access import require_admin

def create_router(identity,database,profile):
    router=APIRouter(prefix='/api')
    class Rating(BaseModel):value:int|None=Field(default=None,ge=1,le=5)
    @router.put('/sessions/{session_id}/rating')
    def rate(session_id:int,body:Rating,subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject)
        row=connection.execute('''UPDATE public.learning_sessions SET rating=%s
          WHERE id=%s AND user_id=%s AND completed_at IS NOT NULL RETURNING rating''',(body.value,session_id,user['id'])).fetchone()
        if not row:raise HTTPException(404,'완료한 본인 학습에서 별점을 남길 수 있어요.')
        return row

    class Report(BaseModel):
        request_id:UUID
        session_id:int=Field(gt=0)
        reason:str=Field(min_length=5,max_length=2000)
    @router.post('/reports')
    def report(body:Report,subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject);reason=body.reason.strip()
        if len(reason)<5:raise HTTPException(422,'신고 사유를 다섯 글자 이상 적어 주세요.')
        session=connection.execute('SELECT article_id FROM public.learning_sessions WHERE id=%s AND user_id=%s',(body.session_id,user['id'])).fetchone()
        if not session:raise HTTPException(404,'본인의 학습 기록을 찾을 수 없어요.')
        connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(str(body.request_id),))
        old=connection.execute('SELECT id,user_id,article_id,reason,status FROM public.error_reports WHERE request_id=%s',(body.request_id,)).fetchone()
        if old:
            if old['user_id']!=user['id'] or old['article_id']!=session['article_id'] or old['reason']!=reason:raise HTTPException(409,'다른 신고에 사용한 요청 번호예요.')
            return {'id':old['id'],'status':old['status']}
        return connection.execute('''INSERT INTO public.error_reports(user_id,article_id,reason,request_id)
          VALUES(%s,%s,%s,%s) RETURNING id,status''',(user['id'],session['article_id'],reason,body.request_id)).fetchone()

    @router.get('/reports')
    def reports(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject)
        return connection.execute('''SELECT r.id,r.reason,r.status,r.resolution_note,r.created_at,t.title,a.version
          FROM public.error_reports r JOIN public.articles a ON a.id=r.article_id JOIN public.topics t ON t.id=a.topic_id
          WHERE r.user_id=%s ORDER BY r.created_at DESC LIMIT 100''',(user['id'],)).fetchall()

    @router.get('/admin/reports')
    def admin_reports(subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject);require_admin(connection,user['id'])
        return connection.execute('''SELECT r.id,r.article_id,r.reason,r.status,r.resolution_note,r.created_at,t.title,a.version
          FROM public.error_reports r JOIN public.articles a ON a.id=r.article_id JOIN public.topics t ON t.id=a.topic_id
          ORDER BY (r.status='open') DESC,r.created_at DESC LIMIT 100''').fetchall()

    class Resolution(BaseModel):
        status:Literal['open','resolved','dismissed']
        note:str=Field(min_length=5,max_length=1000)
    @router.put('/admin/reports/{report_id}')
    def resolve(report_id:int,body:Resolution,subject=Depends(identity),connection=Depends(database)):
        user=profile(connection,subject);require_admin(connection,user['id'])
        note=body.note.strip()
        if len(note)<5:raise HTTPException(422,'처리 설명을 다섯 글자 이상 적어 주세요.')
        row=connection.execute('UPDATE public.error_reports SET status=%s,resolution_note=%s WHERE id=%s RETURNING id,status',(body.status,note,report_id)).fetchone()
        if not row:raise HTTPException(404,'신고를 찾을 수 없어요.')
        return row
    return router
