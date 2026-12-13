import { useState } from "react";
import { initialOcrSearch } from "./adminOcrApi";
import type { ModifiedFilter, OcrReviewPage, OcrSearch } from "./adminOcrApi";
import { candidateTypeLabel } from "./AdminCandidateType";

export function modificationLabel(value: boolean | null) {
  return value === null ? "비교 준비 중" : value ? "학생 수정 있음" : "학생 수정 없음";
}

export function AdminOcrReviewList({ page, filter, search, loading, previous, onFilter, onSearch, onOpen, onNext, onPrevious }: {
  page: OcrReviewPage | null;
  filter: ModifiedFilter;
  search: OcrSearch;
  loading: boolean;
  previous: boolean;
  onFilter: (value: ModifiedFilter) => void;
  onSearch: (value: OcrSearch) => void;
  onOpen: (id: string) => void;
  onNext: () => void;
  onPrevious: () => void;
}) {
  const [draft, setDraft] = useState(search);
  const [dateError, setDateError] = useState("");
  return <section aria-label="OCR 검토 문제 목록">
    <form className="admin-ocr-search" onSubmit={(event) => {
      event.preventDefault();
      if (draft.dateFrom && draft.dateTo && draft.dateFrom > draft.dateTo) {
        setDateError("시작 날짜는 종료 날짜보다 늦을 수 없습니다."); return;
      }
      setDateError(""); onSearch({ ...draft, name: draft.name.trim() });
    }}>
      <label>학생 이름<input type="search" value={draft.name} placeholder="이름 일부로 검색"
        onChange={(event) => { const name = event.currentTarget.value; setDraft((current) => ({ ...current, name })); }} /></label>
      <label>제출 시작일<input type="date" value={draft.dateFrom} max={draft.dateTo || undefined}
        onInput={(event) => { const dateFrom = event.currentTarget.value; setDraft((current) => ({ ...current, dateFrom })); setDateError(""); }} /></label>
      <label>제출 종료일<input type="date" value={draft.dateTo} min={draft.dateFrom || undefined}
        onInput={(event) => { const dateTo = event.currentTarget.value; setDraft((current) => ({ ...current, dateTo })); setDateError(""); }} /></label>
      <button type="submit" disabled={loading}>검색</button>
      <button type="button" disabled={loading} onClick={() => {
        setDraft(initialOcrSearch); setDateError(""); onSearch(initialOcrSearch); onFilter("all");
      }}>초기화</button>
    </form>
    {dateError && <p role="alert">{dateError}</p>}
    <p className="admin-ocr-help">제출 날짜는 한국 시간 기준이며, 종료일에 제출한 문제까지 포함합니다.</p>
    <div className="admin-ocr-toolbar">
      <label>학생 수정 여부 <select value={filter} disabled={loading}
        onChange={(event) => onFilter(event.currentTarget.value as ModifiedFilter)}>
        <option value="all">전체</option>
        <option value="modified">학생 수정 있음</option>
        <option value="unchanged">학생 수정 없음</option>
      </select></label>
      <label>제출순 정렬 <select value={search.sort} disabled={loading} onChange={(event) => {
        const sort = event.currentTarget.value as OcrSearch["sort"];
        setDraft((current) => ({ ...current, sort })); onSearch({ ...search, sort });
      }}><option value="newest">최근 제출순</option><option value="oldest">오래된 제출순</option></select></label>
    </div>
    <p className="admin-ocr-help">학생의 현재 입력과 OCR 원문을 비교합니다. 수정 후 원문으로 되돌린 문제는 ‘수정 없음’으로 표시됩니다.</p>
    {loading ? <p role="status">문제를 불러오고 있어요.</p> : page && <>
      {page.items.length === 0 ? <p className="admin-ocr-empty">조건에 맞는 사진 문제가 없습니다.</p> :
        <ul className="admin-ocr-list">{page.items.map((item) => <li key={item.review_id}>
          <button type="button" onClick={() => onOpen(item.review_id)}>
            <div className="admin-ocr-row-title"><strong>문제 #{item.review_id}</strong>
              {item.candidate_status === "unclassified" && <span className="admin-ocr-badge">문제은행 등록 후보</span>}
              {item.status === "failed" && <span className="admin-ocr-badge failed">인식 실패</span>}
              <span className={`admin-ocr-badge ${item.is_modified ? "modified" : ""}`}>{modificationLabel(item.is_modified)}</span>
              {!item.confirmed_at && <span className="admin-ocr-badge">학생 확인 전</span>}
              {item.admin_revision > 0 && <span className="admin-ocr-badge">{item.admin_correction_stale ? "관리자 수정본 재확인 필요" : "관리자 수정본 있음"}</span>}
            </div>
            <p className="admin-ocr-preview">{item.confirmed_equation ?? item.recognized_equation ?? (item.status === "failed" ? "인식에 실패했습니다. 원본 사진과 중간 출력을 확인해 주세요." : "OCR 결과가 아직 없습니다.")}</p>
            {item.candidate_status && <p className="admin-ocr-meta">{candidateTypeLabel(item)}</p>}
            <span className="admin-ocr-meta">{item.student_name ?? "회원 정보 없음"} · {item.original_filename} · {new Date(item.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</span>
            <span className="admin-ocr-open">이미지와 내용 비교 →</span>
          </button>
        </li>)}</ul>}
    </>}
    <nav className="admin-ocr-pagination" aria-label="문제 목록 페이지">
      <button type="button" disabled={loading || !previous} onClick={onPrevious}>이전</button>
      <button type="button" disabled={loading || !page?.next_cursor} onClick={onNext}>다음</button>
    </nav>
  </section>;
}
