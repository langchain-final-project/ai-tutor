import type { UnitTypeMatch } from "../api/problemOcr";

export function typeCandidateLabel(type: { source_topic_code: string; source_topic_name: string }): string {
  const relation = type.source_topic_code === "7104024" ? "정비례"
    : type.source_topic_code === "7104038" ? "반비례" : null;
  return relation ? `${type.source_topic_name} (${relation})` : type.source_topic_name;
}

export function TypeCandidateList({ candidates }: { candidates: UnitTypeMatch["candidates"] }) {
  return <ul className="review-condition-list">
    {candidates.slice(0, 3).map((candidate) => <li className="review-condition-card" key={candidate.source_topic_code}>
      <p className="review-condition-label">{typeCandidateLabel(candidate)}</p>
      <p className="review-help">{candidate.scope
        ? `${candidate.scope.grade ? `중${candidate.scope.grade} · ` : ""}${candidate.scope.semester ? `${candidate.scope.semester}학기 · ` : ""}${candidate.scope.unit_name}`
        : "이 후보의 소속 단원 정보가 없습니다."}</p>
      {!!candidate.semantic_reasons?.length && <p className="review-help">
        {candidate.semantic_reasons.slice(0, 2).join(" ")}
      </p>}
    </li>)}
  </ul>;
}
