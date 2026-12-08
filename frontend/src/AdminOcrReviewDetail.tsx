import type { ComponentProps } from "react";
import { AdminOcrReviewDetail as AdminOcrFullReview } from "./AdminOcrFullReview";
import { AdminOcrTrainingForm } from "./AdminOcrTrainingForm";

const finishLabels: Record<string, string> = {
  repetition: "반복 출력 감지",
  length: "출력 길이 제한",
  stop: "출력 종료",
  error: "호출 오류",
  limit: "실행 제한",
  incomplete: "출력 미완료",
};

type Props = Omit<ComponentProps<typeof AdminOcrFullReview>, "renderModelReview">;

export function AdminOcrReviewDetail(props: Props) {
  const { review } = props;
  const attempts = review.ocr_model_attempts ?? [];
  const hasFailure = review.status === "failed" || attempts.some((attempt) => attempt.status === "failed");
  return <AdminOcrFullReview {...props} renderModelReview={(photoReady) => <>
    {hasFailure && <section className="admin-ocr-panel admin-ocr-audit" aria-label="OCR 실패 및 재시도 기록">
      <h3>모델 실행 기록 · 중간 출력</h3>
      <p className="admin-ocr-help">실패한 출력은 완성된 OCR 원문이나 학습 정답으로 사용하지 않습니다. 최근 20개 인식 시도의 기록입니다.</p>
      {attempts.map((attempt, index) => {
        const model = attempt.provider === "qwen" ? "Qwen" : attempt.provider === "omniedu" ? "OmniEdu" : attempt.model;
        return <details key={`${attempt.ocr_result_id}-${attempt.provider}-${index}`}>
          <summary>{model} · {attempt.status === "failed" ? "실패" : "완료"} · 기록 #{attempt.ocr_result_id}</summary>
          {!!attempt.finish_reasons.length && <p>종료 사유: {attempt.finish_reasons.map((reason) => finishLabels[reason] ?? reason).join(", ")}</p>}
          {!!attempt.issues.length && <ul>{attempt.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul>}
          <pre className="admin-ocr-transcription">{attempt.text || "저장된 중간 출력이 없습니다."}</pre>
        </details>;
      })}
    </section>}
    {review.ocr_training_available !== false &&
      <AdminOcrTrainingForm key={`${review.review_id}:${review.version_number}`} review={review} photoReady={photoReady} />}
  </>} />;
}
