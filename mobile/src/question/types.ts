export type Step = { id: string; text: string; state: "active" | "deleted" | "uncertain" };
export type TutorIntent = "hint" | "submit" | "more_help" | "answer";
export type TutorTurn = {
  request_id: string;
  expected_revision: number;
  intent: TutorIntent;
  student_text: string;
  steps: Step[];
  notebook_ref?: string;
  notebook_reset?: boolean;
  work_input_mode?: 'keyboard' | 'handwriting';
  schedule_review?: boolean;
};
export type TutorWorkPhoto = {
  lines: Pick<Step, "text" | "state">[];
  recognition_seconds: number;
  session_revision?: number;
};
export type TutorState = {
  last_notebook?: { request_id: string };
  attempts?: number;
  help_level?: number;
  hint_count?: number;
  answer_revealed?: boolean;
  assisted?: boolean;
  solved?: boolean;
  independent_verified?: boolean;
  needs_independent_check?: boolean;
  learning_status?: string;
  visual_tutoring?: { status: 'in_progress' | 'completed'; input_key?: string; work_fingerprint?: string; source?: 'ai_review'; verified?: false; outcome?: 'completed_with_help' | 'completed_without_recorded_help' };
  session_end?: { reason: 'student'; ended_at: string; request_id: string; work_reviewed: false };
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
  crosscheck?: { status: 'pending' | 'agreed' | 'corrected' | 'conflict' | 'unmapped' | 'uncertain' | 'catalog_unavailable' };
  scope?: { grade?: number | null; semester?: number | null; unit_code?: string; unit_name?: string };
  selected_type?: { source_topic_name: string; source_topic_code: string } | null;
  candidates?: { source_topic_name: string; source_topic_code: string }[];
  reasons?: string[];
  status?: string;
  method?: string;
};
export type TutorTypeOption = {
  grade: number; semester: number;
  unit_code: string; unit_name: string; source_topic_code: string; source_topic_name: string;
};
export const feedbackStatuses = ['correct', 'first_error', 'ai_correct', 'ai_incorrect', 'review', 'uncertain', 'unreviewed'] as const;
export type StepFeedback = {
  step_id: string;
  status: typeof feedbackStatuses[number];
  label: string;
};
export type TutorResponse = {
  visual_tutoring?: TutorState['visual_tutoring'];
  tool_supported?: boolean;
  step_feedback?: StepFeedback[];
  numeric_checks?: { step_id: string | null; judgement: 'correct' | 'incorrect'; scope: 'numeric_equality_only';
    verified: true; ignored_as_ocr_mismatch?: boolean; input_source?: 'ocr_transcription' }[];
  visual_review?: {
    verified: false;
    completion?: string; current_first_error_step_id?: string | null;
    item_reviews?: { item_id: string; label: string; judgement: 'correct' | 'incorrect' | 'not_answered' | 'undetermined';
      complete: boolean; step_ids: string[]; reason?: string }[];
    steps: { step_id: string; judgement: string; role?: string; reason?: string; superseded_by_step_id?: string | null }[];
  };
  action: string;
  reason: string;
  policy_version: string;
  message: string;
  guidance?: { kind: "hint" | "notice" | null; next_hint_intent: "hint" | "more_help" | null };
  verification: TutorVerification | null;
  model: string | null;
  usage: Record<string, unknown>;
  output_verification?: { scope: string; status: string; prose_verified: false };
  output_guard?: string;
};
export type TutorEvent = {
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
  status: "single_equation" | "linear_expression" | "integer_arithmetic" | "rational_arithmetic" | "word_problem" | "blank_equation" | "corrected_calculation" | "expression_recovery" | "linear_equation_transform" | "linear_inequality" | "linear_graph" | "substitution" | "rational_order" | "selection_required" | "open_problem";
  work_instruction?: string;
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
  tutoring_status?: { status: 'in_progress' | 'completed'; reason: 'student' | 'solved' | null };
  alternative_practice?: boolean;
  id: number;
  submission_id: number;
  input_version_number: number;
  subject: string;
  attempt_mode?: "practice" | "independent" | "review";
  learning_context?: Record<string, unknown> | null;
  updated_at?: string;
  source_text: string;
  target_input_text?: string;
  target_text: string;
  input_kind: "photo" | "text";
  type_match?: TypeMatch | null;
  condition_extraction?: Record<string, unknown> | null;
  revision: number;
  is_current: boolean;
  can_submit?: boolean;
  target_selection?: TutorTargetSelection;
  created_at: string;
  state: TutorState;
  events: TutorEvent[];
  pending_request?: {
    request_id: string; status: string; error?: string | null;
    expected_revision?: number; intent?: TutorIntent; student_text?: string;
    steps?: Step[]; lease_expires_at?: number;
    notebook?: {id: string; sha256: string; data_url: string; has_diagram: boolean}[];
    notebook_ref?: string; notebook_reset?: boolean;
    work_input_mode?: 'keyboard' | 'handwriting'; schedule_review?: boolean;
  } | null;
};

export type LearningAvailability = { available: boolean; reason: string; remediation_suggestion?: string;
  bank_recommendations?: { items: {question_id: string}[] };
};

export type BankPracticeOpening = { submission_id: number; session_id?: number; review_required?: boolean };

export type LearningPath = {
  policy_version?: string;
  review_goal?: { round: number; title: string; description: string } | null;
  id: number;
  revision: number;
  source_session_id: number;
  type: { code: string; name: string };
  phase: string;
  status: string;
  next_action: { alternative_practice?: boolean; label: string; reason: string; available: boolean; available_at?: string | null };
  active_session_id: number | null;
  review_due_at?: string | null;
  review_count?: number;
  created_at?: string;
  updated_at?: string;
  mobile_review?: {
    status: 'learning' | 'awaiting_learning_finish' | 'review_due' | 'review_active' | 'awaiting_review_finish' | 'completed';
    review_count: number; max_reviews: number; due_at: string | null;
    pending_session_id: number | null; last_completed_session_id: number | null;
    completed_at: string | null; policy_version: string;
  } | null;
  history: {
    session_id: number;
    mode: string;
    status: string;
    created_at?: string;
    completed_at?: string | null;
    question_text: string;
    outcome: { code: string; assisted?: boolean; independent_verified?: boolean; verified_complete?: boolean };
    is_new_question?: boolean;
    selection_reason?: string;
  }[];
  remediation: {
    title: string;
    text: string;
    concept_cards: { concept_id: string; title: string; definition: string; rules?: string[] }[];
  } | null;
  mastery_claim: false;
};
