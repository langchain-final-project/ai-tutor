import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { build } from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const bundle = await build({stdin:{contents:'export {tutoringStatus} from "../src/tutoring-status";export {questionHistory,performance,independentSuccess} from "../src/web-learning-model";export {continueStudy} from "../src/student-home-model";export {LearningHistory} from "../src/LearningHistory";export {tutorApi} from "../src/api/tutorSession";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'}});
const compiled={exports:{}},require=createRequire(import.meta.url);
new Function('require','module','exports',bundle.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),compiled,compiled.exports);
const {tutoringStatus,questionHistory,performance,independentSuccess,continueStudy,LearningHistory,tutorApi,createElement,renderToStaticMarkup}=compiled.exports;
const session=(id,state={},extra={})=>({id,submission_id:id,created_at:`2026-12-${String(id).padStart(2,'0')}T12:00:00Z`,is_current:true,can_submit:true,target_text:'방정식 (2/3)*x+3/4 = (2/4)x - 4를 풀어라.',subject:'mathematics',attempt_mode:'practice',state:{solved:false,...state},events:[],...extra});
const closed=session(2,{session_end:{reason:'student',ended_at:'2026-12-12T00:00:00Z',work_reviewed:false}});

test('student ending is complete without creating a correct answer or independent success',()=>{
  assert.deepEqual(tutoringStatus(closed),{status:'completed',reason:'student'});
  assert.equal(performance(closed),'풀이 확인 전 종료');
  assert.equal(independentSuccess(closed,[]),false);
  assert.equal(closed.state.solved,false);
});

test('history shows latest questions first and distinguishes automatic and student completion',()=>{
  const visual=session(3,{visual_tutoring:{status:'completed'}});
  const items=questionHistory([session(1),closed,visual,session(4,{}, {attempt_mode:'review',learning_context:{path_id:1}})]);
  assert.deepEqual(items.map(item=>item.session.id),[3,2,1]);
  assert.deepEqual(items.map(item=>[item.status,item.explanation]),[
    ['완료','풀이를 검토했어요.'],['완료','튜터링 종료'],['진행중','튜터링을 이어서 할 수 있어요']]);
  const verified=session(6,{solved:true},{events:[{intent:'submit',response:{verification:{judgement:'correct',completion:'complete'}}}]});
  assert.equal(questionHistory([verified])[0].explanation,'혼자 해결');
  const html=renderToStaticMarkup(createElement(LearningHistory,{data:{sessions:[visual],paths:[],limited:false}}));
  assert.match(html,/풀이 검토 완료/);
  assert.match(html,/풀이를 검토했어요\./);
  assert.doesNotMatch(html,/AI 검토|혼자 해결|도움받아 해결|맞는 것으로 보여요/);
  assert.equal(tutoringStatus(session(5,{solved:true})).status,'in_progress','A solved flag without verification cannot invent completion');
});

test('history renders stacked fractions, dates, statuses and links back to the owned tutor',()=>{
  const html=renderToStaticMarkup(createElement(LearningHistory,{data:{sessions:[session(1),closed],paths:[],limited:false}}));
  assert.ok(html.includes('학습 기록') && html.includes('진행 중') && html.includes('완료') && html.includes('튜터링 종료'));
  assert.ok(html.indexOf('#tutor/2?origin=learning')<html.indexOf('#tutor/1?origin=learning'));
  assert.equal((html.match(/class="mfrac"/g)??[]).length,6);
  assert.ok(!html.includes('(2/3)*x'));
});

test('ended sessions are removed from Continue even with an old active learning activity',()=>{
  assert.deepEqual(continueStudy({sessions:[closed,session(1)],paths:[]}).map(item=>item.sessionId),[1]);
  const path={id:1,source_session_id:1,status:'active',phase:'practice',active_session_id:2,type:{name:'일차방정식'},history:[{session_id:2,status:'active'}],next_action:{available:true}};
  assert.deepEqual(continueStudy({sessions:[closed],paths:[path]}),[]);
});

test('end API saves an empty draft with credentials without submitting a tutor turn',async()=>{
  const original=globalThis.fetch,calls=[];
  globalThis.fetch=async(url,options)=>{calls.push({url,options});return new Response(JSON.stringify(closed),{status:200});};
  try {
    const body={request_id:'ending-test-001',expected_revision:0,steps:[],student_text:''};
    assert.equal((await tutorApi.end(2,body)).id,2);
    assert.equal(calls[0].url,'/api/tutor-sessions/2/end');
    assert.equal(calls[0].options.credentials,'same-origin');
    assert.deepEqual(JSON.parse(calls[0].options.body),body);
    assert.equal(calls.length,1);
  } finally {globalThis.fetch=original;}
});
