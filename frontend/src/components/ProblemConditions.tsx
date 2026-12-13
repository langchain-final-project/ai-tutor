import { MathFormula } from "./MathFormula"
import { ReadableContent } from './ReadableContent'
import type { ConditionExtraction } from "../types/problemCondition"
import { OcrTableContent } from "./OcrTableContent"

type ProblemConditionsProps = {
  extraction?: ConditionExtraction | null
  tableText?: string | null
  hideTables?: boolean
}

export function ProblemConditions({
  extraction,
  tableText,
  hideTables = false,
}: ProblemConditionsProps) {
  if (!extraction || extraction.status === "not_run") {
    return null
  }

  const isTable = (label: string) => /^(?:표(?:\s|[·:：\d]|의|$)|table(?:\s|[\d:·]|$))/i.test(label.trim())
  const legacyWarning = "미확정(모델 간 판독 차이 또는 보조 판독 실패): "
  let conditions = extraction.conditions.map((condition) =>
    condition.label.includes("OmniEdu") && condition.value.startsWith(legacyWarning)
      ? { ...condition, value: condition.value.slice(legacyWarning.length) }
      : condition
  )
  if (hideTables) conditions = conditions.filter((condition) => !isTable(condition.label))
  if (!hideTables && typeof tableText === "string" && tableText.trim() && !/^(?:해당\s*)?없음\.?$/.test(tableText.trim())) {
    const originals = conditions.filter((condition) => isTable(condition.label))
    const first = originals[0]
    const prefix = originals.map((condition) => /^\s*미확정\s*[（(][^\n)）]*[)）]\s*[:：]\s*/.exec(condition.value)?.[0]).find(Boolean) ?? ""
    const combined = { id: first?.id ?? "full-table-transcription", kind: "note" as const,
      label: first?.label ?? "표 · OCR 판독 후보", value: prefix + tableText, value_format: "text" as const, source_text: tableText }
    if (!first) conditions = [combined, ...conditions]
    else conditions = conditions.flatMap((condition) => !isTable(condition.label) ? [condition] : condition === first ? [combined] : [])
  }

  if (hideTables && conditions.length === 0) return null

  return (
    <section
      className="review-section"
      aria-labelledby="review-conditions-title"
    >
      <div className="review-section-heading">
        <h2 id="review-conditions-title">
          문제에서 읽은 조건
        </h2>
      </div>

      {extraction.status === "failed" ? (
        <p className="review-help" role="status">
          조건을 읽지 못했어요. 원본 사진과 본문을 확인해 주세요.
        </p>
      ) : conditions.length === 0 ? (
        <p className="review-help">
          별도로 읽어낸 조건이 없어요.
          원본에 필요한 조건이 있는지 확인해 주세요.
        </p>
      ) : (
        <ul className="review-condition-list">
          {conditions.map((condition) => (
            <li
              key={condition.id}
              className="review-condition-card"
            >
              <p className="review-condition-label">
                {condition.label}
              </p>

              <div className="review-condition-value">
                {isTable(condition.label) ? <OcrTableContent value={condition.value} /> : condition.value_format === "latex" ? (
                  <MathFormula latex={condition.value} />
                ) : (
                  <ReadableContent text={condition.value} />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
