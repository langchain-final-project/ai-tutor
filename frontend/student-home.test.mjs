import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { todayStudy, continueStudy, questionFrequency } from './src/student-home-model.ts';

const bundled = await build({stdin:{contents:'export { createHomeApi } from "./src/student-home-api"; export { ApiError } from "./src/auth";',resolveDir:import.meta.dirname},bundle:true,format:'esm',platform:'node',write:false});
const { createHomeApi, ApiError } = await import('data:text/javascript;base64,'+Buffer.from(bundled.outputFiles[0].text).toString('base64'));
const now = Date.parse('2026-12-07T12:00:00+09:00');

test('overview keeps both the new learning cards and live study shortcuts available during loading', async () => {
  const { outputFiles } = await build({
    stdin: { resolveDir: import.meta.dirname, contents: `
      import { createElement } from 'react';
      import { renderToStaticMarkup } from 'react-dom/server';
      import { StudentHome } from './src/StudentHome';
      export const html = renderToStaticMarkup(createElement(StudentHome, {
        view: 'overview', userId: 'learner', loginUrl: '/login'
      }));
    ` },
    bundle: true, platform: 'node', format: 'cjs', write: false, jsx: 'automatic',
    loader: { '.css': 'empty' }, define: { 'process.env.NODE_ENV': '"production"' },
  });
  const module = { exports: {} };
  const { createRequire } = await import('node:module');
  new Function('module', 'exports', 'require', outputFiles[0].text)(module, module.exports, createRequire(import.meta.url));
  const links = [...module.exports.html.matchAll(/href="(#[^"]+)"/g)].map(match => match[1]);
  for (const href of ['#history/notes', '#practice/concepts/m1-s1', '#level-test', '#home/today',
    '#home/continue', '#home/types', '#tutor/new?fresh=1', '#practice']) {
    assert.equal(links.filter(link => link === href).length, 1, href);
  }
});
function session(id, extra={}) { return {id,submission_id:id,input_version_number:1,subject:'math',source_text:'2x=8',target_text:'2x=8',input_kind:'text',revision:1,is_current:true,state:{solved:false},events:[],created_at:'2026-12-07T00:00:00Z',...extra}; }
function path(id, extra={}) { return {id,revision:1,source_session_id:100+id,type:{name:'일차방정식의 풀이',code:'7103047'},phase:'review_due',status:'review_scheduled',active_session_id:null,history:[],remediation:null,mastery_claim:false,review_count:0,review_due_at:'2026-12-06T00:00:00Z',next_action:{available:true,label:'복습하기',reason:'복습할 차례예요'},...extra}; }

