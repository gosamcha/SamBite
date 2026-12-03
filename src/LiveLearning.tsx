import {useEffect, useState} from 'react';
import {api} from './api';
import {Account} from './Account';
import {SavedInterests} from './Onboarding';

type Topic = {id:number;kind:string;title:string;domains:string[]};
type Article = {id:number;article_id:number;kind:string;title:string;body:{sections:{title:string;text:string}[]};sources:{url:string;title:string}[];quiz:null|{question:string;options:{id:number;label:string}[]}};
type History = {id:number;title:string;completion_local_date:string;body:Article['body']};
const kinds:Record<string,string>={interest:'흥미형',discussion:'토론형',fusion:'융합형'};

export function LiveLearning(){
 const[page,setPage]=useState('home'),[topics,setTopics]=useState<Topic[]>([]),[article,setArticle]=useState<Article|null>(null),[session,setSession]=useState<number|null>(null),[choice,setChoice]=useState<number|null>(null),[result,setResult]=useState<{correct:boolean;answer:string;explanation:string}|null>(null),[history,setHistory]=useState<History[]>([]),[past,setPast]=useState<History|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function run(work:()=>Promise<void>){setBusy(true);setError('');try{await work()}catch(e){setError(e instanceof Error?e.message:'요청을 완료하지 못했어요.')}finally{setBusy(false)}}
 async function refresh(){const[t,h]=await Promise.all([api<Topic[]>('/api/topics'),api<History[]>('/api/history')]);setTopics(t);setHistory(h)}
 useEffect(()=>{void run(refresh)},[]);
 function go(next:string){setPage(next);setError('');window.scrollTo(0,0)}
 async function open(id:number){await run(async()=>{const a=await api<Article>(`/api/topics/${id}`);const s=await api<{id:number}>('/api/sessions',{method:'POST',body:JSON.stringify({article_id:a.article_id})});setArticle(a);setSession(s.id);setChoice(null);setResult(null);go('article')})}
 async function read(){await run(async()=>{await api(`/api/sessions/${session}/read`,{method:'POST'});go('quiz')})}
 async function submit(){await run(async()=>{setResult(await api(`/api/sessions/${session}/quiz`,{method:'POST',body:JSON.stringify({option_id:choice})}))})}
 async function complete(){await run(async()=>{await api(`/api/sessions/${session}/complete`,{method:'POST'});await refresh();go('complete')})}
 return <div className="layout"><aside><a className="brand">SamBite<span>●</span></a><div className="side-copy"><span className="eyebrow">A LITTLE EVERY DAY</span><h1>하루 세 입,<br/>생각이 자라는 시간.</h1><p>익숙한 일상에 낯선 질문 하나.</p></div></aside><div className="phone"><header><button className="text-button" disabled={busy} onClick={()=>go('home')}>SamBite · 오늘</button></header><main>
 {error&&<div role="alert" className="feedback">{error}<button className="secondary" disabled={busy} onClick={()=>void run(refresh)}>목록 새로고침</button></div>}
 {busy&&<p role="status">불러오는 중…</p>}
 {page==='home'&&<><span className="eyebrow">오늘의 발견</span><h1>오늘은 어떤 이야기를<br/>발견할까요?</h1><p>저장된 학습 주제에서 시작해 보세요.</p><div className="topic-list">{topics.map(t=><button className="topic" disabled={busy} key={t.id} onClick={()=>void open(t.id)}><div className="topic-text"><span className="tag">{kinds[t.kind]} / {t.domains.join(' · ')}</span><h2>{t.title}</h2></div></button>)}</div>{!busy&&!topics.length&&<p>학습 주제를 준비하고 있어요.</p>}</>}
 {page==='article'&&article&&<><span className="tag">{kinds[article.kind]}</span><h1>{article.title}</h1>{article.body.sections.map((s,i)=><section className="prose" key={i}><h2>{s.title}</h2><p>{s.text}</p></section>)}<div className="sources">{article.sources.map(s=><a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title}</a>)}</div>{article.quiz?<button className="primary" disabled={busy} onClick={()=>void read()}>읽었어요 · 퀴즈로 확인하기</button>:<p>토론 기능 연결을 준비하고 있어요.</p>}</>}
 {page==='quiz'&&article?.quiz&&<><h1>이해 확인</h1><h2>{article.quiz.question}</h2>{article.quiz.options.map(o=><button key={o.id} disabled={busy||!!result} className={`option ${choice===o.id?'chosen':''}`} onClick={()=>setChoice(o.id)}>{o.label}</button>)}{result?<><div className="feedback"><b>{result.correct?'잘 이해했어요!':'함께 확인해요.'}</b><p>정답: {result.answer}</p><p>{result.explanation}</p></div><button className="primary" disabled={busy} onClick={()=>void complete()}>해설 확인 · 학습 완료</button></>:<button className="primary" disabled={busy||choice===null} onClick={()=>void submit()}>답안 제출</button>}</>}
 {page==='complete'&&<><h1>오늘도 한 입,<br/>생각이 자랐어요.</h1><p>내 계정에 학습 기록을 저장했어요.</p><button className="primary" onClick={()=>go('history')}>학습 기록 보기</button></>}
 {page==='history'&&<><h1>차곡차곡, 학습 기록</h1>{history.map(h=><button className="history-card" key={h.id} onClick={()=>{setPast(h);go('past')}}><div><small>{h.completion_local_date}</small><h2>{h.title}</h2></div></button>)}{!history.length&&<p>아직 완료한 이야기가 없어요.</p>}</>}
 {page==='past'&&past&&<><h1>{past.title}</h1>{past.body.sections.map((s,i)=><section className="prose" key={i}><h2>{s.title}</h2><p>{s.text}</p></section>)}</>}
 {page==='profile'&&<><Account/><SavedInterests/></>}
 </main><nav>{[['home','오늘'],['history','기록'],['profile','내 정보']].map(([id,label])=><button key={id} disabled={busy} className={page===id?'active':''} onClick={()=>go(id)}>{label}</button>)}</nav></div></div>
}
