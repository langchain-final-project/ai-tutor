import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyDraft, parseDraft } from '../src/question/state.ts';
import { ApiError } from '../src/api/client.ts';
import { createLearningRecordsApi } from '../src/learning/api.ts';
import { reviewQuestions } from '../../frontend/src/learning-review.ts';
import { completedActivities, growthCards, independentSuccess, notes, performance, questionedTypes, recommendation, semesterOf, storedSolution, weekDays } from '../src/learning/model.ts';
const stamp='2026-12-07T14:00:00+09:00';const now=Date.parse(stamp);
const event=(id,extra={})=>({id,request_id:'r'+id,intent:'submit',student_text:'',steps:[{id:'x',text:'x=4',state:'active'}],response:{action:'feedback',message:'확인했어요',verification:{judgement:'correct',completion:'complete'}},state_after:{solved:true,independent_verified:true,assisted:false},created_at:stamp,...extra});
const session=(id,extra={})=>({id,submission_id:id,input_version_number:1,subject:'mathematics',target_text:'2x+3=11',source_text:'2x+3=11',input_kind:'text',attempt_mode:'practice',learning_context:null,is_current:true,can_submit:true,created_at:stamp,revision:0,state:{solved:false},events:[],type_match:{selected_type:{source_topic_code:'7103001',source_topic_name:'일차방정식'}},...extra});
const path=(extra={})=>({id:1,source_session_id:1,phase:'review_due',status:'in_progress',type:{name:'일차방정식',code:'7103001'},history:[],review_count:0,review_due_at:stamp,next_action:{available:true,label:'복습',reason:''},active_session_id:null,...extra});
test('question counts exclude generated practice/reviews and count an upload once',()=>{
  const values=questionedTypes([session(1),session(2,{submission_id:1}),session(3,{learning_context:{mode:'practice'}}),session(4,{attempt_mode:'review'}),session(5,{type_match:null})]);
  assert.equal(values.reduce((n,x)=>n+x.count,0),2);assert.equal(values.find(x=>x.code==='unknown').count,1);
});
test('semester filters use explicit scope or bank codes and keep unknown records',()=>{
  assert.equal(semesterOf(session(1)),'m1-s1');assert.equal(semesterOf(session(1,{type_match:{selected_type:{source_topic_code:'9206001'}}})),'m3-s2');
  assert.equal(semesterOf(session(1,{type_match:{scope:{grade:2,semester:1}}})),'m2-s1');assert.equal(semesterOf(session(1,{type_match:{scope:{grade:null,semester:null}}})),'unknown');
});
test('notebook status follows actual review completion and overdue schedule',()=>{
  const result=notes([session(1),session(2),session(3),session(4)],[path({review_due_at:'2026-12-06T12:00:00+09:00'}),path({id:2,source_session_id:2,mobile_review:{status:'completed',review_count:3}}),path({id:3,source_session_id:3,review_due_at:'2026-12-10T12:00:00+09:00'})],now);
  assert.equal(result.find(n=>n.session.id===1).status,'복습할 차례');assert.match(result.find(n=>n.session.id===1).description,/지난 복습/);
  assert.equal(result.find(n=>n.session.id===2).status,'복습 완료');assert.equal(result.find(n=>n.session.id===3).status,'저장한 문제');assert.equal(result.find(n=>n.session.id===4).status,'저장한 문제');
});

test('a current review supplies its missing type title and semester without changing evidence',()=>{
  const source=session(1,{type_match:{selected_type:null,scope:{grade:2,semester:1}}});
  const review=path({type:{code:'7103047',name:'간단한 일차방정식의 풀이'}});
  const original=structuredClone({source,review});
  const note=notes([source],[review],now)[0];
  assert.equal(note.title,'간단한 일차방정식의 풀이');
  assert.equal(note.semester,'m1-s1');
  assert.equal(note.status,'복습할 차례');
  assert.equal(note.needsTypeReview,true);
  assert.deepEqual({source,review},original);
});

