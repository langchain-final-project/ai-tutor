import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';
import { readablePlainText } from '../src/question/math-html.ts';
import * as remediationUI from '../../frontend/src/level-remediation.ts';

const source = readFileSync(new URL('../src/level-test/LevelTestScreen.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source + '\nexport { StartScreen, RoundScreen, RoundResult, ResultItem };', {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

function setup({ round, overview } = {}) {
  const slots = [];
  let cursor = 0;
  const calls = [];
  const react = {
    useState(initial) {
      const index = cursor++;
      if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
      return [slots[index], value => { slots[index] = typeof value === 'function' ? value(slots[index]) : value; }];
    },
    useRef: current => ({ current }), useCallback: fn => fn,
  };
  const flow = { round, saveState: 'saved', error: '', busy: false,
    edit: (...args) => calls.push(['edit', ...args]), flush: async () => true,
    submit: async () => calls.push(['submit']) };
  const native = Object.fromEntries(['ActivityIndicator', 'KeyboardAvoidingView', 'Pressable', 'ScrollView', 'Text', 'TextInput', 'View'].map(name => [name, name]));
  Object.assign(native, { StyleSheet: { create: value => value }, Platform: { OS: 'android' },
    Keyboard: { dismiss() {} }, Alert: { alert: (...args) => calls.push(['alert', ...args]) } });
  const router = { navigate: value => calls.push(['navigate', value]), setParams: value => calls.push(['params', value]) };
  const module = { exports: {} };
  new Function('require', 'exports', compiled)(id => {
    if (id === 'react') return react;
    if (id === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }), Fragment: 'Fragment' };
    if (id === 'react-native') return native;
    if (id === 'expo-router') return { router };
    if (id === '../theme') return { colors: {}, fonts: {} };
    if (id === '../question/math-html') return { readablePlainText };
    if (id === '../learning/components') return { Button: 'Button', Dropdown: 'Dropdown', ui: {} };
    if (id === './presentation') return { LevelPageHeading: 'Heading', levelStyles: { content: {} } };
    if (id === './useLevelRound') return { useLevelRound: () => flow };
    if (id === '../../../frontend/src/level-remediation') return remediationUI;
    if (id === './useLevelOverview') return { useLevelOverview: () => ({ data: overview }) };
    if (id === './LevelHistory') return { openLevelPractice: (...args) => calls.push(['practice', ...args]) };
    return {};
  }, module.exports);
  return { calls, render(name, props) { cursor = 0; return module.exports[name](props); } };
}

function nodes(root) {
  if (!root || typeof root !== 'object') return [];
  return [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)];
}
const text = root => [root?.props?.children].flat(Infinity).filter(child => typeof child === 'string' || typeof child === 'number').join('');
const result = { id: 'round-1', number: 3, scope_label: '서버에서 받은 단원', items: [
  { id: 'item-1', answer: '4', judgement: 'incorrect', type_name: '검수된 유형', question_text: '서버 문제', solution_steps: ['서버 해설'] },
], score: { total: 10, correct: 2, incorrect: 3, unanswered: 1, pending: 5 },
remediation: { assessment_id: 'round-1', concepts: [{ concept_id: 'concept-1', title: '보충 개념', status: 'needs_practice' }] } };

test('native result tabs show only the selected content and retain the results-list action', () => {
  const screen = setup();
  const render = () => screen.render('RoundResult', { round: result, busy: false, error: '', next() {} });
  let tree = render();
  assert.ok(nodes(tree).some(node => text(node) === '보충 개념'));
  assert.ok(!nodes(tree).some(node => node.type === 'Button' && node.props.text === '오답 복습'));
  nodes(tree).find(node => node.props?.accessibilityRole === 'tab' && text(node.props.children) === '문항별 풀이').props.onPress();
  tree = render();
  assert.ok(!nodes(tree).some(node => text(node) === '보충 개념'));
  assert.ok(nodes(tree).some(node => node.type === 'Button' && node.props.text === '오답 복습'));
  const link = nodes(tree).find(node => node.type === 'Pressable' && text(node.props.children) === '테스트 결과 목록으로 →');
  link.props.onPress();
  assert.deepEqual(screen.calls.at(-1), ['navigate', { pathname: '/(tabs)/learning', params: { view: 'level-test' } }]);
});

test('math in a saved assessment heading and practice action is readable and keeps the original IDs', () => {
  const round = structuredClone(result);
  round.remediation.concepts[0].title = '원의 넓이 \\pi r^2';
  const screen = setup();
  const tree = screen.render('RoundResult', { round, busy: false, error: '', next() {} });
  assert.ok(nodes(tree).some(node => text(node) === '원의 넓이 π r²'));
  nodes(tree).find(node => node.props?.accessibilityLabel === '원의 넓이 π r² 추천 문제 풀기').props.onPress();
  assert.deepEqual(screen.calls, [['practice', 'round-1', 'concept-1', undefined]]);
});

