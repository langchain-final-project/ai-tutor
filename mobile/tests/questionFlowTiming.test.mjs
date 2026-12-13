import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import ts from 'typescript';
import { canRetryType } from '../src/question/api.ts';
import * as state from '../src/question/state.ts';
import { selectedProblemPhoto } from '../src/question/photo-recovery.ts';

// Exercise the real hooks with an in-memory draft, deterministic frames and no native modules.
function compile(name) {
  const code = readFileSync(new URL(`../src/question/${name}.ts`, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(code, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  return new Function('require', 'exports', 'host', `
    const {__DEV__, console, performance, requestAnimationFrame, cancelAnimationFrame, setInterval, clearInterval} = host;
    ${outputText}
  `);
}
const initHook = compile('useQuestionFlow');
const initTiming = compile('clientTiming');

function mount(api, initial = {}) {
  let index = 0, clock = 0, id = 0;
  const reports = [], frames = new Map(), polls = new Map(), slots = [];
  const host = {
    __DEV__: true,
    performance: { now: () => clock },
    console: { info(line) { assert.match(line, /^\[didgo\.timing\] /); reports.push(JSON.parse(line.slice('[didgo.timing] '.length))); } },
    requestAnimationFrame(fn) { frames.set(++id, fn); return id; },
    cancelAnimationFrame(key) { frames.delete(key); },
    setInterval(fn) { polls.set(++id, fn); return id; },
    clearInterval(key) { polls.delete(key); },
  };
  const tick = ms => {
    clock += ms;
    const pending = [...frames.values()];
    frames.clear();
    pending.forEach(fn => fn());
  };
  function effect(fn, deps) {
    const i = index++;
    if (slots[i] && deps.every((dep, n) => Object.is(dep, slots[i].deps[n]))) return;
    slots[i]?.cleanup?.();
    slots[i] = { deps, cleanup: fn() };
  }
  const react = {
    useCallback(fn, deps) {
      const i = index++;
      if (!slots[i] || deps.some((dep, n) => !Object.is(dep, slots[i].deps[n]))) slots[i] = { deps, fn };
      return slots[i].fn;
    },
    useEffect: effect, useLayoutEffect: effect,
    useRef(value) { return slots[index++] ??= { current: value }; },
    useState(value) {
      const i = index++;
      if (!(i in slots)) slots[i] = typeof value === 'function' ? value() : value;
      return [slots[i], next => { slots[i] = typeof next === 'function' ? next(slots[i]) : next; }];
    },
  };
  const store = {
    hydrated: true, draft: { ...state.emptyDraft(), ...initial },
    read: () => store.draft, commit: async changes => { store.draft = { ...store.draft, ...changes }; },
    restoreSession: async () => null,
  };
  const timing = {}, hook = {};
  initTiming(() => react, timing, host);
  const appListeners = new Set();
  const deps = {
    'expo-router': { useFocusEffect: fn => effect(fn, [fn]) },
    'react-native': { AppState: { addEventListener(event, fn) {
      appListeners.add(fn); return {remove: () => appListeners.delete(fn)};
    } } },
    react, '../api': { api }, './state': state, './clientTiming': timing,
    './photo-recovery': { selectedProblemPhoto },
    './api': { canRetryType, createQuestionApi: () => api, questionMessage: e => e.message },
    './QuestionProvider': { useQuestionDraft: () => store },
    '../auth/SessionProvider': { useSession: () => ({ teacherName: '테스트' }) },
  };
  initHook(name => deps[name], hook, host);
  const render = () => { index = 0; return hook.useQuestionFlow(); };
  return { render, tick, polls, reports, foreground: () => appListeners.forEach(fn => fn('active')) };
}

test('mobile OCR uses the received submission once and reports timings only after rendering', async () => {
  let reads = 0;
  const { render, tick, reports } = mount({
    async upload() { tick(70); return { id: 42 }; },
    async startOcr() { tick(550); return { id: 'job', status: 'completed' }; },
    async submission(id) { reads++; tick(35); return { id, latest_input: { content_text: '원문' } }; },
  });
  await render().choosePhoto({ uri: 'file:///cache/private-photo.jpg', width: 1200, height: 1600 });
  await render().recognize();
  assert.equal(render().draft.reviewText, '원문');
  assert.equal(reads, 1);
  tick(16); assert.equal(reports.length, 0);
  tick(16);
  assert.deepEqual(reports, [{ client: 'mobile', flow: 'ocr', ms: { upload: 70, ocr: 550, fetch: 35, render: 32, total: 687 } }]);
});

test('opening a session avoids a second GET; polling starts only after a pending POST response', async () => {
  const base = { id: 15, revision: 1, is_current: true, state: {}, events: [], target_text: '원문', source_text: '원문' };
  let reads = 0;
  const deferred = Promise.withResolvers();
  const { render, tick, reports, polls } = mount({
    async session() { reads++; return reads === 1 ? base : { ...base, revision: 2, events: [{ request_id: pending.request_id }] }; },
    async turn() { return deferred.promise; },
  });
  await render().openSession(15);
  const result = render().send('hint');
  const pending = render().draft.pending;
  assert.equal(reads, 1);
  assert.equal(polls.size, 0);
  await Promise.resolve();
  tick(1500);
  deferred.resolve({ ...base, pending_request: { ...pending, status: 'running' } });
  await result;
  render();
  assert.equal(polls.size, 1);
  tick(3000);
  await [...polls.values()][0]();
  assert.equal(render().draft.pending, null);
  assert.equal(polls.size, 0);
  assert.equal(reads, 2);
  tick(16); tick(16);
  assert.deepEqual(reports, [{ client: 'mobile', flow: 'hint', ms: { prepare: 0, turn: 4500, render: 32, total: 4532 } }]);
});

test('failed requests keep their original retry key without background polling or a success timing', async () => {
  const pending = { request_id: 'original', intent: 'submit', expected_revision: 1, steps: [{ id: 's1', text: 'x=4', state: 'active' }] };
  const base = { id: 15, revision: 1, is_current: true, state: {}, events: [], pending_request: { ...pending, status: 'failed' } };
  const { render, polls, reports } = mount({ session: async () => base });
  await render().openSession(15);
  const flow = render();
  assert.equal(flow.draft.pending.request_id, pending.request_id);
  assert.deepEqual(flow.draft.steps, pending.steps);
  assert.equal(polls.size, 0);
  assert.deepEqual(reports, []);
});

test('foregrounding a reclassified photo refreshes learning eligibility without changing revision, draft or calling a model',async()=>{
  const s={id:15,revision:2,input_version_number:5,submission_id:13,is_current:true,input_kind:'photo',
    source_text:'사진 문제',target_text:'사진 문제',events:[],state:{solved:true}};
  let reads=0,paths=0,retries=0;
  const {render,foreground}=mount({
    async session(){return {...s,type_match:++reads===1?{crosscheck:{status:'pending'}}:
      {crosscheck:{status:'agreed'},selected_type:{source_topic_code:'A'}}};},
    async path(){return {id:41,status:++paths===1?'needs_type':'in_progress'};},
    async retryType(){retries++;},
  });
  await render().openSession(15);
  render().update({entry:'저장 전 풀이'});
  await Promise.resolve();
  assert.equal(render().path.status,'needs_type');
  foreground();await Promise.resolve();
  assert.equal(render().snapshot.revision,2);
  await Promise.resolve();
  assert.equal(render().path.status,'in_progress');
  assert.equal(render().draft.entry,'저장 전 풀이');
  foreground();await Promise.resolve();
  assert.deepEqual({reads,paths,retries},{reads:2,paths:2,retries:0});
});
