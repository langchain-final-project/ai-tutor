import type { Step, TutorEvent, TutorIntent, TutorResponse, TutorSnapshot, TutorTurn } from './types';
export type QuestionDraft = {
  version: 1; stage: 'input' | 'review' | 'solve'; mode: 'photo' | 'text';
  text: string; reviewText: string; submissionId?: number; jobId?: string; sessionId?: number;
  choiceId?: string; targetText: string; steps: Step[]; entry: string; followUp: string;
  pending: TutorTurn | null; ignoredRequestId?: string;
  origin?: 'question' | 'today' | 'continue' | 'learning';
};
export const emptyDraft = (): QuestionDraft => ({ version: 1, stage: 'input', mode: 'photo', text: '', reviewText: '', targetText: '', steps: [], entry: '', followUp: '', pending: null,
  submissionId: undefined, sessionId: undefined, jobId: undefined, choiceId: undefined, ignoredRequestId: undefined, origin: 'question' });
export const newId = () => `m_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 14)}`;
export function parseDraft(raw: string | null): QuestionDraft {
  try {
    const d = JSON.parse(raw || 'null') as QuestionDraft;
    if (!d || d.version !== 1 || !['input', 'review', 'solve'].includes(d.stage) || !['photo', 'text'].includes(d.mode)) return emptyDraft();
    if (d.origin && !['question', 'today', 'continue', 'learning'].includes(d.origin)) return emptyDraft();
    if (![d.text, d.reviewText, d.targetText, d.entry].every(x => typeof x === 'string' && x.length <= 24000)) return emptyDraft();
    if (d.followUp !== undefined && (typeof d.followUp !== 'string' || d.followUp.length > 10000)) return emptyDraft();
    if (!validSteps(d.steps) || [d.submissionId, d.sessionId].some(x => x !== undefined && (!Number.isSafeInteger(x) || x < 1))) return emptyDraft();
    if (d.stage === 'solve' && !d.sessionId || d.stage === 'review' && !d.submissionId) return emptyDraft();
    if (d.pending && (!/^[A-Za-z0-9_-]{8,100}$/.test(d.pending.request_id) || !validSteps(d.pending.steps) ||
      !['submit', 'hint', 'more_help', 'answer'].includes(d.pending.intent) || !Number.isSafeInteger(d.pending.expected_revision) || d.pending.expected_revision < 0 || typeof d.pending.student_text !== 'string')) return emptyDraft();
    return { ...emptyDraft(), ...d };
  } catch { return emptyDraft(); }
}
function validSteps(steps: Step[]) {
  return Array.isArray(steps) && steps.length <= 100 && steps.every(s => s && typeof s.id === 'string' && s.id.length > 0 && s.id.length <= 100 && typeof s.text === 'string' && s.text.length <= 10000 && ['active', 'deleted', 'uncertain'].includes(s.state)) && new Set(steps.map(s => s.id)).size === steps.length;
}
export function sameWork(a: Step[], b: Step[]) {
  return a.length === b.length && a.every((s, i) => s.id === b[i].id && s.text === b[i].text && s.state === b[i].state);
}
export function lastSubmitted(snapshot: TutorSnapshot): TutorEvent | undefined {
  return [...snapshot.events].reverse().find(e => e.intent === 'submit');
}
export function currentVerification(snapshot: TutorSnapshot | null, steps: Step[]) {
  if (!snapshot) return null;
  const event = lastSubmitted(snapshot);
  return event && sameWork(event.steps, steps) ? event.response.verification : null;
}
export function solvedCurrent(snapshot: TutorSnapshot | null, steps: Step[], entry: string) {
  const check = currentVerification(snapshot, steps);
  return !!snapshot?.state.solved && !entry.trim() && check?.judgement === 'correct' && check.completion === 'complete';
}
export function prepareTurn(snapshot: TutorSnapshot, draft: QuestionDraft, intent: TutorIntent, question = false): TutorTurn {
  if (snapshot.id !== draft.sessionId) throw new Error('현재 문제의 풀이를 다시 불러와 주세요.');
  const steps = [...draft.steps];
  const studentText = question && intent === 'more_help' ? draft.followUp.trim() : '';
  if (intent === 'submit' && draft.entry.trim()) steps.push({ id: newId(), text: draft.entry.trim(), state: 'active' });
  if (steps.length > 100 || steps.reduce((n, s) => n + s.text.length, studentText.length) > 24000)
    throw new Error('풀이를 100줄, 24000자 이내로 정리해 주세요.');
  if (intent === 'submit' && !steps.some(s => s.state !== 'deleted' && s.text.trim()))
    throw new Error('풀이 한 줄을 입력해 주세요. 막혔다면 힌트 보기를 눌러 주세요.');
  if (question && !studentText) throw new Error('궁금한 점을 입력해 주세요.');
  const reference = snapshot.state.last_notebook?.request_id;
  return { request_id: newId(), expected_revision: snapshot.revision, intent, student_text: studentText, steps,
    ...(reference && { notebook_ref: reference, work_input_mode: 'keyboard' as const }) };
}

