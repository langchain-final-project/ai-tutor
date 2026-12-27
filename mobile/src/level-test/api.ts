import { api } from '../api';
import { ApiError, ConnectionError } from '../api/client';

export type LevelScore = { correct: number; incorrect: number; unanswered: number; pending: number; total: number };
export type LevelRemediation = {
  assessment_id: string;
  types?: {code: string; name: string; level: number; streak: number; completed: boolean; answered: number; unavailable?: boolean}[];
  phase: string;
  answered: number;
  concepts: {
    concept_id: string;
    title: string;
    status: 'needs_practice' | 'practiced' | 'unavailable';
    answered: number;
    completed_type_count: number;
    type_codes: string[];
  }[];
};
export type LevelSummary = {
  id: string;
  number: number;
  state: 'in_progress' | 'submitted';
  unit_id: string;
  scope_label: string;
  answered_count: number;
  created_at: string;
  submitted_at: string | null;
  score: LevelScore | null;
  remediation?: LevelRemediation | null;
};
export type LevelConcept = { concept_id: string; title: string; definition: string; rules: string[] };
export type LevelItem = {
  id: string;
  question_text: string;
  image_url?: string | null;
  answer: string;
  version: number;
  type_name?: string | null;
  judgement?: 'correct' | 'incorrect' | 'unanswered' | 'pending';
  expected_answer?: string;
  solution_steps?: string[];
  concepts?: LevelConcept[];
  reason?: string;
};
export type LevelRound = LevelSummary & { items: LevelItem[] };
export type LevelOverview = {
  scope_options: { id: string; label: string; grade: number; semester: number; available: boolean }[];
  current_unit_id: string | null;
  active_round: LevelSummary | null;
  results: LevelSummary[];
};
type AnswerChange = { item_id: string; answer: string; expected_version: number };

const roundPath = (id: string) => `/level-tests/${encodeURIComponent(id)}`;
export const levelApi = {
  overview: (signal?: AbortSignal) => api.get<LevelOverview>('/level-tests', signal),
  get: (id: string, signal?: AbortSignal) => api.get<LevelRound>(roundPath(id), signal),
  start: (unit_id: string, request_id: string) => api.post<LevelRound>('/level-tests', { unit_id, request_id }),
  save: (id: string, change: AnswerChange) => api.patch<LevelRound>(`${roundPath(id)}/answers`, change),
  submit: (id: string, request_id: string, answers: AnswerChange[]) =>
    api.post<LevelRound>(`${roundPath(id)}/submit`, { request_id, answers }),
  next: (id: string, request_id: string) => api.post<LevelRound>(`${roundPath(id)}/next`, { request_id }),
  image: (path: string, signal?: AbortSignal) => api.photo(path, signal),
};

export function levelError(error: unknown) {
  if (error instanceof ApiError && typeof error.detail === 'string' && /[가-힣]/.test(error.detail)) return error.detail;
  if (error instanceof ApiError && error.status === 404) return '이 레벨테스트 기록을 찾을 수 없어요.';
  if (error instanceof ConnectionError) return error.message;
  return '레벨테스트를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.';
}
