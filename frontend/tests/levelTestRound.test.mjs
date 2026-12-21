import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../src/useLevelTestRound.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const runHookModule = new Function('require', 'exports', 'window', 'document', outputText);

class ApiError extends Error {
  constructor(status) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

function setup({ storage = new Map(), userId = 'student-A', roundId = 'round-1',
  answer = '', version = 0, state = 'in_progress', offline = false, failSubmission = false } = {}) {
  const initial = { id: roundId, state, items: [{ id: 'question-1', version, answer }] };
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
      if (offline) throw new TypeError('Offline');
      update(draft.answer, draft.expected_version);
      if (writes.length === 1) await firstResponse.promise;
      return structuredClone(server);
    },
    round: async () => structuredClone(server),
    submit: async (_roundId, _requestId, drafts) => {
      submissions.push(drafts);
      if (failSubmission) throw new ApiError(503);
      for (const draft of drafts) update(draft.answer, draft.expected_version);
      server.state = 'submitted';
      return structuredClone(server);
    },
  };

  const canLeave = { current: null };
  const window = Object.assign(new EventTarget(), {
    setTimeout: () => 1, clearTimeout() {},
    confirm: () => false,
    sessionStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, text) => storage.set(key, text),
      removeItem: key => storage.delete(key),
    },
  });
  let closed = false;
  const slots = [];
  let index = 0;
  const changed = (slot, deps) => !slots[slot] || deps.some((dep, i) => dep !== slots[slot].deps[i]);
  const react = {
    useState(initialValue) {
      const slot = index++;
      if (!(slot in slots)) slots[slot] = typeof initialValue === 'function' ? initialValue() : initialValue;
      return [slots[slot], next => { slots[slot] = next; }];
    },
    useRef(initialValue) {
      const slot = index++;
      slots[slot] ??= { current: initialValue };
      return slots[slot];
    },
    useCallback(callback, deps) {
      const slot = index++;
      if (changed(slot, deps)) slots[slot] = { deps, callback };
      return slots[slot].callback;
    },
    useEffect(effect, deps) {
      const slot = index++;
      if (!changed(slot, deps)) return;
      slots[slot]?.cleanup?.();
      slots[slot] = { deps, cleanup: effect() };
    },
  };
  const modules = {
    react,
    './auth': { ApiError },
    './web-session': { isSessionClosed: () => closed },
    './level-test-api': { levelTestApi: api, levelTestRequestId: () => 'submit-1', levelTestMessage: String },
  };
  const hook = {};
  runHookModule(id => modules[id], hook, window, new EventTarget());

  function render() {
    index = 0;
    return hook.useLevelTestRound(initial, '/login', userId, canLeave);
  }

  function unmount() {
    for (const slot of slots) slot?.cleanup?.();
  }
  function loseResponse() {
    firstResponse.reject(new TypeError('Connection closed before the response arrived'));
  }

  return { render, server, writes, submissions, update, loseResponse, window, storage, unmount, canLeave,
    confirmSave: () => firstResponse.resolve(), closeSession: () => { closed = true; } };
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

function warnedOnClose(app) {
  const event = new Event('beforeunload', { cancelable: true });
  Object.defineProperty(event, 'returnValue', { writable: true });
  app.window.dispatchEvent(event);
  return event.defaultPrevented;
}

test('failed autosave warns on exit and restores only this account and round until a confirmed save', async () => {
  const app = setup({ offline: true });
  const { storage, window } = app;
  const flow = app.render();
  assert.equal(warnedOnClose(app), false);
  flow.edit('question-1', '42');
  assert.equal(await flow.save(), false);
  assert.equal(app.render().saveStatus, 'failed');
  assert.equal(warnedOnClose(app), true);

  assert.equal(app.canLeave.current(), false);
  window.confirm = () => true;
  assert.equal(app.canLeave.current(), true);
  app.unmount();
  assert.equal(app.canLeave.current, null);
  assert.equal(storage.size, 1);
  assert.deepEqual(setup({ storage, userId: 'student-B' }).render().drafts, {});
  assert.deepEqual(setup({ storage, roundId: 'round-2' }).render().drafts, {});

  const reopened = setup({ storage });
  const restored = reopened.render();
  assert.equal(restored.saveStatus, 'restored');
  assert.deepEqual(restored.drafts['question-1'], draft('42', 0));
  const saving = restored.save();
  assert.equal(storage.size, 1);
  reopened.confirmSave();
  assert.equal(await saving, true);
  assert.equal(reopened.render().saveStatus, 'saved');
  assert.equal(reopened.server.items[0].answer, '42');
  assert.equal(storage.size, 0);
  assert.equal(warnedOnClose(reopened), false);
  assert.equal(reopened.canLeave.current, null);
});

