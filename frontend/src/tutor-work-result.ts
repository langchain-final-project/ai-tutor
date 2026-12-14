// This only matches server evidence to the displayed work. Completion here
// must never independently award mastery or authorize a new learning path.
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
