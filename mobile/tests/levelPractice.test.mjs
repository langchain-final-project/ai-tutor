import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import ts from 'typescript';

const hooks = readFileSync(new URL('../src/diagnostic/client.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(hooks, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const run = new Function('require', 'exports', outputText);
const shared = {};
const source = readFileSync(new URL('../../frontend/src/diagnostic-session.ts', import.meta.url), 'utf8');
new Function('exports', ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText)(shared);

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
  run(id => id === 'react' ? react : shared, api);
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

test('새로고침은 진단을 조회만 하고 같은 문항의 미전송 답과 재시도 번호를 유지한다', async () => {
  const state={id:'round-uuid',revision:2,phase:'remediation',types:[{code:'A',completed:false}],
    current:{id:'one',type_code:'A'}};
  let latest=state;
  const writes=[];
  const render=mount({get:async()=>latest,post:async(path,body)=>{
    writes.push({path,body});throw new Error('offline');
  }},'A');
  await new Promise(resolve=>setImmediate(resolve));
  render().setAnswer('2/3');
  await render().refresh();
  assert.equal(render().answer,'2/3');
  assert.deepEqual(writes,[]);
  await render().submit();
  await render().refresh();
  assert.equal(render().retrying,true);
  await render().submit();
  assert.deepEqual(writes[0],writes[1]);
  latest={...state,revision:3,current:{...state.current,id:'two'}};
  await render().refresh();
  assert.equal(render().answer,'');
  assert.equal(render().previousAnswer,'2/3');
  assert.equal(render().retrying,false);
  latest={...state,revision:4,current:null,blocked_reason:'소진'};
  await render().refresh();
  assert.equal(render().active.blocked_reason,'소진');
  assert.equal(writes.length,2);
});

test('invalid and stale refreshes cannot replace the active diagnostic answer or show transport errors', async () => {
  const initial={id:'round-uuid',revision:2,phase:'remediation',types:[{code:'A',completed:false}],current:{id:'q',type_code:'A'}};
  let latest=initial, failure=null;
  const writes=[];
  const render=mount({get:async()=>{ if(failure) throw failure; return latest; },post:async(...args)=>writes.push(args)},'A');
  await new Promise(resolve=>setImmediate(resolve));
  render().setAnswer('5/6');
  for (const stale of [{...initial,revision:1,current:null}, {...initial,revision:3,current:{}}, {...initial,revision:undefined,current:null}]) {
    latest=stale;
    await render().refresh();
    assert.equal(render().answer, '5/6');
    assert.equal(render().active.current.id, 'q');
    assert.match(render().error,/최신 기록/);
  }
  for (const error of [new TypeError('Failed to fetch'),{status:503,detail:'저장 구조를 먼저 준비해 주세요.'},{status:409,detail:'request ID conflict'}]) {
    failure=error;
    await render().refresh();
    assert.equal(render().answer, '5/6');
    assert.doesNotMatch(render().error,/Failed|저장 구조|request ID/);
    assert.match(render().error,/[가-힣]/);
  }
  assert.deepEqual(writes,[]);
});
