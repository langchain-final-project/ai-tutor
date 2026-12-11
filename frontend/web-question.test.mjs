import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { prepareWebTurn, sameWork, verifiedWebWork, matchingResponse, readQuestionEntry, guidanceKind, nextHintIntent, orderDrawingWork, reviewedWebPhotoLines } from './src/web-question-state.ts';
const bundle=await build({stdin:{contents:'export {createWebLearningFlow} from "./src/web-learning-flow";export {learningPathApi} from "./src/api/learningPath";export {tutorApi} from "./src/api/tutorSession";export {ApiError} from "./src/auth";',resolveDir:import.meta.dirname},bundle:true,format:'esm',platform:'node',write:false});
const {createWebLearningFlow,learningPathApi,tutorApi,ApiError}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].text).toString('base64'));
const step=(id,text,state='active')=>({id,text,state});
const work=[step('a','2x=8')];
const snapshot=(events=[],extra={})=>({id:10,revision:3,state:{solved:false},events,...extra});
const event=(intent='submit',extra={})=>({id:1,intent,steps:work,student_text:'',response:{action:'next_step',message:'양변을 2로 나누어 보세요.',verification:{judgement:'correct',completion:'complete'}},...extra});
const path=(extra={})=>({id:1,revision:7,phase:'independent',...extra});

test('photo transcription is scoped to the displayed tutor revision',async t=>{
  const controller = new AbortController();
  const result = {lines: [{text:'x=3',state:'active'}],recognition_seconds:0,session_revision:3};
  const request = t.mock.method(globalThis,'fetch',async (url, init)=>{
    assert.equal(url,'/api/tutor-sessions/10/work-photo?expected_revision=3');
    assert.equal(init.credentials,'same-origin');
    assert.equal(init.signal,controller.signal);
    assert.equal(init.body.get('file').name,'work.png');
    return Response.json(result);
  });
  assert.deepEqual(await tutorApi.workPhoto(10,new File(['ink'],'work.png',{type:'image/png'}),3,controller.signal),result);
  assert.equal(request.mock.callCount(),1);
});

test('photo review needs confirmed work and preserves skipped line states',()=>{
  const first = step('first','2x=6');
  const erased = step('erased','x=5','deleted');
  const uncertain = step('uncertain','x=?','uncertain');
  assert.equal(reviewedWebPhotoLines([first,erased,uncertain]),null);
  assert.equal(reviewedWebPhotoLines([erased,step('blank',' ') ]),null);
  assert.deepEqual(reviewedWebPhotoLines([first,erased]),[first,erased]);
});

test('only submit appends the next line; drafts and deleted lines remain intact',()=>{
  const steps=[...work,step('b','x=5','deleted')];
  const body=prepareWebTurn(snapshot(),steps,' x=4 ','  생각  ','submit','request','entry');
  assert.deepEqual(body.steps,[...steps,step('entry','x=4')]);assert.equal(body.student_text,'생각');assert.equal(body.expected_revision,3);assert.equal(body.request_id,'request');assert.equal(steps.length,2);
  for(const intent of ['hint','more_help','answer'])assert.deepEqual(prepareWebTurn(snapshot(),steps,'x=4','',intent,'request','entry').steps,steps);
});
test('a typed graph calculation reaches the verifier before the active drawing',()=>{
  const drawing=step('figure','@drawing {"points":[["0","0"],["2/3","-2"]]}');
  const evidence=step('entry','x=1일 때 y=-3*1');
  const submitted=prepareWebTurn(snapshot(),[drawing],evidence.text,'','submit','request',evidence.id,drawing.id);
  assert.deepEqual(submitted.steps,[evidence,drawing]);
  const solved=snapshot([event('submit',{steps:submitted.steps})],{state:{solved:true}});
  assert.equal(verifiedWebWork(solved,submitted.steps,'',''),true);
  assert.equal(verifiedWebWork(solved,[evidence,{...drawing,text:'@drawing {"points":[["2","4"]]}'}],'',''),false);
});
test('handwritten evidence keeps original row states and order ahead of the active drawing',()=>{
  const drawing=step('figure','@drawing {"endpoint":"-2","closed":false,"direction":"right"}');
  const erased=step('erased',drawing.text,'deleted');
  const confirmed=step('ocr1','-2x<4');
  const uncertain=step('ocr2','x>?','uncertain');
  const rows=[erased,drawing,confirmed,uncertain];
  const ordered=[erased,confirmed,uncertain,drawing];
  assert.deepEqual(orderDrawingWork(rows,drawing.id),ordered);
  assert.deepEqual(prepareWebTurn(snapshot(),rows,'','','hint','request','entry',drawing.id).steps,ordered);
  assert.deepEqual(rows,[erased,drawing,confirmed,uncertain]);
  assert.equal(orderDrawingWork(rows,erased.id),rows);
  assert.equal(orderDrawingWork(rows),rows);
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
  assert.equal(result('hint','correct'),'hint');
  assert.equal(result('more_help','undetermined','scaffold'),'hint');
  assert.equal(result('submit','undetermined','ask_confirmation'),'notice');
  assert.equal(result('submit','correct','ask_confirmation'),'notice');
  assert.equal(result('submit','undetermined','unsupported'),'notice');
  assert.equal(result('answer','correct','answer'),null);
  assert.equal(guidanceKind(null),null);
});

test('verified incomplete work shows the next action and subsequent hints escalate once', () => {
  const turn = (intent, action, reason, verification) => ({
    intent, response: { action, reason, verification, message: '다음 안내를 확인해요.' }
  });
  const partial = { judgement: 'correct', completion: 'incomplete' };
  const step = turn('submit', 'next_step', 'correct_incomplete_work', partial);
  assert.equal(guidanceKind(step), 'hint');
  assert.equal(nextHintIntent(step), 'more_help');
  const assessment = turn('submit', 'continue', 'assessment_incomplete_without_hint', partial);
  assert.equal(guidanceKind(assessment), 'notice');
  assert.equal(nextHintIntent(assessment), 'hint');
  assert.equal(nextHintIntent(null), 'hint');
  assert.equal(nextHintIntent(turn('hint', 'first_hint', 'no_work')), 'more_help');
  assert.equal(nextHintIntent(turn('more_help', 'scaffold', 'verified_one_step_scaffold')), null);
  assert.equal(nextHintIntent(turn('more_help', 'request_attempt', 'scaffold_already_shown')), null);
  assert.equal(nextHintIntent(turn('more_help', 'scaffold', 'verified_concept_follow_up')), 'more_help');
});

test('web uses the server guidance contract when available', () => {
  const guidance = { kind: 'notice', next_hint_intent: null };
  const turn = { intent: 'submit', response: { action: 'next_step', message: '안내', guidance } };
  assert.equal(guidanceKind(turn), 'notice');
  assert.equal(nextHintIntent(turn), null);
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
