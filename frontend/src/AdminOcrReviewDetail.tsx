import { useMemo, useState } from "react";
import type { OcrReview } from "./adminOcrApi";
import { PhotoViewer } from "./components/PhotoViewer";
import { diffOcrText } from "./utils/ocrDiff";
import { modificationLabel } from "./AdminOcrReviewList";
import { AdminOcrTrainingForm } from "./AdminOcrTrainingForm";
import { reviewFields } from "./utils/ocrReviewSections";

export function AdminOcrReviewDetail({ review, imageUrl, photoError, onRetryPhoto, onBack }: {
  review: OcrReview;
  imageUrl: string | null;
  photoError: string;
  onRetryPhoto: () => void;
  onBack: () => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const parts = useMemo(() => diffOcrText(review.recognized_equation ?? "", review.confirmed_equation ?? ""), [review]);
  return <section aria-label="OCR 상세 비교">
    <button type="button" onClick={onBack}>← 문제 목록으로</button>
    <div className="admin-ocr-detail-heading"><h2>문제 #{review.review_id}</h2>
      {review.status === "failed" && <span className="admin-ocr-badge failed">인식 실패</span>}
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
        {(review.status === "failed" || review.ocr_attempts?.some((attempt) => attempt.status === "failed")) && (
          <section className="admin-ocr-panel" aria-label="OCR 실패 및 재시도 기록">
            <h3>모델 실행 기록 · 중간 출력</h3>
            <p className="admin-ocr-help">실패한 출력은 완성된 OCR 원문이나 학습 정답으로 사용하지 않습니다. 최근 20개 인식 시도의 기록입니다.</p>
            {review.ocr_attempts?.map((attempt, index) => <details key={`${attempt.ocr_result_id}-${attempt.provider}-${index}`}>
              <summary>{attempt.provider === "qwen" ? "Qwen" : attempt.provider === "omniedu" ? "OmniEdu" : attempt.model} · {attempt.status === "failed" ? "실패" : "완료"} · 기록 #{attempt.ocr_result_id}</summary>
              {!!attempt.finish_reasons.length && <p>종료 사유: {attempt.finish_reasons.map((reason) => ({ repetition: "반복 출력 감지", length: "출력 길이 제한", stop: "출력 종료", error: "호출 오류", limit: "실행 제한", incomplete: "출력 미완료" }[reason] ?? reason)).join(", ")}</p>}
              {!!attempt.issues.length && <ul>{attempt.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul>}
              <pre className="admin-ocr-transcription">{attempt.text || "저장된 중간 출력이 없습니다."}</pre>
            </details>)}
          </section>
        )}
        <p className="admin-ocr-legend"><span className="admin-ocr-added">밑줄: 학생이 추가·변경한 내용</span><br />
          <span className="admin-ocr-removed">취소선: OCR 원문에서 삭제·변경된 내용</span></p>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-student-title">
          <h3 id="admin-ocr-student-title">학생 {review.confirmed_at ? "확정" : "현재 입력"} 내용</h3>
          {review.confirmed_equation === null ? <p>학생 입력이 아직 준비되지 않았습니다.</p> :
            <div className="admin-ocr-transcription">{parts.filter((part) => part.kind !== "removed").map((part, index) =>
              part.kind === "added" ? <ins key={index} className="admin-ocr-added">{part.text}</ins> : <span key={index}>{part.text}</span>)}</div>}
        </section>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-original-title">
          <h3 id="admin-ocr-original-title">학생에게 제시한 OCR 원문</h3>
          <p className="admin-ocr-help">여러 번 인식한 경우 학생 수정의 기준이 된 OCR 결과입니다.</p>
          {review.recognized_equation === null ? <p>저장된 OCR 원문이 없습니다.</p> :
            <div className="admin-ocr-transcription">{parts.filter((part) => part.kind !== "added").map((part, index) =>
              part.kind === "removed" ? <del key={index} className="admin-ocr-removed">{part.text}</del> : <span key={index}>{part.text}</span>)}</div>}
        </section>
        <section className="admin-ocr-panel" aria-labelledby="admin-ocr-conditions-title">
          <h3 id="admin-ocr-conditions-title">표·그림 조건의 OCR 원문</h3>
          {reviewFields.filter(({ key }) => key !== "body").map(({ key, label }) => <div key={key}>
            <h4>{label}</h4>
            <div className="admin-ocr-transcription">{review.recognized_sections?.[key] ?? "저장된 판독 원문이 없습니다."}</div>
          </div>)}
        </section>
        <AdminOcrTrainingForm
          key={`${review.review_id}:${review.version_number}`}
          review={review}
          photoReady={Boolean(imageUrl) && !photoError && !imageFailed}
        />
      </div>
    </div>
  </section>;
}
