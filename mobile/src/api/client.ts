export type Profile = { user_id: string; name: string; email: string };
export type Vault = { read(): Promise<string | null>; save(value: string): Promise<void>; clear(): Promise<void> };
export type Session = { token: string; expiresAt: number };
export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) { super(`API ${status}`); this.status = status; this.detail = detail; }
}
export class ConnectionError extends Error {}

export function readSessionCookie(header: string | null, now = Date.now()): Session | null {
  const match = header?.match(/(?:^|,\s*)didgo_session=([A-Za-z0-9_-]+)(?:;|$)/);
  if (!match) return null;
  const age = header?.match(/(?:^|;)\s*Max-Age=(\d+)/i);
  return { token: match[1], expiresAt: age ? now + Number(age[1]) * 1000 : now + 12 * 60 * 60 * 1000 };
}

export function createApi(origin: string, vault: Vault, transport: typeof fetch = fetch) {
  const base = origin.replace(/\/$/, '');
  let session: Session | null = null;
  let invalidated = () => {};
  let lastRecordsRead: number | undefined;
  async function forget() { session = null; lastRecordsRead = undefined; await vault.clear(); }
  async function invalidate() {
    try { await forget(); } finally { invalidated(); }
  }
  async function request<T>(path: string, init: RequestInit = {}, authenticated = true, timeoutMs = 15000, binary = false): Promise<{ data: T; response: Response }> {
    if (!path.startsWith('/') || path.startsWith('//')) throw new Error('Invalid API path');
    if (authenticated && session && session.expiresAt <= Date.now()) {
      await invalidate(); throw new ApiError(401, 'Session expired');
    }
    const requestingSession = session;
    const controller = new AbortController();
    const abort = () => controller.abort();
    init.signal?.addEventListener('abort', abort, { once: true });
    if (init.signal?.aborted) controller.abort();
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; abort(); }, timeoutMs);
    let response: Response;
    try {
      response = await transport(`${base}${path}`, {
        ...init, credentials: 'omit', redirect: 'error', signal: controller.signal,
        headers: { Accept: binary ? 'image/*' : 'application/json', ...(init.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
          ...(authenticated && session ? { Cookie: `didgo_session=${session.token}` } : {}), ...init.headers },
      });
    } catch {
      if (init.signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      if (timedOut) throw new ConnectionError('서버 응답이 늦어지고 있어요. 잠시 후 다시 시도해 주세요.');
      throw new ConnectionError('서버에 연결하지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.');
    } finally { clearTimeout(timer); init.signal?.removeEventListener('abort', abort); }
    const data = response.ok && binary ? await response.blob() : response.status === 204 ? null : await response.json().catch(() => null);
    if (authenticated && requestingSession !== session) throw new ConnectionError('로그인 계정이 변경되어 이전 응답을 표시하지 않았어요.');
    if (!response.ok) {
      if (response.status === 401 && authenticated) { await invalidate(); }
      if (response.status === 530) throw new ConnectionError('서버 연결이 잠시 끊겼어요. 잠시 후 다시 연결해 주세요. 계속되면 팀 서버 주소를 확인해 주세요.');
      throw new ApiError(response.status, data?.detail);
    }
    if (requestingSession && (init.method ?? 'GET') === 'GET' && path.split('?')[0] === '/mobile/learning-records' && data) {
      lastRecordsRead = Date.now();
    }
    return { data: data as T, response };
  }
  return {
    lastRecordsRead: () => lastRecordsRead,
    // The bundled student UI uses this transport; the session cookie stays native.
    async webResponse(path: string, init: RequestInit = {}) {
      if (!path.startsWith('/') || path.startsWith('//')) throw new Error('Invalid API path');
      if (session && session.expiresAt <= Date.now()) { await invalidate(); throw new ApiError(401,'Session expired'); }
      const requestingSession = session;
      const headers: Record<string,string> = {};
      new Headers(init.headers).forEach((value,key) => { if (key === 'accept' || key === 'content-type') headers[key] = value; });
      const response = await transport(`${base}${path}`, { ...init, credentials: 'omit', redirect: 'error',
        headers: { ...headers, ...(requestingSession ? { Cookie: `didgo_session=${requestingSession.token}` } : {}) } });
      if (requestingSession !== session) throw new ConnectionError('로그인 계정이 변경되어 이전 응답을 표시하지 않았어요.');
      if (response.status === 401) { await invalidate(); }
      return response;
    },
    async endSession() { await invalidate(); },
    async patch<T>(path: string, body: unknown, signal?: AbortSignal) { return (await request<T>(path, {method:'PATCH',body:JSON.stringify(body),signal})).data; },
    async publicPost<T>(path: string, body: unknown, signal?: AbortSignal) { return (await request<T>(path, {method:'POST',body:JSON.stringify(body),signal},false,30000)).data; },
    onInvalidated(fn: () => void) { invalidated = fn; return () => { invalidated = () => {}; }; },
    async restore() {
      const saved = await vault.read();
      if (!saved) return null;
      try {
        const candidate = JSON.parse(saved) as Session;
        if (!/^[A-Za-z0-9_-]+$/.test(candidate.token) || !Number.isFinite(candidate.expiresAt) || candidate.expiresAt <= Date.now()) {
          await forget(); return null;
        }
        session = candidate;
      } catch { await forget(); return null; }
      try { return (await request<Profile>('/me')).data; }
      catch (error) { if (error instanceof ApiError && error.status === 401) return null; throw error; }
    },
    async signUp(body: { name: string; email: string; password: string; password_confirmation: string }, signal?: AbortSignal) {
      const { data } = await request<{ user_id: string }>('/auth/signup', {
        method: 'POST', signal,
        body: JSON.stringify({ ...body, name: body.name.trim(), email: body.email.trim().toLowerCase() }),
      }, false);
      if (!data || typeof data.user_id !== 'string' || !data.user_id) {
        throw new ConnectionError('가입 결과를 확인하지 못했어요. 가입한 이메일로 로그인해 보거나 잠시 후 다시 시도해 주세요.');
      }
      return data;
    },
    async login(email: string, password: string, remember: boolean) {
      await forget();
      const { response } = await request('/auth/login', { method: 'POST',
        body: JSON.stringify({ email: email.trim().toLowerCase(), password, remember_me: remember }) }, false);
      session = readSessionCookie(response.headers.get('set-cookie'));
      if (!session) throw new ConnectionError('로그인 세션을 읽지 못했어요. 다시 로그인해 주세요.');
      try {
        const profile = (await request<Profile>('/me')).data;
        if (remember) await vault.save(JSON.stringify(session));
        return profile;
      } catch (error) { await forget(); throw error; }
    },
    async logout() {
      // Keep the session if the server could not revoke it, so the user can retry.
      await request('/auth/logout', { method: 'POST' });
      await invalidate();
    },
    async get<T>(path: string, signal?: AbortSignal, timeoutMs?: number) {
      return (await request<T>(path, { signal }, true, timeoutMs)).data;
    },
    async post<T>(path: string, body: unknown, signal?: AbortSignal, timeoutMs = 180000) {
      return (await request<T>(path, { method: 'POST', body: JSON.stringify(body), signal }, true, timeoutMs)).data;
    },
    async upload<T>(path: string, body: FormData, signal?: AbortSignal) {
      return (await request<T>(path, { method: 'POST', body, signal }, true, 180000)).data;
    },
    async photo(path: string, signal?: AbortSignal) {
      return (await request<Blob>(path, { signal }, true, 30000, true)).data;
    },
  };
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return '이메일 또는 비밀번호를 확인해 주세요.';
    if (error.status === 429) return '로그인 시도가 많아요. 잠시 후 다시 시도해 주세요.';
    if (error.status === 422) return '입력한 이메일과 비밀번호를 확인해 주세요.';
    if (error.status === 403) return '이 계정으로 이용할 수 없는 기능이에요.';
    return '서버에서 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.';
  }
  return error instanceof ConnectionError ? error.message : '잠시 후 다시 시도해 주세요.';
}
