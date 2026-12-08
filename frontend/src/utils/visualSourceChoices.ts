import type { Submission } from "../api/problemOcr"
import type { ConditionExtraction, VisualSection, VisualSource, VisualSources } from "../types/problemCondition"

export type ComparisonWarning = NonNullable<Submission["ocr_review"]>["review_warnings"][number]

export const visualHeadings: Record<VisualSection, string> = {
  table: "[표]", visual: "[그림에 표시된 정보]",
}

export function comparisonSection(warning: ComparisonWarning): VisualSection | null {
  if (warning.code !== "hybrid_visual_difference") return null
  if (warning.section === "table" || warning.section === "visual") return warning.section
  if (warning.message.includes("표 판독")) return "table"
  if (warning.message.includes("그림 판독")) return "visual"
  return null
}

export function candidateText(submission: Submission | null, section: VisualSection, source: VisualSource): string | null {
  const model = submission?.hybrid_transcription?.[source]
  if (!model || (source === "omniedu" && submission?.hybrid_transcription?.omniedu?.status !== "needs_review")) return null
  if (model.status !== undefined && model.status !== "needs_review") return null
  if (model.transcription?.format_valid === false) return null
  const value = model.transcription?.sections?.[visualHeadings[section]]
  return typeof value === "string" && value.trim() ? value : null
}

export function bodyCandidateText(submission: Submission | null, source: VisualSource): string | null {
  const model = submission?.hybrid_transcription?.[source]
  if (!model || model.status !== "needs_review" || model.transcription?.format_valid === false) return null
  const value = model.transcription?.sections?.["[본문과 선택지]"]
  return typeof value === "string" && value.trim() ? value : null
}

export function sameVisualSources(first: VisualSources, second: VisualSources): boolean {
  return first.table === second.table && first.visual === second.visual
}

export function selectedVisualSource(submission: Submission | null, choices: VisualSources, section: VisualSection): VisualSource | null {
  const source = choices[section] ?? submission?.hybrid_transcription?.visual_sources?.[visualHeadings[section]]
  return source === "qwen" || source === "qwen_fallback" ? "qwen" : source === "omniedu" ? "omniedu" : null
}

export function previewVisualSources(submission: Submission | null, choices: VisualSources): {
  extraction: ConditionExtraction | null | undefined; tableText: string | undefined
} {
  let extraction = submission?.condition_extraction
  let tableText = submission?.hybrid_transcription?.merged_sections?.[visualHeadings.table]
    ?? submission?.trained_transcription?.sections?.[visualHeadings.table]
  for (const section of ["table", "visual"] as const) {
    const source = choices[section]
    if (!source) continue
    const value = candidateText(submission, section, source)
    if (value === null) continue
    const title = section === "table" ? "표" : "그림"
    const conditions = (extraction?.conditions ?? []).filter((condition) => !condition.label.startsWith(title))
    if (!["없음", "없음.", "해당 없음", "해당 없음."].includes(value.trim())) {
      conditions.push({ id: "selected-" + section, kind: "note", label: `${title} · ${source === "qwen" ? "Qwen" : "OmniEdu"} 선택`,
        value, value_format: "text", source_text: value })
    }
    extraction = { schema_version: "conditions-v1", status: "completed", conditions }
    if (section === "table") tableText = value
  }
  return { extraction, tableText }
}
