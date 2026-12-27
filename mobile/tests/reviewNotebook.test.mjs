import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';
import { readablePlainText } from '../src/question/math-html.ts';

const source = readFileSync(new URL('../src/learning/ReviewNotebook.tsx', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;

function setup(items) {
  const slots = [];
  const calls = [];
  let cursor = 0;
  const react = { useState(initial) {
    const index = cursor++;
    if (!(index in slots)) slots[index] = initial;
    return [slots[index], value => { slots[index] = value; }];
  } };
  const module = { exports: {} };
  new Function('require', 'exports', code)(id => {
    if (id === 'react') return react;
    if (id === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }), Fragment: 'Fragment' };
    if (id === 'react-native') return { ...Object.fromEntries(['Modal', 'Pressable', 'ScrollView', 'Text', 'View'].map(name => [name, name])), StyleSheet: { create: value => value } };
    if (id === '../theme') return { colors: {}, fonts: {} };
    if (id === '../question/math-html') return { readablePlainText };
    if (id === './components') return { Button: 'Button', ui: {} };
    if (id === './model') return { formatRecordDate: value => value };
    if (id === '../practice/model') return { semesters: [{ id: 'm1-s1', label: '중학교 1학년 1학기' }] };
    throw new Error(`Unexpected dependency: ${id}`);
  }, module.exports);
  const props = { items, semester: 'all', hasRecords: true,
    changeSemester: value => calls.push(['semester', value]),
    open: id => calls.push(['open', id]), newQuestion: () => calls.push(['new']) };
  return { calls, props, render() { cursor = 0; return module.exports.ReviewNotebook(props); } };
}

function nodes(root) {
  if (!root || typeof root !== 'object') return [];
  return [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)];
}
const cards = tree => nodes(tree).filter(node => node.type === 'Pressable' && node.props.accessibilityLabel?.endsWith('문제 상세'));
const filter = (tree, label) => nodes(tree).find(node => node.props.accessibilityRole === 'tab' && node.props.accessibilityLabel.startsWith(label));
const entry = (id, status, description) => ({ status, description, title: '일차방정식', semester: 'm1-s1', session: {
  id, created_at: '2026-12-12', target_text: '2x + 3 = 11', type_match: { selected_type: { source_topic_name: '일차방정식' } },
} });

test('status filters use the existing statuses and keep saved problems in All', () => {
  const screen = setup([entry(1, '저장한 문제', '문제 풀이 진행 중'), entry(2, '복습할 차례', '2차 복습 · 지난 복습'), entry(3, '복습 완료', '3차 복습까지 마쳤어요')]);
  assert.equal(cards(screen.render()).length, 3);
  filter(screen.render(), '복습할 차례').props.onPress();
  assert.equal(cards(screen.render()).length, 1);
  cards(screen.render())[0].props.onPress();
  assert.deepEqual(screen.calls, [['open', 2]]);
  filter(screen.render(), '복습 완료').props.onPress();
  cards(screen.render())[0].props.onPress();
  assert.deepEqual(screen.calls.at(-1), ['open', 3]);
});

test('record cards show readable math in compact previews and accessible titles without modifying the saved question', () => {
  const item = entry(4, '저장한 문제', '풀이 진행 중');
  const original = '원기둥의 부피 = \\pi \\cdot r^2 \\cdot h\n구의 부피 = \\frac{4}{3} \\cdot \\pi \\cdot r^3';
  item.session.target_text = original;
  item.session.type_match.selected_type.source_topic_name = '부피와 \\pi';
  item.title = '부피와 \\pi';
  const card = cards(setup([item]).render())[0];
  const preview = nodes(card).find(node => node.type === 'Text' && node.props.numberOfLines === 2);
  assert.match(card.props.accessibilityLabel, /부피와 π/);
  assert.match(preview.props.children, /π · r² · h/);
  assert.match(preview.props.children, /π · r³/);
  assert.doesNotMatch(preview.props.children, /[\\{}]/);
  assert.equal(item.session.target_text, original);
});

test('the existing schedule description is displayed verbatim', () => {
  const description = '2차 복습 · 지난 복습';
  const screen = setup([entry(91, '복습할 차례', description)]);
  assert.ok(nodes(screen.render()).some(node => node.type === 'Text' && node.props.children === description));
  cards(screen.render())[0].props.onPress();
  assert.deepEqual(screen.calls, [['open', 91]]);
});

test('an empty status filter can return to All without opening or creating a problem', () => {
  const screen = setup([entry(1, '저장한 문제', '다음 학습을 이어갈 수 있어요')]);
  filter(screen.render(), '복습 완료').props.onPress();
  assert.equal(cards(screen.render()).length, 0);
  nodes(screen.render()).find(node => node.type === 'Button' && node.props.text === '전체 문제 보기').props.onPress();
  assert.equal(cards(screen.render()).length, 1);
  assert.deepEqual(screen.calls, []);
});

test('semester selection retains the existing all, known-semester and unknown choices', () => {
  const screen = setup([]);
  const option = nodes(screen.render()).find(node => node.props.accessibilityRole === 'radio' && node.props.children.props.children === '학기 미확인');
  option.props.onPress();
  assert.deepEqual(screen.calls, [['semester', 'unknown']]);
  const options = nodes(screen.render()).filter(node => node.props.accessibilityRole === 'radio');
  assert.equal(options.length, 3);
});
