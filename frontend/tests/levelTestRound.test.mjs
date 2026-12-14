import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../src/useLevelTestRound.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const runHookModule = new Function('require', 'exports', 'window', outputText);

class ApiError extends Error {
  constructor(status) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

function setup() {
  const initial = { id: 'round-1', state: 'in_progress', items: [{ id: 'question-1', version: 0, answer: '' }] };
  const server = structuredClone(initial);
  const firstResponse = Promise.withResolvers();
  const writes = [];
  const submissions = [];

  function update(answer, expectedVersion) {
    const item = server.items[0];
    if (item.answer !== answer) {
      if (item.version !== expectedVersion) throw new ApiError(409);
      item.answer = answer;
      item.version += 1;
    }
  }

  const api = {
    save: async (_roundId, draft) => {
      writes.push(draft);
      update(draft.answer, draft.expected_version);
      if (writes.length === 1) await firstResponse.promise;
      return structuredClone(server);
    },
    round: async () => structuredClone(server),
    submit: async (_roundId, _requestId, drafts) => {
      submissions.push(drafts);
      for (const draft of drafts) update(draft.answer, draft.expected_version);
      server.state = 'submitted';
      return structuredClone(server);
    },
  };

  // Preserve React state and refs across renders without running browser effects.
  const slots = [];
  let index = 0;
  const react = {
    useState(initialValue) {
      const slot = index++;
      if (!(slot in slots)) slots[slot] = initialValue;
      return [slots[slot], next => { slots[slot] = next; }];
    },
    useRef(initialValue) {
      const slot = index++;
      slots[slot] ??= { current: initialValue };
      return slots[slot];
    },
    useCallback(callback) { return callback; },
    useEffect() {},
  };
  const modules = {
    react,
    './auth': { ApiError },
    './level-test-api': { levelTestApi: api, levelTestRequestId: () => 'submit-1', levelTestMessage: String },
  };
  const hook = {};
  runHookModule(id => modules[id], hook, { setTimeout: () => 1, clearTimeout() {} });

  function render() {
    index = 0;
    return hook.useLevelTestRound(initial, '/login');
  }

  function loseResponse() {
    firstResponse.reject(new TypeError('Connection closed before the response arrived'));
  }

  return { render, server, writes, submissions, update, loseResponse };
}

const draft = (answer, expected_version) => ({ item_id: 'question-1', answer, expected_version });

test('autosave replays the acknowledged-by-server write before saving the newer local answer', async () => {
  const app = setup();
  const flow = app.render();
  flow.edit('question-1', '1');
  const firstSave = flow.save();
  assert.equal(app.server.items[0].answer, '1');
  flow.edit('question-1', '2');
  app.loseResponse();
  assert.equal(await firstSave, false);

  assert.equal(await flow.save(), true);
  assert.deepEqual(app.writes, [draft('1', 0), draft('1', 0), draft('2', 1)]);
  const saved = app.render();
  assert.equal(saved.saveStatus, 'saved');
  assert.deepEqual(saved.drafts, {});
  assert.equal(saved.round.items[0].answer, '2');
});

test('submitting after losing a save response sends the newer answer with the acknowledged version', async () => {
  const app = setup();
  const flow = app.render();
  flow.edit('question-1', '1');
  const firstSave = flow.save();
  flow.edit('question-1', '2');
  const submission = flow.submit();
  app.loseResponse();
  assert.equal(await firstSave, false);
  await submission;

  assert.deepEqual(app.writes, [draft('1', 0), draft('1', 0)]);
  assert.deepEqual(app.submissions, [[draft('2', 1)]]);
  const saved = app.render();
  assert.equal(saved.round.state, 'submitted');
  assert.equal(saved.round.items[0].answer, '2');
});

test('autosave preserves conflict recovery for a genuinely different server edit', async () => {
  const app = setup();
  const flow = app.render();
  flow.edit('question-1', '1');
  const firstSave = flow.save();
  flow.edit('question-1', '2');
  app.loseResponse();
  await firstSave;
  app.update('7', 1);

  assert.equal(await flow.save(), false);
  const conflicted = app.render();
  assert.equal(conflicted.saveStatus, 'conflict');
  assert.equal(conflicted.drafts['question-1'].answer, '2');
  assert.equal(app.server.items[0].answer, '7');
  conflicted.chooseServerAnswers();
  assert.equal(app.render().round.items[0].answer, '7');
  assert.deepEqual(app.render().drafts, {});
});

test('an untouched answer is submitted with its original version and requires explicit conflict resolution', async () => {
  const app = setup();
  const flow = app.render();
  app.update('5', 0);
  await flow.submit();
  assert.deepEqual(app.submissions, [[draft('', 0)]]);
  const conflict = app.render();
  assert.equal(conflict.saveStatus, 'conflict');
  assert.equal(conflict.conflict.answer, '5');
  assert.equal(conflict.drafts['question-1'].answer, '');
  assert.equal(app.server.state, 'in_progress');
  conflict.chooseServerAnswers();
  await app.render().submit();
  assert.deepEqual(app.submissions[1], [draft('5', 1)]);
  assert.equal(app.render().round.state, 'submitted');
});

test('a local answer can be deliberately kept after reviewing a newer remote version', async () => {
  const app = setup();
  const flow = app.render();
  flow.edit('question-1', '4');
  app.update('7', 0);
  await flow.submit();
  assert.equal(app.render().conflict.answer, '7');
  app.render().keepLocalAnswer();
  assert.deepEqual(app.writes, [draft('4', 1)]);
  assert.equal(app.server.items[0].answer, '4');
  app.loseResponse();
  await app.render().save();
});
