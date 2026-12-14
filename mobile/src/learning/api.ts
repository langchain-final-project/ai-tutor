import { readRecordPages, type RecordView } from '../../../frontend/src/learning-record-pages.ts';
import type { createApi } from '../api/client.ts';
import type { LearningPath, TutorSnapshot, TutorTurn } from '../question/types';
import { newId } from '../question/state.ts';
import { storedSolution } from './model.ts';
import { reviewAnswerTurn } from '../../../frontend/src/learning-review.ts';
export type LearningRecords = { sessions: TutorSnapshot[]; paths: LearningPath[]; limited: boolean };
type Transport = Pick<ReturnType<typeof createApi>, 'get' | 'post'>;
const validId = (id: number) => { if (!Number.isSafeInteger(id) || id < 1) throw new Error('학습 기록을 다시 선택해 주세요.'); return id; };
export function createLearningRecordsApi(api: Transport) {
  return {
    list(signal?: AbortSignal, onProgress?: (sessions: number) => void, view: RecordView = 'full'): Promise<LearningRecords> {
      return readRecordPages<TutorSnapshot, LearningPath>(path => api.get(path, signal, 45_000), { view, signal, onProgress });
    },
    session: (id: number, signal?: AbortSignal) => api.get<TutorSnapshot>(`/tutor-sessions/${validId(id)}`, signal),
    async recheckType(id: number, signal?: AbortSignal) {
      const path = `/tutor-sessions/${validId(id)}`;
      const fresh = await api.get<TutorSnapshot>(path, signal);
      if (!fresh.is_current || fresh.learning_context || fresh.attempt_mode !== 'practice')
        throw new Error('현재 원본 문제에서만 유형을 다시 확인할 수 있어요.');
      if (signal?.aborted) throw new Error('요청이 취소되었어요.');
      await api.post(`/submissions/${validId(fresh.submission_id)}/type-match`, {
        expected_version_number: fresh.input_version_number,
      }, signal);
      return api.get<TutorSnapshot>(path, signal);
    },
    async reveal(id: number, pending: TutorTurn | null, prepared: (value: TutorTurn) => void, signal?: AbortSignal) {
      const fresh = await api.get<TutorSnapshot>(`/tutor-sessions/${validId(id)}`, signal);
      if (storedSolution(fresh)) return fresh;
      if (!fresh.is_current || fresh.can_submit === false) throw new Error('이전 버전의 문제에는 새 풀이를 요청할 수 없어요. 저장된 풀이 기록만 확인할 수 있어요.');
      if (signal?.aborted) throw new Error('요청이 취소되었어요.');
      const request = reviewAnswerTurn(fresh, pending, newId);
      prepared(request);
      return api.post<TutorSnapshot>(`/tutor-sessions/${id}/turns`, request, signal);
    },
  };
}
