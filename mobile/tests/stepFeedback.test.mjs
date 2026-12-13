import test from 'node:test';
import assert from 'node:assert/strict';
import { completionTitle, emptyDraft, practiceReview, solvedCurrent, tombstone } from '../src/question/state.ts';

const step = { id: 'line-1', text: 'x = 4', state: 'active' };
const request = { request_id: 'pending-request', intent: 'submit', steps: [step] };
function snapshot(overrides = {}) {
  return {
    id: 7, is_current: true, state: { solved: true }, events: [{
      intent: 'submit', steps: [step],
      response: { verification: { judgement: 'correct', completion: 'complete', steps: [] } },
    }], ...overrides,
  };
}

test('practice lines use the shared status and label by id, independent of AI, arithmetic or completion', () => {
  const statuses = ['correct', 'first_error', 'review', 'uncertain', 'unreviewed', 'ai_correct', 'ai_incorrect'];
  const steps = statuses.map((_, i) => ({ ...step, id: `s${i}` }));
  const draft = { ...emptyDraft(), sessionId: 7, steps };
  const source = snapshot({ state: { solved: false } });
  const event = source.events[0];
  event.steps = steps;
  event.response.verification = { action: 'unsupported', steps: [] };
  event.response.visual_review = { verified: false, steps: [{ step_id: 's1', judgement: 'correct' }] };
  event.response.numeric_checks = [{ step_id: 's0', verified: true, scope: 'numeric_equality_only', judgement: 'incorrect' }];
  const feedback = statuses.map((status, i) => ({ step_id: steps[i].id, label: `서버 문구 ${i}`, status }));
  event.response.step_feedback = [...feedback].reverse();
  source.events.push({ ...event, intent: 'hint', response: {} });
  const review = practiceReview(source, draft);
  for (const { step_id, status, label } of feedback) assert.deepEqual(review.lines.get(step_id), { status, label });
  assert.equal(solvedCurrent(source, steps, ''), false);
});

test('missing, malformed or duplicate policy rows never fall back to a stale judgement', () => {
  const source = snapshot();
  const draft = { ...emptyDraft(), sessionId: 7, steps: [step] };
  const response = source.events[0].response;
  response.verification.steps = [{ step_id: step.id, judgement: 'correct' }];
  const row = { step_id: step.id, status: 'correct', label: '맞음' };
  for (const rows of [null, [], [row, row], [{ ...row, step_id: 'other' }], [{ ...row, label: ' ' }], [{ ...row, status: 'unknown' }]]) {
    response.step_feedback = rows;
    assert.deepEqual(practiceReview(source, draft).lines.get(step.id), { status: 'unreviewed', label: '검토 전' });
  }
});

test('current practice feedback is hidden while editing, sending or taking an assessment', () => {
  const source = snapshot();
  const draft = { ...emptyDraft(), sessionId: 7, steps: [step] };
  source.events[0].response.step_feedback = [{ step_id: step.id, status: 'correct', label: '맞음' }];
  assert.equal(practiceReview(source, draft).lines.get(step.id).status, 'correct');
  for (const patch of [
    { sessionId: 8 }, { entry: 'x=5' }, { pending: request },
    { steps: [{ ...step, text: 'x=5' }] }, { steps: tombstone([step], step.id) },
  ]) assert.equal(practiceReview(source, { ...draft, ...patch }), null);
  for (const patch of [
    { is_current: false }, { pending_request: { status: 'running' } },
    { attempt_mode: 'independent' }, { attempt_mode: 'review' },
  ]) assert.equal(practiceReview({ ...source, ...patch }, draft), null);
  source.events.push({ intent: 'submit', steps: [{ ...step, text: 'x=5' }], response: {} });
  assert.equal(practiceReview(source, draft), null);
});

test('server image markers, empty lines and deleted steps never become student feedback', () => {
  const steps = [
    step, { ...step, id: 'ink-image-page1' }, { ...step, id: 'blank', text: ' ' },
    { ...step, id: 'deleted', state: 'deleted' }, { ...step, id: 'ocr', text: '', state: 'uncertain' },
  ];
  const source = snapshot();
  const event = source.events[0];
  event.steps = steps;
  event.response.step_feedback = steps.map(({ id }) => ({ step_id: id, status: 'uncertain', label: '확인 필요' }));
  const review = practiceReview(source, { ...emptyDraft(), sessionId: 7, steps });
  assert.deepEqual([...review.lines.keys()], [step.id, 'ocr']);
});

test('legacy math verification stops at the first error or unresolved line', () => {
  const steps = ['a', 'deleted', 'b', 'c'].map(id => ({ ...step, id, state: id === 'deleted' ? 'deleted' : 'active' }));
  const draft = { ...emptyDraft(), sessionId: 7, steps };
  const source = snapshot();
  const event = source.events[0];
  event.steps = steps;
  const check = event.response.verification;
  check.steps = steps.map(({ id }) => ({ step_id: id, judgement: id === 'b' ? 'incorrect' : 'correct' }));
  check.first_error_step_id = 'b';
  const statuses = () => Array.from(practiceReview(source, draft).lines.values(), row => row.status);
  assert.deepEqual(statuses(), ['correct', 'first_error', 'review']);
  check.earliest_unresolved_step_id = 'a';
  assert.deepEqual(statuses(), ['uncertain', 'review', 'review']);
});

test('legacy AI, arithmetic and ambiguous OCR never confirm a whole line', () => {
  const steps = ['a', 'b', 'c', 'd'].map(id => ({ ...step, id }));
  const source = snapshot();
  const event = source.events[0];
  event.steps = steps;
  event.response.verification = { action: 'unsupported', steps: [] };
  event.response.visual_review = { verified: false,
    steps: steps.map(({ id }) => ({ step_id: id, judgement: id === 'a' ? 'incorrect' : 'correct' })) };
  const check = { verified: true, scope: 'numeric_equality_only', judgement: 'correct' };
  event.response.numeric_checks = [{ ...check, step_id: 'c' },
    { ...check, step_id: 'd', judgement: 'incorrect', ignored_as_ocr_mismatch: true }];
  const review = practiceReview(source, { ...emptyDraft(), sessionId: 7, steps });
  assert.deepEqual([...review.lines.values()], [
    { status: 'review', label: '확인 필요' }, { status: 'review', label: '확인 필요' },
    { status: 'review', label: '계산식만 확인했어요' }, { status: 'uncertain', label: '인식 내용 확인 필요' },
  ]);
});

test('completion notices separate review-only progress, assisted work and verified completion', () => {
  const source = snapshot();
  const response = source.events[0].response;
  response.tool_supported = false;
  assert.equal(solvedCurrent(source, [step], ''), false);
  response.tool_supported = true;
  response.verification.earliest_unresolved_step_id = step.id;
  assert.equal(solvedCurrent(source, [step], ''), false);
  assert.equal(completionTitle({}, false, true), 'AI 검토를 마쳤어요');
  assert.equal(completionTitle({ assisted: true }, false, false), '이번 학습을 마쳤어요');
  assert.equal(completionTitle({ hint_count: 1 }, true, false), '도움을 받아 해결했어요');
  assert.equal(completionTitle({ assisted: true, learning_status: 'solved_without_recorded_help' }, true, false), '현재 문제의 풀이를 확인했어요');
});
