import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../src/level-test/LevelHistory.tsx', import.meta.url), 'utf8');
const code = ts.transpileModule(source + '\nexport { ResultCard };', { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;
const calls = [];
const module = { exports: {} };
new Function('require', 'exports', code)(id => {
  if (id === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }), Fragment: 'Fragment' };
  if (id === 'expo-router') return { router: { navigate: value => calls.push(value) } };
  if (id === 'react-native') return { ...Object.fromEntries(['ActivityIndicator', 'Pressable', 'Text', 'View'].map(name => [name, name])), StyleSheet: { create: value => value } };
  if (id === '../learning/components') return { Button: 'Button', ui: {} };
  if (id === '../learning/model') return { formatRecordDate: value => value };
  if (id === '../theme') return { colors: {}, fonts: {} };
  throw new Error(`Unexpected dependency: ${id}`);
}, module.exports);

function nodes(root) {
  if (!root || typeof root !== 'object') return [];
  return [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)];
}
const texts = tree => nodes(tree).filter(node => node.type === 'Text').map(node => [node.props.children].flat(Infinity).join(''));
const summary = (id, number = 1) => ({ id, number, state: 'submitted', scope_label: '서버 단원', submitted_at: '서버 제출일', created_at: '서버 생성일',
  score: { correct: 7, total: 10 }, answered_count: 9,
  remediation: { answered: 8, concepts: [{ status: 'practiced' }, { status: 'needs_practice' }] } });

test('history keeps the active round first and preserves the exact server result order', () => {
  const active = { ...summary('active'), state: 'in_progress' };
  const data = { active_round: active, results: [summary('later', 4), summary('earlier', 2)] };
  const tree = module.exports.LevelHistory({ data, loading: false, refresh() {} });
  const cards = nodes(tree).filter(node => typeof node.type === 'function' && node.type.name === 'ResultCard');
  assert.deepEqual(cards.map(node => node.props.round.id), ['active', 'later', 'earlier']);
  assert.ok(texts(tree).includes('완료한 테스트 2개'));
});

test('result card displays existing score and practice counts and opens the same round', () => {
  calls.length = 0;
  const tree = module.exports.ResultCard({ round: summary('round-from-server', 6) });
  const values = texts(tree);
  assert.ok(values.includes('7'));
  assert.ok(values.includes('/ 10 정답'));
  assert.ok(values.some(value => value.includes('추천 연습 8문제') && value.includes('연습을 완료한 개념 1개')));
  assert.ok(values.includes('서버 제출일'));
  tree.props.onPress();
  assert.deepEqual(calls, [{ pathname: '/(tabs)/level-test', params: { round: 'round-from-server', from: 'learning' } }]);
});

test('ongoing card retains answered count and the resume destination', () => {
  calls.length = 0;
  const round = { ...summary('ongoing'), state: 'in_progress', submitted_at: null, score: null };
  const tree = module.exports.ResultCard({ round });
  assert.ok(texts(tree).includes('9/10문제 입력'));
  assert.ok(texts(tree).includes('서버 생성일'));
  assert.ok(texts(tree).includes('이어서 풀기'));
  tree.props.onPress();
  assert.equal(calls[0].params.round, 'ongoing');
});

test('type and concept recommendations reuse the same diagnostic client and clear stale selectors', () => {
  calls.length = 0;
  module.exports.openLevelPractice('assessment-A', 'concept-A', '7103047');
  module.exports.openLevelPractice('assessment-B', 'concept-B');
  assert.deepEqual(calls, [
    { pathname: '/(tabs)/diagnostic', params: { assessment: 'assessment-A', concept: '', type: '7103047' } },
    { pathname: '/(tabs)/diagnostic', params: { assessment: 'assessment-B', concept: 'concept-B', type: '' } },
  ]);
});
