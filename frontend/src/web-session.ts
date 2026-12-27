// 다른 탭의 HttpOnly 쿠키 변경에 대비해 화면을 한 계정에 고정
const changeKey = "didgo:session-change";
const sessionChanges = new Set(["/auth/login", "/auth/logout", "/me/password", "/me/withdrawal"]);
type WebSession = { userId: string; closed: boolean; close(): void };
let active: WebSession | undefined;

export function isSessionClosed() {
  return active?.closed === true;
}

export async function send(path: string, options: RequestInit) {
  const session = active;
  if (session?.closed) throw new DOMException("Account changed", "AbortError");
  if (session) {
    const headers = new Headers(options.headers);
    // 다른 탭에서 계정이 바뀐 직후에도 서버가 화면의 사용자와 쿠키 소유자를 대조하도록 요청
    headers.set("X-Didgo-Expected-User", session.userId);
    options = { ...options, headers };
  }
  const response = await fetch(`/api${path}`, { ...options, credentials: "same-origin" });
  // 계정 전환 전에 보낸 요청의 늦은 응답 차단
  if (session?.closed || session !== active) throw new DOMException("Account changed", "AbortError");
  if (response.status === 401) session?.close();
  if (response.ok && sessionChanges.has(path)) {
    // 계정 정보 없이 변경 시각만 다른 탭에 전달
    try { localStorage.setItem(changeKey, String(Date.now())); } catch { /* 저장소 접근 제한 시 탭 복귀 때 재확인 */ }
    if (session) session.closed = true;
  }
  return response;
}

export function watchWebSession(userId: string, onClose: () => void) {
  const session: WebSession = {
    userId,
    closed: false,
    close() {
      if (active !== session || session.closed) return;
      session.closed = true;
      onClose();
    },
  };
  active = session;
  let checking = false;
  async function check() {
    if (checking || session.closed || document.hidden) return;
    checking = true;
    try {
      const response = await send("/me", { cache: "no-store" });
      if (response.ok && (await response.json()).user_id !== userId) session.close();
    } catch {
      // 일시적인 연결 오류 시 작성 중인 내용 유지
    } finally {
      checking = false;
    }
  }
  function changed(event: StorageEvent) {
    if (event.key === changeKey) session.close();
  }
  function restored(event: PageTransitionEvent) {
    if (event.persisted) void check();
  }
  window.addEventListener("storage", changed);
  window.addEventListener("focus", check);
  window.addEventListener("pageshow", restored);
  document.addEventListener("visibilitychange", check);
  return () => {
    if (active === session && !session.closed) active = undefined;
    window.removeEventListener("storage", changed);
    window.removeEventListener("focus", check);
    window.removeEventListener("pageshow", restored);
    document.removeEventListener("visibilitychange", check);
  };
}
