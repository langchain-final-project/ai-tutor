import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApi, ApiError } from '../src/api/client.ts';
import { createQuestionApi, photoBody } from '../src/question/api.ts';
import { alternativeCurrent, practiceReview, prepareTurn, emptyDraft, parseDraft, reconcilePending, resumeWork, tombstone, currentVerification, solvedCurrent, guidanceKind, nextHintIntent, sameWork } from '../src/question/state.ts';
import { mathContent, mathHtml } from '../src/question/math-html.ts';

const step = { id: 'line-original', text: 'x = 4', state: 'active' };
const request = { request_id: 'request-original-123', expected_revision: 3, intent: 'submit', student_text: '', steps: [step] };
function snapshot(overrides = {}) {
  return { id: 7, revision: 4, is_current: true, state: { solved: true, assisted: false },
    events: [{ id: 1, request_id: request.request_id, intent: 'submit', student_text: '', steps: [step],
      response: { message: '확인했어요.', verification: { judgement: 'correct', completion: 'complete', steps: [] } } }], ...overrides };
}
const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } });
function authenticated(handler, readPhotoFile) {
  const calls = []; let saved = JSON.stringify({ token: 'qa-session-token', expiresAt: Date.now() + 120000 });
  const api = createApi('https://didgo.example.test', { read: async () => saved, save: async s => { saved = s; }, clear: async () => { saved = null; } }, async (url, init) => {
    calls.push({ path: new URL(url).pathname, init });
    return url.endsWith('/me') ? json({ user_id: 'qa-user' }) : handler(new URL(url).pathname, init);
  });
  return { api, q: createQuestionApi(api, readPhotoFile), calls, saved: () => saved };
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
test('photo multipart sends readable blobs, preserves fields and auth, and omits JSON content type', async () => {
  const asset = { uri: 'file:///cache/chosen.jpg', fileName: 'chosen.jpg', mimeType: 'image/jpeg', width: 500, height: 300 };
  const bytes = new Uint8Array([255, 216, 255, 0, 7]);
  const readFile = input => { assert.equal(input.uri, asset.uri); return new Blob([bytes], { type: input.mimeType }); };
  const file = (await photoBody(asset, 'files', readFile)).get('files');
  assert.equal(file.name, 'chosen.jpg');
  assert.equal(file.type, 'image/jpeg');
  assert.deepEqual(new Uint8Array(await file.arrayBuffer()), bytes);
  const f = authenticated((_path, init) => { assert.equal(init.headers['Content-Type'], undefined); return json({ id: 13, lines: [{ text: '2x=8', state: 'uncertain' }] }); }, readFile);
  await f.api.restore(); await f.q.upload(asset); const work = await f.q.workPhoto(7, asset);
  assert.equal(work.lines[0].state, 'uncertain');
  assert.deepEqual([...f.calls[1].init.body.keys()], ['files']);
  assert.deepEqual([...f.calls[2].init.body.keys()], ['file']);
  assert.match(f.calls[2].path, /work-photo$/);
  assert.ok(f.calls.slice(1).every(x => x.init.headers.Cookie === 'didgo_session=qa-session-token'));
});

test('photo upload rejects oversize or unreadable files before making a server request', async () => {
  let requests = 0;
  const asset = { uri: 'file:///photo.jpg', width: 100, height: 100 };
  const api = { upload() { requests++; } };
  const oversized = createQuestionApi(api, () => ({ size: 30 * 1024 * 1024 + 1 }));
  await assert.rejects(oversized.upload(asset), /30MB/);
  const missing = createQuestionApi(api, () => { throw Error('사진을 다시 선택해 주세요.'); });
  await assert.rejects(missing.upload(asset), /다시 선택/);
  assert.equal(requests, 0);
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

test('a newer correct submission clears an older hint for the same work',()=>{
 const wrong={intent:'submit',steps:[step],response:{message:'다시 생각해요',action:'error_hint',verification:{judgement:'incorrect'}}};
 const correct={...wrong,response:{message:'확인했어요',action:'continue',verification:{judgement:'correct'}}};
 const latest=[wrong,correct].reverse().find(e=>e.intent!=='answer'&&sameWork(e.steps,[step]));
 assert.equal(guidanceKind(latest),null);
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

test('a follow-up includes current work and keeps the question separate',()=>{
  const draft={...emptyDraft(),sessionId:7,steps:[step],entry:'x=5',followUp:'  왜 2로 나눠요?  '};
  const body=prepareTurn(snapshot(),draft,'more_help',true);
  assert.equal(body.student_text,'왜 2로 나눠요?');
  assert.deepEqual(body.steps.map(s=>s.text),[step.text,'x=5']);
  assert.equal(prepareTurn(snapshot(),draft,'hint').steps.at(-1).text,'x=5');
  assert.deepEqual(prepareTurn(snapshot(),draft,'answer').steps,[step]);
  assert.equal(body.expected_revision,4);
  assert.equal(prepareTurn(snapshot(),draft,'more_help').student_text,'');
  assert.equal(prepareTurn(snapshot(),draft,'submit').steps.at(-1).text,'x=5');
  assert.equal(parseDraft(JSON.stringify(draft)).followUp,draft.followUp);
  assert.equal(resumeWork(draft,snapshot({id:8})).followUp,'');
  assert.equal(parseDraft(JSON.stringify({...draft,followUp:undefined})).followUp,'');
});

test('an AI review offers an alternative only for unchanged submitted work and never claims a solve',()=>{
  const source=snapshot({state:{solved:false},alternative_practice:true});
  const draft={...emptyDraft(),sessionId:7,steps:[step]};
  assert.ok(alternativeCurrent(source,draft));
  assert.equal(solvedCurrent(source,draft.steps,''),false);
  assert.equal(alternativeCurrent(source,{...draft,entry:'x=5'}),false);
  assert.equal(alternativeCurrent(source,{...draft,steps:tombstone(draft.steps,step.id)}),false);
  assert.equal(alternativeCurrent(source,{...draft,pending:request}),false);
  assert.equal(alternativeCurrent({...source,is_current:false},draft),false);
});

test('item reviews retain separate decisions on the same line; numeric errors win, assessment feedback stays hidden',()=>{
  const source=snapshot({state:{solved:false}});
  const draft={...emptyDraft(),sessionId:7,steps:[step]};
  const response=source.events[0].response;
  response.verification={action:'unsupported',steps:[]};
  response.visual_review={verified:false,steps:[{step_id:step.id,judgement:'incorrect'}],item_reviews:[
    {item_id:'a',step_ids:[step.id],label:'(1)',judgement:'incorrect'},
    {item_id:'b',step_ids:[step.id],label:'(2)',judgement:'correct',complete:true},
    {item_id:'c',step_ids:[],label:'(3)',judgement:'not_answered'},
  ]};
  response.numeric_checks=['incorrect','correct'].map(judgement=>({step_id:step.id,judgement,scope:'numeric_equality_only',verified:true}));
  const review=practiceReview(source,draft);
  assert.deepEqual(review.lines.get(step.id),{status:'review',label:'계산 결과 확인 필요'});
  assert.deepEqual(review.items.map(i=>i.result),['다시 확인 필요','검토 완료','아직 답하지 않음']);
  for (const mode of ['independent','review']) assert.equal(practiceReview({...source,attempt_mode:mode},draft),null);
  assert.equal(practiceReview(source,{...draft,entry:'new'}),null);
});

test('bank fallback and explicit alternative assessment use distinct endpoints without completing the original',async()=>{
  const f=authenticated((path,init)=>{
    if(path.endsWith('/bank-recommendations/q%2F2/open')){
      assert.deepEqual(JSON.parse(init.body),{start_tutor:true});
      return json({submission_id:33,review_required:true});
    }
    assert.equal(path,'/learning-paths/13/next');
    assert.deepEqual(JSON.parse(init.body),{expected_revision:9});
    return json({active_session_id:99});
  });
  await f.api.restore();
  assert.equal((await f.q.openBank(7,'q/2')).submission_id,33);
  assert.equal((await f.q.next({id:13,revision:9})).active_session_id,99);
});

test('mobile retries keep web notebook binding without persisting image bytes in draft storage',async()=>{
  const {retryPayload}=await import('../src/question/state.ts');
  const pending={...request,status:'failed',notebook:[{id:'page',data_url:'data:image/png;base64,mock'}],work_input_mode:'handwriting'};
  const s=snapshot({revision:3,events:[],pending_request:pending});
  const body=reconcilePending(s,null);
  assert.equal(body.work_input_mode,'handwriting');
  assert.ok(!JSON.stringify(body).includes('base64'));
  assert.deepEqual(retryPayload(s,body).notebook,pending.notebook);
  assert.equal(retryPayload(s,{...body,request_id:'unrelated-id'}).notebook,undefined);
  const draft={...emptyDraft(),sessionId:s.id,steps:[step]};
  const next=prepareTurn({...s,state:{last_notebook:{request_id:'drawing-request'}}},draft,'hint');
  assert.equal(next.notebook_ref,'drawing-request');
  assert.throws(()=>prepareTurn(s,{...draft,sessionId:9},'hint'));
});

test('web and mobile follow the same server guidance and solve only complete verified work',async()=>{
  const web=await import('../../frontend/src/web-question-state.ts');
  for(const intent of ['submit','hint','more_help','answer']){
    for(const action of ['work_confirmation','tutor_complete','scaffold','continue','complete','error_hint','ask_confirmation']){
      const e={intent,response:{action,message:'서버 안내',verification:{judgement:'correct',completion:'incomplete'}}};
      assert.equal(guidanceKind(e),web.guidanceKind(e));
      assert.equal(nextHintIntent(e),web.nextHintIntent(e));
    }
  }
  for(const judgement of ['correct','incorrect','undetermined']){
    for(const completion of ['complete','incomplete','unknown']){
      const s=snapshot();
      s.events[0].response.verification={judgement,completion};
      assert.equal(solvedCurrent(s,[step],''),web.verifiedWebWork(s,[step],'',''));
    }
  }
});

const waitingForType = () => snapshot({submission_id:13,input_version_number:2,input_kind:'photo',
  source_text:'도수분포표를 확인하시오.\n[사진에서 확인한 조건]\n해당 계급은 12명',
  target_input_text:'도수분포표를 확인하시오.', type_match:{crosscheck:{status:'pending'}}});
test('explicit type retry re-reads the same tutor revision after a version-bound parent review',async()=>{
  const waiting=waitingForType();
  let classified=false;
  const f=authenticated((path,init)=>{
    if(path==='/submissions/13/type-match'){
      assert.deepEqual(JSON.parse(init.body),{expected_version_number:2});
      classified=true;
      return json({status:'classified'});
    }
    assert.equal(path,'/tutor-sessions/7');
    return json(classified ? {...waiting,type_match:{crosscheck:{status:'agreed'},selected_type:{source_topic_code:'A'}}} : waiting);
  });
  await f.api.restore();
  const fresh=await f.q.retryType(waiting);
  assert.equal(fresh.revision,waiting.revision);
  assert.equal(fresh.type_match.crosscheck.status,'agreed');
  await f.q.retryType(waiting);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/type-match')).length,1);
});
test('stale, selected and assessment sessions cannot trigger a whole-input model retry',async()=>{
  const s=waitingForType();
  const f=authenticated(()=>json({...s,is_current:false}));
  await f.api.restore();
  for(const patch of [{target_input_text:'(2)만'}, {attempt_mode:'review'}, {learning_context:{path_id:9}},
    {pending_request:{status:'running'}}, {is_current:false}, {input_kind:'text'}])
    await assert.rejects(f.q.retryType({...s,...patch}),e=>e.status===409);
  assert.equal(f.calls.length,1);
  await assert.rejects(f.q.retryType(s),e=>e.status===409);
  assert.equal(f.calls.filter(x=>x.path.endsWith('/type-match')).length,0);
});
