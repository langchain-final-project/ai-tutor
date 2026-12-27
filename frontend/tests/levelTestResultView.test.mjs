import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { build } from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const source = readFileSync(new URL('../src/LevelTestScreen.tsx', import.meta.url), 'utf8');
const bundle = await build({
  stdin: { contents: source + '\nexport { Result };', loader: 'tsx', resolveDir: fileURLToPath(new URL('../src', import.meta.url)) },
  bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', jsx: 'automatic', loader: { '.css': 'empty' },
});
const require = createRequire(import.meta.url);

function setup(returnItem, fields = {}) {
  const slots = [];
  let cursor = 0;
  const react = { ...require('react'), useEffect() {}, useRef: value => ({ current: value }),
    useState(initial) {
      const index = cursor++;
      if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
      return [slots[index], value => { slots[index] = typeof value === 'function' ? value(slots[index]) : value; }];
    },
  };
  const module = { exports: {} };
  new Function('require', 'module', 'exports', bundle.outputFiles[0].text)(id => id.endsWith('.css') ? {} : id === 'react' ? react : id === 'mathlive/ssr' ? mathlive : require(id), module, module.exports);
  const round = { id: 'round-1', number: 1, scope_label: '수와 계산', items: [],
    remediation: { assessment_id: 'round-1', concepts: [{ concept_id: 'concept-1', title: '뺄셈', status: 'needs_practice', answered: 0 }] },
  };
  Object.assign(round, fields);
  return { render() { cursor = 0; return module.exports.Result({ round, loginUrl: '/login', returnItem }); } };
}

function nodes(root) {
  if (!root || typeof root !== 'object') return [];
  return [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)];
}

test('selecting a result tab mounts only its own panel and keeps the results-list link', () => {
  const screen = setup();
  let tree = screen.render();
  const panels = value => nodes(value).filter(node => node.props?.role === 'tabpanel');
  assert.deepEqual(panels(tree).map(node => node.props.id), ['level-concepts-panel']);
  assert.ok(nodes(tree).some(node => node.type === 'a' && node.props.href === '#history/tests'));
  nodes(tree).find(node => node.props?.id === 'level-questions-tab').props.onClick();
  tree = screen.render();
  assert.deepEqual(panels(tree).map(node => node.props.id), ['level-questions-panel']);
  nodes(tree).find(node => node.props?.id === 'level-concepts-tab').props.onClick();
  tree = screen.render();
  assert.deepEqual(panels(tree).map(node => node.props.id), ['level-concepts-panel']);
  const panel = nodes(tree).find(node => node.props?.id === 'level-concepts-panel');
  assert.equal(panel.props.children.props.showHeading, false);
});

test('returning from a question concept opens the question explanations tab', () => {
  const tree = setup('item-1').render();
  assert.deepEqual(nodes(tree).filter(node => node.props?.role === 'tabpanel').map(node => node.props.id), ['level-questions-panel']);
});

test('a held grade directs the student to the explanation without promising another check', () => {
  const screen = setup('pending', { items:[{id:'pending',answer:'?',judgement:'pending',expected_answer:'3'}],
    score:{correct:0,incorrect:0,total:1,unanswered:0,pending:1} });
  const words = nodes(screen.render()).flatMap(item => item.props?.children).filter(value=>typeof value==='string').join(' ');
  assert.match(words,/채점 보류/);
  assert.match(words,/자동으로 채점하지 못했어요. 정답과 풀이를 확인해 주세요./);
  assert.doesNotMatch(words,/판정 보류|채점을 확인하고 있어요/);
});
