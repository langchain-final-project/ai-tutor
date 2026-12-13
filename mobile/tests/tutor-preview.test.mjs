import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('typescript');

test('tutor preview uses the existing exercise locally and never requests or saves a session', async () => {
  const slots = [];
  let cursor = 0;
  const react = {
    useCallback: fn => fn,
    useState(value) {
      const i = cursor++;
      if (!(i in slots)) slots[i] = typeof value === 'function' ? value() : value;
      return [slots[i], next => { slots[i] = typeof next === 'function' ? next(slots[i]) : next; }];
    },
  };
  const file = new URL('../src/question/useTutorPreview.ts', import.meta.url);
  const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;
  const module = { exports: {} };
  new Function('exports', 'require', code)(module.exports, name => {
    if (name === 'react') return react;
    if (name.endsWith('m1-s1.json')) return JSON.parse(fs.readFileSync(new URL('../src/practice/generated/m1-s1.json', import.meta.url), 'utf8'));
    if (name === './state') return { emptyDraft: () => ({ version: 1, steps: [], entry: '', pending: null }) };
    throw new Error(`Preview imported a runtime dependency: ${name}`);
  });
  const render = () => { cursor = 0; return module.exports.useTutorPreview(); };
  const originalFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('Preview must not access a server'); };
  try {
    let flow = render();
    assert.equal(flow.draft.stage, 'solve');
    assert.ok(flow.snapshot.target_text);
    assert.equal(flow.snapshot.events.length, 0);
    await flow.send('hint');
    flow = render();
    assert.equal(flow.snapshot.events[0].response.model, null);
    assert.equal(flow.snapshot.events[0].response.reason, 'ui_preview');
    flow.update({ entry: 'my draft' });
    flow = render();
    await flow.send('submit');
    flow = render();
    assert.equal(flow.draft.steps[0].text, 'my draft');
    assert.equal(flow.snapshot.events.at(-1).response.verification, null);
    assert.match(flow.snapshot.events.at(-1).response.message, /판정하거나 저장하지/);
    await flow.reset();
    assert.equal(render().snapshot.events.length, 0);
  } finally { globalThis.fetch = originalFetch; }
});