test('today includes overdue and active reviews, with future, stale and completed records omitted',()=>{
  const paths=[path(1),path(2,{review_due_at:'2026-12-08T00:00:00Z'}),path(3,{phase:'review',active_session_id:31,history:[{session_id:31,question_text:'x=2',status:'active'}]}),path(4,{mobile_review:{status:'review_due',last_completed_session_id:41,review_count:2,due_at:'2026-12-09T00:00:00Z'}}),path(5,{mobile_review:{status:'completed',review_count:3,pending_session_id:null,due_at:null}}),path(6,{status:'source_changed'}),path(7,{review_count:3}),path(8,{next_action:{available:false,reason:'지원 문항 확인 중'}})];
  assert.deepEqual(todayStudy(paths,now).map(x=>x.key).sort(),['path-1','path-3','path-8']);
  assert.equal(todayStudy(paths,now).find(x=>x.pathId===8).disabled,true);
});
test('continue groups activities without duplicating a source or historical sibling',()=>{
  const paths=[path(1,{phase:'independent',active_session_id:10,history:[{session_id:10,status:'active',question_text:'x=4'}]}),path(2),path(3,{phase:'practice',active_session_id:null}),path(4,{phase:'review_due',mobile_review:{status:'review_due',last_completed_session_id:40,review_count:0,due_at:'2026-12-08T00:00:00Z'},history:[{session_id:40,status:'completed',question_text:'x=3'}]}),path(5,{phase:'remediation',active_session_id:null,next_action:{available:false,reason:'보충 먼저'}})];
  const sessions=[session(10),session(101),session(102),session(40,{state:{solved:true}}),session(105),session(200),session(201,{is_current:false}),session(202,{state:{solved:true}})];
  const values=continueStudy({paths,sessions});
  assert.deepEqual(values.map(x=>x.key),['path-1','path-3','session-105','session-200','session-202']);
});
test('question counts deduplicate uploads and exclude generated practice/review/independent questions',()=>{
  const type={selected_type:{source_topic_code:'7103047',source_topic_name:'일차방정식의 풀이'}};
  const sessions=[session(1,{submission_id:9,type_match:type}),session(2,{submission_id:9,type_match:type}),session(3,{type_match:type}),session(4,{type_match:type,learning_context:{path_id:1}}),session(5,{attempt_mode:'independent',type_match:type}),session(6,{attempt_mode:'review',type_match:type}),session(7)];
  const result=questionFrequency(sessions);
  assert.deepEqual(result.map(g=>[g.code,g.count]),[['7103047',2],['unknown',1]]);
});
test('all pages are loaded without duplicates and both cursors are independent',async()=>{
  const calls=[];const api=createHomeApi(async url=>{calls.push(url);return calls.length===1?{sessions:[session(10)],paths:[path(10)],next_session_id:10,next_path_id:null}:{sessions:[session(9),session(10)],paths:[],next_session_id:null,next_path_id:null};});
  const data=await api.records();assert.equal(data.limited,false);assert.equal(data.sessions.length,2);assert.equal(data.paths.length,1);
  assert.match(calls[1],/before_session_id=10&before_path_id=0/);
});
test('only a first-page 404 falls back to old APIs, with an explicit limit',async()=>{
  const calls=[];const api=createHomeApi(async url=>{calls.push(url);if(url.startsWith('/mobile'))throw new ApiError(404,'missing');return url.startsWith('/tutor')?[session(1)]:[path(1)];});
  const data=await api.records();assert.equal(data.limited,true);assert.equal(calls.length,3);
  let count=0;const later=createHomeApi(async()=>{if(++count>1)throw new ApiError(404,'missing');return {sessions:[],paths:[],next_session_id:3,next_path_id:null};});
  await assert.rejects(later.records(),e=>e.status===404);assert.equal(count,2);
});
test('authentication failures are preserved; malformed and repeated cursors do not spin',async()=>{
  await assert.rejects(createHomeApi(async()=>{throw new ApiError(401,'Authentication required');}).records(),e=>e.status===401);
  let count=0;await assert.rejects(createHomeApi(async()=>{count++;return {sessions:[],paths:[],next_session_id:5,next_path_id:null};}).records(),/cursor/);assert.equal(count,2);
  await assert.rejects(createHomeApi(async()=>({sessions:[],paths:[],next_session_id:'bad',next_path_id:null})).records(),/cursor/);
});
test('opening an unfinished review reuses its existing session without posting next',async()=>{
  const calls=[];const api=createHomeApi(async(url,signal,body)=>{calls.push({url,body});return path(1,{phase:'review',active_session_id:77,mobile_review:{status:'review_active'},history:[{session_id:77,mode:'review',status:'active'}]});});
  assert.equal(await api.openPath(1),77);assert.equal(calls.length,1);assert.equal(calls[0].body,undefined);
});
test('due review opens using latest revision, and a conflict re-reads the server',async()=>{
  const calls=[];const api=createHomeApi(async(url,signal,body)=>{calls.push({url,body});if(body)throw new ApiError(409,'changed');return path(1,{revision:7,active_session_id:calls.length>1?88:null,history:calls.length>1?[{session_id:88,status:'active'}]:[]});});
  assert.equal(await api.openPath(1),88);assert.deepEqual(calls[1].body,{expected_revision:7});assert.equal(calls.length,3);
});
test('a network failure never automatically posts a second next request',async()=>{
  const calls=[];const api=createHomeApi(async(url,signal,body)=>{calls.push({url,body});if(body)throw new Error('offline');return path(1);});
  await assert.rejects(api.openPath(1),/offline/);assert.equal(calls.filter(c=>c.body).length,1);
  await assert.rejects(api.openPath(-1),/ID/);
});
test('completed and changed paths cannot open or create another question',async()=>{
  for(const status of ['completed','source_changed','activity_changed']){let requests=0;const api=createHomeApi(async()=>{requests++;return path(1,{status});});await assert.rejects(api.openPath(1),/상태/);assert.equal(requests,1);}
});
