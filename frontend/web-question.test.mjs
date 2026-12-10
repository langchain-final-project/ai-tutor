import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { prepareWebTurn, sameWork, verifiedWebWork, reviewedWebCompletion, matchingResponse, readQuestionEntry, guidanceKind } from './src/web-question-state.ts';
const bundle=await build({stdin:{contents:'export {createWebLearningFlow} from "./src/web-learning-flow";export {learningPathApi} from "./src/api/learningPath";export {tutorApi} from "./src/api/tutorSession";export {ApiError} from "./src/auth";',resolveDir:import.meta.dirname},bundle:true,format:'esm',platform:'node',write:false});
const {createWebLearningFlow,learningPathApi,tutorApi,ApiError}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].text).toString('base64'));
const step=(id,text,state='active')=>({id,text,state});
const work=[step('a','2x=8')];
const snapshot=(events=[],extra={})=>({id:10,revision:3,state:{solved:false},events,...extra});
const event=(intent='submit',extra={})=>({id:1,intent,steps:work,student_text:'',response:{action:'next_step',message:'양변을 2로 나누어 보세요.',verification:{judgement:'correct',completion:'complete'}},...extra});
const path=(extra={})=>({id:1,revision:7,phase:'independent',...extra});

test('only submit appends the next line; drafts and deleted lines remain intact',()=>{
  const steps=[...work,step('b','x=5','deleted')];
  const body=prepareWebTurn(snapshot(),steps,' x=4 ','  생각  ','submit','request','entry');
  assert.deepEqual(body.steps,[...steps,step('entry','x=4')]);assert.equal(body.student_text,'생각');assert.equal(body.expected_revision,3);assert.equal(body.request_id,'request');assert.equal(steps.length,2);
  for(const intent of ['hint','more_help','answer'])assert.deepEqual(prepareWebTurn(snapshot(),steps,'x=4','',intent,'request','entry').steps,steps);
});
test('structured drawing work survives a typed addition and edits invalidate the old verification',()=>{
  const drawing=step('figure','@drawing {"points":[["2","3"]]}');
  const submitted=prepareWebTurn(snapshot(),[drawing],'점의 좌표를 표시했어요.','','submit','request','entry');
  assert.deepEqual(submitted.steps,[drawing,step('entry','점의 좌표를 표시했어요.')]);
  const solved=snapshot([event('submit',{steps:submitted.steps})],{state:{solved:true}});
  assert.equal(verifiedWebWork(solved,submitted.steps,'',''),true);
  assert.equal(verifiedWebWork(solved,[{...drawing,text:'@drawing {"points":[["2","4"]]}'},submitted.steps[1]],'',''),false);
});
test('empty/deleted-only work cannot be silently treated as a submitted solution',()=>{
  assert.throws(()=>prepareWebTurn(snapshot(),[step('a','x=4','deleted')],'','','submit','request','entry'),/풀이 한 줄/);
  assert.doesNotThrow(()=>prepareWebTurn(snapshot(),[],'','어디서 시작할까요?','submit','request','entry'));
});
test('work limits apply before a pending model request can be created',()=>{
  assert.throws(()=>prepareWebTurn(snapshot(),Array.from({length:100},(_,i)=>step(String(i),'x=1')),'x=2','','submit','request','entry'),/100줄/);
  assert.throws(()=>prepareWebTurn(snapshot(),[step('a','x'.repeat(24001))],'','','hint','request','entry'),/24,000/);
});
test('editing, deleting or an unsubmitted next line invalidate completion',()=>{
  const solved=snapshot([event()],{state:{solved:true}});
  assert.equal(verifiedWebWork(solved,work,'',''),true);
  assert.equal(verifiedWebWork(solved,[step('a','2x=9')],'',''),false);
  assert.equal(verifiedWebWork(solved,[step('a','2x=8','deleted')],'',''),false);
  assert.equal(verifiedWebWork(solved,work,'x=4',''),false);
  assert.equal(verifiedWebWork(solved,work,'','새 생각'),false);
});
test('an answer response or an older successful submission cannot establish current completion',()=>{
  assert.equal(verifiedWebWork(snapshot([event('answer')],{state:{solved:true}}),work,'',''),false);
  const later=event('submit',{id:2,response:{verification:{judgement:'incorrect',completion:'incomplete'}}});
  assert.equal(verifiedWebWork(snapshot([event(),later],{state:{solved:true}}),work,'',''),false);
});
test('AI tutoring completion stays separate from verified work and is invalidated by edits',()=>{
  const completion={status:'completed',source:'ai_review',verified:false};
  const done=event('submit',{response:{action:'tutor_complete',message:'이번 문제를 마쳤어요.',visual_tutoring:completion}});
  const saved=snapshot([done],{state:{solved:false,visual_tutoring:completion}});
  assert.equal(reviewedWebCompletion(saved,work,'',''),true);
  assert.equal(verifiedWebWork(saved,work,'',''),false);
  assert.equal(reviewedWebCompletion(saved,[step('a','2x=9')],'',''),false);
  assert.equal(reviewedWebCompletion(saved,work,'x=4',''),false);
  assert.equal(reviewedWebCompletion(saved,work,'','새 질문'),false);
  assert.equal(reviewedWebCompletion({...saved,is_current:false},work,'',''),false);
  assert.equal(reviewedWebCompletion(snapshot([event('answer')],{state:saved.state}),work,'',''),false);
  assert.equal(guidanceKind(done),'notice');
});
test('hints match the current work and answers stay separate',()=>{
  const first=event('hint'),answer=event('answer',{id:2});
  assert.equal(matchingResponse(snapshot([first,answer]),work,'').id,first.id);
  assert.equal(matchingResponse(snapshot([first]),[step('a','x=4')],''),undefined);
  assert.equal(sameWork(work,[...work,step('empty','')]),true);
});
test('entry restoration is scoped text data and safely rejects malformed saved values',()=>{
  assert.deepEqual(readQuestionEntry(null),{question:'',mode:'photo'});
  assert.deepEqual(readQuestionEntry({question:{},mode:'other'}),{question:'',mode:'photo'});
  assert.equal(readQuestionEntry({question:'x'.repeat(10001),mode:'text'}).question.length,10000);
});
function port(overrides={}){const calls=[];const invoke=(name,result)=>async(...args)=>{calls.push({name,args});return typeof result==='function'?result(...args):result;};return {calls,get:invoke('get',path({mobile_review:{status:'learning'}})),start:invoke('start',path()),adopt:invoke('adopt',path({mobile_review:{status:'learning'}})),openPath:invoke('open',42),complete:invoke('complete',path({mobile_review:{last_completed_session_id:10}})),...overrides};}
test('first similar-problem action creates/adopts/opens the next problem in one action',async()=>{
  const api=port();const value=await createWebLearningFlow(api).advance(10,null,false);
  assert.deepEqual(api.calls.map(x=>x.name),['start','adopt','open']);assert.equal(value.sessionId,42);
});
test('an existing mobile-policy path is not adopted again',async()=>{
  const api=port();await createWebLearningFlow(api).advance(10,path(),false);
  assert.deepEqual(api.calls.map(x=>x.name),['get','open']);
});
test('explicit remediation shows the concept before opening a practice problem',async()=>{
  const api=port();const value=await createWebLearningFlow(api).advance(10,null,true);
  assert.deepEqual(api.calls.map(x=>x.name),['start','adopt']);assert.equal(value.sessionId,null);
});
test('completion sends the displayed path revision and exact session id',async()=>{
  const api=port();await createWebLearningFlow(api).complete(path(),10);
  assert.deepEqual(api.calls[0].args.slice(0,3),[1,7,10]);
});
test('a lost completion response is recovered by GET; no automatic duplicate completion',async()=>{
  let posts=0,gets=0;const api=port({complete:async()=>{posts++;throw new Error('connection lost');},get:async()=>{gets++;return path({mobile_review:{last_completed_session_id:10}});}});
  assert.equal((await createWebLearningFlow(api).complete(path(),10)).mobile_review.last_completed_session_id,10);assert.equal(posts,1);assert.equal(gets,1);
});
test('failed or cancelled completion without server proof never becomes success',async()=>{
  const api=port({complete:async()=>{throw new Error('offline');}});await assert.rejects(createWebLearningFlow(api).complete(path(),10),/offline/);
  const c=new AbortController();c.abort();let read=0;const cancelled=port({complete:async()=>{throw new Error('aborted');},get:async()=>{read++;return path();}});await assert.rejects(createWebLearningFlow(cancelled).complete(path(),10,c.signal),/aborted/);assert.equal(read,0);
});
test('existing tutor turn and mobile completion API contracts keep credentials and request identity',async()=>{
  const original=globalThis.fetch,calls=[];globalThis.fetch=async(url,options)=>{calls.push({url,options});return new Response(JSON.stringify(path()),{status:200});};
  try {
    const body=prepareWebTurn(snapshot(),work,'x=4','','submit','same-request','entry');
    await tutorApi.turn(10,body);await tutorApi.turn(10,body);
    assert.deepEqual(JSON.parse(calls[0].options.body),JSON.parse(calls[1].options.body));
    await learningPathApi.adopt(1);await learningPathApi.complete(1,7,10);
    assert.equal(calls[2].url,'/api/mobile/learning-paths/1/adopt');assert.equal(calls[3].url,'/api/mobile/learning-paths/1/complete');
    assert.deepEqual(JSON.parse(calls[3].options.body),{expected_revision:7,expected_session_id:10});
    assert.ok(calls.every(c=>c.options.credentials==='same-origin'));
  } finally {globalThis.fetch=original;}
});

