import { ApiError } from "./auth";
import type { TutorSnapshot } from "./api/tutorSession";
import { reviewSession } from "./student-home-model";
import type { HomePath, HomeRecords } from "./student-home-model";

type Page = Omit<HomeRecords, "limited"> & { next_session_id: number | null; next_path_id: number | null };
type Request = <T>(path: string, signal?: AbortSignal, body?: unknown) => Promise<T>;
async function request<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: "same-origin", signal,
    ...(body !== undefined ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, value?.detail);
  if (!value) throw new Error("Invalid learning records");
  return value as T;
}
const id = (value: number) => { if (!Number.isSafeInteger(value) || value < 1) throw new Error("Invalid record ID"); return value; };

export function createHomeApi(get: Request = request) {
  return {
    async records(signal?: AbortSignal): Promise<HomeRecords> {
      const sessions = new Map<number, TutorSnapshot>(), paths = new Map<number, HomePath>();
      let session: number | null = null, path: number | null = null;
      do {
        let page: Page;
        try {
          page = await get<Page>(`/mobile/learning-records?limit=50${session !== null ? `&before_session_id=${session}` : ""}${path !== null ? `&before_path_id=${path}` : ""}`, signal);
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 404) || session !== null || path !== null) throw e;
          const [recent, learning] = await Promise.all([
            get<TutorSnapshot[] | { sessions: TutorSnapshot[] }>("/tutor-sessions?limit=100", signal),
            get<HomePath[]>("/learning-paths?limit=100", signal),
          ]);
          const records = Array.isArray(recent) ? recent : recent.sessions;
          if (!Array.isArray(records) || !Array.isArray(learning)) throw new Error("Invalid learning records");
          return { sessions: records, paths: learning, limited: true };
        }
        if (!Array.isArray(page.sessions) || !Array.isArray(page.paths)) throw new Error("Invalid learning records");
        page.sessions.forEach(s => sessions.set(id(s.id), s)); page.paths.forEach(p => paths.set(id(p.id), p));
        for (const [next, previous] of [[page.next_session_id, session], [page.next_path_id, path]]) {
          if (next !== null && (!Number.isSafeInteger(next) || next! < 1 || previous !== null && next! >= previous)) throw new Error("Invalid record cursor");
        }
        session = page.next_session_id ?? 0; path = page.next_path_id ?? 0;
        if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
      } while (session || path);
      return { sessions: [...sessions.values()], paths: [...paths.values()], limited: false };
    },
    async openPath(pathId: number, signal?: AbortSignal, reviewOnly = false) {
      let p = await get<HomePath>(`/learning-paths/${id(pathId)}`, signal);
      const changed = (value: HomePath) => ["source_changed", "activity_changed", "completed"].includes(value.status) || value.mobile_review?.status === "completed" || (!value.mobile_review && (value.review_count ?? 0) >= 3);
      if (changed(p)) throw new Error("학습 상태가 변경됐어요. 목록을 새로고침해 주세요.");
      if (reviewOnly && !reviewSession(p) && p.phase !== "review_due" && p.mobile_review?.status !== "review_due") throw new Error("복습 상태가 변경됐어요. 오늘 할 학습을 새로고침해 주세요.");
      const active = reviewOnly ? reviewSession(p) : p.mobile_review?.pending_session_id ?? (p.history.find(h => h.session_id === p.active_session_id)?.status === "active" ? p.active_session_id : null);
      if (active) return id(active);
      if (!p.next_action.available) throw new Error(p.next_action.reason);
      try { p = await get<HomePath>(`/learning-paths/${id(pathId)}/next`, signal, { expected_revision: p.revision }); }
      catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
        p = await get<HomePath>(`/learning-paths/${id(pathId)}`, signal);
        if (changed(p)) throw e;
        const recovered = reviewOnly ? reviewSession(p) : p.mobile_review?.pending_session_id ?? (p.history.find(h => h.session_id === p.active_session_id)?.status === "active" ? p.active_session_id : null);
        if (!recovered) throw e;
        return id(recovered);
      }
      if (reviewOnly && !reviewSession(p)) throw new Error("복습 문제를 확인하지 못했어요. 목록을 다시 확인해 주세요.");
      return id(p.active_session_id!);
    },
  };
}
export const homeApi = createHomeApi();
