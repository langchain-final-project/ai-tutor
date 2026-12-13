import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, createApi } from '../src/api/client.ts';
import { createQuestionApi } from '../src/question/api.ts';
import { emptyDraft, newQuestionAction, nextLearningReady, parseDraft, reconcilePending, reviewedCurrent, solvedCurrent, tombstone } from '../src/question/state.ts';
import { notes, performance, independentSuccess } from '../src/learning/model.ts';
import { continueItems } from '../src/study/model.ts';

const step = { id: 'answer', text: 'x=40°', state: 'active' };
const completion = { status: 'completed', input_key: 'photo-version-2', work_fingerprint: 'work-v1', source: 'ai_review', verified: false };
const event = { id: 1, intent: 'submit', student_text: '', steps: [step], response: {
  action: 'tutor_complete', message: '이번 문제의 튜터링을 마쳤어요.', visual_tutoring: completion,
  verification: { judgement: 'undetermined', completion: 'unknown' },
} };
const source = () => ({ id: 7, is_current: true, alternative_practice: true, state: { solved: false, independent_verified: false, visual_tutoring: completion }, events: [event] });
const recommendations = { available: false, reason: '같은 유형의 문제은행 문항으로 연습을 이어갈 수 있어요.', bank_recommendations: {
  type_code: '7201001', type_name: '도형', source: 'problem_bank', type_is_provisional: true,
  mastery_claim: false, requires_input_confirmation: true,
  items: [{ question_id: 'question-42', question_text: '각 x의 크기를 구하여라.', type_code: '7201001', type_name: '도형', selection_reason: '같은 유형' }],
} };

test('SOL completion unlocks next learning without promoting it to verified independent success', () => {
  const s = source();
  assert.equal(reviewedCurrent(s, [step], ''), true);
  assert.equal(nextLearningReady(s, [step], ''), true);
  assert.equal(solvedCurrent(s, [step], ''), false);
  assert.equal(s.state.solved, false);
  assert.equal(s.state.independent_verified, false);
  assert.equal(newQuestionAction({ ...emptyDraft(), stage: 'solve', sessionId: 7, steps: [step] }, s), 'confirm');
});

test('edited, deleted, unsent, superseded and incompletely reviewed work cannot reuse SOL completion', () => {
  const s = source();
  for (const [snapshot, steps, entry] of [
    [s, [{ ...step, text: 'x=50°' }], ''], [s, tombstone([step], step.id), ''], [s, [step], 'new work'],
    [{ ...s, is_current: false }, [step], ''],
    [{ ...s, state: { ...s.state, visual_tutoring: { ...completion, status: 'in_progress' } } }, [step], ''],
    [{ ...s, state: { ...s.state, visual_tutoring: { ...completion, input_key: 'new-problem-version' } } }, [step], ''],
    [{ ...s, state: { ...s.state, visual_tutoring: { ...completion, work_fingerprint: 'new-work' } } }, [step], ''],
    [{ ...s, events: [event, { ...event, response: { action: 'undetermined' } }] }, [step], ''],
  ]) assert.equal(nextLearningReady(snapshot, steps, entry), false);
});

test('opening an answer alone never completes tutoring, but preserves an earlier matching completion', () => {
  const answer = { ...event, intent: 'answer', response: { action: 'answer', message: '40°' } };
  assert.equal(reviewedCurrent({ ...source(), events: [answer] }, [step], ''), false);
  assert.equal(reviewedCurrent({ ...source(), events: [event, answer] }, [step], ''), true);
});

test('a student-ended session alone cannot unlock a verified learning transition', () => {
  const s = { ...source(), state: { solved: false, session_end: { reason: 'student' } } };
  assert.equal(nextLearningReady(s, [step], ''), false);
  assert.equal(solvedCurrent(s, [step], ''), false);
  assert.equal(nextLearningReady(s, [step], 'unsubmitted change'), false);
});

test('saved SOL work is labeled as reviewed rather than unfinished or independently mastered', () => {
  const s = { ...source(), submission_id: 10, created_at: '2026-12-13T11:00:00Z', attempt_mode: 'practice', can_submit: true };
  assert.equal(performance(s), 'AI 검토 완료');
  assert.equal(notes([s], [])[0].description, '다음 학습을 이어갈 수 있어요');
  assert.equal(continueItems([], [s])[0].stage, '다음 학습 확인');
  assert.equal(independentSuccess({ ...s, attempt_mode: 'independent' }, []), false);
});

test('review scheduling survives a stored pending request and server-side request recovery', () => {
  const pending = { request_id: 'saved-request-123', expected_revision: 3, intent: 'hint', student_text: '', steps: [step], schedule_review: true };
  const s = { ...source(), revision: 3, events: [], pending_request: { ...pending, status: 'running' } };
  const restored = reconcilePending(s, null);
  assert.deepEqual(restored, pending);
  const draft = { ...emptyDraft(), stage: 'solve', sessionId: 7, steps: [step], pending: restored };
  assert.deepEqual(parseDraft(JSON.stringify(draft)).pending, pending);
});

test('recommendations remain available when the legacy generator reports available=false and has no path', async () => {
  const calls = [];
  const q = createQuestionApi({ get: async route => {
    calls.push(route);
    if (route.endsWith('/learning-path')) throw new ApiError(404, 'no path');
    return recommendations;
  } });
  const result = await q.learning(7);
  assert.equal(result.path, null);
  assert.deepEqual(result.availability, recommendations);
  assert.deepEqual(calls.sort(), ['/tutor-sessions/7/learning-availability', '/tutor-sessions/7/learning-path']);
});

test('scheduled reviews and immediate similar-problem recommendations are both loaded', async () => {
  const path = { id: 9, policy_version: 'help-review-1-3-7-v1', review_count: 0, next_action: { available: false } };
  const q = createQuestionApi({ get: async route => route.endsWith('/learning-path') ? path : recommendations });
  assert.deepEqual(await q.learning(7), { path, availability: recommendations });
});

test('a learning lookup error is propagated for a visible retry instead of being treated as no recommendation', async () => {
  for (const status of [401, 503]) {
    const q = createQuestionApi({ get: async route => {
      if (route.endsWith('/learning-path')) throw new ApiError(status, 'failure');
      return recommendations;
    } });
    await assert.rejects(q.learning(7), error => error instanceof ApiError && error.status === status);
  }
});

test('opening a bank problem uses the authenticated existing API and requests a reusable tutor session', async () => {
  const calls = [];
  let saved = JSON.stringify({ token: 'test-only-session', expiresAt: Date.now() + 120000 });
  const api = createApi('https://api.example.test', { read: async () => saved, save: async value => { saved = value; }, clear: async () => { saved = null; } }, async (url, init) => {
    if (url.endsWith('/me')) return Response.json({ user_id: 'learner' });
    calls.push({ route: new URL(url).pathname, init });
    return Response.json({ submission_id: 14, session_id: 18 });
  });
  await api.restore();
  const q = createQuestionApi(api);
  for (let n = 0; n < 2; n++) assert.deepEqual(await q.openBankRecommendation(7, 'question-42'), { submission_id: 14, session_id: 18 });
  assert.equal(calls.length, 2);
  for (const call of calls) {
    assert.equal(call.route, '/tutor-sessions/7/bank-recommendations/question-42/open');
    assert.equal(call.init.headers.Cookie, 'didgo_session=test-only-session');
    assert.deepEqual(JSON.parse(call.init.body), { start_tutor: true });
  }
});
