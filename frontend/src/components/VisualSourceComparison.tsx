import type { Submission } from "../api/problemOcr"
import type { VisualSection, VisualSource, VisualSources } from "../types/problemCondition"
import { candidateText, selectedVisualSource } from "../utils/visualSourceChoices"
import type { ComparisonWarning } from "../utils/visualSourceChoices"
import { OcrTableContent } from "./OcrTableContent"

export function VisualSourceComparison({ warning, section, submission, choices, disabled, onChoose }: {
  warning: ComparisonWarning
  section: VisualSection
  submission: Submission
  choices: VisualSources
  disabled: boolean
  onChoose: (section: VisualSection, source: VisualSource) => void
}) {
  const selected = selectedVisualSource(submission, choices, section)
  return (
    <details>
      <summary>두 인식 결과 비교</summary>
      <div className="review-source-options" role="group" aria-label={`${section === "table" ? "표" : "그림"} 판독 출처 선택`}>
        {(["qwen", "omniedu"] as const).map((source) => {
          const candidate = candidateText(submission, section, source)
          const text = candidate ?? (source === "qwen" ? warning.first_text : warning.second_text) ?? "판독 결과 없음"
          const title = source === "qwen" ? "Qwen" : "OmniEdu"
          return (
            <div className="review-source-option" key={source}>
              <p>{title} 판독 후보</p>
              {section === "table" ? <OcrTableContent value={text} /> : <pre className="review-candidate-text">{text}</pre>}
              <button type="button" aria-pressed={selected === source} disabled={disabled || candidate === null}
                onClick={() => onChoose(section, source)}>{title} 설명 사용</button>
            </div>
          )
        })}
      </div>
      <p className="review-help">선택한 설명은 아래 조건에 표시됩니다. 수정본 저장 또는 확인 완료를 누르면 출처와 함께 저장됩니다.</p>
    </details>
  )
}