test('disputed, unavailable and archived types never become confirmed notebook titles',()=>{
  const missing=session(1,{type_match:null});
  assert.equal(notes([missing],[],now)[0].title,'유형 미확인');
  assert.equal(notes([missing],[path({status:'unavailable'})],now)[0].title,'유형 미확인');
  assert.equal(notes([{...missing,is_current:false}],[path()],now)[0].title,'유형 미확인');
  const conflict=session(1,{type_match:{selected_type:{source_topic_code:'7103047',source_topic_name:'old'},crosscheck:{status:'conflict'}}});
  const note=notes([conflict],[path()],now)[0];
  assert.equal(note.title,'유형 재확인 필요');assert.equal(note.semester,'unknown');
  assert.equal(note.needsTypeReview,true);
});

test('type recheck binds the current input and does not submit work or open a tutor',async()=>{
  const calls=[];let reads=0;const controller=new AbortController();
  const fresh=session(7,{submission_id:12,input_version_number:3});
  const updated={...fresh,type_match:{selected_type:{source_topic_code:'7103047',source_topic_name:'간단한 일차방정식의 풀이'}}};
  const api=createLearningRecordsApi({get:async url=>{calls.push(url);return ++reads===1?fresh:updated;},post:async(url,body,signal)=>{calls.push({url,body});assert.equal(signal,controller.signal);}});
  assert.equal(await api.recheckType(7,controller.signal),updated);
  assert.deepEqual(calls,['/tutor-sessions/7',{url:'/submissions/12/type-match',body:{expected_version_number:3}},'/tutor-sessions/7']);
  for(const source of [session(1,{is_current:false}),session(1,{learning_context:{mode:'review'}}),session(1,{attempt_mode:'independent'})]){
    await assert.rejects(createLearningRecordsApi({get:async()=>source,post:async()=>assert.fail('unexpected write')}).recheckType(1));
  }
});
test('first submission, self correction, hint and answer exposure stay distinct',()=>{
  assert.equal(performance(session(1,{events:[event(1)]})),'첫 시도 정답');
  const wrong=event(1,{response:{action:'feedback',message:'다시 확인',verification:{judgement:'incorrect',completion:'incomplete'}},state_after:{solved:false}});
  assert.equal(performance(session(1,{events:[wrong,event(2)]})),'혼자 고친 풀이');
  assert.equal(performance(session(1,{events:[event(1,{intent:'hint',response:{action:'first_hint'}}),event(2)]})),'힌트 받고 해결');
  assert.equal(performance(session(1,{events:[event(1,{intent:'answer',response:{action:'answer'}}),event(2)]})),'정답을 본 뒤 해결');
  assert.equal(performance(session(1,{events:[event(1,{state_after:{solved:true,hint_count:1}})]})),'힌트 받고 해결');
  assert.equal(performance(session(1,{events:[event(1,{state_after:{solved:true,assisted:true}})]})),'도움받아 해결');
  assert.equal(performance(session(1,{events:[wrong]})),'풀이 중');
});
test('independent success requires a new independent question and first verified unaided submission',()=>{
  const s=session(2,{attempt_mode:'independent',events:[event(1)]});const p=path({history:[{session_id:2,is_new_question:true}]});
  assert(independentSuccess(s,[p]));assert(!independentSuccess({...s,attempt_mode:'practice'},[p]));assert(!independentSuccess(s,[path({history:[{session_id:2,is_new_question:false}]})]));
  assert(!independentSuccess({...s,events:[event(0,{intent:'hint',response:{action:'first_hint'}}),event(1)]},[p]));
  assert(!independentSuccess({...s,events:[event(1,{response:{verification:{judgement:'incorrect',completion:'incomplete'}}}),event(2)]},[p]));
});
test('a blocked help or answer request leaves the first independent success eligible',()=>{
  const success=event(2);
  const history=[{session_id:22,mode:'independent',status:'completed',is_new_question:true,outcome:{code:'independent_pass',independent_verified:true}}];
  for (const intent of ['hint','answer']) {
    const blocked=event(1,{intent,response:{action:'request_attempt',message:'먼저 풀이를 제출하세요.'},state_after:{solved:false,assisted:false,hint_count:0}});
    const solved=session(22,{attempt_mode:'independent',events:[blocked,success]});
    assert.equal(performance(solved),'첫 시도 정답');
    assert.ok(independentSuccess(solved,[path({history})]));
    assert.equal(completedActivities([solved],[path({history})])[0].kind,'혼자 풀기');
  }
});
test('unaided self-correction and aided completion get different activity labels',()=>{
  const wrong=event(1,{response:{action:'retry',message:'풀이를 다시 확인하세요.',verification:{judgement:'incorrect',completion:'incomplete'}},state_after:{solved:false}});
  const success=event(3);
  const solved=session(22,{attempt_mode:'independent',events:[wrong,success]});
  const entry={session_id:22,mode:'independent',status:'completed',is_new_question:true,outcome:{code:'independent_pass',independent_verified:true}};
  const learningPath=path({history:[entry]});
  assert.equal(independentSuccess(solved,[learningPath]),false);
  assert.equal(completedActivities([solved],[learningPath])[0].kind,'혼자 고친 풀이');
  assert.ok(growthCards([session(1),solved],[learningPath])[0].evidence.some(e=>e.title==='새 문제 풀이를 혼자 고쳤어요'));
  const hint=event(2,{intent:'more_help',response:{action:'scaffold',message:'부호를 확인하세요.'},state_after:{solved:false}});
  const aided={...solved,events:[wrong,hint,success]};
  const remediation=path({history:[{...entry,status:'needs_support',outcome:{code:'assisted_complete',assisted:true}}]});
  assert.equal(completedActivities([aided],[remediation])[0].kind,'힌트 받고 해결');
  assert.deepEqual(growthCards([session(1),aided],[remediation]),[]);
  const incomplete={...wrong,response:{action:'continue',verification:{judgement:'correct',completion:'incomplete'}}};
  const continued={...solved,events:[incomplete,success]};
  assert.equal(independentSuccess(continued,[learningPath]),false);
  assert.equal(completedActivities([continued],[learningPath])[0].kind,'다시 도전해 혼자 해결');
});
test('weekly footsteps use Korean dates for UTC database stamps and only finished reviews',()=>{
  assert.deepEqual(weekDays(now).map(d=>d.date),['2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-12','2026-12-13']);
  const review=session(2,{attempt_mode:'review',events:[event(2,{created_at:'2026-12-06 16:10:00'})]});
  const p=path({history:[{session_id:2,status:'completed',mode:'review',completed_at:'2026-12-06 16:20:00'}],mobile_review:{status:'awaiting_review_finish',pending_session_id:2}});
  assert.equal(completedActivities([review],[p]).length,0);p.mobile_review={status:'review_due',pending_session_id:null};
  assert.equal(completedActivities([review],[p])[0].at,'2026-12-06T16:20:00Z');
});
test('growth stages contain actual evidence without filling future achievements',()=>{
  const s=session(1,{events:[event(1,{response:{action:'error_hint',message:'부호를 확인해요',verification:{judgement:'incorrect',completion:'incomplete'}},state_after:{solved:false}}),event(2)]});
  const cards=growthCards([s],[path()]);assert.equal(cards[0].evidence.length,2);assert.match(cards[0].evidence[1].title,/힌트/);assert(cards[0].evidence[0].before.includes('x=4'));
  assert.equal(growthCards([session(1)],[path()]).length,0);
});
test('recommendation chooses due reviews, active learning and first problem appropriately',()=>{
  assert.equal(recommendation([],[],'next',now).button,'첫 문제 풀기');assert.equal(recommendation([session(1)],[path()],'next',now).button,'오늘 복습 1문제');
  const p=path({phase:'practice',active_session_id:null,next_action:{available:true,label:'새 문제 도움 없이 풀기'}});
  assert.equal(recommendation([session(1)],[p],'next',now).button,'새 문제 혼자 풀기');
});
test('recommendations skip invalidated future reviews and expose practice reasons only',()=>{
  const due='2026-12-10T00:00:00Z';
  const prior=path({status:'source_changed',review_due_at:due});
  const changed=path({status:'activity_changed',review_due_at:due});
  assert.equal(recommendation([], [prior,changed], 'next', now).next,'첫 풀이 다음 학습 추천으로 이어져요');
  const p=path({phase:'practice',status:'in_progress',active_session_id:22,
    history:[{session_id:22,mode:'practice',status:'active',selection_reason:'식을 세우는 연습을 골랐어요.'}]});
  assert.equal(recommendation([], [p], 'next', now).reason,'식을 세우는 연습을 골랐어요.');
  const independent={...p,phase:'independent',history:[{...p.history[0],mode:'independent'}]};
  assert.equal(recommendation([], [independent], 'next', now).reason,undefined);
});
test('solution prefers a saved answer or verified work, never a hint or deleted line',()=>{
  assert.equal(storedSolution(session(1,{events:[event(1,{intent:'hint'})]})),null);
  const s=session(1,{events:[event(1,{steps:[{id:'old',text:'x=99',state:'deleted'},{id:'new',text:'x=4',state:'active'}]})]});
  assert.equal(storedSolution(s).answer,'x=4');assert.deepEqual(storedSolution(s).steps,['x=4']);
  assert.equal(storedSolution(session(1,{events:[event(1,{intent:'answer',response:{action:'ask_confirmation',message:'문제를 확인해 주세요'}})]})),null);
});

