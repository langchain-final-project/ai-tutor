import type { Step } from "./api/solutionFlow";
import type { TutorVerification } from "./api/tutorSession";

export type StepFeedback = { tone: "correct" | "first-error" | "review" | "uncertain" | "unreviewed"; label: string };

// A later correct answer does not repair earlier active errors. Missing/unreadable
// evidence also prevents a later row from being shown as a verified green prefix.
export function tutorStepFeedback(steps: Step[], verification: TutorVerification | null): Map<string, StepFeedback> {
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
