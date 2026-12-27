import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';
import { readablePlainText } from '../src/question/math-html.ts';

const source = readFileSync(new URL('../src/learning/LearningActivityCarousel.tsx', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;

function setup(slides) {
  const slots = [];
  const calls = [];
  let cursor = 0;
  const react = {
    useState(initial) {
      const index = cursor++;
      if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
      return [slots[index], next => { slots[index] = typeof next === 'function' ? next(slots[index]) : next; }];
    },
    useRef(initial) {
      const index = cursor++;
      slots[index] ??= { current: initial };
      return slots[index];
    },
  };
  const module = { exports: {} };
  new Function('require', 'exports', code)(id => {
    if (id === 'react') return react;
    if (id === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) };
    if (id === 'react-native') return { Pressable: 'Pressable', ScrollView: 'ScrollView', Text: 'Text', View: 'View', StyleSheet: { create: value => value } };
    if (id === '../theme') return { colors: {}, fonts: {} };
    if (id === '../question/math-html') return { readablePlainText };
    if (id === './components') return { Button: 'Button', ui: {} };
    throw new Error(`Unexpected dependency: ${id}`);
  }, module.exports);
  const props = { slides, opening: false, error: '', open: item => calls.push(['open', item]), selectionChanged: () => calls.push(['selection']) };
  const render = () => { cursor = 0; return module.exports.LearningActivityCarousel(props); };
  const measure = width => nodes(render()).find(node => node.props.onLayout).props.onLayout({ nativeEvent: { layout: { width } } });
  measure(320);
  return { calls, props, render, measure };
}

function nodes(root) {
  if (!root || typeof root !== 'object') return [];
  return [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)];
}
const tabs = tree => nodes(tree).filter(node => node.props.accessibilityRole === 'tab');
const pager = tree => nodes(tree).find(node => node.type === 'ScrollView');
const current = tree => nodes(tree).find(node => node.props.importantForAccessibility === 'auto');
const cardButton = tree => nodes(current(tree)).find(node => node.type === 'Button');
const event = x => ({ nativeEvent: { contentOffset: { x, y: 0 } } });
const slide = (id, item) => ({ id, label: id, recommendation: { title: id, current: '현재', goal: '목표', next: '다음 안내', button: '문제 열기', item } });
const slides = () => [slide('next'), slide('continue', { sessionId: 23 }), slide('today', { pathId: 7 })];

test('activity cards format formulas in review titles and reasons', () => {
  const items = slides();
  items[1].recommendation.title = '원 넓이 \\pi r^2';
  items[1].recommendation.reason = '\\sqrt{25} 확인하기';
  const labels = nodes(setup(items).render()).filter(node => node.type === 'Text').map(node => node.props.children);
  assert.ok(labels.includes('원 넓이 π r²'));
  assert.ok(labels.some(text => typeof text === 'string' && text.includes('√') && text.includes('확인하기')));
});

test('entry prioritizes ongoing work once and record refresh does not advance the card', () => {
  const screen = setup(slides());
  assert.equal(tabs(screen.render())[1].props.accessibilityState.selected, true);
  screen.props.slides = [slide('next'), slide('continue'), slide('today', { pathId: 9 })];
  assert.equal(tabs(screen.render())[1].props.accessibilityState.selected, true);
  assert.deepEqual(screen.calls, []);
});

test('tabs and swipes select cards without opening a problem', () => {
  const screen = setup(slides());
  tabs(screen.render())[2].props.onPress();
  assert.equal(tabs(screen.render())[2].props.accessibilityState.selected, true);
  pager(screen.render()).props.onMomentumScrollEnd(event(0));
  assert.equal(tabs(screen.render())[0].props.accessibilityState.selected, true);
  assert.ok(!screen.calls.some(call => call[0] === 'open'));
});

test('a swipe blocks the action until settled and then opens only the selected recommendation', () => {
  const screen = setup(slides());
  pager(screen.render()).props.onScrollBeginDrag();
  assert.equal(cardButton(screen.render()).props.disabled, true);
  cardButton(screen.render()).props.onPress();
  assert.ok(!screen.calls.some(call => call[0] === 'open'));
  pager(screen.render()).props.onMomentumScrollEnd(event(640));
  cardButton(screen.render()).props.onPress();
  assert.deepEqual(screen.calls.at(-1), ['open', { pathId: 7 }]);
});

test('empty review stays available and its action selects next learning without navigation', () => {
  const screen = setup([slide('next'), slide('continue'), slide('today')]);
  tabs(screen.render())[2].props.onPress();
  assert.equal(cardButton(screen.render()).props.text, '다음 학습 보기');
  cardButton(screen.render()).props.onPress();
  assert.equal(tabs(screen.render())[0].props.accessibilityState.selected, true);
  assert.ok(!screen.calls.some(call => call[0] === 'open'));
});

test('resizing preserves the selected card and hides inactive cards from interaction and accessibility', () => {
  const screen = setup(slides());
  tabs(screen.render())[2].props.onPress();
  screen.measure(600);
  const tree = screen.render();
  assert.deepEqual(pager(tree).props.contentOffset, { x: 1200, y: 0 });
  const inactive = nodes(tree).filter(node => node.props.importantForAccessibility === 'no-hide-descendants');
  assert.equal(inactive.length, 2);
  assert.ok(inactive.every(node => node.props.pointerEvents === 'none' && node.props.accessibilityElementsHidden));
});

test('cards have visible space before measurement and expand for wrapped content without navigation', () => {
  const screen = setup(slides());
  const height = () => nodes(screen.render()).find(node => node.props.onLayout).props.style
    .reduce((style, value) => ({ ...style, ...value }), {}).height;
  assert.ok(height() > 0);
  pager(screen.render()).props.onContentSizeChange(960, 487.5);
  assert.ok(height() >= 487.5);
  screen.measure(600);
  pager(screen.render()).props.onContentSizeChange(1800, 0);
  assert.ok(height() >= 487.5);
  assert.equal(tabs(screen.render())[1].props.accessibilityState.selected, true);
  assert.deepEqual(screen.calls, []);
});
