import type { ReviewBlock } from "../types/problemReview"
import { parseOcrTables, tableSourceParts } from "./ocrTables.ts"

// Filter only the rendered copy. The draft and serialized OCR source stay intact.
export function reviewDisplayBlocks(blocks: ReviewBlock[]): ReviewBlock[] {
  const seen = new Set<string>()
  const hasTable = blocks.some((block) => block.kind === "paragraph" && block.parts.some((part) => part.kind === "table"))
  return blocks.map((block) => {
    if (block.kind !== "paragraph") return block
    const parts = block.parts.filter((part) => part.kind !== "text" || !/^\s*\[표\]\s*$/.test(part.text)).map((part) => part.kind === "text" && hasTable
      ? { ...part, text: part.text.replace(/^[ \t]*\[표\][ \t]*(?:\r?\n|$)/gm, "") } : part)
    return { ...block, parts: parts.filter((part) => {
      if (part.kind === "text") return !/^\s*\[표\]\s*$/.test(part.text)
      if (part.kind !== "table") return true
      const parsed = parseOcrTables(part.text, true)
      const tables = parsed.filter((item) => item.kind === "table")
      if (tables.length !== 1 || parsed.some((item) => item.kind === "text" && item.text.trim())) return true
      const table = tables[0].table
      const key = JSON.stringify([
        table.caption?.trim() ?? "",
        table.rows.map((row) => row.map((cell) => [cell.text.trim().replace(/\r\n/g, "\n"), cell.rowSpan, cell.colSpan])),
      ])
      if (seen.has(key)) return false
      seen.add(key)
      return true
    }) }
  })
}

export function reviewTextDisplayParts(text: string) {
  const parts = tableSourceParts(text).map((part, index) => ({ ...part, id: `display-${index}` }))
  const blocks = reviewDisplayBlocks([{ id: "display", kind: "paragraph", parts }])
  return blocks.flatMap((block) => block.kind === "paragraph" ? block.parts : [])
}