test('bank practice opens an owned review submission without calling mastery or review completion',async()=>{
  const original=globalThis.fetch,calls=[];
  globalThis.fetch=async(url,options)=>{calls.push({url,options});return new Response(JSON.stringify({submission_id:42}),{status:200});};
  try {
    const opened=await learningPathApi.openBankRecommendation(22,'M3_1_04_00043_65655.png');
    assert.equal(opened.submission_id,42);
    assert.equal(calls.length,1);
    assert.equal(calls[0].url,'/api/tutor-sessions/22/bank-recommendations/M3_1_04_00043_65655.png/open');
    assert.equal(calls[0].options.credentials,'same-origin');
    assert.equal(calls[0].options.method,'POST');
    assert.deepEqual(JSON.parse(calls[0].options.body),{});
  } finally {globalThis.fetch=original;}
});

test('a server without the new policy endpoint keeps the existing web learning flow',async()=>{
  const api=port({adopt:async()=>{throw new ApiError(404,'Not Found');}});
  const result=await createWebLearningFlow(api).advance(10,null,false);
  assert.equal(result.legacy,true);assert.equal(result.sessionId,42);
});
test('adoption authorization and missing-owned-resource errors are not treated as a legacy server',async()=>{
  for(const error of [new ApiError(401,'Authentication required'),new ApiError(404,'Learning path not found')]){
    let next=0;const api=port({adopt:async()=>{throw error;},openPath:async()=>{next++;return 42;}});
    await assert.rejects(createWebLearningFlow(api).advance(10,null,false),e=>e===error);assert.equal(next,0);
  }
});