export function alternativeCurrent(snapshot: TutorSnapshot | null, draft: QuestionDraft) {
  const event = snapshot?.events.at(-1);
  return !!snapshot?.alternative_practice && snapshot.is_current && snapshot.can_submit !== false &&
    draft.sessionId === snapshot.id && !draft.entry.trim() && !draft.pending && !snapshot.pending_request &&
    event?.intent === 'submit' && sameWork(event.steps, draft.steps);
}

// A checked equality does not prove the rest of a line or a whole answer.
// Keep AI observations separate from tool checks, and never reveal assessment feedback.
export function practiceReview(snapshot: TutorSnapshot | null, draft: QuestionDraft) {
  if (!snapshot?.is_current || snapshot.id !== draft.sessionId || draft.pending || draft.entry.trim() ||
      snapshot.attempt_mode === 'independent' || snapshot.attempt_mode === 'review') return null;
  const event = lastSubmitted(snapshot);
  if (!event || !sameWork(event.steps, draft.steps)) return null;
  const response = event.response;
  const numeric = new Map<string, 'correct' | 'incorrect'>();
  for (const check of response.numeric_checks ?? []) {
    if (check.verified && check.scope === 'numeric_equality_only' && check.step_id && numeric.get(check.step_id) !== 'incorrect')
      numeric.set(check.step_id, check.judgement);
  }
  const review = response.visual_review;
  const showAi = review?.verified === false && response.action !== 'ask_confirmation'
    && response.verification?.action === 'unsupported' && !response.verification.steps?.length;
  const items = (showAi ? review.item_reviews ?? [] : []).map(item => ({
    id: item.item_id, label: item.label,
    result: item.judgement === 'not_answered' ? '아직 답하지 않음'
      : item.judgement === 'incorrect' ? '수정 필요'
      : item.judgement !== 'correct' ? '판단 보류' : item.complete ? '맞음' : '답은 맞음 · 풀이 확인 필요',
  }));
  const labels = new Map<string, string>();
  const checked = response.verification;
  let blocked = false;
  for (const step of draft.steps) {
    if (step.state === 'deleted') continue;
    const row = checked?.steps?.find(r => r.step_id === step.id);
    const ai = showAi ? review.steps.find(r => r.step_id === step.id) : undefined;
    if (step.state === 'uncertain' || ai?.role === 'ocr_candidate') labels.set(step.id, '인식 내용 확인 필요');
    else if (ai?.superseded_by_step_id || ai?.role === 'question') labels.set(step.id, ai.superseded_by_step_id ? '수정 전 기록' : '질문');
    else if (numeric.get(step.id) === 'incorrect') labels.set(step.id, '계산 결과 확인 필요');
    else if (row?.judgement === 'undetermined' || step.id === checked?.earliest_unresolved_step_id)
      labels.set(step.id, '인식·판정 확인 필요');
    else if (blocked && !showAi) labels.set(step.id, '앞줄 확인 후 재검토');
    else if (row?.judgement === 'incorrect' || step.id === checked?.first_error_step_id) labels.set(step.id, '다시 확인해 주세요');
    else if (row?.judgement === 'correct' && !row.skipped) labels.set(step.id, '여기까지 맞음');
    else if (numeric.get(step.id) === 'correct') labels.set(step.id, '계산식만 확인했어요');
    else if (ai) labels.set(step.id, ai.judgement === 'incorrect' ? 'AI 검토 · 다시 확인' : ai.judgement === 'correct' ? 'AI 검토 · 맞음' : 'AI 판정 보류');
    if (row?.judgement !== 'correct' && !row?.skipped || numeric.get(step.id) === 'incorrect') blocked = true;
  }
  return { numeric, items, labels, verification: checked };
}

