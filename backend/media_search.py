"""Related Wikimedia Commons media, only when reusable license metadata is present."""
import html,re,time
from urllib.parse import urlparse
import httpx
from retrieval import HEADERS

def plain(value):
    return html.unescape(re.sub('<[^>]+>','',value or '')).strip()

def safe_url(value,hosts):
    try:return urlparse(value).scheme=='https' and urlparse(value).hostname in hosts
    except (TypeError,ValueError):return False

def image_record(page,source_id,source_title):
    info=(page.get('imageinfo') or [{}])[0];meta=info.get('extmetadata',{})
    license=plain(meta.get('LicenseShortName',{}).get('value',''))
    if not re.fullmatch(r'(?:CC BY(?:-SA)? [1-4]\.0|CC0(?: 1\.0)?|Public domain)',license,re.I):return None
    url=info.get('thumburl') or info.get('url','');page_url=info.get('descriptionurl','')
    if not safe_url(url,{'upload.wikimedia.org','thumb.wikimedia.org'}) or not safe_url(page_url,{'commons.wikimedia.org'}):return None
    if info.get('width',0)<240 or info.get('height',0)<150:return None
    if info.get('mime') not in ('image/jpeg','image/png','image/svg+xml','image/webp'):return None
    artist=plain(meta.get('Artist',{}).get('value',''))
    if not artist:return None
    license_url=meta.get('LicenseUrl',{}).get('value','')
    if not safe_url(license_url,{'creativecommons.org'}):license_url=page_url
    return {'url':url,'page_url':page_url,'title':page['title'].removeprefix('File:'),
            'alt':f'{source_title} 관련 원문 이미지','artist':artist,'license':license,'license_url':license_url,
            'source_id':source_id,'source_title':source_title}

def find_images(sources,query=None):
    images=[];seen=set();started=time.monotonic()
    with httpx.Client(timeout=10,headers=HEADERS,follow_redirects=False) as client:
        for source in sources[:3]:
            if time.monotonic()-started>35:break
            parsed=urlparse(str(source['url']))
            if parsed.hostname not in ('ko.wikipedia.org','en.wikipedia.org'):continue
            try:
                params={'action':'query','format':'json','formatversion':2,'prop':'pageimages|langlinks',
                        'piprop':'name','pilicense':'free','lllang':'en','titles':source['title']}
                r=client.get(f'https://{parsed.hostname}/w/api.php',params=params);r.raise_for_status()
                pages=r.json().get('query',{}).get('pages',[])
                names=[p['pageimage'] for p in pages if p.get('pageimage')]
                if not names and parsed.hostname=='ko.wikipedia.org':
                    translated=[l.get('title') for p in pages for l in p.get('langlinks',[]) if l.get('lang')=='en']
                    if translated:
                        params.update(titles=translated[0],prop='pageimages')
                        r=client.get('https://en.wikipedia.org/w/api.php',params=params);r.raise_for_status()
                        names=[p['pageimage'] for p in r.json().get('query',{}).get('pages',[]) if p.get('pageimage')]
                if not names:continue
                name=names[0]
                if name in seen:continue
                seen.add(name)
                r=client.get('https://commons.wikimedia.org/w/api.php',params={
                    'action':'query','format':'json','formatversion':2,'prop':'imageinfo','titles':'File:'+name,
                    'iiprop':'url|extmetadata|size|mime','iiurlwidth':800});r.raise_for_status()
                for page in r.json().get('query',{}).get('pages',[]):
                    image=image_record(page,source['id'],source['title'])
                    if image:images.append(image)
            except (httpx.HTTPError,ValueError,KeyError,TypeError):continue
    # An editorial related concept, explicitly captioned, not a photograph of the condition.
    if not images and query=='카그라스 증후군' and sources:
        related={'id':sources[0]['id'],'title':'Face perception','url':'https://en.wikipedia.org/wiki/Face_perception'}
        images=find_images([related])
        for image in images:image['source_title']='얼굴 지각 · 본문의 관련 개념';image['alt']='얼굴 지각 문서의 관련 이미지 (카그라스 증후군의 진단 자료가 아님)'
    return images

def attach_images(draft,images):
    """Never call a related photograph proof of a specific example or diagnosis."""
    readings=[c for c in draft['cards'] if c['type']=='reading']
    selected=set(draft.get('selected_topic',{}).get('source_ids',[]))
    referenced={sid for c in readings for sid in c.get('source_ids',[])}
    images=[i for i in images if i['source_id'] in referenced and (not selected or i['source_id'] in selected)]
    images=sorted(images,key=lambda i:sum(i['source_id'] in c.get('source_ids',[]) for c in readings),reverse=True)
    draft['cover_image']=images[0] if images else None
    draft['media_status']='found' if images else 'unavailable'
    used=set()
    for card in draft['cards']:
        card.pop('image',None)
        if card['type']!='reading' or card['id'] not in ('r2','r4','r6'):continue
        image=next((i for i in images if i['source_id'] in card.get('source_ids',[]) and i['url'] not in used),None)
        if image:
            card['image']=image;used.add(image['url'])
    return draft
