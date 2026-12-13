import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import ts from 'typescript';

const hooks = readFileSync(new URL('../src/level-test/practice-client.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(hooks, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const run = new Function('require', 'exports', outputText);

function mount(transport, typeCode) {
  const slots = [];
  const effects = [];
  let index = 0;
  const react = {
    useState(initial) {
      const slot = index++;
      if (!(slot in slots)) slots[slot] = initial;
      return [slots[slot], value => { slots[slot] = typeof value === 'function' ? value(slots[slot]) : value; }];
    },
    useRef(initial) {
      const slot = index++;
      slots[slot] ??= { current: initial };
      return slots[slot];
    },
    useEffect(effect) {
      const slot = index++;
      if (!(slot in slots)) {
        slots[slot] = true;
        effects.push(effect);
      }
    },
  };
  const api = {};
  run(() => react, api);
  function render() {
    index = 0;
    return api.useDiagnostic(transport, 'round-uuid', undefined, typeCode);
  }
  render();
  effects.forEach(effect => effect());
  return render;
}

test('linked mobile practice loads one assessment, requests its concept, and updates progress', async () => {
  const practice = '/diagnostics/round-uuid';
  const concept = 'integer-addition';
  const state = { id: 'round-uuid', revision: 0, current: null };
  const submitted = [];
  const render = mount({
    async get(path) {
      assert.equal(path, practice);
      return state;
    },
    async post(path, body) {
      if (path === `${practice}/next`) {
        assert.deepEqual(body, { expected_revision: 0, concept_id: concept });
        return { ...state, revision: 1, current: { id: 'recommended-item' } };
      }
      assert.equal(path, `${practice}/answers`);
      assert.equal(body.expected_revision, 1);
      assert.equal(body.item_id, 'recommended-item');
      submitted.push(body);
      if (body.answer === '?') throw { status: 422, detail: '자동 채점 범위 밖의 답이에요.' };
      if (submitted.length === 2) throw new Error('The answer response was lost');
      return { ...state, revision: 2, last_result: { correct: true },
        remediation: { concepts: [{ concept_id: concept, answered: 1 }] } };
    },
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(render().active.id, 'round-uuid');
  await render().next(concept);
  render().setAnswer('?');
  await render().submit();
  assert.equal(render().retrying, false);
  render().setAnswer('4');
  await render().submit();
  assert.equal(render().retrying, true);
  await render().submit();
  assert.notEqual(submitted[0].request_id, submitted[1].request_id);
  assert.deepEqual(submitted[1], submitted[2]);
  assert.equal(render().active.remediation.concepts[0].answered, 1);
});


test('a type link opens its own saved question before displaying the practice screen', async () => {
  const requests=[];
  const before={id:'round-uuid',revision:2,phase:'remediation',types:[{code:'type-B',completed:false}],
    current:{id:'question-A',type_code:'type-A'}};
  const render=mount({
    get:async () => before,
    post:async (path,body) => {
      requests.push({path,body});return {...before,revision:3,current:{id:'question-B',type_code:'type-B'}};
    },
  },'type-B');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(render().active.current.id,'question-B');
  assert.deepEqual(requests,[{path:'/diagnostics/round-uuid/next',body:{expected_revision:2,type_code:'type-B'}}]);
});
