import { feedbackStatuses, type Step, type StepFeedback, type TutorResponse } from './types.ts';

type Lines = Map<string, Pick<StepFeedback, 'status' | 'label'>>;
const unreviewed = { status: 'unreviewed', label: '검토 전' } as const;

// A partial or ambiguous server response must never pick up a second verdict from legacy fields.
function serverLines(steps: Step[], feedback: StepFeedback[]) {
  const byId = new Map<string, StepFeedback | null>();
  for (const row of feedback) {
    if (row?.step_id) byId.set(row.step_id, byId.has(row.step_id) ? null : row);
  }
  const lines: Lines = new Map();
  for (const { id } of steps) {
    const row = byId.get(id);
    lines.set(id, row && feedbackStatuses.includes(row.status) && typeof row.label === 'string' && row.label.trim()
      ? { status: row.status, label: row.label } : unreviewed);
  }
  return lines;
}

// Older snapshots have no step_feedback. Only verified steps before a gap can be green or red.
function legacyVerification(steps: Step[], check: TutorResponse['verification']) {
  const lines: Lines = new Map();
  const rows = new Map(check?.steps?.map(row => [row.step_id, row]));
  let blocked = false;
  for (const { id, state } of steps) {
    const row = rows.get(id);
    if (!check) {
      lines.set(id, unreviewed);
    } else if (state === 'uncertain' || id === check.earliest_unresolved_step_id || row?.judgement === 'undetermined') {
      lines.set(id, { status: 'uncertain', label: '인식·판정 확인 필요' });
      blocked = true;
    } else if (!row || row.skipped) {
      lines.set(id, unreviewed);
      if (!row) blocked = true;
    } else if (blocked) {
      lines.set(id, { status: 'review', label: '앞줄 수정·확인 후 재검토' });
    } else if (id === check.first_error_step_id && row.judgement === 'incorrect') {
      lines.set(id, { status: 'first_error', label: '처음 틀린 줄' });
      blocked = true;
    } else if (row.judgement === 'correct') {
      lines.set(id, { status: 'correct', label: '여기까지 맞음' });
    } else {
      lines.set(id, { status: 'review', label: '확인 필요' });
      blocked = true;
    }
  }
  return lines;
}

// A checked equality does not prove the rest of a line or a whole answer.
function legacyReview(steps: Step[], review: NonNullable<TutorResponse['visual_review']>, checks: TutorResponse['numeric_checks']) {
  const lines: Lines = new Map();
  const observations = new Map(review.steps.map(row => [row.step_id, row]));
  const numeric = new Map<string, 'correct' | 'incorrect' | 'ocr'>();
  for (const check of checks ?? []) {
    if (check.verified !== true || check.scope !== 'numeric_equality_only' || !check.step_id) continue;
    const previous = numeric.get(check.step_id);
    if (check.ignored_as_ocr_mismatch || check.input_source === 'ocr_transcription') numeric.set(check.step_id, 'ocr');
    else if (!previous || previous === 'correct') numeric.set(check.step_id, check.judgement);
  }
  for (const { id, state } of steps) {
    const ai = observations.get(id);
    const calculation = numeric.get(id);
    if (state === 'uncertain' || ai?.role === 'ocr_candidate' || calculation === 'ocr') {
      lines.set(id, { status: 'uncertain', label: '인식 내용 확인 필요' });
    } else if (ai?.superseded_by_step_id || ai?.role === 'question') {
      lines.set(id, { status: 'unreviewed', label: ai.superseded_by_step_id ? '수정 전 기록' : '질문' });
    } else if (calculation) {
      lines.set(id, { status: 'review', label: calculation === 'incorrect' ? '계산 결과 확인 필요' : '계산식만 확인했어요' });
    } else {
      lines.set(id, { status: !ai || ai.judgement === 'undetermined' ? 'uncertain' : 'review', label: '확인 필요' });
    }
  }
  return lines;
}

export function visibleWork(step: Step) {
  return step.state !== 'deleted' && !step.id.startsWith('ink-image-') && (!!step.text.trim() || step.state === 'uncertain');
}

export function practiceFeedback(steps: Step[], response: TutorResponse) {
  const visible = steps.filter(visibleWork);
  const review = response.visual_review;
  const showAi = review?.verified === false && response.action !== 'ask_confirmation'
    && response.verification?.action === 'unsupported' && !response.verification.steps?.length;
  const items = (showAi ? review.item_reviews ?? [] : []).map(item => ({
    id: item.item_id, label: item.label,
    result: item.judgement === 'correct' ? item.complete ? '풀이가 타당해 보여요' : '풀이 과정 확인 필요'
      : item.judgement === 'not_answered' ? '아직 답하지 않음' : '다시 확인 필요',
  }));
  const rows = response.step_feedback;
  if (rows !== undefined) return { lines: serverLines(visible, Array.isArray(rows) ? rows : []), items };
  const lines = showAi && review.steps?.length
    ? legacyReview(visible, review, response.numeric_checks)
    : legacyVerification(visible, response.verification);
  return { lines, items };
}
