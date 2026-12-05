import { useEffect, useRef, useState } from "react";
import { ApiError } from "./auth";
import { addOcrTrainingSample, saveOcrReviewedSections } from "./adminOcrApi";
import type { OcrReview, OcrTrainingSampleResult, ReviewedSections } from "./adminOcrApi";
import { completeReview, fullReviewText, initialReviewSections, reviewFields } from "./utils/ocrReviewSections";

export function AdminOcrTrainingForm({ review, photoReady }: { review: OcrReview; photoReady: boolean }) {
  const [sections, setSections] = useState(() => initialReviewSections(review));
  const [reviewed, setReviewed] = useState(false);
  const [saving, setSaving] = useState<"save" | "queue" | null>(null);
  const [saved, setSaved] = useState<Pick<OcrTrainingSampleResult, "sample_id" | "status" | "target_scope"> | null>(
    review.reviewed_sample?.target_scope === "hybrid_full_transcription" ? review.reviewed_sample : null,
  );
  const [expectedSampleId, setExpectedSampleId] = useState(saved?.sample_id ?? null);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  useEffect(() => () => controllerRef.current?.abort(), []);

  const eligible = review.version_number !== null && review.recognized_equation !== null;
  const ready = eligible && photoReady && completeReview(sections) && !saving && !stale;
  const canQueue = ready && review.confirmed_at !== null && reviewed
    && saved?.status !== "queued" && saved?.status !== "trained";

  function edit(key: keyof ReviewedSections, value: string) {
    setSections((previous) => ({ ...previous, [key]: value }));
    setReviewed(false);
    setSaved(null);
    setError("");
  }

  async function persist(action: "save" | "queue") {
    if (!ready || (action === "queue" && !canQueue) || review.version_number === null || controllerRef.current) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setSaving(action);
    setError("");
    try {
      const operation = action === "queue" ? addOcrTrainingSample : saveOcrReviewedSections;
      const result = await operation(review.review_id, review.version_number, sections, controller.signal, expectedSampleId);
      if (!controller.signal.aborted) {
        setSaved(result);
        setExpectedSampleId(result.sample_id);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 409) setStale(true);
      setError(error instanceof Error ? error.message : "검수본을 저장하지 못했습니다.");
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
      if (!controller.signal.aborted) setSaving(null);
    }
  }

  return <section className="admin-ocr-panel" aria-labelledby="final-review-title">
    <h3 id="final-review-title">관리자 최종 검수본</h3>
    <p className="admin-ocr-help">
      원본 사진과 비교하여 본문과 모든 조건을 교정해 주세요. 해당 항목이 없음을 확인했다면 ‘없음’,
      흐려서 알 수 없다면 그 위치와 ‘판독 불가’를 적어 주세요. 저장되지 않은 원문은 빈칸으로 표시됩니다.
      OCR 원문과 학생 수정본은 따로 보존됩니다.
    </p>
    <form className="admin-ocr-review-editor" onSubmit={(event) => { event.preventDefault(); void persist("save"); }}>
      {reviewFields.map(({ key, label, rows }) => <label key={key} className="admin-ocr-review-field" htmlFor={`admin-final-${key}`}>
        <span>{label}</span>
        <textarea id={`admin-final-${key}`} value={sections[key]} rows={rows} maxLength={24000}
          disabled={Boolean(saving)} placeholder="원문이 없거나 저장되지 않았습니다. 사진을 확인해 직접 입력해 주세요."
          onChange={(event) => edit(key, event.currentTarget.value)} />
      </label>)}
      <p className="admin-ocr-help">제목 포함 전체 {fullReviewText(sections).length.toLocaleString()} / 24,000자</p>
      <label className="admin-ocr-review-check">
        <input type="checkbox" checked={reviewed} disabled={Boolean(saving) || !photoReady}
          onChange={(event) => setReviewed(event.currentTarget.checked)} />
        원본 사진과 본문·선택지·수식·표·그림 조건·판독 불가 항목을 모두 대조했습니다.
      </label>
      {!eligible && <p>완료된 OCR 결과와 학생 입력 버전이 필요합니다.</p>}
      {!photoReady && <p>원본 사진을 먼저 불러와 주세요.</p>}
      {review.confirmed_at === null && <p>검수본은 저장할 수 있습니다. 학습 데이터 등록은 학생 확인 완료 후 가능합니다.</p>}
      <div className="admin-ocr-review-actions">
        <button type="submit" disabled={!ready}>{saving === "save" ? "저장 중…" : "최종 검수본 저장"}</button>
        <button type="button" disabled={!canQueue} onClick={() => void persist("queue")}>
          {saving === "queue" ? "등록 중…" : "학습 데이터에 추가"}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {stale && <p>작성한 내용을 복사해 보관한 뒤 목록에서 문제를 다시 열어 최신 검수본과 비교해 주세요.</p>}
      {saved && <p role="status">{
        saved.status === "draft" ? "네 항목의 검수본을 저장했습니다. 아직 학습 대기 자료에는 포함되지 않습니다."
        : saved.status === "queued" ? "네 항목의 검수본이 학습 대기 자료에 등록되어 있습니다. 학습은 시작하지 않았습니다."
        : saved.status === "trained" ? "이미 학습에 사용된 검수본입니다. 수정하면 새 검수본으로 저장됩니다."
        : "학습 대기에서 제외된 검수본입니다."
      }</p>}
    </form>
  </section>;
}
