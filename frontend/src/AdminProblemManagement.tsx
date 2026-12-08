import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "./auth";
import { bankApi, bankError, initialBankSearch } from "./adminProblemApi";
import type { BankOptions, BankSearch, Difficulty, ProblemChanges, ProblemDetail, ProblemPage } from "./adminProblemApi";
import { MathFormula } from "./components/MathFormula";
import { createReviewProblem } from "./api/problemOcr";
import { displayLatexSpacing } from "./utils/reviewLatex";
import "./admin-problems.css";

function BankText({ text }: { text: string }) {
  const blocks = useMemo(() => createReviewProblem({ id: 0, review_status: "awaiting_input",
    latest_input: { content_text: text, version_number: 1, confirmed_at: null } }).draft, [text]);
  return <div className="bank-problem-text">{blocks.map(block => block.kind === "paragraph" && <p key={block.id}>
    {block.parts.map(part => part.kind === "math" ? <MathFormula key={part.id} latex={part.latex} />
      : <span key={part.id}>{displayLatexSpacing(part.text)}</span>)}
  </p>)}</div>;
}

function ClassificationFields({ problem, options, disabled, onChange }: {
  problem: ProblemDetail; options: BankOptions; disabled: boolean; onChange: (changes: ProblemChanges) => void;
}) {
  const topics = options.units.find(unit => unit.unit_id === problem.unit_id)?.topics ?? [];
  return <div className="bank-classification-fields">
    <label>유형<select value={problem.topic_code} disabled={disabled}
      onChange={event => onChange({ topic_code: event.target.value })}>
      {topics.map(topic => <option key={topic.topic_code} value={topic.topic_code}>{topic.topic_name}</option>)}
    </select></label>
    <label>난이도<select value={problem.difficulty} disabled={disabled}
      onChange={event => onChange({ difficulty: event.target.value as Difficulty })}>
      {options.difficulties.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
    </select></label>
  </div>;
}

function ProblemEditor({ id, classificationOnly, options, onBack, onDetail, onSaved }: {
  id: string; classificationOnly: boolean; options: BankOptions;
  onBack: () => void; onDetail: () => void; onSaved: () => void;
}) {
  const [original, setOriginal] = useState<ProblemDetail | null>(null);
  const [draft, setDraft] = useState<ProblemDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [conflict, setConflict] = useState(false);
  const [reload, setReload] = useState(0);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(""); setMessage(""); setConflict(false);
    bankApi.detail(id, controller.signal).then(value => {
      if (!controller.signal.aborted) { setOriginal(value); setDraft(value); }
    }).catch(error => { if (!controller.signal.aborted) setError(bankError(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [id, reload]);

  const changes: ProblemChanges = {};
  if (draft && original) {
    if (draft.topic_code !== original.topic_code) changes.topic_code = draft.topic_code;
    if (draft.difficulty !== original.difficulty) changes.difficulty = draft.difficulty;
    if (!classificationOnly) {
      if (draft.question_text !== original.question_text) changes.question_text = draft.question_text;
      if (draft.equation !== original.equation) changes.equation = draft.equation;
      if (draft.answer !== original.answer) changes.answer = draft.answer;
      if (draft.answer_text !== original.answer_text) changes.answer_text = draft.answer_text;
    }
  }
  const dirty = Object.keys(changes).length > 0;
  function leave(action: () => void) {
    if (!saving && (!dirty || window.confirm("저장하지 않은 변경 내용을 버리고 이동할까요?"))) action();
  }
  async function save() {
    if (!original || !draft || saving || !dirty) return;
    setSaving(true); setError(""); setMessage("");
    try {
      const saved = await bankApi.save(original, changes);
      if (mounted.current) {
        setOriginal(saved); setDraft(saved); setConflict(false);
        setMessage("변경 내용을 저장했어요."); onSaved();
      }
    } catch (error) {
      if (mounted.current) {
        setError(bankError(error)); setConflict(error instanceof ApiError && error.status === 409);
      }
    } finally { if (mounted.current) setSaving(false); }
  }
  return <section className="bank-panel bank-editor" aria-busy={loading || saving}>
    <div className="bank-panel-heading"><h2>{classificationOnly ? "유형·난이도 변경" : "문제 상세"}</h2>
      <button type="button" disabled={saving} onClick={() => leave(onBack)}>← 목록으로</button></div>
    {loading && <p role="status">문제를 불러오고 있어요.</p>}
    {error && <p className="bank-error" role="alert">{error}</p>}
    {!loading && (conflict || !draft) && <button type="button" disabled={saving} onClick={() => leave(() => setReload(value => value + 1))}>최신 내용 다시 불러오기</button>}
    {!loading && draft && <>
      <p className="bank-muted">{draft.problem_id} · 중{draft.grade} · {draft.semester}학기 · {draft.unit_name} · 버전 {draft.version}</p>
      {!draft.editable && <p className="bank-notice">공통 OCR 평가 문항입니다. 원본 비교를 위해 조회만 가능합니다.</p>}
      <form onSubmit={event => { event.preventDefault(); void save(); }}>
        <fieldset disabled={saving || !draft.editable || conflict}>
          <ClassificationFields problem={draft} options={options} disabled={false}
            onChange={value => setDraft({ ...draft, ...value })} />
          {classificationOnly ? <div className="bank-preview">
            <BankText text={draft.question_text} />
            {draft.equation && <MathFormula latex={draft.equation} />}
          </div> : <div className="bank-editor-columns">
            <div className="bank-edit-fields">
              <label>문제 본문·선택지<textarea required rows={8} value={draft.question_text}
                onChange={event => setDraft({ ...draft, question_text: event.target.value })} /></label>
              <label>문제 수식 (LaTeX)<textarea rows={3} value={draft.equation ?? ""}
                onChange={event => setDraft({ ...draft, equation: event.target.value || null })} /></label>
              <label>정답<input value={draft.answer ?? ""} onChange={event => setDraft({ ...draft, answer: event.target.value || null })} /></label>
              <label>해설<textarea rows={6} value={draft.answer_text}
                onChange={event => setDraft({ ...draft, answer_text: event.target.value })} /></label>
            </div>
            <section className="bank-preview" aria-label="수정 내용 미리보기">
              <h3>미리보기</h3><BankText text={draft.question_text} />
              {draft.equation && <div className="bank-formula"><MathFormula latex={draft.equation} /></div>}
              <h3>정답</h3><BankText text={draft.answer || "등록된 정답이 없어요."} />
              <h3>해설</h3><BankText text={draft.answer_text || "등록된 해설이 없어요."} />
              {draft.figure_text && <><h3>도형 설명</h3><BankText text={draft.figure_text} /></>}
            </section>
          </div>}
        </fieldset>
        {!classificationOnly && <p className="bank-notice">본문·수식·정답·해설을 수정하면 검수 필요로 표시합니다. 기존 학생 풀이와 OCR 기록은 변경하지 않아요.</p>}
        <div className="bank-actions">
          <button className="bank-primary" disabled={!draft.editable || !dirty || saving || conflict || !draft.question_text.trim()}>
            {saving ? "저장 중…" : classificationOnly ? "유형·난이도 저장" : "변경 내용 저장"}</button>
          <button type="button" disabled={!dirty || saving} onClick={() => { setDraft(original); setError(""); setMessage(""); }}>변경 취소</button>
          {classificationOnly && <button type="button" disabled={saving} onClick={() => leave(onDetail)}>상세 보기·내용 수정 →</button>}
        </div>
      </form>
      {message && <p className="bank-success" role="status">{message}</p>}
    </>}
  </section>;
}

export function AdminProblemManagement({ classification = false }: { classification?: boolean }) {
  const [options, setOptions] = useState<BankOptions | null>(null);
  const [draftSearch, setDraftSearch] = useState<BankSearch>(initialBankSearch);
  const [search, setSearch] = useState<BankSearch>(initialBankSearch);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [page, setPage] = useState<ProblemPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<{ id: string; classificationOnly: boolean } | null>(null);
  const [optionsRetry, setOptionsRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    bankApi.options(controller.signal).then(value => { if (!controller.signal.aborted) setOptions(value); })
      .catch(error => { if (!controller.signal.aborted) setError(bankError(error)); });
    return () => controller.abort();
  }, [optionsRetry]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    bankApi.list(search, cursors[cursors.length - 1], controller.signal).then(value => {
      if (!controller.signal.aborted) setPage(value);
    }).catch(error => { if (!controller.signal.aborted) { setPage(null); setError(bankError(error)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [search, cursors, retry]);
  const topics = options?.units.find(unit => unit.unit_id === draftSearch.unit_id)?.topics ?? [];
  const difficultyLabel = (value: string) => options?.difficulties.find(item => item.value === value)?.label ?? value;
  if (selected && options) return <div className="admin-bank"><ProblemEditor key={`${selected.id}:${selected.classificationOnly}`}
    {...selected} options={options} onBack={() => setSelected(null)} onDetail={() => setSelected({ ...selected, classificationOnly: false })}
    onSaved={() => setRetry(value => value + 1)} /></div>;
  return <div className="admin-bank">
    <p className="bank-intro">{classification ? "등록된 문제의 유형과 난이도를 관리해요. 본문·수식은 문제 상세에서 수정할 수 있어요." : "문제은행에서 문항을 검색하고, 상세 화면에서 내용을 확인·수정해요."}</p>
    <section className="bank-panel">
      <h2>문제 검색</h2>
      <form className="bank-search" onSubmit={event => { event.preventDefault(); setSearch({ ...draftSearch }); setCursors([null]); }}>
        <label className="bank-keyword">문제 ID·본문·수식<input placeholder="검색어를 입력해 주세요" value={draftSearch.q}
          onChange={event => setDraftSearch({ ...draftSearch, q: event.target.value })} /></label>
        <label>학년·학기·단원<select value={draftSearch.unit_id} onChange={event => setDraftSearch({ ...draftSearch, unit_id: event.target.value, topic_code: "" })}>
          <option value="">전체 단원</option>{options?.units.map(unit => <option key={unit.unit_id} value={unit.unit_id}>중{unit.grade} · {unit.semester}학기 · {unit.unit_name}</option>)}
        </select></label>
        <label>유형<select disabled={!draftSearch.unit_id} value={draftSearch.topic_code} onChange={event => setDraftSearch({ ...draftSearch, topic_code: event.target.value })}>
          <option value="">전체 유형</option>{topics.map(topic => <option key={topic.topic_code} value={topic.topic_code}>{topic.topic_name}</option>)}
        </select></label>
        <label>난이도<select value={draftSearch.difficulty} onChange={event => setDraftSearch({ ...draftSearch, difficulty: event.target.value })}>
          <option value="">전체</option>{options?.difficulties.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
        </select></label>
        <div className="bank-actions"><button className="bank-primary" disabled={loading}>검색</button>
          <button type="button" disabled={loading} onClick={() => { setDraftSearch(initialBankSearch); setSearch(initialBankSearch); setCursors([null]); }}>초기화</button></div>
      </form>
    </section>
    <section className="bank-panel" aria-busy={loading}>
      <div className="bank-panel-heading"><h2>{classification ? "유형·난이도 목록" : "문제 목록"} {page && <span className="bank-muted">{page.total.toLocaleString()}문항</span>}</h2>
        <button type="button" disabled={loading} onClick={() => { setRetry(value => value + 1); setOptionsRetry(value => value + 1); }}>새로고침</button></div>
      {loading && <p role="status">문제은행을 불러오고 있어요.</p>}
      {error && <p role="alert" className="bank-error">{error}</p>}
      {!loading && page && page.items.length === 0 && <p className="bank-empty">검색 조건에 맞는 문제가 없어요.</p>}
      {!loading && page && page.items.length > 0 && <>
        <div className="bank-table-frame"><table>
          <caption className="bank-sr-only">문제은행 검색 결과</caption>
          <thead><tr><th scope="col">문제 ID</th><th scope="col">문제 본문·수식</th><th scope="col">단원·유형</th><th scope="col">난이도</th><th scope="col">검수</th><th scope="col">작업</th></tr></thead>
          <tbody>{page.items.map(problem => <tr key={problem.problem_id}>
            <td className="bank-id">{problem.problem_id}</td>
            <td><p className="bank-text-excerpt">{problem.question_text}</p>{problem.equation && <div className="bank-table-formula"><MathFormula latex={problem.equation} /></div>}</td>
            <td><p>중{problem.grade} · {problem.semester}학기 · {problem.unit_name}</p><p className="bank-muted">{problem.topic_name}</p></td>
            <td><span className={`bank-badge bank-difficulty-${problem.difficulty}`}>{difficultyLabel(problem.difficulty)}</span></td>
            <td><span className={`bank-badge ${problem.review_status === "verified" ? "bank-reviewed" : "bank-pending"}`}>{problem.review_status === "verified" ? "검수 완료" : "검수 필요"}</span></td>
            <td><button type="button" disabled={!options} onClick={() => setSelected({ id: problem.problem_id, classificationOnly: classification })}>{classification ? "분류 변경" : "상세 보기"}</button></td>
          </tr>)}</tbody>
        </table></div>
        <nav className="bank-pagination" aria-label="문제 목록 페이지">
          <button type="button" disabled={cursors.length === 1 || loading} onClick={() => setCursors(value => value.slice(0, -1))}>이전</button>
          <span aria-current="page">{cursors.length} 페이지</span>
          <button type="button" disabled={!page.next_cursor || loading} onClick={() => setCursors(value => [...value, page.next_cursor])}>다음</button>
        </nav>
      </>}
    </section>
  </div>;
}
