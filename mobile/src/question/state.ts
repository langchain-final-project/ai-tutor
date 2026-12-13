import type { PhotoAsset } from './api';
import { practiceFeedback } from './stepFeedback.ts';
import type { Step, TutorEvent, TutorIntent, TutorResponse, TutorSnapshot, TutorState, TutorTurn } from './types';
export type QuestionDraft = {
  version: 1; stage: 'input' | 'review' | 'solve'; mode: 'photo' | 'text';
  text: string; reviewText: string; submissionId?: number; jobId?: string; sessionId?: number;
  choiceId?: string; targetText: string; steps: Step[]; entry: string; followUp: string;
  pending: TutorTurn | null; ignoredRequestId?: string;
  origin?: 'question' | 'today' | 'continue' | 'learning';
  photoAsset?: PhotoAsset; photoRequestedAt?: number; photoRecovered?: boolean; photoRecoveryNotice?: string;
};
export const emptyDraft = (): QuestionDraft => ({ version: 1, stage: 'input', mode: 'photo', text: '', reviewText: '', targetText: '', steps: [], entry: '', followUp: '', pending: null,
  submissionId: undefined, sessionId: undefined, jobId: undefined, choiceId: undefined, ignoredRequestId: undefined, origin: 'question',
  photoAsset: undefined, photoRequestedAt: undefined, photoRecovered: undefined, photoRecoveryNotice: undefined });
export const newId = () => `m_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 14)}`;
export function parseDraft(raw: string | null): QuestionDraft {
  try {
    const d = JSON.parse(raw || 'null') as QuestionDraft;
    if (!d || d.version !== 1 || !['input', 'review', 'solve'].includes(d.stage) || !['photo', 'text'].includes(d.mode)) return emptyDraft();
    if (d.origin && !['question', 'today', 'continue', 'learning'].includes(d.origin)) return emptyDraft();
    if (![d.text, d.reviewText, d.targetText, d.entry].every(x => typeof x === 'string' && x.length <= 24000)) return emptyDraft();
    if (d.followUp !== undefined && (typeof d.followUp !== 'string' || d.followUp.length > 10000)) return emptyDraft();
    if (!validSteps(d.steps) || [d.submissionId, d.sessionId].some(x => x !== undefined && (!Number.isSafeInteger(x) || x < 1))) return emptyDraft();
    if (d.photoAsset !== undefined && !validPhotoAsset(d.photoAsset)) d.photoAsset = undefined;
    if (d.photoRequestedAt !== undefined && (!Number.isSafeInteger(d.photoRequestedAt) || d.photoRequestedAt < 0)) d.photoRequestedAt = undefined;
    if (d.photoRecovered !== true) d.photoRecovered = undefined;
    if (typeof d.photoRecoveryNotice !== 'string' || d.photoRecoveryNotice.length > 1000) d.photoRecoveryNotice = undefined;
    if (d.stage === 'solve' && !d.sessionId || d.stage === 'review' && !d.submissionId) return emptyDraft();
    if (d.pending && (!/^[A-Za-z0-9_-]{8,100}$/.test(d.pending.request_id) || !validSteps(d.pending.steps) ||
      !['submit', 'hint', 'more_help', 'answer'].includes(d.pending.intent) || !Number.isSafeInteger(d.pending.expected_revision) || d.pending.expected_revision < 0 || typeof d.pending.student_text !== 'string')) return emptyDraft();
    return { ...emptyDraft(), ...d };
  } catch { return emptyDraft(); }
}
export function validPhotoAsset(value: unknown): value is PhotoAsset {
  if (!value || typeof value !== 'object') return false;
  const photo = value as PhotoAsset;
  return typeof photo.uri === 'string' && /^(file|content):\/\//.test(photo.uri) && photo.uri.length <= 8000
    && Number.isFinite(photo.width) && photo.width > 0 && Number.isFinite(photo.height) && photo.height > 0
    && (photo.fileSize === undefined || photo.fileSize === null || Number.isFinite(photo.fileSize) && photo.fileSize >= 0 && photo.fileSize <= 30 * 1024 * 1024);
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
  return event && sameWork(event.steps, steps) && event.response.tool_supported !== false ? event.response.verification : null;
}
export function solvedCurrent(snapshot: TutorSnapshot | null, steps: Step[], entry: string) {
  const check = currentVerification(snapshot, steps);
  return !!snapshot?.is_current && !!snapshot.state.solved && !entry.trim() &&
    check?.judgement === 'correct' && check.completion === 'complete' && check.action !== 'unsupported' &&
    !check.first_error_step_id && !check.earliest_unresolved_step_id;
}

// Older mobile consumers can open the server-approved alternative practice,
// but AI line feedback by itself cannot establish completion.
export function reviewedCurrent(snapshot: TutorSnapshot | null, steps: Step[], entry: string) {
  const completion = snapshot?.state.visual_tutoring;
  if (!snapshot?.is_current || snapshot.alternative_practice !== true || entry.trim() || completion?.status !== 'completed') return false;
  const event = lastSubmitted(snapshot), reviewed = event?.response.visual_tutoring;
  return !!event && sameWork(event.steps, steps) && reviewed?.status === 'completed'
    && reviewed.input_key === completion.input_key && reviewed.work_fingerprint === completion.work_fingerprint;
}
export function tutoringCompleteCurrent(snapshot: TutorSnapshot | null, steps: Step[], entry: string) {
  return solvedCurrent(snapshot, steps, entry) || reviewedCurrent(snapshot, steps, entry);
}
export function nextLearningReady(snapshot: TutorSnapshot | null, steps: Step[], entry: string) {
  return tutoringCompleteCurrent(snapshot, steps, entry);
}

export function completionTitle(state: TutorState, solved: boolean, reviewOnly: boolean) {
  if (reviewOnly || (!state.solved && state.visual_tutoring?.status === 'completed')) return 'AI 검토를 마쳤어요';
  if (!solved) return '이번 학습을 마쳤어요';
  const assisted = !['solved_without_recorded_help', 'independent_verified', 'review_verified'].includes(state.learning_status ?? '')
    && (state.assisted || state.answer_revealed || (state.hint_count ?? 0) > 0);
  return assisted ? '도움을 받아 해결했어요' : '현재 문제의 풀이를 확인했어요';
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

// Line feedback is presentation only. Completion and independent success come from the session.
export function practiceReview(snapshot: TutorSnapshot | null, draft: QuestionDraft) {
  if (!snapshot?.is_current || snapshot.id !== draft.sessionId || snapshot.pending_request?.status === 'running' ||
      draft.pending || draft.entry.trim() ||
      (snapshot.attempt_mode ?? 'practice') !== 'practice') return null;
  const event = lastSubmitted(snapshot);
  if (!event || !sameWork(event.steps, draft.steps)) return null;
  return practiceFeedback(draft.steps, event.response);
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
  if (draft.stage === 'input' && !draft.text.trim() && !draft.entry.trim() && !draft.submissionId && !draft.jobId && !draft.sessionId && !hasPhoto && !draft.photoAsset && !draft.photoRequestedAt) return 'reset';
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
