import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from '../src/api/client.ts';
import { createStudyApi } from '../src/study/api.ts';
import { continueItems, dateKey, newStudyQuestionParams, studyQuestionParams, todayItems } from '../src/study/model.ts';
import { nativeTutorHash } from '../src/tutor-web/model.ts';
import { emptyDraft } from '../src/question/state.ts';
import { readSessionDraft, saveQuestionDraft } from '../src/question/draft-storage.ts';

const now = Date.parse('2026-12-08T00:00:00+09:00');
const history = (id, mode = 'practice', status = 'active') => ({ session_id: id, mode, status, question_text: `problem ${id}`, outcome: { code: 'pending' } });
const path = (extra = {}) => ({ id: 1, revision: 4, source_session_id: 10, type: { code: 'test', name: '일차방정식' }, phase: 'review_due', status: 'in_progress', review_count: 0,
  review_due_at: '2026-12-07T18:00:00+09:00', next_action: { available: true, label: '복습', reason: '복습할 차례예요.' }, active_session_id: null, history: [], ...extra });
const session = (id, extra = {}) => ({ id, is_current: true, can_submit: true, attempt_mode: 'practice', state: { solved: false }, target_text: '2x+3=11', events: [], ...extra });

test('today keeps overdue reviews, excludes future and completed, and counts an active review', () => {
  const items = todayItems([
    path(), path({ id: 2, review_due_at: '2026-12-09T00:00:00+09:00', next_action: { available: false } }),
    path({ id: 3, status: 'completed', review_count: 3 }),
    path({ id: 4, phase: 'review', active_session_id: 44, history: [history(44, 'review')], review_due_at: '2026-12-08T00:00:00+09:00' }),
  ], now);
  assert.deepEqual(items.map(x => x.pathId), [1, 4]);
  assert.equal(items[0].overdue, true); assert.equal(items[1].overdue, false);
  assert.equal(items[1].sessionId, 44); assert.equal(items[0].reviewRound, 1);
});
test('Korean calendar dates handle UTC midnight boundaries', () => {
  assert.equal(dateKey('2026-12-07T15:00:00Z'), '2026-12-08');
  assert.equal(dateKey('2026-12-07T14:59:59Z'), '2026-12-07');
  assert.equal(dateKey('invalid'), '');
});
test('unavailable due reviews remain visible instead of becoming an empty day', () => {
  const items = todayItems([path({ status: 'unavailable', next_action: { available: false, reason: '문제 준비 중' } })], now);
  assert.equal(items.length, 1); assert.equal(items[0].disabled, true); assert.equal(items[0].reason, '문제 준비 중');
});
test('a verified review moves directly to the next scheduled round', () => {
  const due = '2026-12-09T00:00:00+09:00';
  const scheduled = path({ history: [history(42, 'review', 'completed')], mobile_review: {
    status: 'review_due', review_count: 1, last_completed_session_id: 42, due_at: due,
  } });
  assert.deepEqual(todayItems([scheduled], now), []);
  assert.deepEqual(continueItems([scheduled], [session(42, { state: { solved: true } })]), []);
  const next = todayItems([scheduled], Date.parse(due))[0];
  assert.equal(next.reviewRound, 2);
  assert.equal(next.sessionId, undefined);
});
test('resume uses the current phase once, excludes old path siblings and closed sessions', () => {
  const p = path({ phase: 'independent', active_session_id: 12, history: [history(11, 'practice', 'completed'), history(12, 'independent')] });
  const records = [session(10), session(11, { can_submit: false }), session(12, { attempt_mode: 'independent' }), session(90), session(91, { can_submit: false }), session(92, { is_current: false })];
  const items = continueItems([p], records);
  assert.deepEqual(items.map(x => x.sessionId), [12, 90]);
  assert.equal(items[0].stage, '힌트 없이 풀기');
});
test('a local question in recognition/review is resumable without creating another submission', () => {
  const draft={...emptyDraft(), stage: 'review', submissionId: 8, reviewText: '2x+3=11'};
  const items = continueItems([], [], draft);
  assert.equal(items[0].key, 'local-draft'); assert.equal(items[0].pathId, undefined); assert.equal(items[0].sessionId, undefined);
  assert.deepEqual(studyQuestionParams(items[0],'continue'),{session:'',origin:'continue',resume:'1',fresh:''});
  assert.equal(nativeTutorHash(draft),'#tutor/from-submission/8');
  assert.deepEqual(continueItems([],[],{...draft,sessionId:42}),[]);
  assert.equal(studyQuestionParams(items[0],'continue',42),null);
});
test('resume cannot open a local draft instead of a saved question or a missing review',()=>{
  const saved=continueItems([],[session(33)])[0];
  assert.deepEqual(studyQuestionParams(saved,'continue',33),{session:'33',origin:'continue',resume:'',fresh:''});
  assert.equal(studyQuestionParams(saved,'learning',17),null);
  assert.deepEqual(studyQuestionParams(saved,'learning',33),{session:'33',origin:'learning',resume:'',fresh:''});
  assert.deepEqual(newStudyQuestionParams('continue'),{session:'',origin:'continue',resume:'',fresh:'1'});
  const review=todayItems([path()],now)[0];
  assert.equal(studyQuestionParams(review,'today',undefined),null);
  assert.deepEqual(studyQuestionParams(review,'today',22),{session:'22',origin:'today',resume:'',fresh:''});
});
test('opening an in-progress review reuses its session without requesting next', async () => {
  const calls = []; const p = path({ mobile_review: { status: 'review_active' }, phase: 'review', active_session_id: 42, history: [history(42, 'review')] });
  const api = createStudyApi({ get: async path => { calls.push(['GET', path]); return p; }, post: async () => assert.fail('must not create a second review') });
  const value = await api.openPath(1); assert.equal(value.sessionId, 42); assert.equal(calls.length, 1);
});
test('opening after a completed practice creates the next step rather than reusing a closed session', async () => {
  const p = path({ phase: 'practice', active_session_id: 11, mobile_review: { status: 'learning' }, history: [history(11, 'practice', 'completed')] });
  const calls = [];
  const api = createStudyApi({ get: async () => p, post: async (route, body) => { calls.push({ route, body }); return { ...p, phase: 'independent', active_session_id: 12 }; } });
  assert.equal((await api.openPath(1)).sessionId, 12);
  assert.deepEqual(calls, [{ route: '/learning-paths/1/next', body: { expected_revision: 4 } }]);
});
test('a retry reads the newly created session before making any other next request', async () => {
  let advanced = false; let posts = 0;
  const p = path({ mobile_review: { status: 'review_due' } });
  const api = createStudyApi({ get: async () => advanced ? { ...p, phase: 'review', active_session_id: 42, history: [history(42, 'review')] } : p,
    post: async () => { posts++; advanced = true; throw new Error('response lost'); } });
  await assert.rejects(api.openPath(1));
  assert.equal((await api.openPath(1)).sessionId, 42); assert.equal(posts, 1);
});
test('stale next requests recover an already opened activity, without a second POST', async () => {
  let reads = 0; let writes = 0;
  const p = path({ mobile_review: { status: 'review_due' } });
  const api = createStudyApi({ get: async () => ++reads === 1 ? p : { ...p, active_session_id: 55, history: [history(55, 'review')] },
    post: async () => { writes++; throw new ApiError(409, 'revision changed'); } });
  assert.equal((await api.openPath(1)).sessionId, 55); assert.equal(writes, 1);
});
test('completion sends the displayed path revision and exact verified session', async () => {
  let sent;
  const api = createStudyApi({ get: async () => null, post: async (route, body) => { sent = { route, body }; return path(); } });
  await api.complete(path(), 42);
  assert.deepEqual(sent, { route: '/mobile/learning-paths/1/complete', body: { expected_revision: 4, expected_session_id: 42 } });
});
test('each question keeps its own draft and another account or server cannot inherit it', async () => {
  const data = new Map(); const storage = { getItem: async key => data.get(key) ?? null, multiSet: async entries => entries.forEach(([k, v]) => data.set(k, v)) };
  const a = { ...emptyDraft(), stage: 'solve', sessionId: 7, entry: 'x=4' };
  const b = { ...emptyDraft(), stage: 'solve', sessionId: 8, entry: '다른 문제의 식' };
  await saveQuestionDraft(storage, 'serverA:userA', a); await saveQuestionDraft(storage, 'serverA:userA', b);
  assert.equal((await readSessionDraft(storage, 'serverA:userA', 7)).entry, 'x=4');
  assert.equal((await readSessionDraft(storage, 'serverA:userA', 8)).entry, '다른 문제의 식');
  assert.equal(await readSessionDraft(storage, 'serverA:userB', 7), null);
  assert.equal(await readSessionDraft(storage, 'serverB:userA', 7), null);
});

test('a scheduled review never presents the previous independent question as a newly assigned problem', () => {
  const p = path({ history: [history(12, 'independent', 'completed')] });
  assert.equal(todayItems([p], now)[0].text, '');
});

test('an unavailable next exercise does not hide an unfinished original question', () => {
  const p = path({ phase: 'remediation', next_action: { available: false, reason: '새 문항 준비 중' } });
  const items = continueItems([p], [session(10)]);
  assert.equal(items.length, 1); assert.equal(items[0].sessionId, 10); assert.equal(items[0].pathId, undefined);
});
