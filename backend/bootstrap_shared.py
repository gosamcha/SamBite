"""Explicit one-time administrator registration; no public self-promotion endpoint."""
import argparse,os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from discovery import CATALOG
from shared_cache import register

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');parser.add_argument('--admin-email',required=True);parser.add_argument('--share-own-catalog',action='store_true');args=parser.parse_args()
    if not args.apply:parser.error('--apply is required')
    root=Path(__file__).parent;load_dotenv(root/'.env')
    with psycopg.connect(os.environ['DATABASE_URL'],sslmode='require',connect_timeout=10,row_factory=dict_row) as connection:
        connection.execute((root.parent/'db/006_shared_admin_feedback.sql').read_text(encoding='utf-8'))
        user=connection.execute('SELECT u.id FROM public.users u JOIN auth.users a ON a.id=u.auth_subject WHERE lower(a.email)=lower(%s)',(args.admin_email,)).fetchone()
        if not user:raise SystemExit('The named account must already be registered. No administrator added.')
        connection.execute('INSERT INTO public.app_admins(user_id) VALUES(%s) ON CONFLICT DO NOTHING',(user['id'],))
        total=0
        if args.share_own_catalog:
            allowed=[c[0] for c in CATALOG]+['중국어 방 논증']
            rows=connection.execute('''SELECT topic_id,query,kind FROM public.content_jobs WHERE user_id=%s AND stage='done'
              AND topic_id IS NOT NULL AND query=ANY(%s) ORDER BY created_at''',(user['id'],allowed)).fetchall()
            for row in rows:
                register(connection,row['topic_id'],row['query'],row['kind']);total+=1
        print('Administrator registered for the explicitly named account. Shared educational topics:',total)
        print('No personal sessions, ratings, reports or discussion messages were shared.')
if __name__=='__main__':main()
