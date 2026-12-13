import type { Step } from "./api/solutionFlow";
import type { TutorResponse, TutorVerification } from "./api/tutorSession";

export type StepFeedback = { tone: "correct" | "first-error" | "review" | "uncertain" | "unreviewed" | "ai-positive"; label: string };

// Keep the model's row-level observations separate from proof and learning credit.
// Only the submission that still matches the editor can supply this review.
export function currentAiReview(verification: TutorVerification | null, response?: TutorResponse) {
  const review = response?.visual_review;
  if (!verification || verification.steps?.length || verification.action !== "unsupported" ||
      response?.action === "ask_confirmation" || review?.verified !== false ||
      !Array.isArray(review.steps) || !review.steps.length) return undefined;
  return review;
}

function aiStepFeedback(steps: Step[], review: NonNullable<TutorResponse["visual_review"]>, checks: TutorResponse["numeric_checks"]) {
  const feedback = new Map<string, StepFeedback>();
  const rows = new Map(review.steps.map(row => [row.step_id, row]));
  const numericErrors = new Set(checks?.filter(check => check.judgement === "incorrect").map(check => check.step_id));
  const firstError = review.current_first_error_step_id === undefined ? review.first_error_step_id : review.current_first_error_step_id;
  let blocked = false;
  for (const step of steps) {
    if (step.state === "deleted" || !step.text.trim() && step.state !== "uncertain") continue;
    const row = rows.get(step.id);
    let value: StepFeedback;
    if (row?.role === "ocr_candidate") {
      value = { tone: "uncertain", label: "인식 내용 확인 필요" };
    } else if (step.state === "uncertain") {
      value = { tone: "uncertain", label: "인식 내용 확인 필요" };
      blocked = true;
    } else if (row?.superseded_by_step_id || row?.role === "question") {
      value = { tone: "unreviewed", label: row.superseded_by_step_id ? "수정 전 기록" : "질문" };
    } else if (!row || row.judgement === "undetermined") {
      value = { tone: "uncertain", label: "AI 판정 보류" };
      blocked = true;
    } else if (blocked) {
      value = { tone: "review", label: "앞줄 확인 후 재검토" };
    } else if (numericErrors.has(step.id)) {
      value = { tone: "review", label: "계산 결과 확인 필요" };
      blocked = true;
    } else if (row.judgement === "correct" && step.id !== firstError) {
      value = { tone: "ai-positive", label: "AI 검토 · 맞음" };
    } else {
      value = { tone: "review", label: "AI 검토 · 다시 확인" };
      blocked = true;
    }
    feedback.set(step.id, value);
  }
  // Independent subquestions retain their own dependency chain.
  if (review.item_reviews?.length) {
    const membership = new Map<string, number>();
    for (const item of review.item_reviews) for (const id of new Set(item.step_ids))
      membership.set(id, (membership.get(id) ?? 0) + 1);
    for (const item of review.item_reviews) {
      const ids = new Set(item.step_ids);
      const scoped = aiStepFeedback(steps.filter(step => ids.has(step.id)), {...review, item_reviews: undefined}, checks);
      for (const [id, value] of scoped) {
        if (membership.get(id) !== 1) continue;
        feedback.set(id, item.judgement === 'undetermined' || item.judgement === 'incorrect' && value.tone === 'ai-positive'
          ? {tone: 'uncertain', label: '이 물음의 풀이 확인 필요'} : value);
      }
    }
  }
  return feedback;
}

// A later correct answer does not repair earlier active errors. Missing/unreadable
// evidence also prevents a later row from being shown as a verified green prefix.
export function tutorStepFeedback(steps: Step[], verification: TutorVerification | null, response?: TutorResponse): Map<string, StepFeedback> {
  const review = currentAiReview(verification, response);
  if (review) return aiStepFeedback(steps, review, response?.numeric_checks);
  const feedback = new Map<string, StepFeedback>();
  const rows = new Map(verification?.steps?.map(row => [row.step_id, row]) ?? []);
  let blocked = false;
  for (const step of steps) {
    if (step.state === "deleted" || !step.text.trim() && step.state !== "uncertain") continue;
    const row = rows.get(step.id);
    let value: StepFeedback;
    if (!verification) {
      value = { tone: "unreviewed", label: "검토 전" };
    } else if (step.state === "uncertain" || step.id === verification.earliest_unresolved_step_id || row?.judgement === "undetermined") {
      value = { tone: "uncertain", label: "인식·판정 확인 필요" };
      blocked = true;
    } else if (!row || row.skipped) {
      value = { tone: "unreviewed", label: "확인된 판정 없음" };
      if (!row) blocked = true;
    } else if (step.id === verification.first_error_step_id && !blocked) {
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