test('복습 노트는 질문, 삭제된 줄, 확인이 필요한 줄을 정답으로 쓰지 않는다',()=>{
  const question='다음에는 어떻게 풀어요?';
  const steps=[...event(1).steps,{id:'d',text:'x=0',state:'deleted'},{id:'u',text:'x=7',state:'uncertain'},
    {id:'ink-image-page1',text:'학생 필기 1페이지의 도형·그래프',state:'active'}];
  const events=[event(1,{intent:'more_help',student_text:question}),event(2,{steps,student_text:question})];
  const record=session(1,{events});
  assert.deepEqual(reviewQuestions(events),[question]);
  assert.deepEqual(reviewQuestions([event(1,{student_text:' x=4 '})]),[]);
  assert.deepEqual(storedSolution(record).steps,['x=4']);
  assert.equal(storedSolution(record).answer,'x=4');
  assert.equal(growthCards([record],[path()])[0].evidence[0].after,'x=4');
  assert.equal(storedSolution(session(1,{events:[event(1,{steps:[],student_text:question})]})),null);
});
test('pagination loads beyond 100 records and stops each cursor independently',async()=>{
  const calls=[];const api=createLearningRecordsApi({get:async url=>{calls.push(url);const before=Number(new URL('http://local'+url).searchParams.get('before_session_id')||151);const ids=Array.from({length:Math.min(50,before-1)},(_,i)=>before-i-1);return{sessions:ids.map(id=>session(id)),paths:[],next_session_id:ids.at(-1)>1?ids.at(-1):null,next_path_id:null};}});
  const data=await api.list();assert.equal(data.sessions.length,150);assert.equal(data.limited,false);assert.equal(calls.length,3);assert(calls[1].includes('before_path_id=0'));
});
test('old-server fallback is explicit and a server failure does not become an empty history',async()=>{
  const old=createLearningRecordsApi({get:async url=>{if(url.startsWith('/mobile/'))throw new ApiError(404,'old');return url.startsWith('/tutor')?[session(1)]:[];}});
  assert.equal((await old.list()).limited,true);
  await assert.rejects(createLearningRecordsApi({get:async()=>{throw new ApiError(503,'failed');}}).list());
  await assert.rejects(createLearningRecordsApi({get:async()=>({sessions:[],paths:[],next_session_id:50,next_path_id:null})}).list(),/다시/);
});
test('opening a stored solution performs no POST and cannot change study progress',async()=>{
  let writes=0;const api=createLearningRecordsApi({get:async()=>session(1,{events:[event(1)]}),post:async()=>writes++});await api.reveal(1,null,()=>{});assert.equal(writes,0);
  await assert.rejects(createLearningRecordsApi({get:async()=>session(1,{is_current:false}),post:async()=>writes++}).reveal(1,null,()=>{}));assert.equal(writes,0);
});
test('answer generation uses the existing answer intent and retries the exact request',async()=>{
  let pending=null;const bodies=[];const s=session(1);const api=createLearningRecordsApi({get:async()=>s,post:async(_,body)=>{bodies.push(body);if(bodies.length===1)throw Error('lost response');return session(1,{events:[event(1,{intent:'answer',response:{action:'answer',message:'x=4'}})]});}});
  await assert.rejects(api.reveal(1,pending,v=>pending=v));const saved=pending;await api.reveal(1,pending,v=>pending=v);
  assert.deepEqual(bodies[0],bodies[1]);assert.equal(saved.intent,'answer');assert.equal(saved.expected_revision,0);
});

