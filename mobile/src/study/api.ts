import { ApiError, type createApi } from '../api/client.ts';
import { createLearningRecordsApi } from '../learning/api.ts';
import type { LearningPath } from '../question/types';
type Transport = Pick<ReturnType<typeof createApi>, 'get' | 'post'>;
const safeId = (id: number) => { if (!Number.isSafeInteger(id) || id < 1) throw new Error('학습 기록을 다시 선택해 주세요.'); return id; };
export function createStudyApi(api: Transport) {
  const getPath = (id: number, signal?: AbortSignal) => api.get<LearningPath>(`/learning-paths/${safeId(id)}`, signal);
  const adopt = (path: LearningPath, signal?: AbortSignal) => path.mobile_review ? Promise.resolve(path) : api.post<LearningPath>(`/mobile/learning-paths/${safeId(path.id)}/adopt`, {}, signal);
  const study = {
    list: (signal?: AbortSignal) => createLearningRecordsApi(api).list(signal),
    getPath, adopt,
    async openPath(id: number, signal?: AbortSignal): Promise<{ path: LearningPath; sessionId: number }> {
      let path = await adopt(await getPath(id, signal), signal);
      const active = path.history.find(h => h.session_id === path.active_session_id);
      const existing = path.mobile_review?.pending_session_id ?? (active?.status === 'active' ? path.active_session_id : null);
      if (existing) return { path, sessionId: existing };
      if (!path.next_action.available) throw new Error(path.next_action.reason);
      try { path = await api.post<LearningPath>(`/learning-paths/${safeId(id)}/next`, { expected_revision: path.revision }, signal); }
      catch (error) {
        // GET before a manual retry recovers a newly created session after a lost POST response.
        if (!(error instanceof ApiError && error.status === 409)) throw error;
        const fresh = await getPath(id, signal);
        if (!fresh.active_session_id) throw error;
        path = fresh;
      }
      if (!path.active_session_id) throw new Error('다음 문제를 준비하지 못했어요. 목록에서 다시 확인해 주세요.');
      return { path, sessionId: path.active_session_id };
    },
    async startSource(sourceId: number, remediationOnly = false, signal?: AbortSignal): Promise<{path:LearningPath;sessionId:number|null}> {
      const path = await adopt(await api.post<LearningPath>(`/tutor-sessions/${safeId(sourceId)}/learning-path`, {}, signal), signal);
      return remediationOnly ? { path, sessionId: null } : study.openPath(path.id, signal);
    },
    complete: (path: LearningPath, sessionId: number, signal?: AbortSignal) => api.post<LearningPath>(`/mobile/learning-paths/${safeId(path.id)}/complete`, {
      expected_revision: path.revision, expected_session_id: safeId(sessionId),
    }, signal),
  };
  return study;
}
