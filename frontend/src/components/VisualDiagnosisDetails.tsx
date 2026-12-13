import type { TutorEvent } from "../api/tutorSession";
import { TutorText } from "./TutorText";

const errors = {
  none: "오류를 특정할 근거 없음", visual_reading: "그림 조건 해석 확인 필요",
  calculation: "계산 확인 필요", concept_application: "개념 적용 확인 필요", insufficient_evidence: "진단 근거 부족",
  answer_format: "최종 답의 표현 확인 필요",
};
const understanding = {
  needs_check: "확인 질문 필요", recheck_needed: "추가 확인 필요", provisional_progress: "확인 응답에서 진전 관찰 · 숙달 미확정",
};

export function VisualDiagnosisDetails({ event }: { event: TutorEvent }) {
  const diagnosis = event.response.visual_diagnosis;
  if (!diagnosis) return null;
  const stepNumber = event.steps.findIndex(step => step.id === diagnosis.step_id) + 1;
  return <details className="tutor-details">
    <summary>{event.response.review_mode === 'text' ? '문제 조건과 개념 확인 기록' : '그림 조건과 개념 확인 기록'}</summary>
    <p className="solution-help">{errors[diagnosis.error_kind]}{stepNumber > 0 ? ` · 풀이 ${stepNumber}번 줄` : ""}</p>
    {diagnosis.reason && <TutorText text={diagnosis.reason} generated />}
    {event.response.visual_review?.steps.filter(step => step.judgement === "undetermined" && step.role !== "question").map(step => <p className="solution-help" key={step.step_id}>
      풀이 {event.steps.findIndex(item => item.id === step.step_id) + 1}번 줄: <TutorText text={step.reason} inline />
    </p>)}
    {event.response.visual_review?.steps.filter(step => step.superseded_by_step_id).map(step => <p className="solution-help" key={step.step_id}>
      풀이 {event.steps.findIndex(item => item.id === step.step_id) + 1}번 줄의 이전 오류 → {event.steps.findIndex(item => item.id === step.superseded_by_step_id) + 1}번 줄에서 수정 · 현재 오류에서 제외
    </p>)}
    {diagnosis.student_interpretation && <p>내 풀이에서 읽힌 조건: <TutorText text={diagnosis.student_interpretation} inline /></p>}
    {diagnosis.conditions.length > 0 && <ul>{diagnosis.conditions.map(condition => <li key={condition.id}>
      <TutorText text={condition.statement} inline />
      <p className="solution-help">{condition.source === "image" ? "그림" : "본문"} 근거: <TutorText text={condition.evidence} inline /> · {condition.uncertain ? "판독 확인 필요" : "AI가 읽은 조건 · 미검증"}</p>
    </li>)}</ul>}
    {event.response.numeric_checks?.map((check, index) => <p className="solution-help" key={index}>
      숫자 등식 계산: {check.judgement === "correct" ? "양쪽 값 일치" : "양쪽 값 불일치"}
      {event.response.visual_review?.steps.some(step => step.step_id === check.step_id && step.superseded_by_step_id) ? " · 수정 전 기록" : ""} · 그림 해석과 개념 이해 판정은 별도
    </p>)}
    {event.response.visual_understanding?.map((concept, index) => <p key={index}>
      {concept.name}: {understanding[concept.status]} · 확인 응답 {concept.check_count}회
    </p>)}
    {event.response.visual_check && <p>확인 질문에 대한 응답: {{ correct: "AI 검토상 타당", incorrect: "다시 확인 필요", undetermined: "판단 보류" }[event.response.visual_check.judgement]} · 개념 숙달 판정은 별도</p>}
    <p className="solution-help">개념 기록은 AI 검토에 따른 잠정 기록이며, 한 번의 오답으로 개념 미이해를 확정하지 않아요.</p>
  </details>;
}