test('hints appear only for requested help or wrong work; normal feedback stays out of hints',()=>{
  const result=(intent,judgement,action='continue')=>guidanceKind({intent,response:{message:'선생님의 응답',action,verification:{judgement}}});
  assert.equal(result('submit','correct'),null);
  assert.equal(result('submit','incorrect'),'hint');
  assert.equal(result('submit','undetermined','error_hint'),'hint');
  assert.equal(result('submit','undetermined','check_understanding'),'hint');
  assert.equal(result('submit','undetermined','next_step'),'hint');
  assert.equal(result('hint','correct'),'hint');
  assert.equal(result('more_help','undetermined','scaffold'),'hint');
  assert.equal(result('submit','undetermined','ask_confirmation'),'notice');
  assert.equal(result('submit','correct','ask_confirmation'),'notice');
  assert.equal(result('submit','undetermined','unsupported'),'notice');
  assert.equal(result('answer','correct','answer'),null);
  assert.equal(guidanceKind(null),null);
});

test('the latest matching correct response clears stale hints',()=>{
 const wrong=event('submit',{response:{action:'error_hint',message:'다시 생각해요',verification:{judgement:'incorrect'}}});
 const correct=event('submit');
 assert.equal(guidanceKind(matchingResponse(snapshot([wrong,correct]),work,'')),null);
 assert.equal(guidanceKind(matchingResponse(snapshot([correct,wrong]),work,'')),'hint');
});

test('explicit fresh Home entry ignores old input while Continue can still restore it',()=>{
 const saved={question:'2x+3=11',mode:'text',reviewingInput:true,sourceId:31};
 assert.deepEqual(readQuestionEntry(saved,true),{question:'',mode:'photo'});
 assert.deepEqual(readQuestionEntry(saved),saved);
 assert.equal(saved.sourceId,31);
});
