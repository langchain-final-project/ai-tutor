import type { Submission } from "../api/problemOcr"
import type { VisualSection, VisualSource, VisualSources } from "../types/problemCondition"
import { candidateText, selectedVisualSource } from "../utils/visualSourceChoices"

export function VisualConditionConfirmation({ submission, choices, disabled, onConfirm }: {
  submission: Submission | null
  choices: VisualSources
  disabled: boolean
  onConfirm: (section: VisualSection, source: VisualSource) => void
}) {
  const items = (["table", "visual"] as const).flatMap((section) => {
    const source = selectedVisualSource(submission, choices, section)
    const text = source ? candidateText(submission, section, source) : null
    return source && text && !/^(?:해당\s*)?없음\.?$/.test(text.trim()) ? [{ section, source }] : []
  })
  if (!items.length) return null
  return (
    <div className="review-section" role="group" aria-label="표·그림 조건 확인">
      <p className="review-help">원본과 비교해 확인한 조건을 선택해 주세요. 저장·확인 완료하면 유형 분류에 함께 반영됩니다.</p>
      <div className="review-actions">
        {items.map(({ section, source }) => (
          <button key={section} type="button" disabled={disabled || choices[section] !== undefined}
            aria-pressed={choices[section] !== undefined} onClick={() => onConfirm(section, source)}>
            {section === "table" ? "표" : "그림·그래프"} 조건 {choices[section] !== undefined ? "확인됨" : "확인"}
          </button>
        ))}
      </div>
    </div>
  )
}
