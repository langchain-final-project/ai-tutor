import type { Step } from "./api/solutionFlow";
import type { TutorResponse, TutorStepFeedback, TutorVerification } from "./api/tutorSession";

export type StepFeedback = { tone: "correct" | "first-error" | "ai-correct" | "ai-incorrect" | "review" | "uncertain" | "unreviewed"; label: string };

// 모델의 줄별 의견과 풀이 증명·학습 인정 구분
// 편집기와 일치하는 제출본의 검토 결과만 사용
export function currentAiReview(verification: TutorVerification | null, response?: TutorResponse) {
  const review = response?.visual_review;
  if (!verification || verification.steps?.length || verification.action !== "unsupported" ||
      response?.action === "ask_confirmation" || review?.verified !== false ||
      !Array.isArray(review.steps) || !review.steps.length) return undefined;
  return review;
}

const tones: Record<TutorStepFeedback["status"], StepFeedback["tone"]> = {
  correct: "correct", first_error: "first-error", review: "review", uncertain: "uncertain", unreviewed: "unreviewed",
  ai_correct: "ai-correct", ai_incorrect: "ai-incorrect",
};

export function visibleStep(step: Step) {
  return step.state !== "deleted" && !step.id.startsWith("ink-image-") && (!!step.text.trim() || step.state === "uncertain");
}

// 단계 의존성과 상충 근거는 서버 판정에 따르고 불명확한 줄은 이전 판정으로 보완 금지
function policyFeedback(steps: Step[], rows: TutorStepFeedback[]) {
  const feedback = new Map<string, StepFeedback>();
  const byId = new Map<string, TutorStepFeedback | null>();
  for (const row of rows) {
    if (row?.step_id) byId.set(row.step_id, byId.has(row.step_id) ? null : row);
  }
  for (const step of steps.filter(visibleStep)) {
    const row = byId.get(step.id);
    if (row && Object.hasOwn(tones, row.status) && typeof row.label === "string" && row.label.trim()) {
      feedback.set(step.id, { tone: tones[row.status], label: row.label });
    } else {
      feedback.set(step.id, { tone: "unreviewed", label: "검토 전" });
    }
  }
  return feedback;
}

// 이전 AI 의견은 검증 근거에서 제외하고 등식 검산 결과는 해당 계산에만 적용
function legacyReviewFeedback(steps: Step[], review: NonNullable<TutorResponse["visual_review"]>, checks: TutorResponse["numeric_checks"]) {
  const feedback = new Map<string, StepFeedback>();
  const rows = new Map(review.steps.map(row => [row.step_id, row]));
  const numeric = new Map<string, "correct" | "incorrect" | "ocr">();
  for (const check of checks ?? []) {
    if (check.verified !== true || check.scope !== "numeric_equality_only" || !check.step_id) continue;
    const previous = numeric.get(check.step_id);
    if (check.ignored_as_ocr_mismatch || check.input_source === "ocr_transcription") numeric.set(check.step_id, "ocr");
    else if (!previous || previous === "correct") numeric.set(check.step_id, check.judgement);
  }
  for (const step of steps.filter(visibleStep)) {
    const row = rows.get(step.id);
    const calculation = numeric.get(step.id);
    let value: StepFeedback;
    if (step.state === "uncertain" || row?.role === "ocr_candidate" || calculation === "ocr") {
      value = { tone: "uncertain", label: "인식 내용 확인 필요" };
    } else if (row?.superseded_by_step_id || row?.role === "question") {
      value = { tone: "unreviewed", label: row.superseded_by_step_id ? "수정 전 기록" : "질문" };
    } else if (calculation) {
      value = { tone: "review", label: calculation === "incorrect" ? "계산 결과 확인 필요" : "계산식만 확인했어요" };
    } else {
      value = { tone: !row || row.judgement === "undetermined" ? "uncertain" : "review", label: "확인 필요" };
    }
    feedback.set(step.id, value);
  }
  return feedback;
}

// 전체 풀이 판정이 없어도 수정되지 않은 연습 제출본의 단계별 피드백 표시 가능
export function tutorStepFeedback(steps: Step[], verification: TutorVerification | null, response?: TutorResponse): Map<string, StepFeedback> {
  if (response?.step_feedback !== undefined) {
    return policyFeedback(steps, Array.isArray(response.step_feedback) ? response.step_feedback : []);
  }
  const review = currentAiReview(verification, response);
  if (review) return legacyReviewFeedback(steps, review, response?.numeric_checks);
  // 이전 기록은 검증 근거가 끊기기 전까지의 연속된 단계만 사용
  const feedback = new Map<string, StepFeedback>();
  const rows = new Map(verification?.steps?.map(row => [row.step_id, row]) ?? []);
  let blocked = false;
  for (const step of steps.filter(visibleStep)) {
    const row = rows.get(step.id);
    let value: StepFeedback;
    if (!verification) {
      value = { tone: "unreviewed", label: "검토 전" };
    } else if (step.state === "uncertain" || step.id === verification.earliest_unresolved_step_id || row?.judgement === "undetermined") {
      value = { tone: "uncertain", label: "인식·판정 확인 필요" };
      blocked = true;
    } else if (!row || row.skipped) {
      value = { tone: "unreviewed", label: "검토 전" };
      if (!row) blocked = true;
    } else if (step.id === verification.first_error_step_id && row.judgement === "incorrect" && !blocked) {
      value = { tone: "first-error", label: "처음 틀린 줄" };
      blocked = true;
    } else if (blocked) {
      value = { tone: "review", label: "앞줄 수정·확인 후 재검토" };
    } else if (row.judgement === "correct") {
      value = { tone: "correct", label: "여기까지 맞음" };
    } else {
      value = { tone: "review", label: "확인 필요" };
      blocked = true;
    }
    feedback.set(step.id, value);
  }
  return feedback;
}

// 수정되지 않은 첫 단계부터 서버가 검증한 연속 구간만 이력에 표시
// 이력 표시 결과는 완료·힌트·학습 인정 판단에서 제외
export function previousVerifiedPrefix(previous: Step[], current: Step[], response: TutorResponse, limit: number) {
  const history = tutorStepFeedback(previous, response.verification ?? null, response);
  const result = new Map<string, StepFeedback>();
  for (const step of current.slice(0, limit)) {
    if (!visibleStep(step)) continue;
    const checked = response.verification?.steps?.find(row => row.step_id === step.id);
    if (step.state !== "active" || checked?.judgement !== "correct" || checked.skipped ||
        history.get(step.id)?.tone !== "correct") break;
    result.set(step.id, {tone: "correct", label: "이전 검토에서 확인한 줄"});
  }
  return result;
}
