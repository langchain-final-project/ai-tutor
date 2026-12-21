import { ApiError, send } from "../auth";
import type { TutorDrawing } from "../tutor-drawing";
import type { Step } from "./solutionFlow";
import type { ConditionExtraction } from "../types/problemCondition";

export type TutorIntent = "hint" | "submit" | "more_help" | "answer";
export type ReviewGoal = { focus: string; title: string; description: string; round: number; mastery_claim: false };
export type NotebookPage = { id: string; sha256: string; data_url: string; has_diagram: boolean };
export type NotebookSummary = { request_id: string; pages: { id: string; sha256: string; has_diagram: boolean; image_url?: string }[] };
// 요청 ID로 같은 전송을 식별하고 대화 버전으로 다른 기기의 변경 감지
export type TutorTurn = {
  request_id: string;
  expected_revision: number;
  intent: TutorIntent;
  student_text: string;
  steps: Step[];
  notebook?: NotebookPage[];
  notebook_ref?: string;
  notebook_reset?: boolean;
  work_input_mode?: "handwriting" | "keyboard";
  schedule_review?: boolean;
};
export type TutorWorkPhoto = {
  lines: Pick<Step, "text" | "state">[];
  recognition_seconds: number;
  image_sha256?: string;
  session_revision?: number;
};
export type TutorState = {
  review_enabled?: boolean;
  help_summary?: { type_code?: string; counts: Record<string, number>; hint_count: number; outcome: string; solved_after_help: boolean; answer_revealed: boolean };
  review_plan?: { policy_version?: string; path_id?: number; status: string; due_at?: string | null; goal?: ReviewGoal | null; reason?: string };
  session_end?: { reason: "student"; ended_at: string; request_id: string; work_reviewed: false; work_input_mode?: "handwriting" | "keyboard" };
  last_steps?: Step[];
  last_student_text?: string;
  attempts?: number;
  help_level?: number;
  hint_count?: number;
  answer_revealed?: boolean;
  assisted?: boolean;
  solved?: boolean;
  independent_verified?: boolean;
  needs_independent_check?: boolean;
  learning_status?: string;
  last_notebook?: NotebookSummary;
  visual_tutoring?: { status: "in_progress" | "completed"; input_key: string; work_fingerprint: string;
    source: "ai_review"; verified: false;
    outcome?: "completed_with_help" | "completed_without_recorded_help"; hints_delivered?: number };
};
export type TutorVerification = {
  judgement: "correct" | "incorrect" | "undetermined";
  action: string;
  completion: string;
  reason_code?: string;
  first_error_step_id?: string | null;
  earliest_unresolved_step_id?: string | null;
  steps?: { step_id: string; judgement: string; skipped?: boolean; reason_code?: string; reason?: string }[];
};
export type TypeMatch = {
  scope?: {grade?: number | null; semester?: number | null; unit_code?: string; unit_name?: string} | null;
  selected_type?: { source_topic_name: string; source_topic_code: string } | null;
  candidates?: { source_topic_name: string; source_topic_code: string }[];
  reasons?: string[];
  status?: string;
  method?: string;
  crosscheck?: {
    policy_version: string;
    status: "pending" | "agreed" | "corrected" | "conflict" | "unmapped" | "uncertain" | "catalog_unavailable";
    verified: false;
    observation?: { concept_name: string; task: string; representation?: string };
  };
};
export type TutorTypeOption = {
  grade: number; semester: number;
  unit_code: string; unit_name: string; source_topic_code: string; source_topic_name: string;
};
export type TutorStepFeedback = {
  step_id: string;
  status: "correct" | "first_error" | "ai_correct" | "ai_incorrect" | "review" | "uncertain" | "unreviewed";
  label: string;
};
export type TutorResponse = {
  review_mode?: 'text' | 'visual';
  action: string;
  reason: string;
  policy_version: string;
  message: string;
  guidance?: { kind: "hint" | "notice" | null; next_hint_intent: "hint" | "more_help" | null };
  verification: TutorVerification | null;
  text_verification?: TutorVerification & { scope: "confirmed_text_only" | "ocr_transcription_only" };
  tool_supported?: boolean;
  step_feedback?: TutorStepFeedback[];
  model: string | null;
  usage: Record<string, unknown>;
  output_verification?: { scope: string; status: string; prose_verified: false };
  output_guard?: string;
  visual_tutoring?: TutorState["visual_tutoring"];
  visual_answer_review?: { step_id: string; judgement: "correct" | "incorrect" | "undetermined"; verified: false };
  visual_diagnosis?: {
    verified: false;
    error_kind: "none" | "visual_reading" | "calculation" | "concept_application" | "insufficient_evidence" | "answer_format";
    step_id: string | null;
    concept_name: string | null;
    reason: string;
    student_interpretation: string | null;
    conditions: { id: string; statement: string; source: "text" | "image"; image_id: string | null;
      evidence: string; bbox: number[] | null; uncertain: boolean; status: "model_read" | "uncertain" }[];
  };
  visual_understanding?: { name: string; status: "needs_check" | "recheck_needed" | "provisional_progress";
    observation_count: number; check_count: number; verified: false }[];
  visual_check?: { judgement: "correct" | "incorrect" | "undetermined"; verified: false };
  visual_learning_support?: { id: string; kind: "formula_recall"; name: string; source: "student_report";
    verified: false; status: "help_received" | "applied_with_help"; support_received: boolean;
    independent_recall: "not_checked"; application_source: "ai_review" | null }[];
  numeric_checks?: { step_id: string | null; judgement: "correct" | "incorrect";
    scope: "numeric_equality_only"; verified: true; ignored_as_ocr_mismatch?: boolean; input_source?: "ocr_transcription" }[];
  visual_review?: {
    schema_version: "visual-work-review-v1";
    verified: false;
    judgement: "correct" | "incorrect" | "undetermined";
    completion: "complete" | "incomplete" | "unknown" | "no_work";
    current_goal_id: string | null;
    next_goal_id: string | null;
    first_error_step_id: string | null;
    current_judgement?: "correct" | "incorrect" | "undetermined";
    current_completion?: string;
    current_first_error_step_id?: string | null;
    item_reviews?: { item_id: string; label: string; judgement: 'correct' | 'incorrect' | 'not_answered' | 'undetermined';
      complete: boolean; step_ids: string[]; reason: string }[];
    steps: { step_id: string; judgement: string; reason: string; image_ids: string[]; condition_ids?: string[];
      role?: "work" | "question" | "final_answer" | "ocr_candidate"; superseded_by_step_id?: string | null }[];
  };
};
export type TutorEvent = {
  work_input_mode?: 'handwriting' | 'keyboard';
  id: number;
  request_id: string;
  intent: TutorIntent;
  student_text: string;
  steps: Step[];
  response: TutorResponse;
  state_after: TutorState;
  created_at: string;
};
export type TutorTargetChoice = { id: string; label: string; display_text: string; target_text: string };
export type TutorTargetSelection = {
  status: "single_equation" | "linear_expression" | "integer_arithmetic" | "rational_arithmetic" | "word_problem" | "blank_equation" | "corrected_calculation" | "expression_recovery" | "linear_equation_transform" | "linear_inequality" | "linear_graph" | "substitution" | "rational_order" | "frequency_percentage" | "number_theory" | "structured_reasoning" | "selection_required" | "open_problem";
  work_instruction?: string;
  supports_final_answer?: boolean;
  question_items?: { id: string; label: string; question_text: string }[];
  drawing?: TutorDrawing;
  word_type_code?: string;
  order_type_code?: string;
  normalized_text: string | null;
  choices: TutorTargetChoice[];
  message: string;
};
export type TutorTargetPreview = TutorTargetSelection & {
  submission_id: number;
  input_version_number: number;
  saved_sessions?: { id: number; target_text: string; target_choice_id?: string | null }[];
};
export type TutorSnapshot = {
  step_sources?: boolean;
  alternative_practice?: boolean;
  id: number;
  submission_id: number;
  input_version_number: number;
  subject: string;
  attempt_mode?: "practice" | "independent" | "review";
  learning_context?: Record<string, unknown> | null;
  review_goal?: ReviewGoal | null;
  source_text: string;
  target_text: string;
  input_kind: "photo" | "text";
  geometry_image?: { subquestion: number | null };
  problem_visuals?: { id: string; kind: "figure" | "graph" | "table" | "source" }[];
  type_match?: TypeMatch | null;
  condition_extraction?: ConditionExtraction | null;
  revision: number;
  is_current: boolean;
  can_submit?: boolean;
  target_selection?: TutorTargetSelection;
  created_at: string;
  tutoring_status?: { status: "in_progress" | "completed"; reason: "student" | "solved" | null; ended_at: string | null };
  state: TutorState;
  events: TutorEvent[];
  pending_request?: {
    request_id: string; status: string; error?: string | null;
    expected_revision?: number; intent?: TutorIntent; student_text?: string;
    steps?: Step[]; lease_expires_at?: number;
    notebook?: NotebookPage[]; notebook_ref?: string; notebook_reset?: boolean; work_input_mode?: "handwriting" | "keyboard";
    schedule_review?: boolean;
  } | null;
};

