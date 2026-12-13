import type { Step } from "../api/solutionFlow";
import type { StepFeedback } from "../tutor-step-feedback";
import { TutorText } from "./TutorText";

type Props = {
  lines: { step: Step; index: number }[];
  feedback: ReadonlyMap<string, StepFeedback>;
  handwriting: boolean;
  onConfirmText?: () => void;
};

export function TutorStepReview({ lines, feedback, handwriting, onConfirmText }: Props) {
  const rows = lines.map(({ step, index }) => ({ step, index, result: feedback.get(step.id) }));
  const firstError = rows.find(row => row.result?.tone === "first-error");
  const needsReview = rows.some(row => row.result?.tone === "review" || row.result?.tone === "uncertain");
  return <section className="tutor-step-review" aria-label="줄별 풀이 검토" aria-live="polite">
    <h4>줄별 풀이 확인</h4>
    {firstError
      ? <p className="q-caption">{firstError.index + 1}번 줄부터 고친 뒤 다시 확인해 주세요.</p>
      : needsReview && <p className="q-caption">노란 줄은 아직 맞고 틀림을 확정할 수 없어요.</p>}
    {handwriting && <ol className="tutor-reviewed-lines">{rows.map(({ step, index, result }) =>
      <li key={step.id} className={`tutor-reviewed-line is-${result?.tone ?? "unreviewed"}`}>
        <span className="tutor-review-number">{index + 1}번 줄</span>
        <div className="tutor-review-expression"><TutorText text={step.text} /></div>
        <strong className="tutor-review-label">{result?.label ?? "검토 전"}</strong>
      </li>)}</ol>}
    {handwriting && onConfirmText && rows.length > 0 && rows.every(({step}) => step.state === "active") &&
      <button className="q-button is-outline" type="button" onClick={onConfirmText}>
        인식한 글자가 맞아요 · 다시 검증
      </button>}
  </section>;
}
