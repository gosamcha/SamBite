"""Version the user's named example lessons; preserve all old sessions and answers."""
import os,sys,copy,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'backend'))
from dotenv import load_dotenv
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from media_search import find_images,attach_images
from content_generation import balanced_quizzes

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--email',required=True);parser.add_argument('--query',action='append');args=parser.parse_args()
 load_dotenv(Path(__file__).with_name('.env'))
 with psycopg.connect(os.environ['DATABASE_URL'],sslmode='require',connect_timeout=10,row_factory=dict_row) as conn:
  user=conn.execute("SELECT u.id FROM public.users u JOIN auth.users a ON a.id::text=u.auth_subject::text WHERE a.email=%s",(args.email,)).fetchone()
  if not user:raise SystemExit('Named account not found; no edits.')
  rows=conn.execute("""SELECT DISTINCT ON(t.id) t.id AS topic_id,a.*,j.query,j.data->'selected_topic' AS selected_topic
    FROM public.topics t JOIN public.articles a ON a.topic_id=t.id JOIN public.content_jobs j ON j.topic_id=t.id
    WHERE j.user_id=%s AND j.query=ANY(%s)
    ORDER BY t.id,a.version DESC""",(user['id'],args.query or ['카그라스 증후군','빛공해'])).fetchall()
  for row in rows:
   if row['body'].get('presentation_version')==2 and row['body'].get('cover_image'):continue
   sources=conn.execute('SELECT * FROM public.sources WHERE article_id=%s ORDER BY id',(row['id'],)).fetchall()
   evidence=[{'id':f's{i+1}','title':s['title'],'url':s['url']} for i,s in enumerate(sources)]
   images=find_images(evidence,row['query'])
   if not images and row['body'].get('presentation_version')==2:
    print(row['query'],'no suitable media; text cover retained');continue
   body=copy.deepcopy(row['body']);body['cards']=balanced_quizzes(body['cards']);body['selected_topic']=row['selected_topic'];attach_images(body,images);body.pop('selected_topic',None);body['presentation_version']=2
   new=conn.execute("""INSERT INTO public.articles(topic_id,version,body,reading_minutes,generation_status)
      VALUES(%s,%s,%s,%s,'ready') RETURNING id""",(row['topic_id'],row['version']+1,Jsonb(body),row['reading_minutes'])).fetchone()
   conn.execute('''INSERT INTO public.sources(article_id,url,title,published_at,accessed_at,evidence_excerpt)
      SELECT %s,url,title,published_at,accessed_at,evidence_excerpt FROM public.sources WHERE article_id=%s''',(new['id'],row['id']))
   print(row['query'], 'new version',row['version']+1,'images',len(images),'answers',[c['answer'] for c in body['cards'] if c['type']=='quiz'])
 print('Previous articles and learning sessions preserved.')

if __name__=='__main__':main()
