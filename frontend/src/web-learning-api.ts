import { tutorApi, type TutorSnapshot, type TutorTurn } from './api/tutorSession';
import { storedSolution } from './web-learning-model';
import { reviewAnswerTurn } from './learning-review';
import { refreshTypeMatch } from './api/problemOcr';
type Transport = Pick<typeof tutorApi,'get'|'turn'>;
const validId = (id: number) => {
  if (!Number.isSafeInteger(id) || id < 1) throw new Error('학습 기록을 다시 선택해 주세요.');
  return id;
};
export function createLearningApi(api: Transport = tutorApi, newId = () => crypto.randomUUID(), reviewType = refreshTypeMatch) {
  return {
    session: (id: number, signal?: AbortSignal) => api.get(validId(id), signal),
    async recheckType(id: number, signal?: AbortSignal): Promise<TutorSnapshot> {
      const fresh = await api.get(validId(id), signal);
      if (!fresh.is_current || fresh.learning_context || fresh.attempt_mode !== 'practice')
        throw new Error('현재 원본 문제에서만 유형을 다시 확인할 수 있어요.');
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      await reviewType(fresh.submission_id, fresh.input_version_number, signal ?? new AbortController().signal);
      return api.get(id, signal);
    },
    async reveal(id: number, pending: TutorTurn | null, prepared: (turn: TutorTurn) => void, signal?: AbortSignal): Promise<TutorSnapshot> {
      const fresh = await api.get(validId(id), signal);
      if (storedSolution(fresh)) return fresh;
      if (!fresh.is_current || fresh.can_submit === false) throw new Error('이전 버전의 문제는 저장된 정답·풀이만 볼 수 있어요.');
      const body = reviewAnswerTurn(fresh, pending, newId);
      if (signal?.aborted) throw new DOMException('Aborted','AbortError');
      prepared(body);
      return api.turn(id, body, signal);
    },
  };
}
export const learningApi = createLearningApi();
export function learningAnswerKey(userId: string, id: number) { return `didgo.learning.answer.v1:${userId}:${validId(id)}`; }
export function readLearningAnswer(storage: Pick<Storage,'getItem'>, userId: string, id: number): TutorTurn | null {
  try {
    const value = JSON.parse(storage.getItem(learningAnswerKey(userId,id)) ?? 'null');
    if (!value || value.intent !== 'answer' || typeof value.request_id !== 'string' || !value.request_id
      || !Number.isSafeInteger(value.expected_revision) || value.expected_revision < 0 || typeof value.student_text !== 'string'
      || !Array.isArray(value.steps) || value.steps.length > 100
      || !value.steps.every((s: Record<string,unknown>) => s && typeof s.id === 'string' && typeof s.text === 'string' && ['active','deleted','uncertain'].includes(String(s.state)))) return null;
    return value;
  } catch { return null; }
}
