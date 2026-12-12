import { MathFormula } from "./MathFormula";
import { createLatexListFormatter, splitLooseLatex } from "../utils/reviewLatex";
import { parseOcrTables } from "../utils/ocrTables";

export function OcrCellText({ text }: { text: string }) {
  const formatListText = createLatexListFormatter();
  return <>{text.split(/(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+\$)/g).map((part, i) => {
    const delimiters = [["$$", "$$"], ["\\[", "\\]"], ["\\(", "\\)"], ["$", "$"]];
    const matched = delimiters.find(([start, end]) => part.startsWith(start) && part.endsWith(end) && part.length > start.length + end.length);
    const length = matched?.[0].length ?? 0;
    return length ? <MathFormula key={i} latex={part.slice(length, -length)} />
      : <span key={i}>{splitLooseLatex(part).map((piece, j) => piece.kind === "math"
        ? <MathFormula key={j} latex={piece.latex} /> : <span key={j}>{formatListText(piece.text)}</span>)}</span>;
  })}</>;
}

export function OcrTableContent({ value }: { value: string }) {
  const warning = /^\s*(미확정\s*[（(][^\n)）]*[)）]\s*[:：]|미확정\s*[:：])\s*/.exec(value);
  const text = warning ? value.slice(warning[0].length) : value;
  const blocks = parseOcrTables(text, true);
  const hasTable = blocks.some((block) => block.kind === "table");
  let tableIndex = 0;
  return <div className="review-ocr-table-content">
    {warning && <p className="review-ocr-table-warning" role="status">표 인식 결과에 확인이 필요한 부분이 있어요. 원본과 비교해 주세요.</p>}
    {!hasTable && <p className="review-help">표의 행·열 구조를 확인하지 못했어요. 인식 원문과 원본 사진을 비교해 주세요.</p>}
    {blocks.map((block, index) => block.kind === "text"
      ? <div className="review-ocr-table-note" key={index}><OcrCellText text={block.text} /></div>
      : <div key={index} className="review-ocr-table-scroll" role="region" aria-label={`인식한 표 ${++tableIndex}`} tabIndex={0}>
        <table className="review-ocr-table">
          <caption>{block.table.caption ? <OcrCellText text={block.table.caption} /> : `인식한 표 ${tableIndex}`}</caption>
          <tbody>{block.table.rows.map((row, r) => <tr key={r}>{row.map((entry, c) => {
            const Tag = entry.header ? "th" : "td";
            return <Tag key={c} rowSpan={entry.rowSpan} colSpan={entry.colSpan}
              scope={entry.scope ?? (entry.header ? r === 0 ? "col" : "row" : undefined)}>
              <OcrCellText text={entry.text} />
            </Tag>;
          })}</tr>)}</tbody>
        </table>
      </div>)}
    {hasTable && <details className="review-ocr-table-source"><summary>인식 원문 보기</summary><pre>{value}</pre></details>}
  </div>;
}
