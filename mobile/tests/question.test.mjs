import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApi, ApiError } from '../src/api/client.ts';
import { createQuestionApi, photoBody } from '../src/question/api.ts';
import { emptyDraft, parseDraft, reconcilePending, resumeWork, tombstone, currentVerification, solvedCurrent, guidanceKind, nextHintIntent, sameWork, reviewedPhotoLines } from '../src/question/state.ts';
import { mathContent, mathHtml } from '../src/question/math-html.ts';

const step = { id: 'line-original', text: 'x = 4', state: 'active' };
const request = { request_id: 'request-original-123', expected_revision: 3, intent: 'submit', student_text: '', steps: [step] };
function snapshot(overrides = {}) {
  return { id: 7, revision: 4, is_current: true, state: { solved: true, assisted: false },
    events: [{ id: 1, request_id: request.request_id, intent: 'submit', student_text: '', steps: [step],
      response: { message: '확인했어요.', verification: { judgement: 'correct', completion: 'complete', steps: [] } } }], ...overrides };
}
const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } });
function authenticated(handler) {
  const calls = []; let saved = JSON.stringify({ token: 'qa-session-token', expiresAt: Date.now() + 120000 });
  const api = createApi('https://didgo.example.test', { read: async () => saved, save: async s => { saved = s; }, clear: async () => { saved = null; } }, async (url, init) => {
    calls.push({ path: new URL(url).pathname, query: new URL(url).searchParams, init });
    return url.endsWith('/me') ? json({ user_id: 'qa-user' }) : handler(new URL(url).pathname, init);
  });
  return { api, q: createQuestionApi(api), calls, saved: () => saved };
}
test('text → confirmation version → selected target → tutor uses the existing authenticated API', async () => {
  const submission = { id: 13, input_kind: 'text', latest_input: { version_number: 2, content_text: '2x+3=11', confirmed_at: null } };
  const f = authenticated((path, init) => {
    const body = JSON.parse(init.body || '{}');
    if (path === '/submissions/text') { assert.equal(body.content_text, '2x+3=11'); return json(submission, 201); }
    if (path.endsWith('/confirm')) { assert.equal(body.expected_version_number, 2); return json({ ...submission, latest_input: { ...submission.latest_input, version_number: 3, confirmed_at: '2026-12-07' } }); }
    if (path.endsWith('/tutor-targets')) return json({ submission_id: 13, input_version_number: 3, normalized_text: '2x+3=11', choices: [] });
    if (path.endsWith('/tutor-sessions')) { assert.equal(body.expected_input_version_number, 3); assert.equal(body.target_text, '2x+3=11'); return json(snapshot(), 201); }
    assert.fail(path);
  });
  await f.api.restore();
  const s = await f.q.createText('2x+3=11');
  assert.throws(() => f.q.start(s, '2x+3=11'), /먼저 확인/);
  const confirmed = await f.q.confirm(s, '2x+3=11');
  const t = await f.q.targets(confirmed.id);
  await f.q.start(confirmed, t.normalized_text);
  assert.deepEqual(f.calls.slice(1).map(x => x.path), ['/submissions/text', '/submissions/13/confirm', '/submissions/13/tutor-targets', '/submissions/13/tutor-sessions']);
  assert.ok(f.calls.every(x => x.init.headers.Cookie === 'didgo_session=qa-session-token'));
});
test('timeout retry sends exactly the same turn ID, revision and lines', async () => {
  let attempts = 0;
  const f = authenticated((_path, init) => { if (++attempts === 1) throw new Error('connection lost after server accepted'); return json({ ...snapshot(), received: JSON.parse(init.body) }); });
  await f.api.restore();
  await assert.rejects(f.q.turn(7, request));
  const value = await f.q.turn(7, request);
  assert.deepEqual(value.received, request);
  assert.equal(f.calls[1].init.body, f.calls[2].init.body);
});
test('hint, extra explanation and answer remain distinct server intents', async () => {
  const f = authenticated((_path, init) => json({ ...snapshot({ state: { answer_revealed: JSON.parse(init.body).intent === 'answer', solved: false } }) }));
  await f.api.restore();
  for (const intent of ['hint', 'more_help', 'answer']) {
    const value = await f.q.turn(7, { ...request, intent });
    assert.equal(value.state.solved, false);
  }
  assert.deepEqual(f.calls.slice(1).map(x => JSON.parse(x.init.body).intent), ['hint', 'more_help', 'answer']);
});
test('native multipart uses files for the problem and file for written work, without JSON content type', async t => {
  class NativeForm { entries = []; append(...entry) { this.entries.push(entry); } }
  t.mock.property(globalThis, 'FormData', NativeForm);
  const asset = { uri: 'file:///cache/chosen.jpg', fileName: 'chosen.jpg', mimeType: 'image/jpeg', width: 500, height: 300 };
  assert.deepEqual(photoBody(asset, 'files').entries[0], ['files', { uri: asset.uri, name: 'chosen.jpg', type: 'image/jpeg' }]);
  const f = authenticated((_path, init) => { assert.equal(init.headers['Content-Type'], undefined); return json({ id: 13, session_revision: 3, lines: [{ text: '2x=8', state: 'uncertain' }] }); });
  await f.api.restore(); await f.q.upload(asset); const work = await f.q.workPhoto(7, asset, 3);
  assert.equal(work.lines[0].state, 'uncertain');
  assert.equal(f.calls[1].init.body.entries[0][0], 'files');
  assert.equal(f.calls[2].init.body.entries[0][0], 'file');
  assert.equal(f.calls[2].query.get('expected_revision'), '3');
  await assert.rejects(f.q.workPhoto(7, asset, 4), error => error instanceof ApiError && error.status === 409);
  assert.ok(f.calls.slice(1).every(x => x.init.headers.Cookie === 'didgo_session=qa-session-token'));
});
test('photo review waits for uncertain lines and excludes crossed-out and blank work', () => {
  const first = { text: '2x=8', state: 'active' };
  const crossedOut = { text: 'x=5', state: 'deleted' };
  const uncertain = { text: 'x=?', state: 'uncertain' };
  const blank = { text: ' ', state: 'active' };
  const confirmed = { text: 'x=4', state: 'active' };
  assert.equal(reviewedPhotoLines([first, crossedOut, uncertain]), null);
  assert.equal(reviewedPhotoLines([first, { ...uncertain, text: confirmed.text }]), null);
  assert.equal(reviewedPhotoLines([crossedOut, blank]), null);
  assert.deepEqual(reviewedPhotoLines([first, crossedOut, confirmed, blank]), [first, confirmed]);
  assert.deepEqual(reviewedPhotoLines([first, crossedOut]), [first]);
  assert.equal(crossedOut.state, 'deleted');
});
test('photo retrieval uses authentication and session expiry still signs out', async () => {
  let expired = false;
  const f = authenticated(() => expired ? json({ detail: 'expired' }, 401) : new Response(new Uint8Array([137, 80, 78, 71]), { headers: { 'content-type': 'image/png' } }));
  await f.api.restore(); const image = await f.q.photo(13); assert.equal(image.size, 4);
  expired = true; await assert.rejects(f.q.photo(13), e => e instanceof ApiError && e.status === 401);
  assert.equal(f.saved(), null);
});
test('editing or deleting a verified line invalidates completion immediately', () => {
  const s = snapshot(); assert.equal(solvedCurrent(s, [step], ''), true);
  const deleted = tombstone([step], step.id);
  assert.equal(currentVerification(s, deleted), null); assert.equal(solvedCurrent(s, deleted, ''), false);
  assert.equal(solvedCurrent(s, [{ ...step, text: 'x=5' }], ''), false);
  assert.equal(solvedCurrent(s, [step], 'another unsent line'), false);
});
test('viewing an answer alone cannot establish completion', () => {
  const s = snapshot({ state: { solved: false, answer_revealed: true }, events: [{ intent: 'answer', steps: [], response: { action: 'answer', message: 'x=4' } }] });
  assert.equal(solvedCurrent(s, [], ''), false);
});
test('resuming the same problem keeps unsent writing; another problem never inherits it', () => {
  const draft = { ...emptyDraft(), stage: 'solve', sessionId: 7, steps: [step], entry: '검산하는 중', ignoredRequestId: 'old-failed-request' };
  assert.deepEqual(resumeWork(draft, snapshot()).steps, [step]);
  assert.equal(resumeWork(draft, snapshot()).entry, '검산하는 중');
  assert.equal(resumeWork(draft, snapshot({ id: 8 })).entry, '');
  assert.equal(resumeWork(draft, snapshot({ id: 8 })).ignoredRequestId, undefined);
});
test('restoration clears an acknowledged request; running/failed requests retain exact inputs', () => {
  assert.equal(reconcilePending(snapshot(), request), null);
  const server = { ...request, status: 'running' };
  const waiting = snapshot({ revision: 3, events: [], pending_request: server });
  assert.deepEqual(reconcilePending(waiting, null), request);
  assert.deepEqual(reconcilePending({ ...waiting, pending_request: { ...server, status: 'failed' } }, request), request);
  assert.equal(reconcilePending(waiting, null, request.request_id), null);
  assert.equal(reconcilePending(snapshot({ revision: 5, events: [] }), request), null);
});
test('local draft restores pending photo recognition and rejects malformed or ambiguous state', () => {
  const d = { ...emptyDraft(), submissionId: 13, jobId: 'ocr-job-original', entry: '2x=8' };
  assert.deepEqual(parseDraft(JSON.stringify(d)), d);
  assert.deepEqual(parseDraft('{'), emptyDraft());
  assert.deepEqual(parseDraft(JSON.stringify({ ...d, stage: 'solve' })), emptyDraft());
  assert.deepEqual(parseDraft(JSON.stringify({ ...d, steps: [step, step] })), emptyDraft());
  const reset = { ...d, ...emptyDraft() }; assert.equal(reset.submissionId, undefined); assert.equal(reset.jobId, undefined);
});
test('native math keeps radicals/fractions and escapes model HTML without remote assets', () => {
  const content = mathContent('분수 \\(\\frac{\\sqrt{3}}{2}\\) <script>alert(1)</script>');
  assert.match(content, /class="katex"/); assert.match(content, /sqrt/); assert.ok(!content.includes('<script>'));
  assert.match(content, /&lt;script&gt;/);
  assert.match(mathContent('정답은 \\frac{\\sqrt{3}}{2}입니다.'), /class="katex"/);
  const html = mathHtml('\\(\\href{https://evil.example}{hello}\\)', 'body{}');
  assert.ok(!html.includes('href="https://evil.example'));
  assert.ok(!/<(?:script|link|img)[^>]+(?:src|href)="https?:/.test(html));
  assert.ok(html.includes("default-src 'none'"));
  const bundled = readFileSync(new URL('../src/question/math-assets.ts', import.meta.url), 'utf8');
  assert.ok(!bundled.includes('url(fonts/'));
  assert.equal((bundled.match(/url\(data:font\/woff2;base64,/g) ?? []).length, 20);
});

test('hints appear only for requested help or wrong work; normal feedback stays out of hints',()=>{
  const result=(intent,judgement,action='continue')=>guidanceKind({intent,response:{message:'선생님의 응답',action,verification:{judgement}}});
  assert.equal(result('submit','correct'),null);
  assert.equal(result('submit','incorrect'),'hint');
  assert.equal(result('submit','undetermined','error_hint'),'hint');
  assert.equal(result('hint','correct'),'hint');
  assert.equal(result('more_help','undetermined','scaffold'),'hint');
  assert.equal(result('submit','undetermined','ask_confirmation'),'notice');
  assert.equal(result('submit','correct','ask_confirmation'),'notice');
  assert.equal(result('submit','undetermined','unsupported'),'notice');
  assert.equal(result('answer','correct','answer'),null);
  assert.equal(guidanceKind(null),null);
});

test('verified incomplete work shows the next action and subsequent hints escalate once', () => {
  const turn = (intent, action, reason, verification) => ({
    intent, response: { action, reason, verification, message: '다음 안내를 확인해요.' }
  });
  const partial = { judgement: 'correct', completion: 'incomplete' };
  const step = turn('submit', 'next_step', 'correct_incomplete_work', partial);
  assert.equal(guidanceKind(step), 'hint');
  assert.equal(nextHintIntent(step), 'more_help');
  const assessment = turn('submit', 'continue', 'assessment_incomplete_without_hint', partial);
  assert.equal(guidanceKind(assessment), 'notice');
  assert.equal(nextHintIntent(assessment), 'hint');
  assert.equal(nextHintIntent(null), 'hint');
  assert.equal(nextHintIntent(turn('hint', 'first_hint', 'no_work')), 'more_help');
  assert.equal(nextHintIntent(turn('more_help', 'scaffold', 'verified_one_step_scaffold')), null);
  assert.equal(nextHintIntent(turn('more_help', 'request_attempt', 'scaffold_already_shown')), null);
  assert.equal(nextHintIntent(turn('more_help', 'scaffold', 'verified_concept_follow_up')), 'more_help');
});

test('mobile uses the server guidance contract when available', () => {
  const guidance = { kind: 'notice', next_hint_intent: null };
  const turn = { intent: 'submit', response: { action: 'next_step', message: '안내', guidance } };
  assert.equal(guidanceKind(turn), 'notice');
  assert.equal(nextHintIntent(turn), null);
});

test('a newer correct submission clears an older hint for the same work',()=>{
 const wrong={intent:'submit',steps:[step],response:{message:'다시 생각해요',action:'error_hint',verification:{judgement:'incorrect'}}};
 const correct={...wrong,response:{message:'확인했어요',action:'continue',verification:{judgement:'correct'}}};
 const latest=[wrong,correct].reverse().find(e=>e.intent!=='answer'&&sameWork(e.steps,[step]));
 assert.equal(guidanceKind(latest),null);
});
