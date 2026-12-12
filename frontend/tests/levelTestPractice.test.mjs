import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { setImmediate } from 'node:timers/promises';
import test from 'node:test';
import { build } from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const bundle = await build({
  stdin: {
    contents: `export { LevelTestHistory, LevelTestRemediationPanel } from '../src/LevelTestScreen';
      export { LearningHistory } from '../src/LearningHistory';
      export { levelTestPracticeHref, readLevelTestPractice } from '../src/level-test-api';
      export { useDiagnostic } from '../src/diagnostic-client';`,
    resolveDir: import.meta.dirname,
  },
  bundle: true,
  write: false,
  format: 'cjs',
  platform: 'node',
  packages: 'external',
  loader: { '.css': 'empty' },
});
const require = createRequire(import.meta.url);
const { createElement } = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

function loadBundle(react) {
  const module = { exports: {} };
  const load = id => {
    if (id === 'react' && react) return { ...require(id), ...react };
    if (id === 'mathlive/ssr') return mathlive;
    return id.endsWith('.css') ? {} : require(id);
  };
  new Function('require', 'module', 'exports', bundle.outputFiles[0].text)(load, module, module.exports);
  return module.exports;
}

const { LevelTestHistory, LevelTestRemediationPanel, LearningHistory, levelTestPracticeHref, readLevelTestPractice } = loadBundle();
const concept = {
  concept_id: 'm1.s1.u01.c01', title: '소인수분해', status: 'needs_practice',
  type_codes: ['7101001'], answered: 0, completed_type_count: 0,
};
const remediation = { assessment_id: 'assessment-1', phase: 'remediation', answered: 0, concepts: [concept] };
const summary = {
  id: 'round-1', number: 1, state: 'submitted', scope_label: '중1 · 1학기',
  submitted_at: '2026-12-12T01:00:00Z', score: { correct: 9, total: 10 }, remediation,
};

test('a weak concept links to its own assessment, round and concept', () => {
  const href = levelTestPracticeHref(remediation.assessment_id, summary.id, concept.concept_id);
  assert.equal(href, '#diagnostic/assessment-1?round=round-1&concept=m1.s1.u01.c01');
  assert.deepEqual(readLevelTestPractice('assessment-1', new URLSearchParams(href.split('?')[1])), {
    assessmentId: 'assessment-1', roundId: 'round-1', conceptId: 'm1.s1.u01.c01',
  });
  assert.equal(levelTestPracticeHref('../other', summary.id, concept.concept_id), undefined);
  assert.equal(readLevelTestPractice('assessment-1', new URLSearchParams('round=https://other.test')).roundId, undefined);

  const markup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: summary }));
  assert.match(markup, /href="#diagnostic\/assessment-1\?round=round-1&amp;concept=m1\.s1\.u01\.c01"/);
  assert.match(markup, /소인수분해 추천 문제 풀기/);
  const completed = { ...summary, remediation: { ...remediation, concepts: [{ ...concept, status: 'practiced' }] } };
  const doneMarkup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: completed }));
  assert.match(doneMarkup, /보충 완료/);
  assert.doesNotMatch(doneMarkup, /href="#diagnostic/);
  const exhausted = { ...summary, remediation: { ...remediation, concepts: [{ ...concept, status: 'unavailable' }] } };
  const retryMarkup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: exhausted }));
  assert.match(retryMarkup, /href="#diagnostic\/assessment-1\?round=round-1&amp;concept=m1\.s1\.u01\.c01"/);
  assert.match(retryMarkup, /소인수분해 문항 다시 확인하기/);
});

test('My Learning displays practice progress without changing the submitted test score', () => {
  const updated = { ...summary, remediation: { ...remediation, answered: 1, concepts: [{ ...concept, answered: 1 }] } };
  const markup = renderToStaticMarkup(createElement(LevelTestHistory, { results: [updated] }));
  assert.match(markup, /보충할 개념 1개 · 추천 문제 1개 연습/);
  assert.match(markup, /9 \/ 10 정답/);

  const data = { sessions: [], paths: [], limited: false };
  const learning = results => renderToStaticMarkup(createElement(LearningHistory, { data, levelTests: results }));
  assert.match(learning([updated]), /레벨테스트 보충 학습/);
  const newer = { ...summary, id: 'round-2', submitted_at: '2026-12-12T02:00:00Z', remediation: null };
  const later = learning([updated, newer]);
  assert.doesNotMatch(later, /레벨테스트 보충 학습/);
  assert.match(later, /보충할 개념 1개 · 추천 문제 1개 연습/);
});

function mountDiagnostic(api) {
  const slots = [];
  const effects = [];
  let index = 0;
  const react = {
    useState(initial) {
      const slot = index++;
      if (!(slot in slots)) slots[slot] = initial;
      return [slots[slot], next => { slots[slot] = typeof next === 'function' ? next(slots[slot]) : next; }];
    },
    useRef(initial) {
      const slot = index++;
      slots[slot] ??= { current: initial };
      return slots[slot];
    },
    useEffect(effect) {
      const slot = index++;
      if (slot in slots) return;
      slots[slot] = true;
      effects.push(effect);
    },
  };
  const { useDiagnostic } = loadBundle(react);
  return function render() {
    index = 0;
    const flow = useDiagnostic(api, remediation.assessment_id);
    for (const effect of effects.splice(0)) effect();
    return flow;
  };
}

test('linked practice loads its saved revision and requests a question for the selected concept', async () => {
  const requests = [];
  const record = { id: remediation.assessment_id, revision: 4, current: null };
  const render = mountDiagnostic({
    get: async path => { requests.push({ path }); return record; },
    post: async (path, body) => { requests.push({ path, body }); return { ...record, revision: 5, current: { id: 'practice-item' } }; },
  });
  render();
  await setImmediate();
  await render().next(concept.concept_id);
  assert.deepEqual(requests, [
    { path: '/diagnostics/assessment-1' },
    { path: '/diagnostics/assessment-1/next', body: { expected_revision: 4, concept_id: concept.concept_id } },
  ]);
  assert.equal(render().active.current.id, 'practice-item');
});

test('diagnostic validation unlocks the answer and an ambiguous failure reuses the corrected submission ID', async () => {
  const submissions = [];
  const record = { id: remediation.assessment_id, revision: 4, current: { id: 'practice-item' } };
  const render = mountDiagnostic({
    get: async () => record,
    post: async (_path, body) => {
      submissions.push(body);
      if (submissions.length === 1) throw Object.assign(new Error('Invalid answer'), { status: 422 });
      if (submissions.length === 2) throw new TypeError('Response lost');
      return { ...record, revision: 5, current: null, last_result: { correct: true } };
    },
  });
  render();
  await setImmediate();
  render().setAnswer('unsupported');
  await render().submit();
  assert.equal(render().retrying, false);
  render().setAnswer('2');
  await render().submit();
  assert.equal(render().retrying, true);
  await render().submit();
  assert.equal(render().active.last_result.correct, true);
  assert.notEqual(submissions[0].request_id, submissions[1].request_id);
  assert.deepEqual(submissions[1], submissions[2]);
});
