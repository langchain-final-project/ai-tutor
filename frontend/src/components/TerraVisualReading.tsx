import type { Submission } from "../api/problemOcr"

export function TerraVisualReading({ pack }: { pack: NonNullable<Submission["problem_package"]> }) {
  if (pack.visual_readings === undefined) return null
  if (pack.visual_review_status === "not_applicable") return null
  const facts = pack.visual_conditions ?? pack.visual_facts ?? []
  const issues = pack.validation?.issues ?? []
  return (
    <section className="review-section" aria-label="그림에서 읽은 조건">
      <h2>그림에서 읽은 조건</h2>
      <p className="review-help">자동으로 읽은 후보 조건이에요. 빠뜨리거나 잘못 읽은 내용이 있는지 원본 그림과 비교해 주세요.</p>
      <p className="review-quality-warning" role="status">그림 조건은 아직 검증되지 않았어요. 본문 확인 완료만으로 그림 조건이 승인되지는 않아요.</p>
      {issues.length > 0 && (
        <ul>{issues.map((issue, index) => <li key={index}>{issue.message}</li>)}</ul>
      )}
      {facts.length === 0 ? <p className="review-help">저장된 그림 조건이 없어요. 원본 그림에서 확인해 주세요.</p> : (
        <ul>{facts.map((value, index) => {
          if (!value || typeof value !== "object" || Array.isArray(value)) {
            return <li key={index}>조건 형식을 확인해 주세요.</li>
          }
          const fact = value as Record<string, unknown>
          const label = typeof fact.target === "string" ? fact.target : "미확정 대상"
          const description = typeof fact.value === "string" ? fact.value : "판독 불가"
          const unit = typeof fact.unit === "string" ? fact.unit : ""
          const visualIndex = pack.visuals.findIndex(visual => visual.asset_id === (fact.image_id ?? fact.asset_id))
          return <li key={index}>{visualIndex >= 0 ? `이미지 ${visualIndex + 1} · ` : ""}{label}: {description}{unit ? ` ${unit}` : ""}
            {fact.status === "uncertain" ? " (미확정)" : " (후보)"}</li>
        })}</ul>
      )}
    </section>
  )
}