test('recommendation action uses the actual assessment and concept IDs', () => {
  const screen = setup();
  const tree = screen.render('RoundResult', { round: result, busy: false, error: '', next() {} });
  nodes(tree).find(node => node.props?.accessibilityLabel === '보충 개념 추천 문제 풀기').props.onPress();
  assert.deepEqual(screen.calls, [['practice', 'round-1', 'concept-1', undefined]]);
});

test('results with no remediation open directly to explanations', () => {
  const screen = setup();
  const tree = screen.render('RoundResult', { round: { ...result, remediation: null }, busy: false, error: '', next() {} });
  const questions = nodes(tree).find(node => node.props?.accessibilityRole === 'tab' && text(node.props.children) === '문항별 풀이');
  assert.equal(questions.props.accessibilityState.selected, true);
  assert.ok(nodes(tree).some(node => node.type === 'Button' && node.props.text === '오답 복습'));
});

test('type-specific recommendations retain the result layout and pass the server type code', () => {
  const screen = setup();
  const round = { ...result, remediation: { ...result.remediation,
    types: [{ code: 'server-type', name: '서버 유형', completed: false, answered: 1 }],
  } };
  const tree = screen.render('RoundResult', { round, busy: false, error: '', next() {} });
  nodes(tree).find(node => node.props?.accessibilityLabel === '서버 유형 추천 문제 풀기').props.onPress();
  assert.deepEqual(screen.calls, [['practice', 'round-1', '', 'server-type']]);
  assert.equal(nodes(tree).filter(node => node.props?.accessibilityRole === 'tab').length, 2);
});

test('past results are reachable from the start heading even before the first result', () => {
  const screen = setup({ overview: { scope_options: [], results: [] } });
  const tree = screen.render('StartScreen', { open() {}, back() {} });
  nodes(tree).find(node => node.type === 'Heading').props.history();
  assert.deepEqual(screen.calls, [['navigate', { pathname: '/(tabs)/learning', params: { view: 'level-test' } }]]);
});

test('question navigation precedes the answer card and submission follows it separately', () => {
  const round = { ...result, state: 'in_progress', items: Array.from({ length: 10 }, (_, i) => ({ id: `item-${i}`, answer: '', question_text: `문제 ${i}` })) };
  const screen = setup({ round });
  const tree = screen.render('RoundScreen', { id: round.id, open() {}, back() {} });
  const list = nodes(tree);
  const numbers = list.filter(node => node.props?.accessibilityLabel?.match(/^\d+번 문제,/));
  assert.equal(numbers.length, 10);
  const input = list.findIndex(node => node.type === 'TextInput');
  assert.ok(list.indexOf(numbers.at(-1)) < input);
  assert.ok(list.findIndex(node => node.type === 'Button' && node.props.text === '전체 제출') > input);
  list[input].props.onChangeText('7');
  assert.deepEqual(screen.calls, [['edit', 'item-0', '7']]);
  const submit = list.find(node => node.type === 'Button' && node.props.text === '전체 제출');
  submit.props.onPress();
  assert.equal(screen.calls.at(-1)[0], 'alert');
  assert.ok(!screen.calls.some(call => call[0] === 'submit'));
});

test('depleted types distinguish remaining practice from concept and example links', () => {
  const concept = { concept_id: 'lesson', title: '분배법칙', type_codes: ['empty'], status: 'unavailable' };
  const round = { ...result, items: [{ ...result.items[0], concepts: [concept] }],
    remediation: { ...result.remediation, concepts: [concept], types: [{ code: 'empty', name: '문자와 식', completed: false, answered: 1 }] } };
  const screen = setup();
  const tree = screen.render('RoundResult', { round, busy: false, error: '', next() {} });
  assert.ok(nodes(tree).some(node => node.props?.accessibilityLabel === '문자와 식 문항 다시 확인하기'));
  assert.ok(nodes(tree).some(node => node.props?.text === '개념과 예제 보기'));
});

test('pending grades show a concrete next step consistently on Android and web', () => {
  const screen = setup();
  const resultTree = screen.render('RoundResult', { round: result, busy: false, error: '', next() {} });
  assert.ok(nodes(resultTree).some(node=>text(node).includes('채점 보류 5')));
  const item = { ...result.items[0], judgement:'pending' };
  const explanation = screen.render('ResultItem', { item, openConcept() {} });
  assert.ok(nodes(explanation).some(node => text(node) === '자동으로 채점하지 못했어요. 정답과 풀이를 확인해 주세요.'));
  const normal = screen.render('ResultItem', { item:result.items[0], openConcept() {} });
  assert.ok(!nodes(normal).some(node => text(node).includes('채점하지 못했어요')));
});
