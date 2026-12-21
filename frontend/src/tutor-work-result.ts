// 화면의 풀이와 서버 근거만 대조하고 숙달 인정과 새 학습 경로 결정은 서버에 위임
type Verification = {
  judgement: string; completion?: string; action?: string;
  first_error_step_id?: string | null; earliest_unresolved_step_id?: string | null;
};
type Review = { status: string; input_key?: string; work_fingerprint?: string };

export function verifiedResult(check?: Verification | null) {
  return check?.judgement === 'correct' && check.completion === 'complete' &&
    check.action !== 'unsupported' && !check.first_error_step_id && !check.earliest_unresolved_step_id;
}

export function sameReview(saved?: Review | null, submitted?: Review | null) {
  return saved?.status === 'completed' && submitted?.status === 'completed' &&
    submitted.input_key === saved.input_key && submitted.work_fingerprint === saved.work_fingerprint;
}
