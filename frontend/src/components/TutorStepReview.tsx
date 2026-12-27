import { lineMark } from "../tutor-session-copy";
import type { Step } from "../api/solutionFlow";
import type { StepFeedback } from "../tutor-step-feedback";
import { TutorText } from "./TutorText";

type Props = {
  lines: { step: Step; index: number }[];
  feedback: ReadonlyMap<string, StepFeedback>;
  handwriting: boolean;
  showReviewSource?: boolean;
  errorReason?: (id: string) => string | undefined;
  onConfirmText?: () => void;
};


export function TutorStepMark({ result, id }: { result?: StepFeedback; id?: string }) {
  const [label, mark] = lineMark(result?.tone);
  return <span id={id} className="tutor-review-mark" role="img" aria-label={label}>{mark}</span>;
}

const sources = { handwriting: "손글씨", photo: "사진", corrected: "직접 교정", keyboard: "직접 입력" };

export function TutorStepReview({ lines, feedback, handwriting, showReviewSource, onConfirmText, errorReason }: Props) {
  const rows = lines.map(({ step, index }) => ({ step, index, result: feedback.get(step.id) }));
  return <section className="tutor-step-review" aria-label="줄별 풀이 검토" aria-live="polite">
    <div className="q-result-heading">
      <h4>줄별 풀이 확인</h4>
      {showReviewSource && <span className="q-result-badge">AI 검토 결과</span>}
    </div>
    {handwriting && <ol className="tutor-reviewed-lines">{rows.map(({ step, index, result }) => {
      const reason = result?.tone === "first-error" ? errorReason?.(step.id) : undefined;
      const row = <>
        <span className="tutor-review-number">{index + 1}번 줄{step.source && <small>{sources[step.source]}</small>}</span>
        <span className="tutor-review-expression"><TutorText text={step.text} inline /></span>
        <TutorStepMark result={result} />
      </>;
      return <li key={step.id} className={`tutor-reviewed-line is-${result?.tone ?? "unreviewed"}`}>
        {reason ? <details className="tutor-line-guide">
          <summary>{row}<span>오류 설명</span></summary>
          <TutorText text={reason} generated />
        </details> : row}
      </li>;
    })}</ol>}
    {handwriting && onConfirmText && rows.length > 0 && rows.every(({step}) => step.state === "active") &&
      <button className="q-button is-outline" type="button" onClick={onConfirmText}>
        인식한 글자가 맞아요 · 다시 검증
      </button>}
  </section>;
}
