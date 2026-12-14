import { ApiError, send } from "./auth";

export type LevelTestScore = {
  correct: number;
  incorrect: number;
  unanswered: number;
  pending: number;
  total: number;
};

export type LevelTestRemediation = {
  assessment_id: string;
  types?: {code: string; name: string; level: number; streak: number; completed: boolean; answered: number; unavailable?: boolean}[];
  phase: "remediation" | "completed" | "unsupported";
  answered: number;
  concepts: {
    concept_id: string;
    title: string;
    status: "needs_practice" | "practiced" | "unavailable";
    type_codes: string[];
    answered: number;
    completed_type_count: number;
  }[];
};

export type LevelTestSummary = {
  id: string;
  number: number;
  state: "in_progress" | "submitted";
  unit_id: string;
  scope_label: string;
  answered_count: number;
  created_at: string;
  submitted_at: string | null;
  score: LevelTestScore | null;
  remediation?: LevelTestRemediation | null;
};

export type LevelTestJudgement = "correct" | "incorrect" | "unanswered" | "pending";

export type LevelTestItem = {
  id: string;
  question_text: string;
  image_url?: string | null;
  answer: string;
  version: number;
  type_name?: string | null;
  judgement?: LevelTestJudgement;
  expected_answer?: string;
  solution_steps?: string[];
  concepts?: { concept_id: string; title: string; definition: string; rules: string[] }[];
  reason?: string;
};

export type LevelTestRound = LevelTestSummary & { items: LevelTestItem[] };

export type LevelTestOverview = {
  scope_options: { id: string; label: string; grade: number; semester: number; available: boolean }[];
  current_unit_id: string | null;
  active_round: LevelTestSummary | null;
  results: LevelTestSummary[];
};

export type LevelTestDraft = { item_id: string; answer: string; expected_version: number };

const root = "/level-tests";
const roundPath = (id: string) => `${root}/${encodeURIComponent(id)}`;

async function request<T>(path: string, options: RequestInit = {}) {
  const response = await send(path, { cache: "no-store", ...options });
  const value = await response.json().catch(() => null);
  if (!response.ok || !value) throw new ApiError(response.status, value?.detail);
  return value as T;
}

function payload(method: "POST" | "PATCH", data: object): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}

export const levelTestApi = {
  overview: (signal?: AbortSignal) => request<LevelTestOverview>(root, { signal }),
  round: (id: string, signal?: AbortSignal) => request<LevelTestRound>(roundPath(id), { signal }),
  start: (unitId: string, requestId: string) => request<LevelTestRound>(
    root, payload("POST", { unit_id: unitId, request_id: requestId }),
  ),
  save: (id: string, answer: LevelTestDraft) => request<LevelTestRound>(
    `${roundPath(id)}/answers`, { ...payload("PATCH", answer), keepalive: true },
  ),
  submit: (id: string, requestId: string, answers: LevelTestDraft[]) => request<LevelTestRound>(
    `${roundPath(id)}/submit`, payload("POST", { request_id: requestId, answers }),
  ),
  next: (id: string, requestId: string) => request<LevelTestRound>(
    `${roundPath(id)}/next`, payload("POST", { request_id: requestId }),
  ),
};

export function levelTestMessage(error: unknown) {
  if (error instanceof ApiError && typeof error.detail === "string" && /[가-힣]/.test(error.detail)) {
    return error.detail;
  }
  if (error instanceof ApiError && error.status === 404) return "이 레벨테스트 기록을 찾을 수 없어요.";
  return "연결 상태를 확인하고 다시 시도해 주세요.";
}

export function levelTestRoundHref(id: string) {
  return `#level-test/${encodeURIComponent(id)}`;
}

export function levelTestImageHref(roundId: string, item: LevelTestItem) {
  const path = `${roundPath(roundId)}/items/${encodeURIComponent(item.id)}/image`;
  return item.image_url === path ? `/api${path}` : null;
}

export function levelTestRouteToken(value: string | undefined | null) {
  return value && /^[a-zA-Z0-9_-]{1,80}$/.test(value) ? value : undefined;
}

export function levelTestItemToken(value: string | undefined | null) {
  return value && /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,254}$/.test(value) ? value : undefined;
}

export function levelTestPracticeHref(assessmentId: string, roundId: string, conceptId: string, typeCode?: string) {
  if (!levelTestRouteToken(assessmentId) || !levelTestRouteToken(roundId) || !levelTestItemToken(typeCode ?? conceptId)) return undefined;
  const params = new URLSearchParams(typeCode ? {round: roundId, type: typeCode} : { round: roundId, concept: conceptId });
  return `#diagnostic/${assessmentId}?${params}`;
}

export function readLevelTestPractice(assessment: string | undefined, params: URLSearchParams) {
  const assessmentId = levelTestRouteToken(assessment);
  return {
    assessmentId,
    roundId: assessmentId ? levelTestRouteToken(params.get("round")) : undefined,
    typeCode: assessmentId ? levelTestItemToken(params.get("type")) : undefined,
    conceptId: assessmentId ? levelTestItemToken(params.get("concept")) : undefined,
  };
}

export function levelTestPracticeProgress(remediation: LevelTestSummary["remediation"]) {
  if (!remediation?.concepts.length) return undefined;
  const needed = remediation.concepts.filter(concept => concept.status === "needs_practice").length;
  const completed = remediation.concepts.filter(concept => concept.status === "practiced").length;
  const unavailable = remediation.concepts.length - needed - completed;
  return [needed ? `보충할 개념 ${needed}개` : "", completed ? `보충 완료 ${completed}개` : "",
    unavailable ? `문항 준비 중 ${unavailable}개` : "",
    remediation.answered > 0 ? `추천 문제 ${remediation.answered}개 연습` : ""].filter(Boolean).join(" · ");
}

export function levelTestRequestId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}
