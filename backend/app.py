"""SamBite API. Browser sessions are verified by Supabase before DB access."""
import os
from pathlib import Path
from uuid import UUID

import httpx
import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from psycopg.rows import dict_row

load_dotenv(Path(__file__).with_name('.env'))
app = FastAPI(title='SamBite API', version='0.1.0')
origins = [s.strip() for s in os.getenv('FRONTEND_ORIGINS', 'http://localhost:5173').split(',') if s.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['GET', 'POST', 'PUT'], allow_headers=['Authorization', 'Content-Type'])
bearer = HTTPBearer(auto_error=False)


def configured(name: str) -> str:
    value = os.getenv(name, '').strip()
    if not value:
        raise HTTPException(503, detail=f'{name} is not configured')
    return value


def database():
    try:
        with psycopg.connect(configured('DATABASE_URL'), row_factory=dict_row,
                             connect_timeout=10, sslmode='require',
                             options='-c statement_timeout=10000') as connection:
            yield connection
    except psycopg.Error:
        # Do not return connection strings, database details or secrets to clients.
        raise HTTPException(503, detail='Database unavailable') from None


def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> UUID:
    if credentials is None or credentials.scheme.lower() != 'bearer':
        raise HTTPException(401, detail='Login required')
    url = configured('SUPABASE_URL').rstrip('/')
    key = configured('SUPABASE_PUBLISHABLE_KEY')
    try:
        response = httpx.get(f'{url}/auth/v1/user', headers={
            'apikey': key, 'Authorization': f'Bearer {credentials.credentials}'}, timeout=10)
    except httpx.HTTPError:
        raise HTTPException(503, detail='Authentication service unavailable') from None
    if response.status_code in (401, 403):
        raise HTTPException(401, detail='Session expired; sign in again')
    if response.status_code != 200:
        raise HTTPException(503, detail='Authentication service unavailable')
    try:
        return UUID(response.json()['id'])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(503, detail='Invalid authentication response') from None


def profile(connection, subject, lock=False):
    row = connection.execute(
        'SELECT id, display_name, timezone FROM public.users WHERE auth_subject = %s' +
        (' FOR UPDATE' if lock else ''), (subject,)).fetchone()
    if row is None:
        raise HTTPException(409, detail='Account profile is missing; check auth migration')
    return row


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get('/api/me')
def me(subject=Depends(identity), connection=Depends(database)):
    user = profile(connection, subject)
    interests = connection.execute('''SELECT d.id, d.name FROM public.user_interests ui
        JOIN public.domains d ON d.id=ui.domain_id WHERE ui.user_id=%s ORDER BY d.id''', (user['id'],)).fetchall()
    from admin_access import is_admin
    return {**user, 'is_admin':is_admin(connection,user['id']), 'interests': interests, 'onboarding_completed': bool(interests)}


@app.get('/api/domains')
def domains(subject=Depends(identity), connection=Depends(database)):
    profile(connection, subject)
    return connection.execute('SELECT id, name FROM public.domains ORDER BY id').fetchall()


class InterestSelection(BaseModel):
    domain_ids: list[int] = Field(min_length=1, max_length=8)


@app.put('/api/me/interests')
def save_interests(body: InterestSelection, subject=Depends(identity), connection=Depends(database)):
    user = profile(connection, subject, lock=True)
    ids = sorted(set(body.domain_ids))
    valid = connection.execute('SELECT id FROM public.domains WHERE id = ANY(%s)', (ids,)).fetchall()
    if len(valid) != len(ids):
        raise HTTPException(422, detail='Unknown interest domain')
    connection.execute('DELETE FROM public.user_interests WHERE user_id=%s', (user['id'],))
    with connection.cursor() as cursor:
        cursor.executemany('INSERT INTO public.user_interests(user_id,domain_id) VALUES(%s,%s)',
                           [(user['id'], domain) for domain in ids])
    return {'onboarding_completed': True, 'domain_ids': ids}

from live_learning import create_router
app.include_router(create_router(identity, database, profile))

from content_jobs import create_router as create_content_router
app.include_router(create_content_router(identity,database,profile))

from discovery import create_router as create_discovery_router
app.include_router(create_discovery_router(identity,database,profile))

from feedback import create_router as create_feedback_router
app.include_router(create_feedback_router(identity,database,profile))

from admin_embeddings import create_router as create_embedding_router
app.include_router(create_embedding_router(identity,database,profile))
