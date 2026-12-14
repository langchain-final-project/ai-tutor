import { readRecordPages, type RecordView } from "./learning-record-pages";
import { ApiError } from "./auth";
import type { TutorSnapshot } from "./api/tutorSession";
import { reviewSession } from "./student-home-model";
import type { HomePath, HomeRecords } from "./student-home-model";

type Request = <T>(path: string, signal?: AbortSignal, body?: unknown) => Promise<T>;
async function request<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: "same-origin", signal, cache: "no-store",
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
    records(signal?: AbortSignal, view: RecordView = 'full'): Promise<HomeRecords> {
      return readRecordPages<TutorSnapshot, HomePath>(path => get(path, signal), { view, signal });
    },
    async openPath(pathId: number, signal?: AbortSignal, reviewOnly = false) {
      let p = await get<HomePath>(`/learning-paths/${id(pathId)}`, signal);
      const changed = (value: HomePath) => ["source_changed", "activity_changed", "completed"].includes(value.status) || value.mobile_review?.status === "completed" || (!value.mobile_review && (value.review_count ?? 0) >= 3);
      if (changed(p)) throw new Error("학습 상태가 변경됐어요. 목록을 새로고침해 주세요.");
      if (reviewOnly && !reviewSession(p) && p.phase !== "review_due" && p.mobile_review?.status !== "review_due") throw new Error("복습 상태가 변경됐어요. 오늘 할 학습을 새로고침해 주세요.");
      const active = reviewOnly ? reviewSession(p) : (p.history.find(h => h.session_id === p.active_session_id)?.status === "active" ? p.active_session_id : null);
      if (active) return id(active);
      if (!p.next_action.available) throw new Error(p.next_action.reason);
      try { p = await get<HomePath>(`/learning-paths/${id(pathId)}/next`, signal, { expected_revision: p.revision }); }
      catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
        p = await get<HomePath>(`/learning-paths/${id(pathId)}`, signal);
        if (changed(p)) throw e;
        const recovered = reviewOnly ? reviewSession(p) : (p.history.find(h => h.session_id === p.active_session_id)?.status === "active" ? p.active_session_id : null);
        if (!recovered) throw e;
        return id(recovered);
      }
      if (reviewOnly && !reviewSession(p)) throw new Error("복습 문제를 확인하지 못했어요. 목록을 다시 확인해 주세요.");
      return id(p.active_session_id!);
    },
  };
}
export const homeApi = createHomeApi();
