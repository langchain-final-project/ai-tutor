import { useId, useState } from "react";
import type { OcrBlockKind, OcrCorrectionDocument, OcrDocumentBlock } from "../types/adminOcrDocument";
import { cloneOcrDocument, diagramConditions, readEditableRows, replaceFormula, tableText } from "../utils/adminOcrDocument";
import { MathFormula } from "./MathFormula";
import { MathPad } from "./MathPad";
import { DiagramPreview } from "./DiagramPreview";

const kinds: { value: OcrBlockKind; label: string }[] = [
  { value: "text", label: "글·선택지" }, { value: "formula", label: "수식" }, { value: "table", label: "표" },
  { value: "figure", label: "도형 조건" }, { value: "graph", label: "그래프 조건" },
  { value: "unreadable", label: "판독 불가·불확실" }, { value: "other", label: "기타" },
];

export function OcrDocumentEditor({ document, onChange, disabled = false }: {
  document: OcrCorrectionDocument; onChange?: (value: OcrCorrectionDocument) => void; disabled?: boolean;
}) {
  const id = useId();
  const [formula, setFormula] = useState<number | null>(null);
  const [tableError, setTableError] = useState<string | null>(null);
  const editing = !!onChange;
  function update(index: number, changes: Partial<OcrDocumentBlock>) {
    const next = cloneOcrDocument(document);
    next.blocks[index] = { ...next.blocks[index], ...changes };
    onChange?.(next);
  }
  function updateRows(index: number, rows: string[][]) { update(index, { rows, text: tableText(rows) }); }
  function newBlock(kind: OcrBlockKind) {
    const label = kinds.find((item) => item.value === kind)!.label;
    onChange?.({ ...cloneOcrDocument(document), blocks: [...document.blocks, {
      id: crypto.randomUUID(), kind, label, text: "", rows: [], conditions: [], formulas: [], body_match: null,
    }] });
  }
  return <div className="admin-ocr-document">
    <div className="admin-ocr-document-body">
      {editing ? <label className="admin-ocr-editor-label">문제 본문·선택지
        <textarea rows={7} value={document.body} disabled={disabled} onChange={(event) => onChange?.({ ...document, body: event.target.value })} />
      </label> : <><h4>문제 본문·선택지</h4><pre className="admin-ocr-transcription">{document.body || "저장된 본문이 없습니다."}</pre></>}
    </div>
    {document.blocks.map((block, index) => <section key={block.id} className="admin-ocr-document-block" aria-labelledby={`${id}-${index}`}>
      <div className="admin-ocr-editor-heading"><h4 id={`${id}-${index}`}>{block.label || kinds.find((kind) => kind.value === block.kind)?.label}</h4>
        {editing && <button type="button" disabled={disabled} onClick={() => {
          onChange?.({ ...document, blocks: document.blocks.filter((_, i) => i !== index) }); setFormula(null);
        }}>이 교정 항목 삭제</button>}
      </div>
      {editing && <div className="admin-ocr-block-meta">
        <label>항목 이름<input value={block.label} disabled={disabled} onChange={(event) => update(index, { label: event.target.value })} /></label>
        <label>종류<select value={block.kind} disabled={disabled} onChange={(event) => {
          // Preserve all text; don't discard a table grid on a type switch.
          update(index, { kind: event.target.value as OcrBlockKind, rows: [], text: block.rows.length ? tableText(block.rows) : block.text });
        }}>{kinds.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
      </div>}
      {block.kind === "formula" ? <>
        {editing && <label className="admin-ocr-editor-label">수식 원문·LaTeX<textarea rows={2} value={block.text} disabled={disabled} onChange={(event) => onChange?.(replaceFormula(document, index, event.target.value))} /></label>}
        {block.text && <div className="admin-ocr-math-preview"><MathFormula latex={block.text} /></div>}
        {!editing && <pre className="admin-ocr-transcription">{block.text}</pre>}
        {editing && <button type="button" disabled={disabled} onClick={() => setFormula(index)}>수식 입력기 열기</button>}
        {editing && <p className="admin-ocr-help">본문에서 연결한 수식이 한 곳에 남아 있으면 본문도 함께 바뀝니다. 별도 인식 수식이나 중복 수식은 본문과 각각 대조해 주세요.</p>}
        {editing && formula === index && <div className="admin-ocr-math-pad" role="group" aria-label="관리자 수식 입력기"><MathPad initialLatex={block.text}
          onApply={(latex) => { onChange?.(replaceFormula(document, index, latex)); setFormula(null); }} onCancel={() => setFormula(null)} /></div>}
      </> : block.kind === "table" ? <>
        {!!block.rows.length && <div className="admin-ocr-grid-scroll"><table className="admin-ocr-cell-table"><caption>{block.label || "인식한 표"}</caption><tbody>
          {block.rows.map((row, r) => <tr key={r}>{row.map((value, c) => <td key={c}>{editing
            ? <textarea rows={2} aria-label={`${block.label || "표"} ${r + 1}행 ${c + 1}열`} value={value} disabled={disabled} onChange={(event) => {
              const rows = block.rows.map((line) => [...line]); rows[r][c] = event.target.value; updateRows(index, rows);
            }} /> : value || <span aria-label="빈칸">—</span>}</td>)}
            {editing && <td><button type="button" disabled={disabled || block.rows.length === 1} onClick={() => updateRows(index, block.rows.filter((_, i) => i !== r))}>{r + 1}행 삭제</button></td>}
          </tr>)}
        </tbody></table></div>}
        {editing && block.rows.length > 0 && <div className="admin-ocr-editor-actions">
          <button type="button" disabled={disabled} onClick={() => updateRows(index, [...block.rows, block.rows[0].map(() => "")])}>행 추가</button>
          <button type="button" disabled={disabled} onClick={() => updateRows(index, block.rows.map((row) => [...row, ""]))}>열 추가</button>
          <label>삭제할 열<select defaultValue="" disabled={disabled || block.rows[0].length === 1} onChange={(event) => {
            if (event.target.value !== "") { const column = Number(event.target.value); updateRows(index, block.rows.map((row) => row.filter((_, i) => i !== column))); event.target.value = ""; }
          }}><option value="">선택</option>{block.rows[0].map((_, c) => <option key={c} value={c}>{c + 1}열</option>)}</select></label>
          <button type="button" disabled={disabled} onClick={() => update(index, { rows: [], text: tableText(block.rows) })}>전사 텍스트로 편집</button>
        </div>}
        {editing && !block.rows.length ? <>
          <label className="admin-ocr-editor-label">표 전사 내용<textarea rows={5} value={block.text} disabled={disabled} onChange={(event) => update(index, { text: event.target.value })} /></label>
          <div className="admin-ocr-editor-actions"><button type="button" disabled={disabled} onClick={() => {
            const rows = readEditableRows(block.text);
            if (!rows) { setTableError(block.id); return; }
            update(index, { rows }); setTableError(null);
          }}>행·열 편집으로 전환</button>
            <button type="button" disabled={disabled || !!block.text.trim()} onClick={() => updateRows(index, [["", ""], ["", ""]])}>빈 표 만들기</button></div>
          {tableError === block.id && <p role="status">같은 열 수의 탭 또는 | 구분 표만 변환할 수 있어요. 병합·복잡한 표는 전사 내용으로 수정해 주세요. 원문은 그대로 유지했습니다.</p>}
        </> : <details><summary>표 전사 텍스트</summary><pre className="admin-ocr-transcription">{block.text || "없음"}</pre></details>}
      </> : <>
        {editing ? <label className="admin-ocr-editor-label">{block.kind === "figure" || block.kind === "graph" ? "인식한 설명·조건 전체" : "인식한 내용"}
          <textarea rows={4} value={block.text} disabled={disabled} onChange={(event) => update(index, { text: event.target.value })} /></label>
          : <pre className="admin-ocr-transcription">{block.text || "없음"}</pre>}
      </>}
      {(block.kind === "figure" || block.kind === "graph") && <>
        {editing ? <>
          <label className="admin-ocr-editor-label">길이·각도·점 좌표 등 · 한 줄에 하나<textarea rows={3} value={block.conditions.join("\n")} disabled={disabled}
            onChange={(event) => update(index, { conditions: event.target.value.split("\n") })} /></label>
          <label className="admin-ocr-editor-label">함수식 · 한 줄에 하나<textarea rows={2} value={block.formulas.join("\n")} disabled={disabled}
            onChange={(event) => update(index, { formulas: event.target.value.split("\n") })} /></label>
          <p className="admin-ocr-help">축·눈금·범위·관계 등 모든 설명은 위 내용에 보존하세요. 아래 미리보기는 지원되는 명시적 조건만 표시하며, 표시되지 않은 설명도 저장됩니다.</p>
        </> : <>{!!block.conditions.length && <pre className="admin-ocr-transcription">{block.conditions.join("\n")}</pre>}
          {block.formulas.map((formula, i) => <div key={i}><pre className="admin-ocr-transcription">{formula}</pre><MathFormula latex={formula} /></div>)}</>}
        {diagramConditions(block).trim() && <DiagramPreview sourceText={diagramConditions(block)} />}
      </>}
    </section>)}
    {editing && <div className="admin-ocr-add-blocks" role="group" aria-label="관리자 교정 항목 추가">
      <p>인식되지 않은 내용이나 별도로 고칠 항목 추가</p>
      {kinds.map((item) => <button key={item.value} type="button" disabled={disabled} onClick={() => newBlock(item.value)}>+ {item.label}</button>)}
    </div>}
  </div>;
}
