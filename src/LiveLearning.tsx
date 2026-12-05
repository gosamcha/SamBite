import {useEffect,useRef,useState} from 'react';
import {api} from './api';
import {Account} from './Account';
import {SavedInterests} from './Onboarding';
import {Figure,initial,type LabState,type Visual} from './LessonIllustrations';
import {TopicArt,ReadingImage,MediaCredit,type Media} from './TopicMedia';
import './lesson.css';
import './live-learning.css';

type Topic={id:number;kind:string;title:string;domains:string[];image?:Media|null};
type Slot={kind:string;query:string;title:string;domains:string[];reason:string;topic_id:number|null;image?:Media|null};
type Daily={date:string;slots:Slot[];achieved:boolean};
const reasons:Record<string,string>={interest:'관심 분야에서',unexplored:'아직 만나지 않은 분야',connected:'다른 분야와 연결',rediscovery:'다시 발견하는 관점'};
type Card={image?:Media;id:string;type:'reading'|'quiz';title?:string;body?:string;prompt?:string;options?:string[];panels?:{label:string;text:string}[];term_definitions?:{term:string;plain_definition:string}[];visual?:Visual;note?:string;fictional_example?:boolean};
type Check={card_id:string;verdict:string;reason:string;evidence:{source_id:string;quote:string}[]};
type Source={url:string;title:string;summary?:string;evidence_excerpt?:string};
type Article={rating?:number|null;cover_image?:Media|null;id:number;article_id:number;title:string;kind:string;cards:Card[];hook:string;discussion?:{opening_question:string};verification?:{status:string;notice:string;checks:Check[]};sources:Source[];attempts?:Answer[]};
type Answer={card_id:string;choice:number;correct:boolean;answer:number;explanation:string};
type Session={id:number;position:number;read:boolean;attempts:Answer[]};
type Turn={request_id:string;user_text:string;status:'pending'|'failed'|'sent';reply:string;citations:{url:string;title:string;quote:string}[];stale?:boolean};
type History={rating:number|null;id:number;topic_id:number;title:string;kind:string;completion_local_date:string};
type Report={id:number;title:string;version:number;reason:string;status:string;resolution_note?:string};
type EmbeddingStatus={configured:boolean;model:string;total:number;missing:number};
type Job={cache_hit?:string;embedding_status?:string;id:string;kind:string;query:string;stage:string;running:boolean;stale?:boolean;topic_id:number|null;error:string|null;candidates:{title:string;hook:string;core_question:string}[];sources:Source[];verification?:{status:string;notice:string;checks:Check[]}};
const kinds:Record<string,string>={interest:'흥미형',fusion:'융합형',discussion:'토론형'};
const colors:Record<string,string>={interest:'blue',fusion:'violet',discussion:'orange'};
const stages:Record<string,string>={lookup:'공통 콘텐츠와 유사 주제 찾기',waiting:'같은 주제의 생성 결과 기다리기',search:'웹에서 읽을 자료 찾기',media:'관련 공개 이미지 찾기',candidates:'흥미로운 주제 고르기',selection:'읽고 싶은 주제를 골라 주세요',generate:'카드와 중간 퀴즈 만들기',repair:'본문 형식을 한 번 더 점검하기',verify:'주장을 원문과 대조하기',publish:'내 학습 목록에 저장하기',done:'새로운 한 입이 준비됐어요',failed:'잠시 멈췄어요',blocked:'원문과 다른 내용이 발견됐어요'};
function longSignal(){return AbortSignal.timeout(170000)}
const hasWork=(j:Job)=>['lookup','waiting','search','media','candidates','generate','repair','verify','publish'].includes(j.stage);

