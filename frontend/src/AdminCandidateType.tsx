import type { OcrReview } from "./adminOcrApi";

export function candidateTypeLabel(review: OcrReview): string {
  const match = review.type_match;
  const selected = match?.selected_type;
  if (!selected) return match ? "유형 자동분류 보류" : "유형분류 대기";
  const source = match.method === "manual" ? "선택 유형"
    : match.is_provisional ? "자동 추정 유형" : "자동분류 유형";
  return `${source}: ${selected.source_topic_name}`;
}

export function AdminCandidateType({ review }: { review: OcrReview }) {
  if (!review.candidate_status) return null;
  const match = review.type_match;
  const scope = match?.scope;
  const unit = [scope?.grade ? `${scope.grade}학년` : "", scope?.semester ? `${scope.semester}학기` : "", scope?.unit_name].filter(Boolean).join(" · ");
  return <section className="admin-ocr-panel" aria-label="문제 후보의 기존 유형분류 결과">
    <h3>{candidateTypeLabel(review)}</h3>
    {unit && <p>{unit}</p>}
    {match?.selected_type && <p className="admin-ocr-meta">유형 코드 {match.selected_type.source_topic_code} · 입력 버전 {match.input_version_number}</p>}
    <p className="admin-ocr-help">난이도는 미확정입니다. 유형은 학생이 문제 내용을 확인한 뒤 저장된 분류 결과를 함께 사용합니다.</p>
    {match && review.admin_revision > 0 && <p className="admin-ocr-help">표시된 유형은 관리자 교정 전 학생 입력을 기준으로 합니다. 교정으로 문제 조건이 바뀌면 유형도 달라질 수 있습니다.</p>}
    {!match && <p className="admin-ocr-help">아직 저장된 유형분류 결과가 없습니다. 학생의 문제 확인과 유형분류가 완료되면 여기에 표시됩니다.</p>}
    {match && !match.selected_type && match.reasons.length > 0 && <p className="admin-ocr-help">{match.reasons[0]}</p>}
  </section>;
}
