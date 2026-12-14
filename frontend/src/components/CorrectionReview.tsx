import { TutorText } from "./TutorText";
import type { Step } from "../api/solutionFlow";

export function CorrectionReview({ steps, suggestions, disabled, onResolve }: {
  steps: Step[]; suggestions: Record<string, string>; disabled: boolean;
  onResolve: (step: Step, value: string) => void;
}) {
  if (!Object.keys(suggestions).length) return null;
  return <section className="q-notice correction-review" role="status" aria-label="변경된 필기 확인">
    <strong>직접 고친 부분에 필기가 바뀌었어요.</strong>
    <p>풀이에 사용할 내용을 선택하거나 직접 수정해 주세요.</p>
    {steps.map((step, index) => Object.hasOwn(suggestions, step.id) &&
      <div key={step.id}>
        <p>{index+1}번 줄 · <TutorText inline text={step.text} /></p>
        <button type="button" className="q-button is-outline" disabled={disabled}
          onClick={() => onResolve(step, step.text)}>내가 고친 내용 유지</button>
        {suggestions[step.id] && <button type="button" className="q-button is-outline" disabled={disabled}
          onClick={() => onResolve(step, suggestions[step.id])}>새로 읽은 내용 사용 · <TutorText inline text={suggestions[step.id]} /></button>}
      </div>)}
  </section>;
}
