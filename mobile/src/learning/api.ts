import { ApiError, type createApi } from '../api/client.ts';
import type { LearningPath, TutorSnapshot, TutorTurn } from '../question/types';
import { newId } from '../question/state.ts';
import { storedSolution } from './model.ts';
export type LearningRecords = { sessions: TutorSnapshot[]; paths: LearningPath[]; limited: boolean };
type Transport = Pick<ReturnType<typeof createApi>, 'get' | 'post'>;
type Page = Omit<LearningRecords, 'limited'> & { next_session_id: number | null; next_path_id: number | null };
const validId = (id: number) => { if (!Number.isSafeInteger(id) || id < 1) throw new Error('학습 기록을 다시 선택해 주세요.'); return id; };
export function createLearningRecordsApi(api: Transport) {
  return {
    async list(signal?: AbortSignal): Promise<LearningRecords> {
      const sessions = new Map<number, TutorSnapshot>(), paths = new Map<number, LearningPath>();
      let session: number | null = null, path: number | null = null;
      do {
        const query = `limit=50${session !== null ? '&before_session_id=' + session : ''}${path !== null ? '&before_path_id=' + path : ''}`;
        let page: Page;
        try { page = await api.get<Page>('/mobile/learning-records?' + query, signal); }
        catch (e) {
          if (!(e instanceof ApiError && e.status === 404) || sessions.size || paths.size) throw e;
          const [recent, learning] = await Promise.all([api.get<TutorSnapshot[] | { sessions: TutorSnapshot[] }>('/tutor-sessions?limit=100', signal), api.get<LearningPath[]>('/learning-paths?limit=100', signal)]);
          const records = Array.isArray(recent) ? recent : recent.sessions;
          if (!Array.isArray(records) || !Array.isArray(learning)) throw new Error('학습 기록을 읽지 못했어요.');
          return { sessions: records, paths: learning, limited: true };
        }
        if (!Array.isArray(page.sessions) || !Array.isArray(page.paths)) throw new Error('학습 기록을 읽지 못했어요.');
        page.sessions.forEach(s => sessions.set(validId(s.id), s)); page.paths.forEach(p => paths.set(validId(p.id), p));
        for (const [next, previous] of [[page.next_session_id, session], [page.next_path_id, path]]) {
          if (next !== null && (!Number.isSafeInteger(next) || next! < 1 || previous !== null && next! >= previous)) throw new Error('기록 목록을 다시 불러와 주세요.');
        }
        session = page.next_session_id ?? 0; path = page.next_path_id ?? 0;
        if (signal?.aborted) throw new Error('요청이 취소되었어요.');
      } while (session || path);
      return { sessions: [...sessions.values()], paths: [...paths.values()], limited: false };
    },
    session: (id: number, signal?: AbortSignal) => api.get<TutorSnapshot>(`/tutor-sessions/${validId(id)}`, signal),
    async reveal(id: number, pending: TutorTurn | null, prepared: (value: TutorTurn) => void, signal?: AbortSignal) {
      const fresh = await api.get<TutorSnapshot>(`/tutor-sessions/${validId(id)}`, signal);
      if (storedSolution(fresh)) return fresh;
      if (!fresh.is_current || fresh.can_submit === false) throw new Error('이전 버전의 문제에는 새 풀이를 요청할 수 없어요. 저장된 풀이 기록만 확인할 수 있어요.');
      const server = fresh.pending_request;
      if (server && server.intent !== 'answer' && server.status === 'running') throw new Error('풀이 확인이 진행 중이에요. 완료된 뒤 다시 확인해 주세요.');
      const last = [...fresh.events].reverse().find(e => e.intent === 'submit');
      const request: TutorTurn = server?.intent === 'answer' && server.expected_revision !== undefined ? { request_id: server.request_id, expected_revision: server.expected_revision, intent: 'answer', student_text: server.student_text ?? '', steps: server.steps ?? [] }
        : pending?.expected_revision === fresh.revision ? pending
          : { request_id: newId(), expected_revision: fresh.revision, intent: 'answer', student_text: last?.student_text ?? '', steps: last?.steps ?? [] };
      prepared(request);
      return api.post<TutorSnapshot>(`/tutor-sessions/${id}/turns`, request, signal);
    },
  };
}
