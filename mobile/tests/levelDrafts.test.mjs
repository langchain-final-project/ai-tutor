import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../src/level-test/useLevelRound.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
class ApiError extends Error { status = 409; }

async function setup() {
  const server = { id:'round', state:'in_progress', items: [
    {id:'a',answer:'1',version:1}, {id:'b',answer:'',version:0}, {id:'c',answer:'',version:0},
  ] };
  const copies = [];
  const update = (id,answer) => {
    const item = server.items.find(x => x.id === id);
    item.answer = answer;
    item.version += 1;
  };
  const api = {
    get: async () => structuredClone(server),
    save: async (_, entry) => {
      const saved = server.items.find(x => x.id === entry.item_id);
      if (saved.answer !== entry.answer && saved.version !== entry.expected_version) throw new ApiError();
      update(entry.item_id, entry.answer);
      return structuredClone(server);
    },
    submit: async (_, request, sheet) => {
      copies.push({request, sheet});
      if (sheet.some((entry,index) => entry.answer !== server.items[index].answer)) throw new ApiError();
      if (api.fail) throw Error('lost connection');
      server.state = 'submitted';
      return structuredClone(server);
    },
  };
  let idx=0, identifier=0;
  const state=[];
  const react = {
    useState(v) { const i=idx++; if (!(i in state)) state[i]=v; return [state[i],value=>{state[i]=value;}]; },
    useRef(v) { return state[idx++] ??= { current:v }; },
    useCallback(fn) { return fn; }, useEffect() {},
  };
  const imports = { 'react':react, 'expo-router':{useFocusEffect(){}}, 'react-native':{},
    '../api/client':{ApiError},'../question/state':{newId:()=>String(++identifier)},'./api':{levelApi:api,levelError:String} };
  const hooks = {};
  new Function('require','exports', 'setTimeout', 'clearTimeout', outputText)(id=>imports[id],hooks,()=>1,()=>{});
  const render = () => { idx=0; return hooks.useLevelRound(server.id); };
  render().reload();
  await new Promise(resolve=>setImmediate(resolve));
  return {render,server,copies,update,api};
}

test('a mobile autosave cannot silently include another device’s unseen answers', async () => {
  const {render,update,server,copies}=await setup();
  update('a','9');
  update('c','5');
  render().edit('b','7');
  await render().submit();
  assert.deepEqual(copies[0].sheet.map(item=>item.answer),['1','7','']);
  assert.equal(server.state,'in_progress');
  assert.equal(render().saveState,'conflict');
  assert.equal(render().changed.answer,'9');
  assert.equal(render().round.items[0].answer,'1');
  render().keepLocalAnswer();
  assert.equal(render().changed.answer,'5');
  render().restore();
  await render().submit();
  assert.deepEqual(copies[1].sheet.map(item=>item.answer),['1','7','5']);
  assert.equal(server.state,'submitted');
});

test('a failed submission keeps the request ID only while the sheet stays identical',async()=>{
  const {render,copies,api}=await setup();
  api.fail=true;
  await render().submit();
  await render().submit();
  assert.equal(copies[0].request,copies[1].request);
  api.fail=false;
  render().edit('b','3');
  await render().submit();
  assert.notEqual(copies[0].request,copies[2].request);
  assert.equal(copies[2].sheet[1].answer,'3');
});
