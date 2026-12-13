import { tableSourceParts, parseOcrTables, replaceOcrTableCell, type OcrTable } from '../../../frontend/src/utils/ocrTables.ts';
import { plainMathText, mathMarkup, readablePlainText } from '../../../frontend/src/content-display.ts';
import { mathDisplayParts } from '../../../frontend/src/math-display.ts';
import { createLatexListFormatter, splitLooseLatex } from '../../../frontend/src/utils/reviewLatex.ts';

export type ReviewEditPart = { kind: 'text' | 'formula' | 'label'; start: number; end: number; text: string; raw: string }
  | { kind: 'table'; start: number; end: number; raw: string; table: OcrTable; tableIndex: number };

// Keep source offsets, so editing one fragment never rewrites other OCR formulas.
export function reviewEditParts(source: string): ReviewEditPart[] {
  const parts: ReviewEditPart[] = [], formatList = createLatexListFormatter();
  let cursor = 0, tableIndex = 0;
  function ordinary(raw: string, offset: number) {
    let position = offset;
    for (const piece of splitLooseLatex(raw)) {
      const value = piece.kind === 'math' ? piece.raw : piece.text;
      if (value.trim()) parts.push({ kind: piece.kind === 'math' ? 'formula' : 'text', start: position, end: position + value.length,
        text: piece.kind === 'math' ? piece.latex : readablePlainText(value), raw: value });
      position += value.length;
    }
  }
  for (const section of tableSourceParts(source)) {
    const start = source.indexOf(section.text, cursor), end = start + section.text.length;
    if (section.kind === 'table') {
      const parsed = parseOcrTables(section.text,true).find(block => block.kind === 'table');
      if (parsed?.kind === 'table') parts.push({ kind: 'table', start, end, raw: section.text, table: parsed.table, tableIndex: tableIndex++ });
    } else {
      const tokens = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+\$|\\begin\{(aligned|align\*?|equation\*?|gathered|gather\*?|cases|[bpvBV]?matrix|array)\}[\s\S]*?\\end\{\1\}|\\(?:begin|end)\s*\{(?:enumerate|itemize|description)\}(?:\[[^\]\r\n]*\])?|\\item(?![A-Za-z])(?:[ \t]*\[[^\]\r\n]*\])?[ \t]*|\\setcounter\{[^{}]*\}\{\d+\}/g;
      let offset = 0;
      for (const match of section.text.matchAll(tokens)) {
        ordinary(section.text.slice(offset,match.index),start+offset);
        const raw = match[0];
        if (/^\\(?:begin|end)\s*\{(?:enumerate|itemize|description)\}|^\\item(?![A-Za-z])|^\\setcounter/.test(raw)) {
          const label = /^\\setcounter/.test(raw) ? '' : formatList(raw).trim();
          if (label) parts.push({ kind: 'label', start: start+match.index, end: start+match.index+raw.length, raw, text: label });
        } else {
          const size = raw.startsWith('$$') || raw.startsWith('\\[') || raw.startsWith('\\(') ? 2 : raw.startsWith('$') ? 1 : 0;
          parts.push({ kind: 'formula', start: start+match.index, end: start+match.index+raw.length, raw, text: size ? raw.slice(size,-size) : raw });
        }
        offset = match.index + raw.length;
      }
      ordinary(section.text.slice(offset),start+offset);
    }
    cursor = end;
  }
  return parts;
}

export function replaceReviewText(source: string, part: Exclude<ReviewEditPart,{kind:'table'}>, value: string): string {
  if (part.kind === 'label') return source;
  if (part.kind === 'text' && value === part.text) return source;
  let replacement = value;
  if (part.kind === 'formula') {
    if (!value.trim()) throw new Error('바꿀 수식을 입력해 주세요.');
    const pieces = mathDisplayParts(value);
    const latex = pieces.map(piece => piece.kind === 'math' ? piece.latex : piece.text).join('');
    if (!mathMarkup(latex).valid) throw new Error('수식의 괄호와 기호를 다시 확인해 주세요.');
    replacement = '\\('+latex+'\\)';
  } else {
    replacement = (part.raw.match(/^\s*/)?.[0] ?? '') + value.trim() + (part.raw.match(/\s*$/)?.[0] ?? '');
  }
  if (source.slice(part.start,part.end) !== part.raw) throw new Error('내용이 바뀌었어요. 수정할 부분을 다시 선택해 주세요.');
  return source.slice(0,part.start)+replacement+source.slice(part.end);
}

export function reviewCellText(value: string): string { return readablePlainText(value) || plainMathText(value); }
export { replaceOcrTableCell };
