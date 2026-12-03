"""Account-owned learning APIs. Quiz keys are returned only after submission."""
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field


def create_router(identity, database, profile):
    router = APIRouter(prefix='/api')

    def session_row(connection, subject, session_id):
        user = profile(connection, subject)
        row = connection.execute('''SELECT s.*, t.kind FROM public.learning_sessions s
            JOIN public.topics t ON t.id=s.topic_id
            WHERE s.id=%s AND s.user_id=%s FOR UPDATE OF s''', (session_id, user['id'])).fetchone()
        if not row:
            raise HTTPException(404, 'Learning session not found')
        return row, user

    @router.get('/topics')
    def topics(subject=Depends(identity), connection=Depends(database)):
        profile(connection, subject)
        return connection.execute('''SELECT t.id,t.kind,t.title,t.core_question,
            ARRAY(SELECT d.name FROM public.topic_domains td JOIN public.domains d ON d.id=td.domain_id
                WHERE td.topic_id=t.id ORDER BY d.id) AS domains
            FROM public.topics t WHERE t.status='published'
            AND EXISTS(SELECT 1 FROM public.articles a WHERE a.topic_id=t.id AND a.generation_status='ready')
            ORDER BY t.id LIMIT 100''').fetchall()

    @router.get('/topics/{topic_id}')
    def article(topic_id: int, subject=Depends(identity), connection=Depends(database)):
        profile(connection, subject)
        row = connection.execute('''SELECT t.id,t.kind,t.title,a.id AS article_id,a.body,a.reading_minutes
            FROM public.topics t JOIN public.articles a ON a.topic_id=t.id
            WHERE t.id=%s AND t.status='published' AND a.generation_status='ready'
            ORDER BY a.version DESC LIMIT 1''', (topic_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Article not found')
        row['sources'] = connection.execute('''SELECT url,title,published_at,accessed_at
            FROM public.sources WHERE article_id=%s ORDER BY id''', (row['article_id'],)).fetchall()
        quiz = connection.execute('SELECT id,question FROM public.quizzes WHERE article_id=%s', (row['article_id'],)).fetchone()
        if quiz:
            quiz['options'] = connection.execute('SELECT id,label FROM public.quiz_options WHERE quiz_id=%s ORDER BY position', (quiz['id'],)).fetchall()
        row['quiz'] = quiz
        return row

    class Start(BaseModel):
        article_id: int = Field(gt=0)

    @router.post('/sessions')
    def start(body: Start, subject=Depends(identity), connection=Depends(database)):
        user = profile(connection, subject, lock=True)
        article = connection.execute('''SELECT a.id,a.topic_id FROM public.articles a
            JOIN public.topics t ON t.id=a.topic_id WHERE a.id=%s
            AND t.status='published' AND a.generation_status='ready' ''', (body.article_id,)).fetchone()
        if not article:
            raise HTTPException(404, 'Article not found')
        old = connection.execute('''SELECT id FROM public.learning_sessions
            WHERE user_id=%s AND article_id=%s AND completed_at IS NULL AND mode='live'
            ORDER BY id DESC LIMIT 1''', (user['id'], body.article_id)).fetchone()
        if old:
            return old
        return connection.execute('''INSERT INTO public.learning_sessions(user_id,topic_id,article_id)
            VALUES(%s,%s,%s) RETURNING id''', (user['id'], article['topic_id'], body.article_id)).fetchone()

    @router.post('/sessions/{session_id}/read')
    def read(session_id: int, subject=Depends(identity), connection=Depends(database)):
        session_row(connection, subject, session_id)
        connection.execute('UPDATE public.learning_sessions SET read_at=coalesce(read_at,now()) WHERE id=%s', (session_id,))
        return {'read': True}

    class Answer(BaseModel):
        option_id: int = Field(gt=0)

    @router.post('/sessions/{session_id}/quiz')
    def answer(session_id: int, body: Answer, subject=Depends(identity), connection=Depends(database)):
        session, _ = session_row(connection, subject, session_id)
        if not session['read_at']:
            raise HTTPException(409, 'Read the article first')
        quiz = connection.execute('SELECT id,explanation FROM public.quizzes WHERE article_id=%s', (session['article_id'],)).fetchone()
        if not quiz:
            raise HTTPException(404, 'Quiz not found')
        options = connection.execute('SELECT id,label,is_correct FROM public.quiz_options WHERE quiz_id=%s ORDER BY position', (quiz['id'],)).fetchall()
        selected = next((o for o in options if o['id'] == body.option_id), None)
        correct = [o for o in options if o['is_correct']]
        if len(options) < 2 or len(correct) != 1:
            raise HTTPException(409, 'Quiz is not ready')
        if selected is None:
            raise HTTPException(422, 'Option does not belong to this quiz')
        connection.execute('''INSERT INTO public.quiz_attempts(session_id,quiz_id,option_id)
            VALUES(%s,%s,%s)''', (session_id, quiz['id'], body.option_id))
        return {'correct': selected['is_correct'], 'answer': correct[0]['label'], 'explanation': quiz['explanation']}

    @router.post('/sessions/{session_id}/complete')
    def complete(session_id: int, subject=Depends(identity), connection=Depends(database)):
        session, user = session_row(connection, subject, session_id)
        if session['completed_at']:
            return {'completed': True}
        if not session['read_at'] or session['mode'] != 'live':
            raise HTTPException(409, 'Read the article first')
        if session['kind'] == 'discussion':
            activity = connection.execute('''SELECT 1 FROM public.discussion_messages u
                JOIN public.discussion_messages a ON a.session_id=u.session_id AND a.id>u.id
                WHERE u.session_id=%s AND u.role='user' AND a.role='assistant'
                AND u.status='sent' AND a.status='sent' AND NOT u.is_mock AND NOT a.is_mock LIMIT 1''', (session_id,)).fetchone()
        else:
            activity = connection.execute('''SELECT 1 FROM public.quiz_attempts qa
                JOIN public.quizzes q ON q.id=qa.quiz_id
                WHERE qa.session_id=%s AND q.article_id=%s LIMIT 1''', (session_id, session['article_id'])).fetchone()
        if not activity:
            raise HTTPException(409, 'Finish the required activity first')
        day = datetime.now(ZoneInfo(user['timezone'])).date()
        connection.execute('''UPDATE public.learning_sessions SET completed_at=now(),completion_local_date=%s
            WHERE id=%s''', (day, session_id))
        return {'completed': True}

    @router.get('/history')
    def history(subject=Depends(identity), connection=Depends(database)):
        user = profile(connection, subject)
        return connection.execute('''SELECT s.id,s.topic_id,s.article_id,s.completed_at,s.completion_local_date,
            s.rating,t.title,t.kind,a.body FROM public.learning_sessions s
            JOIN public.topics t ON t.id=s.topic_id JOIN public.articles a ON a.id=s.article_id
            WHERE s.user_id=%s AND s.completed_at IS NOT NULL AND s.mode='live'
            ORDER BY s.completed_at DESC,s.id DESC LIMIT 100''', (user['id'],)).fetchall()

    return router
