import { useMemo, useState } from "react";
import { getOcrReview, saveOcrReview } from "./adminOcrApi";
import type { OcrReview } from "./adminOcrApi";
import { ApiError } from "./auth";
import { adminError } from "./adminMemberApi";
import { PhotoViewer } from "./components/PhotoViewer";
import { diffOcrText } from "./utils/ocrDiff";
import { modificationLabel } from "./AdminOcrReviewList";

export function AdminOcrReviewDetail({ review, imageUrl, photoError, onRetryPhoto, onBack, onSaved }: {
  review: OcrReview;
  imageUrl: string | null;
  photoError: string;
  onRetryPhoto: () => void;
  onBack: () => void;
  onSaved: (review: OcrReview) => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [base, setBase] = useState({ version: review.version_number, revision: review.admin_revision });
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [saved, setSaved] = useState(false);
  const displayText = review.admin_corrected_text ?? review.confirmed_equation;
  const parts = useMemo(() => diffOcrText(review.recognized_equation ?? "", displayText ?? ""), [review, displayText]);

  function startEditing() {
    setDraft(displayText ?? "");
    setBase({ version: review.version_number, revision: review.admin_revision });
    setSaveError(""); setConflict(false); setSaved(false); setEditing(true);
  }
  async function save() {
    if (saving || !draft.trim()) return;
    setSaving(true); setSaveError(""); setConflict(false);
    try {
      const result = await saveOcrReview(review.review_id, {
        content_text: draft, expected_version_number: base.version, expected_admin_revision: base.revision,
      });
      onSaved(result); setEditing(false); setSaved(true);
    } catch (error: unknown) {
      if (error instanceof ApiError && error.status === 409) {
        setConflict(true);
        setSaveError("학생 입력 또는 다른 관리자의 수정본이 변경되어 저장하지 않았습니다. 작성한 내용은 입력칸에 유지됩니다.");
      } else {
        setSaveError(error instanceof ApiError && error.status === 422
          ? (typeof error.detail === "string" ? error.detail : "문제 내용의 형식과 길이를 확인해 주세요.")
          : adminError(error, "저장하지 못했어요. 작성한 내용은 유지됩니다. 다시 시도해 주세요."));
      }
    } finally { setSaving(false); }
  }
  async function reloadLatest() {
    setSaving(true);
    try {
      onSaved(await getOcrReview(review.review_id, new AbortController().signal));
      setEditing(false); setSaveError(""); setConflict(false); setSaved(false);
    } catch (error: unknown) {
      setSaveError(adminError(error, "최신 내용을 불러오지 못했어요. 작성한 내용은 유지됩니다."));
    } finally { setSaving(false); }
  }
  return <section aria-label="OCR 상세 비교">
    <button type="button" onClick={onBack} disabled={editing || saving}>← 문제 목록으로</button>
    <div className="admin-ocr-detail-heading"><h2>문제 #{review.review_id}</h2>
      <span className="admin-ocr-badge">{modificationLabel(review.is_modified)}</span>
      <span>{review.confirmed_at ? "학생 확인 완료" : "학생 확인 전"}</span>
    </div>
    <p className="admin-ocr-meta">{review.student_name ?? "회원 정보 없음"} · 제출 {new Date(review.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</p>
    {review.has_student_edit && review.is_modified === false && <p>수정 이력은 있지만 현재 내용은 OCR 원문과 같습니다.</p>}
    <div className="admin-ocr-comparison">
      <section className="admin-ocr-panel" aria-labelledby="admin-ocr-photo-title">
        <h3 id="admin-ocr-photo-title">학생이 올린 원본 이미지</h3>
        <p className="admin-ocr-meta">{review.original_filename}</p>
        {photoError || imageFailed ? <div role="alert"><p>{photoError || "이미지를 표시하지 못했어요."}</p>
          <button type="button" onClick={() => { setImageFailed(false); onRetryPhoto(); }}>사진 다시 불러오기</button></div>
          : imageUrl ? <PhotoViewer key={imageUrl} imageUrl={imageUrl} onError={() => setImageFailed(true)} />
          : <p role="status">사진을 불러오고 있어요.</p>}
      </section>
      <div className="admin-ocr-text-panels">
        <p className="admin-ocr-legend"><span className="admin-ocr-added">밑줄: {review.admin_corrected_text !== null ? "관리자 수정본에" : "학생이"} 추가·변경한 내용</span><br />
          <span className="admin-ocr-removed">취소선: OCR 원문에서 삭제·변경된 내용</span></p>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-student-title">
          <div className="admin-ocr-editor-heading">
            <h3 id="admin-ocr-student-title">{review.admin_corrected_text !== null ? "관리자 수정본" : `학생 ${review.confirmed_at ? "확정" : "현재 입력"} 내용`}</h3>
            {!editing && <button type="button" onClick={startEditing}>{review.admin_corrected_text !== null ? "다시 수정" : "관리자 수정"}</button>}
          </div>
          <p className="admin-ocr-help">관리자 수정본은 별도로 저장되며 학생의 풀이 기록과 OCR 원문은 유지됩니다.</p>
          {review.admin_correction_stale && <p role="status" className="admin-ocr-warning">관리자 수정 후 학생 입력이 변경됐습니다. 최신 학생 원문과 비교해 다시 확인해 주세요.</p>}
          {review.admin_corrected_at && <p className="admin-ocr-meta">수정: {review.admin_corrected_by ?? "관리자"} · {new Date(review.admin_corrected_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</p>}
          {editing ? <form onSubmit={(event) => { event.preventDefault(); void save(); }}>
            <label className="admin-ocr-editor-label">관리자 수정 내용
              <textarea autoFocus rows={14} value={draft} disabled={saving}
                onChange={(event) => setDraft(event.currentTarget.value)} />
            </label>
            <div className="admin-ocr-editor-actions">
              <button type="submit" disabled={saving || !draft.trim()}>{saving ? "저장 중…" : "저장"}</button>
              <button type="button" disabled={saving} onClick={() => { setEditing(false); setSaveError(""); setConflict(false); }}>취소</button>
            </div>
            {saveError && <p role="alert" className="admin-ocr-warning">{saveError}</p>}
            {conflict && <button type="button" disabled={saving} onClick={() => void reloadLatest()}>작성 취소하고 최신 내용 불러오기</button>}
          </form> : displayText === null ? <p>입력이 아직 준비되지 않았습니다. ‘관리자 수정’으로 내용을 입력할 수 있어요.</p> :
            <div className="admin-ocr-transcription">{parts.filter((part) => part.kind !== "removed").map((part, index) =>
              part.kind === "added" ? <ins key={index} className="admin-ocr-added">{part.text}</ins> : <span key={index}>{part.text}</span>)}</div>}
          {saved && <p role="status">관리자 수정본을 저장했습니다.</p>}
          {review.admin_corrected_text !== null && <details className="admin-ocr-student-original">
            <summary>학생이 {review.confirmed_at ? "확정한" : "입력한"} 원문 보기</summary>
            <div className="admin-ocr-transcription">{review.confirmed_equation ?? "학생 입력이 아직 없습니다."}</div>
          </details>}
        </section>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-original-title">
          <h3 id="admin-ocr-original-title">학생에게 제시한 OCR 원문</h3>
          <p className="admin-ocr-help">여러 번 인식한 경우 학생 수정의 기준이 된 OCR 결과입니다.</p>
          {review.recognized_equation === null ? <p>저장된 OCR 원문이 없습니다.</p> :
            <div className="admin-ocr-transcription">{parts.filter((part) => part.kind !== "added").map((part, index) =>
              part.kind === "removed" ? <del key={index} className="admin-ocr-removed">{part.text}</del> : <span key={index}>{part.text}</span>)}</div>}
        </section>
      </div>
    </div>
  </section>;
}