async function request<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal?.aborted) abort();
  signal?.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(abort, body ? 150_000 : 30_000);
  try {
    const response = await send(path, {
      signal: controller.signal, credentials: "same-origin",
      ...(body !== undefined && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, payload?.detail);
    if (payload === null) throw new Error("튜터 응답을 읽을 수 없어요. 저장된 기록을 확인해 주세요.");
    return payload as T;
  } catch (error) {
    if (controller.signal.aborted && !signal?.aborted) throw new ApiError(504, "요청 시간이 초과됐어요.");
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}

export const tutorApi = {
  async list(signal?: AbortSignal): Promise<TutorSnapshot[]> {
    const value = await request<TutorSnapshot[] | { sessions: TutorSnapshot[] }>("/tutor-sessions", signal);
    return Array.isArray(value) ? value : value.sessions;
  },
  get: (id: number, signal?: AbortSignal) => request<TutorSnapshot>(`/tutor-sessions/${id}`, signal),
  types: (signal?: AbortSignal) => request<TutorTypeOption[]>("/tutor-types", signal),
  targets: (submissionId: number, signal?: AbortSignal) => request<TutorTargetPreview>(`/submissions/${submissionId}/tutor-targets`, signal),
  previewTargets: (submissionId: number, version: number, content: string, signal?: AbortSignal) =>
    request<TutorTargetPreview>(`/submissions/${submissionId}/tutor-targets`, signal, {
      expected_input_version_number: version, content_text: content,
    }),
  start: (submissionId: number, version: number, target: string, signal?: AbortSignal,
    options?: { type?: TutorTypeOption | null; choiceId?: string | null }) =>
    request<TutorSnapshot>(`/submissions/${submissionId}/tutor-sessions`, signal, {
      expected_input_version_number: version, target_text: target, subject: "mathematics",
      ...(options?.type && { grade: options.type.grade, semester: options.type.semester,
        unit_code: options.type.unit_code, topic_code: options.type.source_topic_code }),
      ...(options?.choiceId && { target_choice_id: options.choiceId }),
    }),
  turn: (id: number, body: TutorTurn, signal?: AbortSignal) =>
    request<TutorSnapshot>(`/tutor-sessions/${id}/turns`, signal, body),
  end: (id: number, body: Omit<TutorTurn, "intent">, signal?: AbortSignal) =>
    request<TutorSnapshot>(`/tutor-sessions/${id}/end`, signal, body),
  async voiceQuestion(id: number, audio: Blob, signal: AbortSignal): Promise<{text: string; model: string}> {
    const body = new FormData();
    const extension = audio.type.includes("mp4") ? "mp4" : audio.type.includes("ogg") ? "ogg" : "webm";
    body.append("file", audio, `question.${extension}`);
    const response = await send(`/tutor-sessions/${id}/voice-question`, {
      method: "POST", credentials: "same-origin", body, signal,
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, payload?.detail);
    if (typeof payload?.text !== "string" || !payload.text.trim()) throw new Error("질문을 알아듣지 못했어요. 다시 말해 주세요.");
    return payload;
  },
  async workPhoto(id: number, file: File, signalOrRevision?: AbortSignal | number, signalOrVisual?: AbortSignal | boolean, visualWork = false): Promise<TutorWorkPhoto> {
    const revision = typeof signalOrRevision === "number" ? signalOrRevision : undefined;
    const signal = typeof signalOrRevision === "number"
      ? (typeof signalOrVisual === "boolean" ? undefined : signalOrVisual)
      : signalOrRevision;
    if (typeof signalOrVisual === "boolean") visualWork = signalOrVisual;
    const body = new FormData();
    body.append("file", file);
    if (visualWork) body.append("visual_work", "true");
    const query = revision === undefined ? "" : `?expected_revision=${revision}`;
    const response = await send(`/tutor-sessions/${id}/work-photo${query}`, {
      method: "POST", credentials: "same-origin", body, signal,
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, payload?.detail);
    if (payload?.transcription_status === "failed") throw new Error("필기에서 글자를 읽지 못했어요. 이전 풀이는 유지됩니다. 다시 시도해 주세요.");
    if (!Array.isArray(payload?.lines) || !visualWork && !payload.lines.length) throw new Error("인식한 풀이를 읽을 수 없어요.");
    // 다른 대화 버전의 사진 인식 결과가 현재 풀이에 섞이지 않도록 검사
    if (revision !== undefined && payload.session_revision !== undefined && payload.session_revision !== revision)
      throw new ApiError(409, "풀이 상태가 바뀌었어요. 최신 상태에서 다시 읽어 주세요.");
    return payload as TutorWorkPhoto;
  },
};

export function tutorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 530) return "서버 연결이 잠시 끊겼어요. 잠시 후 저장 상태를 확인해 주세요. 계속되면 서버 주소를 확인해 주세요.";
    if (error.status === 401) return "로그인이 필요해요.";
    if (error.status === 404) return "문제나 튜터 기록을 찾을 수 없어요. 내 기록에서 다시 선택해 주세요.";
    if (error.status === 409) return "문제 또는 튜터 상태가 바뀌었어요. 작성한 내용은 유지했으니 저장된 상태를 확인해 주세요.";
    if (error.status === 422) return typeof error.detail === "string" ? error.detail : "문제와 풀이 입력을 확인해 주세요.";
    if (error.status === 503 || error.status === 504) return "튜터의 응답을 받지 못했어요. 저장 상태를 확인한 뒤 같은 요청을 다시 시도할 수 있어요.";
  }
  return "연결이 끊겼어요. 작성한 내용과 요청을 남겨 두었으니 저장 상태를 확인해 주세요.";
}
