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
    assessmentId: 'assessment-1', roundId: 'round-1', typeCode: undefined, conceptId: 'm1.s1.u01.c01',
  });
  assert.equal(levelTestPracticeHref('../other', summary.id, concept.concept_id), undefined);
  assert.equal(readLevelTestPractice('assessment-1', new URLSearchParams('round=https://other.test')).roundId, undefined);

  const markup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: summary }));
  assert.match(markup, /href="#diagnostic\/assessment-1\?round=round-1&amp;concept=m1\.s1\.u01\.c01"/);
  assert.match(markup, /소인수분해 틀린 유형 연습하기/);
  const completed = { ...summary, remediation: { ...remediation, concepts: [{ ...concept, status: 'practiced' }] } };
  const doneMarkup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: completed }));
  assert.match(doneMarkup, /보충 완료/);
  assert.doesNotMatch(doneMarkup, /href="#diagnostic/);
  const exhausted = { ...summary, remediation: { ...remediation, concepts: [{ ...concept, status: 'unavailable' }] } };
  const retryMarkup = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round: exhausted }));
  assert.match(retryMarkup, /href="#diagnostic\/assessment-1\?round=round-1&amp;concept=m1\.s1\.u01\.c01"/);
  assert.match(retryMarkup, /소인수분해 문항 다시 확인하기/);
});

test('학습 기록과 보충 학습의 수식이 있는 제목은 화면과 접근성 이름에 맞게 표시된다', () => {
  const title = '원주율 \\pi';
  const round = { ...summary, remediation: { ...remediation, concepts: [{ ...concept, title }] } };
  const panel = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round }));
  assert.match(panel, /aria-label="원주율 π 틀린 유형 연습하기"/);
  assert.match(panel, /class="katex"/);
  const session = { id: 42, submission_id: 42, input_version_number: 1, is_current: true,
    target_text: '구의 부피 = \\frac{4}{3} \\cdot r^3 \\cdot \\pi', created_at: summary.submitted_at,
    type_match: { selected_type: { source_topic_name: title } }, events: [], state: { solved: false } };
  const history = renderToStaticMarkup(createElement(LearningHistory, { data: { sessions: [session], paths: [] } }));
  assert.match(history, /href="#tutor\/42\?origin=learning"/);
  assert.match(history, /class="mfrac"/);
  assert.doesNotMatch(history.replace(/<annotation\b[^>]*>.*?<\/annotation>/gs, ''), /\\(?:frac|pi|cdot)|r\^3/);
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

function mountDiagnostic(api, typeCode) {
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
    const flow = useDiagnostic(api, remediation.assessment_id, undefined, typeCode);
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


test('type-based results have one entry for a type shared by multiple concepts', () => {
  const grouped = {...summary, remediation:{...remediation,
    types:[{code:'7103048',name:'괄호가 있는 일차방정식',level:1,streak:0,completed:false,answered:0}],
    concepts:[concept,{...concept,concept_id:'second-concept',title:'다른 개념'}]}};
  const markup=renderToStaticMarkup(createElement(LevelTestRemediationPanel,{round:grouped}));
  assert.equal((markup.match(/href="#diagnostic/g)||[]).length,1);
  assert.match(markup,/type=7103048/);
  assert.match(markup,/괄호가 있는 일차방정식/);
});

test('opening a selected type resolves its own question instead of a different current', async () => {
  const requests=[];
  const before={id:remediation.assessment_id,revision:4,phase:'remediation',
    types:[{code:'type-B',completed:false}],current:{id:'question-A',type_code:'type-A'}};
  const render=mountDiagnostic({
    get:async () => before,
    post:async (path,body) => {
      requests.push({path,body});return {...before,revision:5,current:{id:'question-B',type_code:'type-B'}};
    },
  },'type-B');
  render();await setImmediate();
  assert.equal(render().active.current.id,'question-B');
  assert.deepEqual(requests,[{path:'/diagnostics/assessment-1/next',body:{expected_revision:4,type_code:'type-B'}}]);
});

test('a depleted type links back to its original concept without hiding other available types', () => {
  const depleted = { ...concept, status: 'unavailable', type_codes: ['empty', 'also-open'] };
  const available = { ...concept, concept_id: 'm1.s1.u01.c02', status: 'needs_practice', type_codes: ['also-open'] };
  const round = { ...summary, items: [{id: 'item-1', concepts: [depleted]}],
    remediation: { ...remediation, concepts: [depleted, available], types: [
      { code: 'empty', name: '소진된 유형', completed: false, answered: 0 },
      { code: 'also-open', name: '추가 유형', completed: false, answered: 1 },
    ] } };
  const html = renderToStaticMarkup(createElement(LevelTestRemediationPanel, { round }));
  assert.match(html, /소진된 유형 문항 다시 확인하기/);
  assert.match(html, /추가 유형 틀린 유형 연습하기/);
  assert.match(html, /개념과 예제 보기/);
  assert.match(html, /level-test\?round=round-1&amp;item=item-1/);
});

test('type-specific depletion takes priority over a shared concept and the last request', async () => {
  const { remediationTargets, practiceUnavailable, practiceDifficulty } = await import('../src/level-remediation.ts');
  const linked = {concepts:[{...concept,type_codes:['a','b']}],
    types:[{code:'a', unavailable:true},{code:'b',unavailable:false}]};
  assert.deepEqual(remediationTargets(linked).map(t=>t.status),['unavailable','needs_practice']);
  assert.equal(practiceUnavailable(linked,null,undefined,'a'),true);
  assert.equal(practiceUnavailable(linked,'other type failed',undefined,'b'),false);
  assert.equal(practiceUnavailable(linked,'type a failed',concept.concept_id),false);
  assert.equal(practiceUnavailable(undefined,'empty',undefined,'a'),true);
  assert.equal(practiceDifficulty(null),'같은 유형의 새 문제 · 난이도 등급 미확정');
  assert.equal(practiceDifficulty(3),'연습 수준 3');
});