test('정답 재요청은 필기 원본과 복습 설정을 유지하고 만료된 요청·취소된 요청은 보내지 않는다',async()=>{
  const body={request_id:'original-answer',intent:'answer',expected_revision:0,student_text:'질문',
    steps:[{...event(1).steps[0],source:'photo'}],notebook:[{id:'p',sha256:'abc',data_url:'image',has_diagram:false}],
    work_input_mode:'handwriting',schedule_review:true};
  const fresh=session(1,{pending_request:{...body,status:'failed',lease_expires_at:4,error:'timeout'}});
  const writes=[];
  const api=createLearningRecordsApi({get:async()=>fresh,post:async(_,request)=>{writes.push(request);return fresh;}});
  await api.reveal(1,{...body,steps:[]},request=>assert.deepEqual(request,body));
  assert.deepEqual(writes,[body]);
  fresh.pending_request.status='stale';
  await api.reveal(1,body,()=>{});
  assert.notEqual(writes[1].request_id,body.request_id);
  const controller=new AbortController();controller.abort();
  await assert.rejects(api.reveal(1,null,()=>{},controller.signal));
  fresh.pending_request={intent:'submit',status:'running'};
  await assert.rejects(api.reveal(1,null,()=>{}));
  assert.equal(writes.length,2);
});

