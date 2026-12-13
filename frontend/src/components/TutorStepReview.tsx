import type { Step } from "../api/solutionFlow";
import type { StepFeedback } from "../tutor-step-feedback";
import { TutorText } from "./TutorText";

type Props = {
  lines: { step: Step; index: number }[];
  feedback: ReadonlyMap<string, StepFeedback>;
  handwriting: boolean;
  onConfirmText?: () => void;
};

export function TutorStepMark({ result, id }: { result?: StepFeedback; id?: string }) {
  const correct = result?.tone === "correct" || result?.tone === "ai-correct";
  const incorrect = result?.tone === "first-error" || result?.tone === "ai-incorrect";
  const pending = result?.tone === "review" || result?.tone === "uncertain";
  return <span id={id} className="tutor-review-mark" role="img"
    aria-label={correct ? "맞음" : incorrect ? "틀림" : pending ? "확인 필요" : "검토 전"}>
    {correct ? "O" : incorrect ? "X" : pending ? "?" : "–"}
  </span>;
}

export function TutorStepReview({ lines, feedback, handwriting, onConfirmText }: Props) {
  const rows = lines.map(({ step, index }) => ({ step, index, result: feedback.get(step.id) }));
  return <section className="tutor-step-review" aria-label="줄별 풀이 검토" aria-live="polite">
    <h4>줄별 풀이 확인</h4>
    {handwriting && <ol className="tutor-reviewed-lines">{rows.map(({ step, index, result }) =>
      <li key={step.id} className={`tutor-reviewed-line is-${result?.tone ?? "unreviewed"}`}>
        <span className="tutor-review-number">{index + 1}번 줄</span>
        <div className="tutor-review-expression"><TutorText text={step.text} inline /></div>
        <TutorStepMark result={result} />
      </li>)}</ol>}
    {handwriting && onConfirmText && rows.length > 0 && rows.every(({step}) => step.state === "active") &&
      <button className="q-button is-outline" type="button" onClick={onConfirmText}>
        인식한 글자가 맞아요 · 다시 검증
      </button>}
  </section>;
}