export function reconcilePending(snapshot: TutorSnapshot, pending: TutorTurn | null, ignored?: string): TutorTurn | null {
  if (pending && snapshot.events.some(e => e.request_id === pending.request_id)) return null;
  if (pending && snapshot.revision > pending.expected_revision && snapshot.pending_request?.status !== 'running') return null;
  if (pending) return pending;
  const server = snapshot.pending_request;
  if (!server || server.status === 'stale' || server.request_id === ignored || !server.intent || server.expected_revision === undefined) return null;
  return { request_id: server.request_id, expected_revision: server.expected_revision, intent: server.intent, student_text: server.student_text ?? '', steps: server.steps ?? [],
    ...(server.notebook_ref && {notebook_ref: server.notebook_ref}),
    ...(server.notebook_reset && {notebook_reset: true}),
    ...(server.work_input_mode && {work_input_mode: server.work_input_mode}),
    ...(server.schedule_review && {schedule_review: true}) };
}

// Native storage retains only request metadata. Reattach the web notebook from
// the same pending server request in memory, never store its image data in the draft.
export function retryPayload(snapshot: TutorSnapshot, body: TutorTurn) {
  const pending = snapshot.pending_request;
  if (pending?.request_id === body.request_id && pending.expected_revision === body.expected_revision && pending.notebook)
    return { ...body, notebook: pending.notebook };
  return body;
}
export function tombstone(steps: Step[], id: string): Step[] {
  return steps.map(s => s.id === id ? { ...s, state: 'deleted' } : s);
}
export function reviewedPhotoLines<T extends Pick<Step, 'text' | 'state'>>(lines: T[]) {
  if (lines.some(line => line.state === 'uncertain')) return null;
  const active = lines.filter(line => line.state === 'active' && line.text.trim());
  return active.length ? active : null;
}
export function resumeWork(draft: QuestionDraft, snapshot: TutorSnapshot) {
  const same = draft.sessionId === snapshot.id;
  const ignoredRequestId = same ? draft.ignoredRequestId : undefined;
  const pending = reconcilePending(snapshot, same ? draft.pending : null, ignoredRequestId);
  return {
    steps: same ? draft.steps : pending?.steps ?? lastSubmitted(snapshot)?.steps ?? [],
    entry: same ? draft.entry : '', followUp: same ? draft.followUp : '', pending, ignoredRequestId,
  };
}

// A new-question shortcut must never silently discard unsubmitted work.
export function newQuestionAction(draft: QuestionDraft, snapshot: TutorSnapshot | null, hasPhoto = false): 'blocked' | 'reset' | 'confirm' {
  if (draft.pending || snapshot?.pending_request?.status === 'running') return 'blocked';
  if (draft.followUp.trim()) return 'confirm';
  if (snapshot?.id === draft.sessionId && solvedCurrent(snapshot, draft.steps, draft.entry)) return 'reset';
  if (draft.stage === 'input' && !draft.text.trim() && !draft.entry.trim() && !draft.submissionId && !draft.jobId && !draft.sessionId && !hasPhoto) return 'reset';
  return 'confirm';
}

type GuidanceEvent = {
  intent: string;
  response: Pick<TutorResponse, 'message' | 'guidance'> & {
    action?: string; reason?: string; verification?: { judgement: string; completion?: string } | null;
  };
};

export function guidanceKind(event: GuidanceEvent | null | undefined): 'hint' | 'notice' | null {
  if (!event || event.intent === 'answer' || !event.response.message.trim()) return null;
  if (event.response.guidance) return event.response.guidance.kind;
  if (['ask_confirmation', 'unsupported', 'request_attempt', 'retry', 'undetermined', 'select_target', 'tutor_complete', 'work_confirmation'].includes(event.response.action ?? '')) return 'notice';
  if (event.intent === 'hint' || event.intent === 'more_help' || ['error_hint', 'check_understanding'].includes(event.response.action ?? '') || event.response.verification?.judgement === 'incorrect') return 'hint';
  const { action, verification } = event.response;
  if (verification?.judgement === 'correct') {
    if (verification.completion === 'incomplete' && action === 'next_step') return 'hint';
    if (verification.completion === 'incomplete' && action === 'continue') return 'notice';
    return null;
  }
  if (['next_step', 'scaffold'].includes(action ?? '') && verification?.judgement === 'undetermined') return 'hint';
  return 'notice';
}

export function nextHintIntent(event: GuidanceEvent | null | undefined): 'hint' | 'more_help' | null {
  const response = event?.response;
  if (response?.guidance) return response.guidance.next_hint_intent;
  if (['complete', 'tutor_complete'].includes(response?.action ?? '')) return null;
  if (response?.reason === 'scaffold_already_shown') return null;
  if (response?.action === 'scaffold' && response.reason !== 'student_follow_up' && response.reason !== 'verified_concept_follow_up') return null;
  return guidanceKind(event) === 'hint' ? 'more_help' : 'hint';
}
