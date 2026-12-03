import {Fragment, useEffect, useState, type ReactNode} from 'react';
import {supabase, Account} from './Account';
import {api, apiConfigured, type Domain, type Profile} from './api';

export function Onboarding({children}: {children: ReactNode}) {
  const [user, setUser] = useState<string | null>(null);
  const [checkedUser, setCheckedUser] = useState<string | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [domains, setDomains] = useState<Domain[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!apiConfigured || !supabase) {setAuthReady(true); return;}
    const {data} = supabase.auth.onAuthStateChange((_event, session) => {
      setUser(session?.user.id ?? null);
      setAuthReady(true);
    });
    return () => data.subscription.unsubscribe();
  }, []);

  useEffect(() => {
    setProfile(null); setCheckedUser(null); setSelected([]); setError('');
    if (!user) return;
    const controller = new AbortController();
    Promise.all([
      api<Profile>('/api/me', {signal: controller.signal}),
      api<Domain[]>('/api/domains', {signal: controller.signal}),
    ]).then(([me, available]) => {
      if (controller.signal.aborted) return;
      setProfile(me); setDomains(available); setCheckedUser(user);
    }).catch(e => {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : '관심 분야를 불러오지 못했어요.');
    });
    return () => controller.abort();
  }, [user, retry]);

  if (!apiConfigured) return children;
  if (authReady && !user) return <main className="onboarding"><Account/></main>;
  if (user && checkedUser === user && profile?.onboarding_completed) return <Fragment key={user}>{children}</Fragment>;

  async function save() {
    setBusy(true); setError('');
    try {
      await api('/api/me/interests', {method: 'PUT', body: JSON.stringify({domain_ids: selected})});
      setProfile(old => old ? {...old, onboarding_completed: true} : old);
    } catch (e) {setError(e instanceof Error ? e.message : '저장하지 못했어요.');}
    finally {setBusy(false);}
  }

  return <main className="onboarding">
    <span className="eyebrow">WELCOME TO SAMBITE</span>
    <h1>{checkedUser === user && profile ? '어떤 이야기가 궁금하세요?' : '잠시만 기다려 주세요'}</h1>
    <>{checkedUser === user && profile && <p>관심 분야를 하나 이상 골라주세요. 처음 한 번만 설정해요.</p>}</>
    {checkedUser !== user || !profile ? <>
      {!error && <p role="status">계정 설정을 확인하고 있어요…</p>}
      {error && <><p role="alert">{error}</p><button className="secondary" onClick={() => setRetry(n => n + 1)}>다시 시도</button></>}
    </> : <>
      <div className="interest-grid">{domains.map(domain => <button key={domain.id} disabled={busy}
        aria-pressed={selected.includes(domain.id)} className={selected.includes(domain.id) ? 'active' : ''}
        onClick={() => setSelected(ids => ids.includes(domain.id) ? ids.filter(id => id !== domain.id) : [...ids, domain.id])}>
        {domain.name}
      </button>)}</div>
      {domains.length === 0 && <p role="alert">관심 분야 목록이 아직 준비되지 않았어요. 관리자에게 문의해 주세요.</p>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy || selected.length === 0} onClick={save}>{busy ? '저장 중…' : '선택하고 시작하기'}</button>
    </>}
    <button className="text-button" disabled={busy} onClick={async () => {
      const result = await supabase?.auth.signOut();
      if (result?.error) setError('로그아웃하지 못했어요. 다시 시도해 주세요.');
    }}>로그아웃</button>
  </main>;
}

export function SavedInterests() {
  const [names, setNames] = useState<string[]>([]);
  const [message, setMessage] = useState('관심 분야를 불러오는 중…');
  useEffect(() => {
    const controller = new AbortController();
    api<Profile>('/api/me', {signal: controller.signal}).then(me => {
      if (!controller.signal.aborted) {setNames(me.interests.map(d => d.name)); setMessage('');}
    }).catch(() => {if (!controller.signal.aborted) setMessage('로그인 후 저장된 관심 분야를 확인할 수 있어요.');});
    return () => controller.abort();
  }, []);
  return <section><h2>나의 관심 분야</h2>{message && <p>{message}</p>}<p>{names.join(' · ')}</p></section>;
}
