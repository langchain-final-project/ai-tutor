import { AdminOcrTrainingForm } from "./AdminOcrTrainingForm";
import { useEffect, useMemo, useState } from "react";
import { getOcrReview, saveOcrReview } from "./adminOcrApi";
import type { OcrReview } from "./adminOcrApi";
import type { OcrCorrectionDocument } from "./types/adminOcrDocument";
import { ApiError } from "./auth";
import { adminError } from "./adminMemberApi";
import { PhotoViewer } from "./components/PhotoViewer";
import { OcrDocumentEditor } from "./components/OcrDocumentEditor";
import { OcrRawRecord } from "./components/OcrRawRecord";
import { diffOcrText } from "./utils/ocrDiff";
import { cloneOcrDocument } from "./utils/adminOcrDocument";
import { modificationLabel } from "./AdminOcrReviewList";

function initialDocument(review: OcrReview): OcrCorrectionDocument {
  if (review.admin_correction_document) return cloneOcrDocument(review.admin_correction_document);
  const original = cloneOcrDocument(review.ocr_document ?? { schema_version: "ocr-document-v1", body: review.recognized_equation ?? "", blocks: [] });
  if (review.admin_corrected_text !== null) original.body = review.admin_corrected_text;
  return original;
}

export function AdminOcrReviewDetail({ review, imageUrl, photoError, onRetryPhoto, onBack, onSaved }: {
  review: OcrReview; imageUrl: string | null; photoError: string;
  onRetryPhoto: () => void; onBack: () => void; onSaved: (review: OcrReview) => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<OcrCorrectionDocument>(() => initialDocument(review));
  const [base, setBase] = useState({ version: review.version_number, revision: review.admin_revision, source: review.ocr_source?.id ?? null });
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => setImageFailed(false), [imageUrl]);
  const studentDiff = useMemo(() => diffOcrText(review.recognized_equation ?? "", review.confirmed_equation ?? ""), [review.recognized_equation, review.confirmed_equation]);

  function startEditing() {
    setDraft(initialDocument(review));
    setBase({ version: review.version_number, revision: review.admin_revision, source: review.ocr_source?.id ?? null });
    setSaveError(""); setConflict(false); setSaved(false); setEditing(true);
  }
  async function save() {
    if (saving || !draft.body.trim()) return;
    setSaving(true); setSaveError(""); setConflict(false);
    try {
      const result = await saveOcrReview(review.review_id, {
        content_text: draft.body, expected_version_number: base.version, expected_admin_revision: base.revision,
        correction_document: draft, expected_ocr_result_id: base.source,
      });
      onSaved(result); setEditing(false); setSaved(true);
    } catch (error: unknown) {
      if (error instanceof ApiError && error.status === 409) {
        setConflict(true); setSaveError("학생 입력·기준 OCR·관리자 교정본 중 변경된 내용이 있어 저장하지 않았습니다. 작성 내용은 유지됩니다.");
      } else setSaveError(error instanceof ApiError && error.status === 422
        ? (typeof error.detail === "string" ? error.detail : "문서 본문·표의 행과 열·입력 길이를 확인해 주세요.")
        : adminError(error, "저장하지 못했어요. 작성한 내용은 유지됩니다."));
    } finally { setSaving(false); }
  }
  async function reloadLatest() {
    setSaving(true);
    try {
      onSaved(await getOcrReview(review.review_id, new AbortController().signal));
      setEditing(false); setSaveError(""); setConflict(false); setSaved(false);
    } catch (error: unknown) { setSaveError(adminError(error, "최신 내용을 불러오지 못했어요. 작성한 내용은 유지됩니다.")); }
    finally { setSaving(false); }
  }
  return <section aria-label="OCR 전체 결과와 학생 수정본 비교">
    <button type="button" onClick={onBack} disabled={editing || saving}>← 문제 목록으로</button>
    <div className="admin-ocr-detail-heading"><h2>문제 #{review.review_id}</h2>
      <span className="admin-ocr-badge">{modificationLabel(review.is_modified)}</span>
      <span>{review.confirmed_at ? "학생 확인 완료" : "학생 확인 전"}</span>
    </div>
    <p className="admin-ocr-meta">{review.student_name ?? "회원 정보 없음"} · 제출 {new Date(review.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</p>
        {(review.status === "failed" || review.ocr_attempts?.some((attempt) => attempt.status === "failed")) && (
          <section className="admin-ocr-panel" aria-label="OCR 실패 및 재시도 기록">
            <h3>모델 실행 기록 · 중간 출력</h3>
            <p className="admin-ocr-help">실패한 출력은 완성된 OCR 원문이나 학습 정답으로 사용하지 않습니다. 저장된 인식 시도의 기록입니다.</p>
            {review.ocr_attempts?.map((attempt, index) => <details key={`${attempt.ocr_result_id}-${attempt.provider}-${index}`}>
              <summary>{attempt.provider === "qwen" ? "Qwen" : attempt.provider === "omniedu" ? "OmniEdu" : attempt.model} · {attempt.status === "failed" ? "실패" : "완료"} · 기록 #{attempt.ocr_result_id}</summary>
              {!!attempt.finish_reasons.length && <p>종료 사유: {attempt.finish_reasons.map((reason) => ({ repetition: "반복 출력 감지", length: "출력 길이 제한", stop: "출력 종료", error: "호출 오류", limit: "실행 제한", incomplete: "출력 미완료" }[reason] ?? reason)).join(", ")}</p>}
              {!!attempt.issues.length && <ul>{attempt.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul>}
              <pre className="admin-ocr-transcription">{attempt.text || "저장된 중간 출력이 없습니다."}</pre>
            </details>)}
          </section>
        )}
    <div className="admin-ocr-comparison">
      <section className="admin-ocr-panel" aria-labelledby="admin-ocr-photo-title">
        <h3 id="admin-ocr-photo-title">1. 학생이 올린 원본 사진</h3>
        <p className="admin-ocr-meta">{review.original_filename}</p>
        {photoError || imageFailed ? <><p role="alert">{photoError || "사진을 표시하지 못했어요."}</p><button type="button" onClick={() => { setImageFailed(false); onRetryPhoto(); }}>사진 다시 불러오기</button></>
          : imageUrl ? <PhotoViewer imageUrl={imageUrl} onError={() => setImageFailed(true)} /> : <p role="status">사진을 불러오고 있어요.</p>}
        <p className="admin-ocr-help">업로드한 원본 전체입니다. OCR에 사용한 선택 범위와 회전 정보는 원본 JSON에서 확인할 수 있습니다.</p>
      </section>
      <div className="admin-ocr-text-panels">
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-student-title">
          <h3 id="admin-ocr-student-title">2. 학생 {review.confirmed_at ? "확정" : "현재 입력"} 내용 · 비교 전용</h3>
          <p className="admin-ocr-help">학생이 고친 본문·수식입니다. 관리자 교정으로 이 내용이 바뀌지 않습니다.</p>
          {review.confirmed_equation === null ? <p>학생 입력이 아직 준비되지 않았습니다.</p> : <div className="admin-ocr-transcription">{studentDiff.filter((part) => part.kind !== "removed").map((part, index) =>
            part.kind === "added" ? <ins key={index} className="admin-ocr-added">{part.text}</ins> : <span key={index}>{part.text}</span>)}</div>}
          {review.has_student_edit && review.is_modified === false && <p>학생 수정 이력은 있지만 현재 본문은 OCR 원문과 같습니다.</p>}
        </section>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-original-title">
          <h3 id="admin-ocr-original-title">3. AI 인식 결과 · 관리자 교정의 기준</h3>
          <p className="admin-ocr-help">{review.ocr_source_is_student_basis ? "학생에게 제시한 OCR 결과를 기준으로 합니다." : "학생 기준 OCR이 아직 없어 가장 최근 실행을 보여줍니다."} 본문 외 표·수식·도형 설명·판독 불가도 포함합니다.</p>
          {review.ocr_document ? <OcrDocumentEditor document={review.ocr_document} /> : <p>전체 OCR 데이터를 불러오려면 최신 백엔드를 실행해 주세요.</p>}
        </section>
      </div>
    </div>
    <section className="admin-ocr-panel admin-ocr-correction" aria-labelledby="admin-ocr-correction-title">
      <div className="admin-ocr-editor-heading"><h3 id="admin-ocr-correction-title">관리자 AI 인식 결과 교정본</h3>
        {!editing && <button type="button" disabled={!review.ocr_document} onClick={startEditing}>{review.admin_revision ? "AI 교정본 다시 수정" : "AI 인식 결과 수정"}</button>}
      </div>
      <p className="admin-ocr-help">AI가 읽은 결과에서 시작합니다. 최초 AI 원문과 학생 수정본은 보존하고 관리자 교정본만 새 버전으로 저장합니다.</p>
      {(review.admin_correction_stale || review.admin_ocr_source_stale) && <p role="status" className="admin-ocr-warning">교정 후 학생 입력 또는 기준 OCR이 변경됐습니다. 최신 자료와 다시 비교해 주세요.</p>}
      {review.admin_corrected_at && <p className="admin-ocr-meta">교정 {review.admin_revision} · {review.admin_corrected_by ?? "관리자"} · {new Date(review.admin_corrected_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</p>}
      {editing ? <form onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <OcrDocumentEditor document={draft} onChange={setDraft} disabled={saving} />
        <div className="admin-ocr-editor-actions"><button type="submit" disabled={saving || !draft.body.trim()}>{saving ? "저장 중…" : "AI 교정본 저장"}</button>
          <button type="button" disabled={saving} onClick={() => { setEditing(false); setSaveError(""); setConflict(false); }}>작성 취소</button></div>
        {saveError && <p role="alert" className="admin-ocr-warning">{saveError}</p>}
        {conflict && <button type="button" disabled={saving} onClick={() => void reloadLatest()}>작성 취소하고 최신 내용 불러오기</button>}
      </form> : review.admin_correction_document ? <OcrDocumentEditor document={review.admin_correction_document} />
        : review.admin_corrected_text !== null ? <><p className="admin-ocr-help">이전 방식으로 저장한 본문 교정입니다. 다시 수정하면 AI의 전체 항목을 함께 교정할 수 있습니다.</p><pre className="admin-ocr-transcription">{review.admin_corrected_text}</pre></>
          : <p>아직 관리자 교정본이 없습니다.</p>}
      {saved && <p role="status">AI 교정본을 저장했습니다. 학생 수정본과 최초 AI 원문은 유지됩니다.</p>}
    </section>
    <section className="admin-ocr-panel admin-ocr-audit" aria-label="누락 없는 OCR 저장 원본과 실행 이력">
      <h3>AI가 반환한 전체 저장 원본 · 재시도 이력</h3>
      <p className="admin-ocr-help">모델별 원문·출처·서로 다른 판독·표 구조·그래프 설명·추가 필드를 포함한 전체 JSON을 실행별로 확인합니다. 위 편집 항목에 나누지 못한 정보도 여기에서 빠짐없이 확인하고 내려받을 수 있습니다.</p>
      {review.ocr_raw_attempts?.length ? review.ocr_raw_attempts.map((record) => <OcrRawRecord key={record.id} record={record} selected={record.id === review.ocr_source?.id} />) : <p>저장된 OCR 실행 결과가 없습니다.</p>}
    </section>
    <AdminOcrTrainingForm key={`${review.review_id}-${review.version_number}`} review={review} photoReady={Boolean(imageUrl) && !photoError && !imageFailed} />
    <section className="admin-ocr-panel admin-ocr-audit" aria-label="관리자 교정 이력"><h3>관리자 교정 이력</h3>
      {review.admin_correction_history?.length ? review.admin_correction_history.map((item) => <details key={item.revision}>
        <summary>교정 {item.revision} · {item.corrected_by ?? "관리자"} · {item.corrected_at} · 기준 OCR #{item.source_ocr_result_id ?? "이전 방식"}</summary>
        {item.document ? <OcrDocumentEditor document={item.document} /> : <pre className="admin-ocr-transcription">{item.content_text}</pre>}
      </details>) : <p>저장된 관리자 교정 이력이 없습니다.</p>}
    </section>
  </section>;
}