test('a failed submission offers a save retry only for edits that the server has not confirmed', async () => {
  for (const newerEdit of [true, false]) {
    const app = setup({ failSubmission: true });
    const flow = app.render();
    flow.edit('question-1', '1');
    const firstSave = flow.save();
    if (newerEdit) flow.edit('question-1', '2');
    const submission = flow.submit();
    if (newerEdit) app.confirmSave();
    else app.loseResponse();
    await firstSave;
    await submission;
    const result = app.render();
    assert.equal(result.round.state, 'in_progress');
    assert.match(result.error, /503/);
    assert.equal(result.saveStatus, newerEdit ? 'failed' : 'saved');
    assert.equal(app.storage.size, newerEdit ? 1 : 0);
    if (newerEdit) {
      assert.equal(await result.save(), true);
      assert.equal(app.render().round.items[0].answer, '2');
    }
  }
});

test('a restored blank cannot overwrite a newer server answer without a choice', async () => {
  const app = setup({ answer: '12', version: 1 });
  app.render().edit('question-1', '');
  app.render();
  const changed = { storage: app.storage, answer: '24', version: 2 };
  const reopened = setup(changed);
  const conflict = reopened.render();
  assert.equal(conflict.conflict.answer, '24');
  assert.equal(conflict.drafts['question-1'].answer, '');
  assert.equal(await conflict.save(), false);
  await conflict.submit();
  assert.deepEqual(reopened.submissions, []);
  assert.deepEqual(reopened.writes, []);
  const alternate = setup({ ...changed, storage: new Map(changed.storage) });
  conflict.chooseServerAnswers();
  assert.deepEqual(reopened.render().drafts, {});
  assert.equal(reopened.storage.size, 0);
  alternate.confirmSave();
  alternate.render().keepLocalAnswer();
  await alternate.render().save();
  assert.deepEqual(alternate.writes, [draft('', 2)]);
  assert.equal(alternate.render().saveStatus, 'saved');
});

test('server acknowledgement, submission and completed rounds clear stale backups', async () => {
  const app = setup();
  app.render().edit('question-1', '42');
  app.render();
  for (const fields of [{ answer: '42', version: 1 }, { state: 'submitted' }]) {
    const loaded = setup({ storage: new Map(app.storage), ...fields });
    assert.deepEqual(loaded.render().drafts, {});
    assert.equal(loaded.storage.size, 0);
  }
  const reopened = setup({ storage: app.storage });
  await reopened.render().submit();
  assert.equal(reopened.render().round.state, 'submitted');
  assert.equal(reopened.server.items[0].answer, '42');
  assert.equal(reopened.storage.size, 0);
});

test('a closed account suppresses stale writes and unload prompts while retaining its own draft', async () => {
  const app = setup();
  app.render().edit('question-1', '13');
  const flow = app.render();
  app.closeSession();
  assert.equal(warnedOnClose(app), false);
  assert.equal(await flow.save(), false);
  await flow.submit();
  app.unmount();
  assert.deepEqual(app.writes, []);
  assert.deepEqual(app.submissions, []);
  assert.equal(setup({ storage: app.storage }).render().drafts['question-1'].answer, '13');
});

test('malformed drafts and blocked tab storage still allow editing, warnings and saving', async () => {
  const key = 'didgo.learning.answer.v1:student-A:level-test:round-1';
  for (const text of ['invalid', JSON.stringify({ 'question-1': draft('12', -1) }),
    JSON.stringify({ 'question-1': draft('a'.repeat(1001), 0) })]) {
    assert.deepEqual(setup({ storage: new Map([[key, text]]) }).render().drafts, {});
  }
  const app = setup();
  Object.defineProperty(app.window, 'sessionStorage', { get() { throw new Error('Storage unavailable'); } });
  app.render().edit('question-1', '8');
  assert.equal(app.render().drafts['question-1'].answer, '8');
  assert.equal(warnedOnClose(app), true);
  app.confirmSave();
  await app.render().save();
  assert.equal(app.render().saveStatus, 'saved');
  assert.equal(warnedOnClose(app), false);
});
