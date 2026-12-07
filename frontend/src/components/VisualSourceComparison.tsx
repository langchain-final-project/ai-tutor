import type { Submission } from "../api/problemOcr"
import type { VisualSection, VisualSource, VisualSources } from "../types/problemCondition"
import { candidateText } from "../utils/visualSourceChoices"
import type { ComparisonWarning } from "../utils/visualSourceChoices"
import { OcrTableContent } from "./OcrTableContent"

export function VisualSourceComparison({ warning, section, submission, choices, disabled, onChoose }: {
  warning: ComparisonWarning
  section: VisualSection
  submission: Submission
  choices: VisualSources
  disabled: boolean
  onChoose: (section: VisualSection, source: VisualSource | null) => void
}) {
  return (
    <details>
      <summary>두 인식 결과 비교</summary>
      <div className="review-source-options" role="group" aria-label={`${section === "table" ? "표" : "그림"} 판독 출처 선택`}>
        {(["qwen", "omniedu"] as const).map((source) => {
          const candidate = candidateText(submission, section, source)
          const text = candidate ?? (source === "qwen" ? warning.first_text : warning.second_text) ?? "판독 결과 없음"
          const title = source === "qwen" ? "Qwen" : "OmniEdu"
          const pressed = choices[section] === source
          return (
            <div className="review-source-option" key={source}>
              <p>{title} 판독 후보</p>
              {section === "table" ? <OcrTableContent value={text} /> : <pre className="review-candidate-text">{text}</pre>}
              <button type="button" aria-pressed={pressed} disabled={disabled || (!pressed && candidate === null)}
                onClick={() => onChoose(section, pressed ? null : source)}>{title} 설명 사용</button>
            </div>
          )
        })}
      </div>
      <p className="review-help">원본과 비교해 사용할 설명을 선택해 주세요. 선택한 버튼을 다시 누르면 해제할 수 있어요.</p>
    </details>
  )
}
