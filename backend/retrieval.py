"""Keyless Wikipedia web retrieval; fixed API hosts, lexical paragraph RAG."""
import hashlib
import re
from datetime import datetime, timezone
import httpx
from content_models import Brief, Evidence

HEADERS = {'User-Agent':'SamBite/0.1 (educational reading app; https://sambite-topaz.vercel.app)'}


def chunks(text, size=850):
    text = re.sub(r'\n={2,}.*?={2,}\n', '\n', text)
    result=[]
    for paragraph in re.split(r'\n\s*\n|\n',text):
        paragraph=paragraph.strip()
        if len(paragraph)<50: continue
        result.extend(paragraph[i:i+size] for i in range(0,len(paragraph),size) if len(paragraph[i:i+size])>=50)
    return result


def retrieve_passages(text, query, limit=2):
    terms=set(re.findall(r'[\w가-힣]{2,}',query.lower()))
    ranked=sorted(enumerate(chunks(text)),key=lambda item:(sum(item[1].lower().count(t) for t in terms),-item[0]),reverse=True)
    return [p for _,p in ranked[:limit]]


def search_evidence(query,kind):
    language='ko' if re.search(r'[가-힣]',query) else 'en'
    # URLs supplied by a user or model are never fetched. Redirects are disabled.
    endpoint=f'https://{language}.wikipedia.org/w/api.php'
    try:
        with httpx.Client(timeout=18,headers=HEADERS,follow_redirects=False) as client:
            response=client.get(endpoint,params={'action':'query','format':'json','formatversion':2,
                'list':'search','srsearch':query,'srlimit':3,'srnamespace':0})
            response.raise_for_status()
            hits=response.json().get('query',{}).get('search',[])
            if not hits: raise ValueError('검색 결과가 없어요. 구체적인 개념 이름으로 다시 검색해 주세요.')
            pages=[]
            # TextExtracts only permits one full article per request.
            for hit in hits:
                response=client.get(endpoint,params={'action':'query','format':'json','formatversion':2,
                    'pageids':str(int(hit['pageid'])),'prop':'extracts|info|pageprops','ppprop':'disambiguation',
                    'explaintext':1,'exlimit':1,'inprop':'url'})
                response.raise_for_status()
                pages.extend(response.json().get('query',{}).get('pages',[]))
    except (httpx.HTTPError,KeyError,TypeError) as exc:
        raise ValueError('웹 자료를 가져오지 못했어요. 잠시 후 다시 시도해 주세요.') from None
    sources=[]
    for page in pages:
        if 'disambiguation' in page.get('pageprops',{}):continue
        raw=page.get('extract','')[:30000]
        passages=retrieve_passages(raw,query)
        if not passages: continue
        page_id=int(page['pageid'])
        sources.append({'id':f's{len(sources)+1}','title':page['title'][:160],
            'url':f'https://{language}.wikipedia.org/w/index.php?oldid={int(page["lastrevid"])}' if page.get('lastrevid') else f'https://{language}.wikipedia.org/?curid={page_id}',
            'summary':'\n\n'.join(passages)[:1900], 'checked_on':datetime.now(timezone.utc).date().isoformat(),
            'retrieved_at':datetime.now(timezone.utc).isoformat(), 'content_hash':hashlib.sha256(raw.encode()).hexdigest(),
            'provider':'Wikipedia', 'license':'CC BY-SA · 원문 문서의 라이선스 참조'})
    if not sources: raise ValueError('읽을 수 있는 원문을 찾지 못했어요. 다른 검색어로 시도해 주세요.')
    evidence=[Evidence.model_validate({k:v for k,v in s.items() if k in Evidence.model_fields}) for s in sources]
    return {'brief':Brief(kind=kind,interests=[query[:90]],sources=evidence).model_dump(mode='json'),
            'sources':sources,'retrieval':'Wikipedia 검색 + 원문 문단 키워드 검색'}