export function LiveLearning(){
 const[page,setPage]=useState<'home'|'article'|'discussion'|'history'|'profile'|'complete'|'generation'|'past'|'developer'>('home');
 const[topics,setTopics]=useState<Topic[]>([]),[history,setHistory]=useState<History[]>([]),[article,setArticle]=useState<Article|null>(null),[session,setSession]=useState<Session|null>(null),[step,setStep]=useState(0),[answers,setAnswers]=useState<Record<string,Answer>>({}),[choice,setChoice]=useState<number|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const[visual,setVisual]=useState<LabState>({...initial}),[turns,setTurns]=useState<Turn[]>([]),[message,setMessage]=useState(''),[completed,setCompleted]=useState(false),[reviewOnly,setReviewOnly]=useState(false);
 const[daily,setDaily]=useState<Daily|null>(null),[preview,setPreview]=useState<Slot[]>([]),[autoSelect,setAutoSelect]=useState(false);
 const[job,setJob]=useState<Job|null>(null),[jobs,setJobs]=useState<Job[]>([]),[query,setQuery]=useState(''),[kind,setKind]=useState('interest');
 const[isAdmin,setIsAdmin]=useState(false),[forceNew,setForceNew]=useState(false),[rating,setRating]=useState<number|null>(null),[reportText,setReportText]=useState(''),[reportNotice,setReportNotice]=useState(''),[myReports,setMyReports]=useState<Report[]>([]),[adminReports,setAdminReports]=useState<Report[]>([]),[embedding,setEmbedding]=useState<EmbeddingStatus|null>(null);
 const reportRequest=useRef<{text:string;id:string}|null>(null);
 const mediaDay=useRef('');
 const pending=useRef<{request_id:string;message:string}|null>(null),lock=useRef(false),touch=useRef<{x:number;y:number}|null>(null),stageRef=useRef<HTMLDivElement>(null);
 const card=article?.cards[step],result=card?answers[card.id]:undefined;
 async function run(work:()=>Promise<void>){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await work()}catch(e){setError(e instanceof Error?e.message:'요청을 완료하지 못했어요.')}finally{lock.current=false;setBusy(false)}}
 function go(next:typeof page){setPage(next);setError('');window.scrollTo(0,0)}
 async function refresh(){const[t,h,j,d,me,reports]=await Promise.all([api<Topic[]>('/api/topics'),api<History[]>('/api/history'),api<Job[]>('/api/content/jobs'),api<Daily>('/api/discovery/today'),api<{is_admin:boolean}>('/api/me'),api<Report[]>('/api/reports')]);setTopics(t);setHistory(h);setJobs(j);setDaily(d);setIsAdmin(me.is_admin);setMyReports(reports)}
 useEffect(()=>{void run(refresh)},[]);
 useEffect(()=>{if(!daily)return;
   const checkDate=()=>{const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul'}).format(new Date());if(today!==daily.date&&!lock.current)void run(refresh)};
   const timer=window.setInterval(checkDate,60000);window.addEventListener('focus',checkDate);
   return()=>{clearInterval(timer);window.removeEventListener('focus',checkDate)};
 },[daily?.date]);
 useEffect(()=>{if(!daily||mediaDay.current===daily.date)return;mediaDay.current=daily.date;
   const date=daily.date;
   for(const slot of daily.slots){if(slot.image)continue;
     void api<{kind:string;image:Media|null}>(`/api/discovery/today/media/${slot.kind}`,{method:'POST',signal:longSignal()})
       .then(result=>setDaily(d=>d?.date===date?{...d,slots:d.slots.map(s=>s.kind===result.kind?{...s,image:result.image}:s)}:d)).catch(()=>{});
   }
 },[daily]);
 async function open(id:number,pastSession?:number){await run(async()=>{
   const a=await api<Article>(pastSession?`/api/sessions/${pastSession}/article`:`/api/topics/${id}`);setArticle(a);setRating(a.rating??null);setReportText('');setReportNotice('');reportRequest.current=null;setVisual({...initial});setChoice(null);pending.current=null;setMessage('');setTurns([]);setReviewOnly(!!pastSession);setCompleted(!!pastSession);
   if(pastSession){setSession({id:pastSession,position:0,read:true,attempts:a.attempts||[]});setAnswers(Object.fromEntries((a.attempts||[]).map(x=>[x.card_id,x])));setStep(0);go('past')}
   else{const s=await api<Session>('/api/sessions',{method:'POST',body:JSON.stringify({article_id:a.article_id})});setSession(s);setAnswers(Object.fromEntries(s.attempts.map(x=>[x.card_id,x])));setStep(Math.min(s.position,a.cards.length-1));go('article')}
 })}
 async function move(to:number){if(!article||!session||to<0||to>=article.cards.length)return;await run(async()=>{
   if(!reviewOnly)await api(`/api/sessions/${session.id}/progress`,{method:'PUT',body:JSON.stringify({position:to})});
   setStep(to);setChoice(null);requestAnimationFrame(()=>{stageRef.current?.focus();stageRef.current?.scrollIntoView({block:'start'})});
 })}
 async function submit(){if(!session||!card||choice===null)return;await run(async()=>{const a=await api<Answer>(`/api/sessions/${session.id}/answers`,{method:'POST',body:JSON.stringify({card_id:card.id,choice})});setAnswers(x=>({...x,[a.card_id]:a}))})}
 async function loadConversation(){if(!session)return;const data=await api<{turns:Turn[];completed:boolean}>(`/api/sessions/${session.id}/discussion`);setTurns(data.turns);setCompleted(data.completed)}
 async function finishReading(){if(!session||!article)return;await run(async()=>{
   if(!reviewOnly)await api(`/api/sessions/${session.id}/read`,{method:'POST'});
   if(article.kind==='discussion'){await loadConversation();if(!message&&visual.opinion)setMessage(visual.opinion);go('discussion')}
   else if(reviewOnly)go('history');else{await api(`/api/sessions/${session.id}/complete`,{method:'POST'});await refresh();go('complete')}
 })}
 async function send(existing?:Turn){if(!session)return;const text=(existing?.user_text??message).trim();if(text.length<2)return;
   const request=existing?{request_id:existing.request_id,message:text}:pending.current?.message===text?pending.current:{request_id:crypto.randomUUID(),message:text};pending.current=request;
   await run(async()=>{try{await api(`/api/sessions/${session.id}/discussion`,{method:'POST',body:JSON.stringify(request),signal:longSignal()});pending.current=null;setMessage('')}
     finally{await loadConversation()}})
 }
 async function complete(){if(!session)return;await run(async()=>{await api(`/api/sessions/${session.id}/complete`,{method:'POST'});await refresh();setCompleted(true);go('complete')})}
 async function advance(current:Job,automatic=autoSelect){let next=current;let waits=0;setJob(next);
   try{while(!next.running){
     if(next.stage==='selection'&&automatic)next=await api<Job>(`/api/content/jobs/${next.id}/select`,{method:'POST',body:JSON.stringify({index:0})});
     else if(hasWork(next))next=await api<Job>(`/api/content/jobs/${next.id}/advance`,{method:'POST',signal:longSignal()});
     else break;setJob(next);if(next.stage==='waiting'){if(++waits>=10)break;await new Promise(resolve=>setTimeout(resolve,3000))}
   }}catch(e){try{setJob(await api<Job>(`/api/content/jobs/${next.id}`))}catch{}throw e}
   if(next.stage==='done')await refresh();return next
 }
 async function generate(slot?:Slot,automatic=false){let ready:number|null=null;
   await run(async()=>{setAutoSelect(automatic);const j=await api<Job>('/api/content/jobs',{method:'POST',body:JSON.stringify({request_id:crypto.randomUUID(),query:slot?.query||query,kind:slot?.kind||kind,reuse:automatic,force_new:!automatic&&forceNew})});setJob(j);go('generation');const last=await advance(j,automatic);ready=last.stage==='done'?last.topic_id:null});
   if(automatic&&ready)await open(ready)
 }
 async function selectTopic(index:number){if(!job)return;await run(async()=>{const j=await api<Job>(`/api/content/jobs/${job.id}/select`,{method:'POST',body:JSON.stringify({index})});await advance(j,false)})}
 async function previews(){await run(async()=>{const[data,reports,status]=await Promise.all([api<{slots:Slot[]}>('/api/discovery/preview',{method:'POST'}),api<Report[]>('/api/admin/reports'),api<EmbeddingStatus>('/api/admin/embeddings')]);setPreview(data.slots);setAdminReports(reports);setEmbedding(status)})}
 async function saveRating(value:number|null){if(!session)return;await run(async()=>{await api(`/api/sessions/${session.id}/rating`,{method:'PUT',body:JSON.stringify({value})});setRating(value);await refresh()})}
 async function sendReport(){if(!session||reportText.trim().length<5)return;const text=reportText.trim();const request=reportRequest.current?.text===text?reportRequest.current:{text,id:crypto.randomUUID()};reportRequest.current=request;
   await run(async()=>{const saved=await api<{id:number}>('/api/reports',{method:'POST',body:JSON.stringify({request_id:request.id,session_id:session.id,reason:text})});setReportNotice(`신고 #${saved.id}를 접수했어요. 내 정보에서 처리 상태를 확인할 수 있어요.`);setReportText('');reportRequest.current=null;await refresh()})}
 async function indexEmbeddings(){await run(async()=>{let result=await api<EmbeddingStatus>('/api/admin/embeddings/index',{method:'POST',signal:longSignal()});setEmbedding(result);for(let i=0;result.missing>0&&i<9;i++){result=await api<EmbeddingStatus>('/api/admin/embeddings/index',{method:'POST',signal:longSignal()});setEmbedding(result)}})}
 const ratingBox=<section className="live-rating"><h2>이 이야기는 얼마나 흥미로웠나요?</h2><div role="group" aria-label="학습 별점">{[1,2,3,4,5].map(n=><button key={n} disabled={busy} aria-label={`별점 ${n}점`} aria-pressed={rating===n} onClick={()=>void saveRating(n)} className={rating!==null&&n<=rating?'selected':''}>★</button>)}</div><small>{rating?`${rating}점을 저장했어요.`:'별점은 선택이에요. 평가하지 않아도 학습 완료는 유지돼요.'}</small>{rating!==null&&<button disabled={busy} className="cl-secondary" onClick={()=>void saveRating(null)}>평가 지우기</button>}</section>;

 const waiting=turns.some(t=>t.status==='pending'),sent=turns.filter(t=>t.status==='sent').length;
 const check=article?.verification?.checks.find(c=>c.card_id===card?.id);
 const canNext=reviewOnly||card?.type!=='quiz'||!!result;
 useEffect(()=>{function key(e:KeyboardEvent){if(busy||!['article','past'].includes(page)||!article||['INPUT','TEXTAREA','BUTTON','A','SUMMARY'].includes((e.target as HTMLElement).tagName))return;
   if(e.key==='ArrowRight'&&canNext&&step<article.cards.length-1){e.preventDefault();void move(step+1)}if(e.key==='ArrowLeft'&&step>0){e.preventDefault();void move(step-1)}}window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)},[page,step,busy,canNext,article]);

 return <div className="clab live-app"><div className="cl-topbar"><button className="live-brand" disabled={busy} onClick={()=>go('home')}>SamBite<span>하루 세 입</span></button><div className="live-nav">{([['home','오늘'],['history','기록'],['profile','내 정보']] as const).map(([id,label])=><button key={id} disabled={busy} className={page===id?'active':''} onClick={()=>go(id)}>{label}</button>)}</div></div>
 {error&&<div className="live-alert" role="alert">{error}<button onClick={()=>setError('')}>닫기</button></div>}
 {busy&&<div className="live-request-progress" role="status" aria-label="요청 처리 중"><i/></div>}
 {page==='home'&&<main className="cl-gallery"><div className="cl-intro"><div className="cl-kicker">{daily?.date||'오늘'} · 오늘의 발견</div><h1>궁금한 마음으로,<br/><span>한 입 더 깊이.</span></h1><p>오늘은 세 가지 질문을 준비했어요. 마음이 가는 이야기부터 시작해요.</p>{daily?.achieved&&<span className="live-day-achieved">✓ 오늘의 한 입을 완성했어요</span>}</div>
 <div className="cl-topic-grid">{daily?daily.slots.map(t=><button className={`cl-topic-card ${colors[t.kind]}`} disabled={busy} key={t.kind} onClick={()=>t.topic_id?void open(t.topic_id):void generate(t,true)}><div className="cl-topic-art"><TopicArt key={t.title} title={t.query} image={t.image}/><span className="cl-type-badge">{kinds[t.kind]}</span></div><div className="cl-topic-copy"><span className="cl-kicker">{t.domains.join(' · ')}</span><h2>{t.title}</h2><p className="live-recommend-reason">{reasons[t.reason]}</p><div className="cl-topic-bottom"><span>읽고 · 생각하고 · 반응하기</span><span className="cl-start">읽기 시작</span></div></div></button>):[0,1,2].map(i=><div key={i} className="live-card-skeleton"/>)}</div>
 <p className="live-daily-note">오늘의 세 주제는 다시 접속해도 그대로예요. 처음 여는 이야기는 자료를 찾아 준비하므로 조금 기다릴 수 있어요.</p>
 {daily?.slots.map(t=>t.image&&<div className="live-home-credit" key={t.kind}><MediaCredit image={t.image}/></div>)}</main>}
 {page==='developer'&&isAdmin&&<main className="cl-gallery"><div className="cl-intro"><span className="cl-kicker">개발자 시연 모드</span><h1>세 주제가 만들어지는 과정</h1><p>관심 분야·학습 이력·분야 연결표로 주제를 뽑고, 원문 검색부터 본문 생성까지 확인해요. 오늘의 추천은 바뀌지 않아요.</p><button className="cl-primary" disabled={busy} onClick={()=>void previews()}>세 주제 다시 뽑기</button><small className="live-dev-note">주제 새로고침은 AI를 호출하지 않아요. 관리자는 앱의 콘텐츠 생성 횟수 제한이 없으며, 제공사 API 잔액·한도는 적용돼요.</small></div>
 <label className="live-force"><input type="checkbox" checked={forceNew} disabled={busy} onChange={e=>setForceNew(e.target.checked)}/> 공통 캐시가 있어도 새 본문 생성 (시연용)</label><div className="live-preview-grid">{preview.map(t=><section className="live-preview-card" key={t.kind}><span className="cl-kicker">{kinds[t.kind]} · {t.domains.join(' / ')}</span><h2>{t.title}</h2><p>{reasons[t.reason]}</p><button className="cl-primary" disabled={busy} onClick={()=>void generate(t,false)}>후보와 본문 만들기</button></section>)}</div>
 <details className="live-create"><summary>특정 주제 테스트</summary><form onSubmit={e=>{e.preventDefault();void generate()}}><label>궁금한 개념<input value={query} onChange={e=>setQuery(e.target.value)} required minLength={2} maxLength={90} placeholder="예: 카그라스 증후군"/></label><label>읽는 방식<select value={kind} onChange={e=>setKind(e.target.value)}>{Object.entries(kinds).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label><button className="cl-primary" disabled={busy||query.trim().length<2}>자료 찾고 주제 제안받기</button></form></details>
 {!!jobs.length&&<details className="live-jobs"><summary>생성 작업 · 이어서 진행하기</summary>{jobs.map(j=><button disabled={busy} key={j.id} onClick={()=>{setAutoSelect(false);setJob(j);go('generation')}}>{j.query} · {stages[j.stage]}</button>)}</details>}
 <section className="live-admin-tools"><h2>공통 콘텐츠 임베딩</h2><p>{embedding?.configured?`${embedding.model} · ${embedding.total-embedding.missing}/${embedding.total}개 색인 완료`:'서버에 VOYAGE_API_KEY를 설정하면 의미가 비슷한 주제를 비교할 수 있어요.'}</p><button className="cl-secondary" disabled={busy||!embedding?.configured||embedding.missing===0} onClick={()=>void indexEmbeddings()}>기존 공통 콘텐츠 색인하기</button></section>
 <details className="live-jobs"><summary>오류 신고 관리 ({adminReports.filter(r=>r.status==='open').length}개 대기)</summary>{adminReports.map(r=><form className="live-report-item" key={r.id} onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);void run(async()=>{await api(`/api/admin/reports/${r.id}`,{method:'PUT',body:JSON.stringify({status:f.get('status'),note:f.get('note')})});setAdminReports(await api<Report[]>('/api/admin/reports'));await refresh()})}}><h3>#{r.id} · {r.title} (v{r.version})</h3><p>{r.reason}</p><label>처리 상태<select name="status" defaultValue={r.status}><option value="open">확인 중</option><option value="resolved">수정 완료</option><option value="dismissed">검토 후 종결</option></select></label><label>처리 설명<textarea name="note" minLength={5} maxLength={1000} required defaultValue={r.resolution_note||''}/></label><button disabled={busy}>처리 결과 저장</button></form>)}</details>
 <details className="live-jobs"><summary>저장된 콘텐츠 전체 ({topics.length})</summary>{topics.map(t=><button disabled={busy} key={t.id} onClick={()=>void open(t.id)}>{kinds[t.kind]} · {t.title}</button>)}</details></main>}

 {page==='generation'&&job&&<main className="live-panel"><span className="cl-kicker">{kinds[job.kind]} · {job.query}</span><h1>{stages[job.stage]}</h1><ol className="live-steps">{['lookup','waiting','search','media','candidates','generate','repair','verify','publish'].map(s=><li className={job.stage===s?'active':''} key={s}>{stages[s]}</li>)}</ol>
 {job.running&&<p>서버에서 처리 중이에요. 잠시 후 상태를 확인해 주세요.</p>}
 {job.stage==='selection'&&!autoSelect&&<div className="live-candidates">{job.candidates.map((c,i)=><button key={i} disabled={busy} onClick={()=>void selectTopic(i)}><h2>{c.title}</h2><p>{c.hook}</p><strong>이 주제로 읽기</strong></button>)}</div>}
 {job.stage==='failed'&&<p role="alert">{job.error}</p>}
 {job.stage==='blocked'&&<><p>원문과 충돌하는 내용이 있어 학습 목록에 저장하지 않았어요.</p>{job.verification?.checks.filter(c=>c.verdict==='contradicted').map(c=><p key={c.card_id}>{c.reason}</p>)}</>}
 {job.cache_hit&&<p className="live-cache-note">{job.cache_hit==='semantic'?'의미와 학습 목표가 같은 공통 콘텐츠를 찾았어요.':'이미 준비된 공통 콘텐츠를 재사용했어요.'} 본문 생성 API를 다시 호출하지 않았어요.</p>}{job.embedding_status==='unavailable'&&<p>임베딩 연결이 일시적으로 어려워 정확히 같은 개념만 확인했어요.</p>}{job.stage==='done'&&<><p>{job.verification?.status==='partial'?'확인이 부족한 내용은 카드에 표시했어요. 출처와 함께 읽어 주세요.':'원문 대조를 마쳤어요. 원문 대조가 사실 전체를 보장하는 것은 아니에요.'}</p><button className="cl-primary" disabled={busy} onClick={()=>job.topic_id&&void open(job.topic_id)}>만든 글 읽기</button></>}
 <div className="live-actions">{hasWork(job)&&!job.running&&<button className="cl-primary" disabled={busy} onClick={()=>void run(async()=>{await advance(job)})}>이어서 만들기</button>}<button className="cl-secondary" disabled={busy} onClick={()=>void run(async()=>setJob(await api<Job>(`/api/content/jobs/${job.id}`)))}>상태 새로고침</button>{(job.stage==='failed'||job.stale)&&<button className="cl-secondary" disabled={busy} onClick={()=>void run(async()=>{await advance(await api<Job>(`/api/content/jobs/${job.id}/retry`,{method:'POST'}))})}>다시 시도</button>}<button className="cl-secondary" disabled={busy} onClick={()=>go('home')}>학습 목록</button></div>
 {!!job.sources.length&&<details className="cl-sources"><summary>찾은 원문 {job.sources.length}개</summary>{job.sources.map(s=><a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title}</a>)}<p>Wikipedia · 원문의 라이선스와 출처를 확인할 수 있어요.</p></details>}</main>}

 {(page==='article'||page==='past')&&article&&card&&<main className="cl-workspace"><section className={`cl-lesson-sidebar ${colors[article.kind]}`}><button className="cl-back" disabled={busy} onClick={()=>go(reviewOnly?'history':'home')}>주제 목록</button><span className="cl-kicker">{kinds[article.kind]} {reviewOnly?'· 다시 읽기':''}</span><h1>{article.title}</h1><p>{article.hook}</p><div className="cl-sidebar-art"><TopicArt key={article.id} title={article.title} image={article.cover_image}/></div><MediaCredit image={article.cover_image}/><p className="cl-sidebar-tip">본문 사이의 질문에 답하며 읽어요.<br/>버튼·좌우 방향키·밀기로 넘길 수 있어요.</p></section>
 <div className={`cl-device ${colors[article.kind]}`}><div className="cl-stage" tabIndex={-1} ref={stageRef} onTouchStart={e=>{touch.current=null;if((e.target as HTMLElement).closest('button,input,textarea,a,summary'))return;touch.current={x:e.touches[0].clientX,y:e.touches[0].clientY}}} onTouchEnd={e=>{const start=touch.current;touch.current=null;if(!start||busy)return;const dx=e.changedTouches[0].clientX-start.x,dy=e.changedTouches[0].clientY-start.y;if(Math.abs(dx)>70&&Math.abs(dx)>Math.abs(dy)*1.5){if(dx<0&&canNext)void move(step+1);if(dx>0)void move(step-1)}}}>
 <div className="cl-card-top"><span>{card.type==='quiz'?'잠깐, 당신의 생각은?':'오늘의 한 입'}</span><span>{step+1} / {article.cards.length}</span></div><div className="cl-progress"><div style={{width:`${(step+1)/article.cards.length*100}%`}}/></div>
 <div className="cl-card-content"><h2>{card.title||card.prompt}</h2>{card.fictional_example&&<span className="live-fiction">이해를 돕기 위한 가상 상황</span>}{card.body&&<p className="cl-body">{card.body}</p>}
 {card.type==='reading'&&<>{card.image&&<ReadingImage key={card.image.url} image={card.image}/>} {card.term_definitions?.map(t=><div className="cl-note" key={t.term}><span>{t.term}</span><p>{t.plain_definition}</p></div>)}{card.visual?<Figure kind={card.visual} step={step} state={visual} setState={patch=>setVisual(v=>({...v,...patch}))}/>:!!card.panels?.length&&<div className={`live-reading-panels layout-${step%2}`}>{card.panels.map((p,i)=><div key={i}><strong>{p.label}</strong><p>{p.text}</p></div>)}</div>}{card.note&&<p className="live-note">{card.note}</p>}</>}
 {card.type==='quiz'&&<div className="cl-quiz">{card.title&&<p className="cl-question">{card.prompt}</p>}{reviewOnly?<p>이 질문을 읽으며 당시 생각을 떠올려 보세요.</p>:null}<div className="cl-quiz-options">{card.options?.map((o,i)=><button key={i} disabled={busy||!!result||reviewOnly} aria-pressed={(result?.choice??choice)===i} className={`${(result?.choice??choice)===i?'selected':''} ${result?.answer===i?'correct':''}`} onClick={()=>setChoice(i)}><span>{String.fromCharCode(65+i)}</span><span>{o}</span></button>)}</div>{result?<div className="cl-explanation" role="status"><b>{result.correct?'핵심을 짚었어요.':'이렇게 생각해 볼 수 있어요.'}</b><p>{result.explanation}</p></div>:!reviewOnly&&<button className="cl-primary cl-answer" disabled={busy||choice===null} onClick={()=>void submit()}>생각 확인하기</button>}</div>}
 {check?.verdict==='uncertain'&&<div className="live-source-warning"><b>근거 확인이 더 필요해요</b><p>{check.reason}</p></div>}</div>
 <div className="cl-navigation"><button className="cl-prev" disabled={busy||step===0} onClick={()=>void move(step-1)}>이전</button><span>{card.type==='quiz'?`질문 ${article.cards.slice(0,step+1).filter(c=>c.type==='quiz').length}`:'생각을 하나씩'}</span><button className="cl-next" disabled={busy||!canNext} onClick={()=>step===article.cards.length-1?void finishReading():void move(step+1)}>{step===article.cards.length-1?(article.kind==='discussion'?'AI와 토론하기':reviewOnly?'기록으로':'학습 마치기'):'다음 카드'}</button></div></div>
 {reviewOnly&&ratingBox}<details className="live-report-form"><summary>내용 오류 신고</summary><p>지금 읽는 본문 버전을 함께 저장해요.</p><form onSubmit={e=>{e.preventDefault();void sendReport()}}><label htmlFor="report-reason">확인이 필요한 내용<textarea id="report-reason" value={reportText} onChange={e=>setReportText(e.target.value)} minLength={5} maxLength={2000} required placeholder="어떤 설명이나 출처에 문제가 있는지 적어 주세요."/></label><button className="cl-secondary" disabled={busy||reportText.trim().length<5}>신고 보내기</button></form>{reportNotice&&<p role="status">{reportNotice}</p>}</details><details className="cl-sources"><summary>출처와 원문 대조 상태</summary><p>{article.verification?.notice||'직접 구성한 학습 콘텐츠예요. 아래 자료를 참고했으며 자동 원문 대조 결과는 없어요.'}</p>{article.verification&&<p>{article.verification.status==='partial'?'일부 내용은 확인 부족으로 표시했어요.':'제공된 원문과 대조했어요. 독립적인 사실 보증은 아니에요.'}</p>}{article.sources.map(s=><a href={s.url} target="_blank" rel="noreferrer" key={s.url}>{s.title}</a>)}</details></div></main>}

 {page==='discussion'&&article&&<main className="live-discussion"><div className="live-discussion-heading"><span className="cl-kicker">AI와 생각 나누기 · {sent} / 8회</span><h1>{article.title}</h1><p>입장의 정답을 찾기보다, 이유를 주고받아요.</p><button disabled={busy} className="cl-secondary" onClick={()=>void run(loadConversation)}>대화 새로고침</button></div><div className="live-chat" aria-live="polite"><div className="live-bubble assistant"><b>SamBite의 첫 질문</b><p>{article.discussion?.opening_question||'이 주제에서 가장 중요하다고 생각하는 기준은 무엇인가요? 이유도 함께 들려주세요.'}</p></div>
 {turns.map(t=><div className="live-turn" key={t.request_id}><div className="live-bubble user"><b>나의 생각</b><p>{t.user_text}</p></div>{t.status==='sent'?<div className="live-bubble assistant"><b>SamBite AI</b><p>{t.reply}</p>{t.citations?.map((c,i)=><details key={i}><summary>{c.title}</summary><blockquote>{c.quote}</blockquote><a href={c.url} target="_blank" rel="noreferrer">원문 보기</a></details>)}</div>:<div className="live-chat-status">{t.status==='pending'?'답변을 준비하고 있어요.':'답변을 받지 못했어요.'}{t.status==='failed'&&!completed&&<button disabled={busy} onClick={()=>void send(t)}>이 메시지 다시 보내기</button>}{t.stale&&<button disabled={busy} onClick={()=>void run(async()=>{await api(`/api/sessions/${session?.id}/discussion/${t.request_id}/recover`,{method:'POST'});await loadConversation()})}>멈춘 요청 복구</button>}</div>}</div>)}
 </div>{!completed&&<form className="live-composer" onSubmit={e=>{e.preventDefault();void send()}}><label htmlFor="discussion-message">당신의 의견<textarea id="discussion-message" value={message} onChange={e=>setMessage(e.target.value)} maxLength={1000} minLength={2} placeholder="나는 …라고 생각해. 왜냐하면 …" disabled={busy||waiting||sent>=8}/></label><button className="cl-primary" disabled={busy||waiting||sent>=8||message.trim().length<2}>{busy?'의견을 읽고 있어요…':'AI에게 의견 보내기'}</button><small>AI 답변도 틀릴 수 있어요. 개인정보 대신 주제에 대한 생각을 나눠 주세요.</small></form>}
 <div className="live-actions"><button className="cl-secondary" disabled={busy} onClick={()=>go(reviewOnly?'past':'article')}>본문 다시 보기</button>{!completed&&<button className="cl-primary" disabled={busy||waiting||sent<2} onClick={()=>void complete()}>토론 마무리하기 {sent<2?'· 두 번 이상 대화':''}</button>}</div></main>}

 {page==='complete'&&<main className="live-panel"><span className="cl-kicker">오늘의 한 입 완료</span><h1>생각이 한 걸음<br/>더 넓어졌어요.</h1><p>학습 기록을 내 계정에 저장했어요.</p>{ratingBox}<button className="cl-primary" onClick={()=>go('history')}>학습 기록 보기</button></main>}
 {page==='history'&&<main className="live-panel"><span className="cl-kicker">차곡차곡</span><h1>나의 학습 기록</h1>{history.map(h=><button disabled={busy} className="live-history" key={h.id} onClick={()=>void open(h.topic_id,h.id)}><span>{h.completion_local_date} · {kinds[h.kind]}</span><h2>{h.title}</h2><p>본문과 토론 다시 보기{h.rating?` · 별점 ${h.rating}점`:''}</p></button>)}{!history.length&&<p>완료한 학습을 여기에서 다시 볼 수 있어요.</p>}</main>}
 {page==='profile'&&<main className="live-panel"><Account/><SavedInterests/><details className="live-jobs"><summary>내 오류 신고 ({myReports.length})</summary>{myReports.map(r=><div className="live-report-item" key={r.id}><h3>{r.title} · v{r.version}</h3><p>{r.reason}</p><strong>{({open:'확인 중',resolved:'수정 완료',dismissed:'검토 후 종결'} as Record<string,string>)[r.status]}</strong>{r.resolution_note&&<p>{r.resolution_note}</p>}</div>)}</details>{isAdmin&&<section className="live-dev-entry"><h2>개발자 시연 모드</h2><p>추천 주제 새로고침과 실제 콘텐츠 생성 과정을 확인해요.</p><button className="cl-secondary" disabled={busy} onClick={()=>{go('developer');void previews()}}>시연 모드 열기</button></section>}</main>}
 </div>
}
