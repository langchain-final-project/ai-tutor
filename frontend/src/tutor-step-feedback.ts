import type { Step } from "./api/solutionFlow";
import type { TutorResponse, TutorVerification } from "./api/tutorSession";

export type StepFeedback = { tone: "correct" | "first-error" | "review" | "uncertain" | "unreviewed"; label: string };

// A later correct answer does not repair earlier active errors. Missing/unreadable
// evidence also prevents a later row from being shown as a verified green prefix.
export function tutorStepFeedback(steps: Step[], verification: TutorVerification | null, aiReview?: TutorResponse['visual_review'] | null): Map<string, StepFeedback> {
  const feedback = new Map<string, StepFeedback>();
  const rows = new Map(verification?.steps?.map(row => [row.step_id, row]) ?? []);
  const aiRows = new Map(aiReview?.steps.map(row => [row.step_id, row]) ?? []);
  const firstError = aiReview ? aiReview.current_first_error_step_id === undefined
    ? aiReview.first_error_step_id : aiReview.current_first_error_step_id : verification?.first_error_step_id;
  let blocked = false;
  for (const step of steps) {
    if (step.state === "deleted" || !step.text.trim() && step.state !== "uncertain") continue;
    const ai = aiRows.get(step.id);
    const row = aiReview ? ai : rows.get(step.id);
    let value: StepFeedback;
    if (ai?.superseded_by_step_id && aiRows.get(ai.superseded_by_step_id)?.judgement === 'correct') {
      value = { tone: 'correct', label: '뒤에서 수정한 이전 풀이' };
    } else if (ai?.role === 'question') {
      value = { tone: 'unreviewed', label: '질문' };
    } else if (ai?.role === 'ocr_candidate') {
      value = { tone: 'unreviewed', label: '전사 차이 · 원본 필기로 검토' };
    } else if (!verification && !aiReview) {
      value = { tone: "unreviewed", label: "검토 전" };
    } else if ((step.state === "uncertain" && ai?.judgement !== 'correct') || !aiReview && step.id === verification?.earliest_unresolved_step_id || row?.judgement === "undetermined") {
      value = { tone: "uncertain", label: "인식·판정 확인 필요" };
      blocked = true;
    } else if (!row || 'skipped' in row && row.skipped) {
      value = { tone: "unreviewed", label: "확인된 판정 없음" };
      if (!row) blocked = true;
    } else if ((step.id === firstError || aiReview && row.judgement === 'incorrect') && !blocked) {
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
  // Different tasks inside one exercise do not form one calculation chain.
  // Keep the usual dependency rule inside each task; shared lines retain it.
  if (aiReview?.item_reviews?.length) {
    const membership = new Map<string, number>();
    for (const item of aiReview.item_reviews) for (const id of new Set(item.step_ids))
      membership.set(id, (membership.get(id) ?? 0) + 1);
    for (const item of aiReview.item_reviews) {
      const ids = new Set(item.step_ids);
      const scoped = tutorStepFeedback(steps.filter(step => ids.has(step.id)), null, {...aiReview, item_reviews: undefined});
      for (const [id, value] of scoped) {
        if (membership.get(id) !== 1) continue;
        feedback.set(id, item.judgement === 'undetermined' || item.judgement === 'incorrect' && value.tone === 'correct'
          ? {tone: 'uncertain', label: '이 물음의 풀이 확인 필요'} : value);
      }
    }
  }
  return feedback;
}
