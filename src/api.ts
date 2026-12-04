import {supabase} from './Account';

export const apiConfigured = Boolean(import.meta.env.VITE_API_BASE_URL);
export type Domain = {id: number; name: string};
export type Profile = {id: number; display_name: string; interests: Domain[]; onboarding_completed: boolean};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (!supabase || !apiConfigured) throw new Error('서버 연결 설정이 필요해요.');
  const {data, error} = await supabase.auth.getSession();
  if (error || !data.session) throw new Error('다시 로그인해 주세요.');
  const response = await fetch(`${import.meta.env.VITE_API_BASE_URL.replace(/\/$/, '')}${path}`, {
    ...init,
    headers: {...init.headers, 'Content-Type': 'application/json', Authorization: `Bearer ${data.session.access_token}`},
    signal: init.signal ?? AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    if (response.status === 401) throw new Error('로그인 시간이 만료됐어요. 다시 로그인해 주세요.');
    const body=await response.json().catch(()=>null);
    throw new Error(typeof body?.detail==='string'?body.detail:'서버 요청을 완료하지 못했어요. 잠시 후 다시 시도해 주세요.');
  }
  return response.json() as Promise<T>;
}
