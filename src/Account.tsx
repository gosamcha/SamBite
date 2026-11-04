import {useEffect,useState} from 'react';
import {createClient, type Session} from '@supabase/supabase-js';
const url=import.meta.env.VITE_SUPABASE_URL;
const key=import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
export const supabase=url&&key?createClient(url,key):null;
export function Account({recover=false}:{recover?:boolean}){
 const [session,setSession]=useState<Session|null>(null),[mode,setMode]=useState<'login'|'signup'|'reset'|'password'>(recover?'password':'login'),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[message,setMessage]=useState('');
 useEffect(()=>{if(!supabase){setLoading(false);return}let alive=true;supabase.auth.getSession().then(({data,error})=>{if(alive){setSession(data.session);setLoading(false);if(error)setMessage(error.message)}}).catch(()=>{if(alive){setLoading(false);setMessage('로그인 상태를 확인하지 못했어요. 새로고침해 주세요.')}});const {data}=supabase.auth.onAuthStateChange((event,s)=>{setSession(s);if(event==='PASSWORD_RECOVERY')setMode('password')});return()=>{alive=false;data.subscription.unsubscribe()}},[]);
 if(!supabase)return <section className="feedback"><b>계정 연결 준비 중</b><p>Supabase 설정 후 회원가입과 로그인을 사용할 수 있어요.</p></section>;
 async function submit(e:React.FormEvent<HTMLFormElement>){e.preventDefault();if(!supabase)return;const form=e.currentTarget;const f=new FormData(form);const email=String(f.get('email')||'').trim(),password=String(f.get('password')||'');setBusy(true);setMessage('');try{
 if(mode==='signup'){const{error,data}=await supabase.auth.signUp({email,password,options:{emailRedirectTo:window.location.origin+'/',data:{display_name:String(f.get('name')||'').trim()}}});if(error)throw error;setMessage(data.session?'가입했어요.':'인증 메일을 확인해 주세요. 이미 가입했다면 로그인하거나 비밀번호를 재설정해 주세요.');}
 else if(mode==='reset'){const{error}=await supabase.auth.resetPasswordForEmail(email,{redirectTo:window.location.origin+'/'});if(error)throw error;setMessage('가입된 이메일이면 비밀번호 재설정 메일을 보냈어요.');}
 else if(mode==='password'){const{error}=await supabase.auth.updateUser({password});if(error)throw error;setMode('login');setMessage('비밀번호를 변경했어요.');}
 else{const{error}=await supabase.auth.signInWithPassword({email,password});if(error)throw error;setMessage('로그인했어요.');}
 form.reset();
 }catch(error){setMessage(error instanceof Error?error.message:'요청에 실패했어요. 잠시 후 다시 시도해 주세요.')}finally{setBusy(false)}}
 return <section className="feedback account"><h2>나의 SamBite 계정</h2>{loading?<p>계정을 확인하는 중…</p>:session&&mode!=='password'?<><p>{session.user.email}</p><button className="secondary" disabled={busy} onClick={async()=>{setBusy(true);try{const{error}=await supabase!.auth.signOut();if(error)throw error;setMessage('로그아웃했어요.')}catch(e){setMessage(e instanceof Error?e.message:'로그아웃에 실패했어요.')}finally{setBusy(false)}}}>로그아웃</button></>:<><form onSubmit={submit}>{mode==='signup'&&<label>이름<input name="name" autoComplete="nickname" required maxLength={40}/></label>}{mode!=='password'&&<label>이메일<input name="email" type="email" autoComplete="email" required maxLength={254}/></label>}{mode!=='reset'&&<label>{mode==='password'?'새 비밀번호':'비밀번호'}<input name="password" type="password" autoComplete={mode==='login'?'current-password':'new-password'} minLength={mode==='login'?1:8} maxLength={128} required/></label>}<button className="primary" disabled={busy}>{busy?'처리 중…':mode==='signup'?'회원가입':mode==='reset'?'재설정 메일 받기':mode==='password'?'비밀번호 변경':'로그인'}</button></form>{mode!=='password'&&<div className="filters">{(['login','signup','reset'] as const).map((m,i)=><button disabled={busy} key={m} type="button" onClick={()=>{setMode(m);setMessage('')}}>{['로그인','회원가입','비밀번호 찾기'][i]}</button>)}</div>}</>}{message&&<p role="status">{message}</p>}<small>계정은 Supabase에 연결됩니다. 현재 학습 데이터는 이 브라우저의 공용 시연 데이터이며 계정별 DB 동기화는 다음 단계입니다.</small></section>
}
export function RecoveryPanel(){const[show,setShow]=useState(false);useEffect(()=>{if(!supabase)return;const {data}=supabase.auth.onAuthStateChange(event=>{if(event==='PASSWORD_RECOVERY')setShow(true)});return()=>data.subscription.unsubscribe()},[]);return show?<div className="recovery"><Account recover/><button onClick={()=>setShow(false)} className="secondary">닫기</button></div>:null}