test('learning entry keeps its return destination when a draft is restored',()=>{assert.equal(parseDraft(JSON.stringify({...emptyDraft(),origin:'learning'})).origin,'learning');});

test('a 29-session history is loaded in small, bounded pages with no partial summary', async () => {
  const progress = [], calls = [];
  const api = createLearningRecordsApi({ get: async (url, signal, timeout) => {
    const query = new URL('https://example.test' + url).searchParams;
    const limit = Number(query.get('limit'));
    const before = Number(query.get('before_session_id') ?? 30);
    assert.equal(timeout, 45_000);
    assert.equal(limit, 12);
    calls.push(before);
    const ids = Array.from({ length: Math.min(limit, before - 1) }, (_, i) => before - 1 - i);
    return { sessions: ids.map(id => session(id)), paths: [], next_session_id: ids.at(-1) > 1 ? ids.at(-1) : null, next_path_id: null };
  } });
  const all = await api.list(undefined, count => progress.push(count));
  assert.deepEqual(calls, [30, 18, 6]);
  assert.deepEqual(progress, [12, 24]);
  assert.equal(all.sessions.length, 29);
  assert.equal(all.sessions.at(-1).id, 1);
});
test('leaving the page stops history pagination before the next request', async () => {
  const c = new AbortController();
  let requests = 0;
  const api = createLearningRecordsApi({ get: async () => {
    requests++;
    return { sessions: [session(10)], paths: [], next_session_id: 10, next_path_id: null };
  } });
  await assert.rejects(api.list(c.signal, () => c.abort()), /취소/);
  assert.equal(requests, 1);
});
