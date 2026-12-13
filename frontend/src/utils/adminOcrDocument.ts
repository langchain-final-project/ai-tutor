import type { OcrCorrectionDocument, OcrDocumentBlock } from "../types/adminOcrDocument";

export function cloneOcrDocument(document: OcrCorrectionDocument): OcrCorrectionDocument {
  return structuredClone(document);
}

export function replaceFormula(document: OcrCorrectionDocument, index: number, latex: string): OcrCorrectionDocument {
  const next = cloneOcrDocument(document), block = next.blocks[index];
  const match = block.body_match;
  if (match && next.body.indexOf(match) >= 0 && next.body.indexOf(match) === next.body.lastIndexOf(match)) {
    const wrapped = match.startsWith("\\(") ? `\\(${latex}\\)` : match.startsWith("\\[") ? `\\[${latex}\\]`
      : match.startsWith("$$") ? `$$${latex}$$` : `$${latex}$`;
    next.body = next.body.replace(match, () => wrapped);
    block.body_match = wrapped;
  }
  block.text = latex;
  return next;
}

// Conversion is explicit. Uneven rows, HTML, or a merged table are left as
// original transcription rather than silently flattened or padded.
export function readEditableRows(text: string): string[][] | null {
  if (text.trim().startsWith("[")) {
    try {
      const value: unknown = JSON.parse(text);
      if (Array.isArray(value) && value.length && Array.isArray(value[0]) && value[0].length
        && value.every((row) => Array.isArray(row) && row.length === value[0].length && row.every((cell) => typeof cell === "string"))) return value;
      return null;
    } catch { return null; }
  }
  if (/<\/?[A-Za-z][^>]*>|<fcel>|<lcel>|<ucel>|<xcel>/.test(text)) return null;
  const lines = text.split(/\r?\n/).filter((line) => line.trim() || line.includes("\t") || line.includes("|"));
  if (!lines.length) return null;
  const rows = lines.map((line) => line.includes("\t") ? line.split("\t") : line.includes("|")
    ? line.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((value) => value.trim()) : null);
  if (rows.some((row) => row === null)) return null;
  const data = (rows as string[][]).filter((row) => !row.every((cell) => /^:?-{3,}:?$/.test(cell)));
  if (!data.length || !data[0].length || data.some((row) => row.length !== data[0].length)) return null;
  return data;
}

export function tableText(rows: string[][]): string {
  if (rows[0]?.length === 1 || rows.some((row) => row.some((cell) => /[\t\r\n|]/.test(cell)))) return JSON.stringify(rows, null, 2);
  return rows.map((row) => row.join("\t")).join("\n");
}

export function diagramConditions(block: OcrDocumentBlock): string {
  // Descriptions may contain several questions/uncertainties. Preview only the
  // administrator's explicit drawing fields, not guessed natural-language data.
  return [...block.conditions, ...block.formulas].join("\n");
}

export function modelTranscriptions(rawText: string | null): { label: string; text: string }[] {
  if (!rawText) return [];
  let value: unknown;
  try { value = JSON.parse(rawText); } catch { return []; }
  const stack = [{ label: "", value }], output: { label: string; text: string }[] = [];
  while (stack.length) {
    const current = stack.pop()!;
    if (!current.value || typeof current.value !== "object") continue;
    for (const [key, child] of Object.entries(current.value).reverse()) {
      const label = current.label ? `${current.label} / ${key}` : key;
      if (key === "raw_text" && typeof child === "string") output.push({ label, text: child });
      else if (child && typeof child === "object") stack.push({ label, value: child });
    }
  }
  return output;
}
