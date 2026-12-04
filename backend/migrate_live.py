"""Apply additive migration and seed the three user-approved lessons once."""
import argparse,json,os
from pathlib import Path
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    if not args.apply:parser.error('--apply is required; this adds tables and approved lessons')
    root=Path(__file__).parent;load_dotenv(root/'.env')
    sql=(root.parent/'db/004_live_content.sql').read_text(encoding='utf-8')
    with psycopg.connect(os.environ['DATABASE_URL'],sslmode='require',connect_timeout=10,row_factory=dict_row) as connection:
        connection.execute(sql)
        connection.execute('SELECT pg_advisory_xact_lock(807122)')
        lessons=json.loads((root/'examples/approved-lessons.json').read_text(encoding='utf-8'))
        for lesson in lessons:
            seed_key='approved-v2-'+lesson['id']
            old=connection.execute("SELECT id FROM public.articles WHERE body->>'seed_key'=%s",(seed_key,)).fetchone()
            if old:continue
            cards=[];rn=qn=0
            for card in lesson['cards']:
                if card.get('question'):
                    qn+=1;q=card['question']
                    cards.append({'id':f'q{qn}','type':'quiz','title':card['title'],'prompt':q['prompt'],
                                  'options':q['options'],'answer':q['answer'],'explanation':q['explanation']})
                else:
                    rn+=1
                    cards.append({'id':f'r{rn}','type':'reading',**card,'source_ids':[f's{i+1}' for i in range(len(lesson['sources']))]})
            kind={'흥미형':'interest','융합형':'fusion','토론형':'discussion'}[lesson['type']]
            topic=connection.execute("INSERT INTO public.topics(kind,title,core_question,learning_goal,status) VALUES(%s,%s,%s,%s,'draft') RETURNING id",
                                     (kind,lesson['title'].replace('\n',' '),lesson['title'].replace('\n',' '),lesson['hook'])).fetchone()
            discussion={'opening_question':'두 게시판을 맡았다면 어떤 기준을 먼저 지키고 싶나요? 그 기준이 중요한 이유도 알려주세요.'} if kind=='discussion' else None
            body={'schema_version':'cards-v1','seed_key':seed_key,'origin':'curated','hook':lesson['hook'],'cards':cards,'discussion':discussion}
            article=connection.execute("INSERT INTO public.articles(topic_id,version,body,reading_minutes,generation_status) VALUES(%s,1,%s,%s,'ready') RETURNING id",(topic['id'],Jsonb(body),lesson['minutes'])).fetchone()
            for source in lesson['sources']:
                connection.execute('INSERT INTO public.sources(article_id,url,title,accessed_at) VALUES(%s,%s,%s,now())',(article['id'],source['url'],source['label']))
            print(f"Seeded {lesson['id']}: topic {topic['id']}, article {article['id']}")
        # Keep the deployed legacy API from receiving a format it cannot render.
        # The new API explicitly recognizes ready cards-v1 drafts.
        connection.execute("""UPDATE public.topics SET status='draft' WHERE id IN (
          SELECT topic_id FROM public.articles WHERE body->>'seed_key' IN
          ('approved-v2-demon','approved-v2-simpson','approved-v2-fairness'))""")
    print('Migration and approved lessons ready for new API; existing records preserved.')


if __name__=='__main__':main()
