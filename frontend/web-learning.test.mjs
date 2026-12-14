import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const apiBundle=await build({stdin:{contents:'export {createLearningApi,learningAnswerKey,readLearningAnswer} from "./src/web-learning-api";export * from "./src/web-learning-model";export * from "./src/web-learning-navigation";export * from "./src/web-study-navigation";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'esm',platform:'node'});
const {createLearningApi,learningAnswerKey,readLearningAnswer,semesterOf,scopeLabel,notes,performance,independentSuccess,completedActivities,weekSummary,questionHistory,growthCards,recommendation,storedSolution,dateKey,weekDays,readLearningLocation,noteHref,notesHref,recordBackHref,growthHref,studyOrigin,studyTutorHref,studyListHref}=await import('data:text/javascript;base64,'+Buffer.from(apiBundle.outputFiles[0].text).toString('base64'));
const viewBundle=await build({stdin:{contents:'export {LearningAnalysis,LearningWeek,LearningNotes,LearningGrowth} from "./src/WebLearningViews";export {LearningRecordBody} from "./src/LearningRecord";export {LearningMath} from "./src/LearningMath";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'}});
const compiled={exports:{}};const require=createRequire(import.meta.url);
test('시각 유형 교차 확인이 보류되면 후보 단원을 학습 기록의 확정 단원으로 표시하지 않는다',()=>{
  const value={type_match:{scope:{grade:1,semester:2,unit_name:'기본 도형'},selected_type:null,
    crosscheck:{policy_version:'visual-type-crosscheck-v1',status:'conflict',verified:false}}};
  assert.equal(semesterOf(value),'unknown');
  assert.equal(scopeLabel(value),'유형 재확인 필요');
  value.type_match.crosscheck.status='agreed';
  assert.equal(semesterOf(value),'m1-s2');
});
new Function('require','module','exports',viewBundle.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),compiled,compiled.exports);
const {LearningAnalysis,LearningWeek,LearningNotes,LearningGrowth,LearningRecordBody,LearningMath,createElement,renderToStaticMarkup}=compiled.exports;
const render=(view,props)=>renderToStaticMarkup(createElement(view,props));
const now=Date.parse('2026-12-07T12:00:00+09:00');
const step=(text='x=4',state='active')=>({id:'line-1',text,state});
const event=(extra={})=>({id:1,request_id:'done-1',intent:'submit',student_text:'x=4',steps:[step()],created_at:'2026-12-07 01:00:00',response:{action:'verification',message:'맞았어요.',verification:{judgement:'correct',completion:'complete'}},state_after:{solved:true},...extra});
const session=(id=10,extra={})=>({id,submission_id:id,input_version_number:1,subject:'mathematics',attempt_mode:'practice',learning_context:null,source_text:'2x+3=11',target_text:'2x+3=11',input_kind:'text',revision:2,is_current:true,can_submit:true,created_at:'2026-12-07 00:00:00',state:{solved:false},events:[],type_match:{selected_type:{source_topic_name:'일차방정식의 풀이',source_topic_code:'7103047'}},...extra});
const path=(extra={})=>({id:1,source_session_id:10,revision:3,type:{name:'일차방정식의 풀이',code:'7103047'},phase:'review_due',status:'review_scheduled',active_session_id:null,review_count:0,review_due_at:'2026-12-07T00:00:00Z',next_action:{available:true,label:'복습 시작',reason:'복습할 차례예요'},history:[],...extra});
const route=readLearningLocation('#history');
const data=(sessions=[],paths=[])=>({sessions,paths,limited:false});

test('semester filter uses explicit classification scope, topic codes and an unknown bucket',()=>{
  assert.equal(semesterOf(session()),'m1-s1');assert.equal(semesterOf(session(1,{type_match:{scope:{grade:3,semester:2,unit_name:'통계'}}})),'m3-s2');
  assert.equal(semesterOf(session(2,{type_match:{selected_type:{source_topic_code:'8209001'}}})),'m2-s2');
  assert.equal(semesterOf(session(3,{type_match:null})),'unknown');
  assert.equal(scopeLabel(session(4,{type_match:{scope:{grade:3,semester:2,unit_name:'통계'}}})),'중3 · 2학기 > 통계');
});

test('notes distinguish due, future, completed and archived problems from real review state',()=>{
  assert.equal(notes([session()],[path()],now)[0].status,'복습할 차례');
  assert.equal(notes([session()],[path({review_due_at:'2026-12-10T00:00:00Z'})],now)[0].status,'저장한 문제');
  assert.equal(notes([session()],[path({review_count:3})],now)[0].status,'복습 완료');
  assert.equal(notes([session(10,{is_current:false})],[path()],now)[0].status,'저장한 문제');
  const pending=path({review_count:3,mobile_review:{status:'awaiting_review_finish',review_count:2,pending_session_id:22,due_at:'2026-12-07T00:00:00Z'}});
  assert.notEqual(notes([session()],[pending],now)[0].status,'복습 완료');
  assert.equal(notes([session()],[path({status:'source_changed'})],now)[0].description,'이전 버전의 문제 기록');
});

test('web notebook uses the current review type and semester without accepting disputed labels',()=>{
  const source=session(10,{type_match:{selected_type:null,scope:{grade:2,semester:1}}});
  const review=path({type:{code:'7103047',name:'간단한 일차방정식의 풀이'}});
  const note=notes([source],[review],now)[0];
  assert.equal(note.title,'간단한 일차방정식의 풀이');assert.equal(note.semester,'m1-s1');
  const html=render(LearningNotes,{data:data([source],[review]),route:{...route,semester:'m1-s1'},now});
  assert.match(html,/간단한 일차방정식의 풀이/);assert.doesNotMatch(html,/유형 확인 중/);
  const conflict={...source,type_match:{selected_type:null,crosscheck:{status:'pending'}}};
  assert.equal(notes([conflict],[review],now)[0].title,'유형 재확인 필요');
});

test('web type recheck uses the fresh version and never submits a tutor turn',async()=>{
  const fresh=session(10,{submission_id:19,input_version_number:4});
  const calls=[];let reads=0;
  const api=createLearningApi({get:async id=>{assert.equal(id,10);reads++;return fresh;},turn:async()=>assert.fail('unexpected tutor turn')},()=>'',async(id,version,signal)=>{calls.push({id,version});assert.equal(signal.aborted,false);});
  assert.equal(await api.recheckType(10),fresh);assert.equal(reads,2);
  assert.deepEqual(calls,[{id:19,version:4}]);
  await assert.rejects(createLearningApi({get:async()=>({...fresh,is_current:false})},()=>'',async()=>assert.fail('unexpected classification')).recheckType(10));
});

test('a solved flag alone does not invent a verified answer or successful performance',()=>{
  const s=session(10,{state:{solved:true},events:[event({response:{action:'verification',message:'확인 중',verification:{judgement:'undetermined',completion:'partial'}}})]});
  assert.equal(storedSolution(s),null);assert.equal(performance(s),'풀이 중');
});

test('first correct submission, self correction, hints and answer viewing remain distinct',()=>{
  const wrong=event({id:1,response:{action:'error_hint',message:'부호를 확인해요',verification:{judgement:'incorrect',completion:'partial'}},state_after:{solved:false}});
  const correction=event({id:2,created_at:'2026-12-07 01:01:00'});
  assert.equal(performance(session(10,{events:[event()]})),'첫 시도 정답');
  assert.equal(performance(session(10,{events:[{...wrong,response:{...wrong.response,action:'verification'}},correction]})),'혼자 고친 풀이');
  assert.equal(performance(session(10,{events:[wrong,correction]})),'힌트 받고 해결');
  const answer=event({intent:'answer',response:{action:'answer',message:'정답이에요.'},state_after:{solved:false}});
  assert.equal(performance(session(10,{events:[answer,correction]})),'정답을 본 뒤 해결');
  assert.equal(performance(session(10,{events:[event({state_after:{solved:true,hint_count:1}})]})),'힌트 받고 해결');
  assert.equal(performance(session(10,{events:[event({state_after:{solved:true,assisted:true}})]})),'도움받아 해결');
});

test('independent success requires a new independent problem and first-submit verification without help',()=>{
  const success=session(22,{attempt_mode:'independent',events:[event({state_after:{solved:true,independent_verified:true}})]});
  const p=path({history:[{session_id:22,mode:'independent',status:'completed',is_new_question:true}]});
  assert.ok(independentSuccess(success,[p]));
  assert.equal(independentSuccess({...success,attempt_mode:'practice'},[p]),false);
  assert.equal(independentSuccess(success,[path({history:[{session_id:22,is_new_question:false}]})]),false);
  assert.equal(independentSuccess({...success,events:[event({state_after:{solved:true,independent_verified:true,answer_revealed:true}})]},[p]),false);
  const hint=event({id:0,intent:'hint',response:{action:'first_hint',message:'한 줄 더 쓰세요.'},state_after:{solved:false}});
  assert.equal(independentSuccess({...success,events:[hint,success.events[0]]},[p]),false);
});

test('a blocked help or answer request leaves the first independent success eligible',()=>{
  const success=event({id:2,state_after:{solved:true,independent_verified:true,assisted:false,hint_count:0}});
  const history=[{session_id:22,mode:'independent',status:'completed',is_new_question:true,outcome:{code:'independent_pass',independent_verified:true}}];
  for (const intent of ['hint','answer']) {
    const blocked=event({id:1,intent,response:{action:'request_attempt',message:'먼저 풀이를 제출하세요.'},state_after:{solved:false,assisted:false,hint_count:0}});
    const solved=session(22,{attempt_mode:'independent',events:[blocked,success]});
    assert.equal(performance(solved),'첫 시도 정답');
    assert.ok(independentSuccess(solved,[path({history})]));
    assert.equal(completedActivities([solved],[path({history})])[0].kind,'혼자 풀기');
  }
});

test('unaided self-correction and aided completion get different activity labels',()=>{
  const wrong=event({id:1,response:{action:'retry',message:'풀이를 다시 확인하세요.',verification:{judgement:'incorrect',completion:'incomplete'}},state_after:{solved:false}});
  const success=event({id:3,state_after:{solved:true,independent_verified:true}});
  const solved=session(22,{attempt_mode:'independent',events:[wrong,success]});
  const entry={session_id:22,mode:'independent',status:'completed',is_new_question:true,outcome:{code:'independent_pass',independent_verified:true}};
  const learningPath=path({history:[entry]});
  assert.equal(independentSuccess(solved,[learningPath]),false);
  assert.equal(completedActivities([solved],[learningPath])[0].kind,'혼자 고친 풀이');
  assert.ok(growthCards([session(),solved],[learningPath])[0].evidence.some(e=>e.title==='새 문제 풀이를 혼자 고쳤어요'));
  const hint=event({id:2,intent:'more_help',response:{action:'scaffold',message:'부호를 확인하세요.'},state_after:{solved:false}});
  const aided={...solved,events:[wrong,hint,success]};
  const remediation=path({history:[{...entry,status:'needs_support',outcome:{code:'assisted_complete',assisted:true}}]});
  assert.equal(completedActivities([aided],[remediation])[0].kind,'힌트 받고 해결');
  assert.deepEqual(growthCards([session(),aided],[remediation]),[]);
  const incomplete={...wrong,response:{action:'continue',verification:{judgement:'correct',completion:'incomplete'}}};
  const continued={...solved,events:[incomplete,success]};
  assert.equal(independentSuccess(continued,[learningPath]),false);
  assert.equal(completedActivities([continued],[learningPath])[0].kind,'다시 도전해 혼자 해결');
});

test('weekly review footprints require the explicit completion acknowledgement',()=>{
  const s=session(22,{attempt_mode:'review',events:[event()]});
  const history=[{session_id:22,mode:'review',status:'completed',completed_at:'2026-12-07 02:00:00'}];
  assert.equal(completedActivities([s],[path({history,mobile_review:{status:'awaiting_review_finish',pending_session_id:22}})]).length,0);
  assert.equal(completedActivities([s],[path({history:[{...history[0],status:'active'}]})]).length,0);
  const activity=completedActivities([s],[path({history})])[0];
  assert.equal(activity.kind,'복습');assert.equal(activity.at,'2026-12-07T02:00:00Z');
});

test('week and SQLite timestamps are normalized to Korean calendar days',()=>{
  assert.equal(dateKey('2026-12-06 16:00:00'),'2026-12-07');
  const week=weekDays(now);assert.equal(week[0].date,'2026-12-07');assert.equal(week[6].date,'2026-12-13');
});

test('growth evidence comes from submitted work and hints, without unearned stages',()=>{
  assert.deepEqual(growthCards([session()],[path()]),[]);
  const wrong=event({response:{action:'error_hint',message:'양변의 부호를 확인해요.',verification:{judgement:'incorrect',completion:'partial'}},student_text:'x=7',steps:[step('x=7')],state_after:{solved:false}});
  const corrected=event({id:2,created_at:'2026-12-07 01:02:00'});
  const growth=growthCards([session(10,{events:[corrected,wrong]})],[path()])[0];
  assert.equal(growth.evidence.length,2);assert.ok(growth.evidence[1].before.includes('x=7'));assert.ok(growth.evidence[1].after.includes('x=4'));
  assert.equal(growth.evidence[1].hint,'양변의 부호를 확인해요.');
  assert.ok(growth.evidence.every(e=>!['새 문제 혼자 해결','복습 완료'].includes(e.title)));
});

test('recommendations prioritize due reviews without opening an old independent question',()=>{
  const p=path({active_session_id:22,history:[{session_id:22,mode:'independent',status:'completed',question_text:'OLD QUESTION'}]});
  const next=recommendation([session()],[p],'next',now);
  assert.equal(next.button,'오늘 복습 1문제');assert.equal(next.item.sessionId,undefined);assert.equal(next.item.pathId,1);
  const future=recommendation([session()],[path({review_due_at:'2026-12-10T00:00:00Z'})],'today',now);
  assert.equal(future.item,undefined);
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

test('record links preserve semester and growth context, and reject invalid destinations',()=>{
  const href=noteHref(42,{semester:'m3-s2',fromGrowth:false},true),r=readLearningLocation(href);
  assert.equal(r.view,'record');assert.equal(r.id,42);assert.equal(r.solution,true);assert.equal(recordBackHref(r),notesHref('m3-s2'));
  const growth=readLearningLocation(noteHref(42,{semester:'all',fromGrowth:true,type:'7103047'}));
  assert.equal(recordBackHref(growth),growthHref('7103047'));
  for(const value of ['-1','0','9007199254740992','abc'])assert.equal(readLearningLocation('#history/notes/'+value).invalidRecord,true);
  const hostile=readLearningLocation('#history/notes/42?semester=https://other.example&from=https://other.example&type=<script>');
  assert.equal(hostile.semester,'all');assert.equal(hostile.fromGrowth,false);assert.equal(hostile.type,undefined);
  assert.equal(readLearningLocation('#history/mistakes').view,'notes');assert.throws(()=>noteHref(-1,route));
});

test('learning origin keeps the next tutor and completion return within My Learning',()=>{
  assert.equal(studyOrigin('learning'),'learning');assert.equal(studyTutorHref(22,'learning'),'#tutor/22?origin=learning');assert.equal(studyListHref('learning'),'#history/analysis');
});

test('record API uses stored answers and verified work without requesting new help',async()=>{
  let posts=0;
  for(const s of [session(10,{events:[event()]}),session(10,{events:[event({intent:'answer',response:{action:'answer',message:'정답은 x=4예요.'}})]})]){
    const api=createLearningApi({get:async()=>s,turn:async()=>{posts++;throw new Error('unexpected');}});
    assert.equal(await api.reveal(10,null,()=>{throw new Error('unexpected');}),s);
  }
  assert.equal(posts,0);
});

test('archived, read-only and concurrently checking problems cannot request a new answer',async()=>{
  for(const extra of [{is_current:false},{can_submit:false},{pending_request:{request_id:'submit',intent:'submit',status:'running'}}]){
    let posts=0;const api=createLearningApi({get:async()=>session(10,extra),turn:async()=>{posts++;}});
    await assert.rejects(()=>api.reveal(10,null,()=>{}));assert.equal(posts,0);
  }
});

test('an answer request already running on the server reuses the exact request',async()=>{
  const body={request_id:'server-answer',expected_revision:1,intent:'answer',student_text:'x=4',steps:[step()]};
  let prepared,posted;
  const api=createLearningApi({get:async()=>session(10,{pending_request:{...body,status:'running'}}),turn:async(id,b)=>{posted=b;return session();}},()=>{throw new Error('new ID forbidden');});
  await api.reveal(10,null,b=>prepared=b);assert.deepEqual(prepared,body);assert.deepEqual(posted,body);
});

test('answer retries preserve the exact notebook, step sources and review options without server metadata',async()=>{
  for(const notebook of [
    {notebook:[{id:'page',sha256:'abc',data_url:'data:image/png;base64,AAAA',has_diagram:false}]},
    {notebook_ref:'old-page-id'}, {notebook_reset:true},
  ]) {
    const original={request_id:'retry-answer',expected_revision:2,intent:'answer',student_text:'방법이 궁금해요',
      steps:[{...step(),source:'corrected'}],...notebook,work_input_mode:'handwriting',schedule_review:true};
    const fresh=session(10,{pending_request:{...original,status:'failed',error:'timeout',lease_expires_at:123}});
    let prepared,posted;
    const api=createLearningApi({get:async()=>fresh,turn:async(id,b)=>{posted=b;return fresh;}});
    await api.reveal(10,{...original,steps:[]},b=>prepared=b);
    assert.deepEqual(prepared,original);assert.deepEqual(posted,original);
  }
});

test('a stale server answer is never resurrected through the local retry cache',async()=>{
  const local={request_id:'old-answer',expected_revision:2,intent:'answer',student_text:'',steps:[]};
  let posted;
  const api=createLearningApi({get:async()=>session(10,{pending_request:{...local,status:'stale'}}),
    turn:async(id,b)=>{posted=b;return session();}},()=> 'new-answer');
  await api.reveal(10,local,()=>{});
  assert.equal(posted.request_id,'new-answer');
});

test('a failed network request retries with its saved ID and original content',async()=>{
  const requests=[];let pending=null;
  const api=createLearningApi({get:async()=>session(),turn:async(id,b)=>{requests.push(b);throw new Error('network');}},()=> 'stable-id');
  await assert.rejects(()=>api.reveal(10,pending,b=>pending=b));
  await assert.rejects(()=>api.reveal(10,pending,b=>pending=b));
  assert.deepEqual(requests[0],requests[1]);assert.equal(requests[1].request_id,'stable-id');
});

test('stale local answer revisions are replaced, and aborted requests never submit',async()=>{
  const pending={request_id:'stale',expected_revision:1,intent:'answer',student_text:'',steps:[]};
  let body;const api=createLearningApi({get:async()=>session(),turn:async(id,b)=>{body=b;return session();}},()=> 'new-id');
  await api.reveal(10,pending,()=>{});assert.equal(body.request_id,'new-id');assert.equal(body.expected_revision,2);
  const c=new AbortController();c.abort();body=null;await assert.rejects(()=>api.reveal(10,null,()=>{},c.signal));assert.equal(body,null);
});

test('pending answer storage is account scoped and validates damaged data',()=>{
  const map=new Map();const storage={getItem:key=>map.get(key)??null};
  const value={request_id:'a',expected_revision:2,intent:'answer',student_text:'',steps:[step()]};
  map.set(learningAnswerKey('alice',10),JSON.stringify(value));assert.deepEqual(readLearningAnswer(storage,'alice',10),value);assert.equal(readLearningAnswer(storage,'bob',10),null);
  for(const v of ['{broken',JSON.stringify({...value,intent:'submit'}),JSON.stringify({...value,steps:[{...step(),state:'bad'}]})]){map.set(learningAnswerKey('alice',10),v);assert.equal(readLearningAnswer(storage,'alice',10),null);}
  assert.equal(readLearningAnswer({getItem(){throw new Error('blocked');}},'alice',10),null);
});

test('analysis view displays real footprints and one primary learning action',()=>{
  const html=render(LearningAnalysis,{data:data([session(10,{events:[event()]})],[path()]),route,now,day:dateKey(now),onDay(){},onEvidence(){},onOpen(){},opening:false,openError:''});
  for(const title of ['오늘의 한 문제','이번 주 발자국','성장 발자국','이번 주 처음부터 혼자 맞힌 새 문제 0개','오늘 복습 1문제'])assert.ok(html.includes(title));
  assert.equal((html.match(/<button[^>]*class="learning-day/g)||[]).length,7);
  assert.equal((html.match(/class="learning-button"/g)||[]).length,1);
  assert.ok(html.includes('aria-label="학습 안내 선택"'));
});

test('notebook renders actual problem text and term-specific detail links',()=>{
  const r=readLearningLocation('#history/notes?semester=m1-s1');
  const html=render(LearningNotes,{data:data([session(),session(11,{target_text:'OTHER TERM',type_match:{scope:{grade:3,semester:2}}})],[path()]),route:r,now});
  assert.ok(html.includes('복습할 차례'));assert.ok(html.includes('2x+3=11'));assert.ok(html.includes('href="#history/notes/10?semester=m1-s1"'));assert.ok(!html.includes('OTHER TERM'));
  assert.equal((html.match(/<option /g)||[]).length,8);
});

test('복습 노트에서 같은 질문은 따로 한 번만 보이고 정답과 성장 기록에는 활성 풀이만 남는다',()=>{
  const question='두 배를 하는 이유가 궁금해요.';
  const source=session(10,{events:[event({intent:'more_help',student_text:question}),event({id:2,student_text:question})]});
  const detail=render(LearningRecordBody,{session:source,status:'복습 완료',description:'',solution:true,busy:false,onShow(){},onReveal(){}});
  assert.match(detail,/당시 내 질문/);
  assert.equal(detail.split(question).length,2);
  assert.ok(!detail.slice(detail.indexOf('정답 · 확인된 나의 풀이')).includes(question));
  assert.equal(storedSolution(source).answer,'x=4');
  assert.deepEqual(storedSolution(source).steps,['x=4']);
  assert.equal(growthCards([source],[path()])[0].evidence[0].after,'x=4');
  assert.equal(storedSolution(session(10,{events:[event({student_text:question,steps:[]})]})),null);
});

test('복습 노트와 성장 기록, 상세 풀이에서 원문을 유지하며 수식과 유형명을 표시한다',()=>{
  const question = '원기둥의 부피 = \\pi \\cdot r^2 \\cdot h';
  const formula = '구의 부피 = \\frac{4}{3} \\cdot (12)^3 \\cdot \\pi';
  const source=session(10,{type_match:{selected_type:{source_topic_code:'7103047',source_topic_name:'원주율 \\pi'}},
    target_text:question,source_text:question,events:[event({student_text:formula,steps:[step(formula)]})]});
  const records=data([source]);
  const notesPage=render(LearningNotes,{data:records,route,now});
  const growth=render(LearningGrowth,{data:records,route:readLearningLocation('#history/growth?type=7103047'),onEvidence(){}});
  const detail=render(LearningRecordBody,{session:source,status:'복습 완료',description:'',solution:true,busy:false,onShow(){},onReveal(){}});
  for(const html of [notesPage,growth,detail]){
    assert.match(html,/<msup>/);
    assert.doesNotMatch(html.replace(/<annotation\b[^>]*>.*?<\/annotation>/gs,''),/\\(?:pi|frac|cdot)|r\^2/);
  }
  assert.match(detail,/class="mfrac"/);
  assert.match(growth,/href="#history\/notes\/10\?from=growth&amp;type=7103047"/);
  assert.equal(source.target_text,question);
  assert.equal(source.events[0].steps[0].text,formula);
});

test('과거에 확인한 AI 해설의 이중 이스케이프된 수식 구분자를 복원한다',()=>{
  const message='정답은 \\\\(\\frac{4}{3}\\pi\\\\)입니다.';
  const record=session(10,{events:[event({intent:'answer',response:{action:'answer',message}})]});
  const html=render(LearningRecordBody,{session:record,status:'저장한 문제',description:'',solution:true,busy:false,onShow(){},onReveal(){}});
  assert.match(html,/class="mfrac"/);
  assert.doesNotMatch(html.replace(/<annotation\b[^>]*>.*?<\/annotation>/gs,''),/\\[()]|\\(?:frac|pi)/);
  assert.equal(record.events[0].response.message,message);
});

test('growth chart counts direct questions once per upload and links the related records',()=>{
  const source=session(10,{events:[event()]});
  const html=render(LearningGrowth,{data:data([source,session(11,{submission_id:10}),session(22,{attempt_mode:'review',learning_context:{path_id:1}})]),route:readLearningLocation('#history/growth?type=7103047'),onEvidence(){}});
  assert.ok(html.includes('총 1문제'));assert.ok(html.includes('질문 횟수만으로 취약한 유형을 판단하지 않아요.'));
  assert.ok(html.includes('href="#history/notes/11?from=growth&amp;type=7103047"'));
});

test('question history keeps the latest upload version across SQLite and ISO timestamps',()=>{
  const records=[session(10,{submission_id:5,created_at:'2026-12-06T23:30:00Z'}),session(20,{submission_id:5,created_at:'2026-12-07 00:00:00'})];
  const html=render(LearningGrowth,{data:data(records),route:readLearningLocation('#history/growth?type=7103047'),onEvidence(){}});
  assert.ok(html.includes('총 1문제'));assert.ok(html.includes('href="#history/notes/20?from=growth&amp;type=7103047"'));
  assert.ok(!html.includes('href="#history/notes/10?'));
});

test('detail and solution views render the stored question, answer and active solution steps',()=>{
  const s=session(10,{events:[event({steps:[step('2x=8'),{id:'line-2',text:'x=4',state:'active'},{id:'deleted',text:'WRONG DELETED STEP',state:'deleted'}]})]});
  const props={session:s,status:'복습 완료',description:'3차 복습까지 마쳤어요',busy:false,onShow(){},onReveal(){}};
  const collapsed=render(LearningRecordBody,{...props,solution:false});assert.ok(collapsed.includes('풀이 보기'));assert.ok(!collapsed.includes('id="learning-record-solution"'));
  const html=render(LearningRecordBody,{...props,solution:true});
  for(const text of ['2x+3=11','정답과 풀이','2x=8','x=4','내용을 확인한 것만으로 복습이 완료되지는 않아요.'])assert.ok(html.includes(text));
  assert.ok(!html.includes('WRONG DELETED STEP'));assert.ok(html.includes('풀이 접기'));
});

test('missing and archived solutions are explicit, with no invented answer',()=>{
  const props={status:'저장한 문제',description:'',solution:true,busy:false,onShow(){},onReveal(){}};
  const active=render(LearningRecordBody,{...props,session:session()});assert.ok(active.includes('아직 저장된 정답·풀이가 없어요.'));assert.ok(active.includes('정답과 풀이 불러오기'));
  const old=render(LearningRecordBody,{...props,session:session(10,{is_current:false})});assert.ok(old.includes('이전 버전의 문제는 저장된 기록만 볼 수 있어요.'));assert.ok(!old.includes('정답과 풀이 불러오기'));
});

test('archived photo records show the original upload instead of the current cropped selection',()=>{
  const props={status:'저장한 문제',description:'',solution:false,busy:false,onShow(){},onReveal(){}};
  const html=render(LearningRecordBody,{...props,session:session(10,{input_kind:'photo',is_current:false})});
  assert.ok(html.includes('src="/api/submissions/10/photo"'));assert.ok(!html.includes('selected=true'));
  assert.ok(html.includes('업로드한 원본 문제 사진'));
});

test('math rendering supports mobile-style fractions and roots while escaping untrusted text',()=>{
  const html=render(LearningMath,{text:'정답: $x=\\frac{1}{2}$, \\sqrt{3}\n<script>alert(1)</script>'});
  assert.ok(html.includes('class="katex"'));assert.ok(html.includes('&lt;script&gt;'));assert.ok(!html.includes('<script>'));assert.ok(!html.includes('수식 확인 필요'));
});

test('weekly footprints reveal day details only after a day is chosen',()=>{
 const props={data:data([session(10,{events:[event()]})],[path()]),route,now,onDay(){},onEvidence(){},onOpen(){},opening:false,openError:''};
 const initial=render(LearningAnalysis,{...props,day:null});
 assert.equal((initial.match(/<button[^>]*class="learning-day/g)||[]).length,7);
 assert.equal(initial.includes('class="learning-day-records"'),false);
 assert.equal(initial.includes('aria-pressed="true"'),false);
 const chosen=render(LearningAnalysis,{...props,day:dateKey(now)});
 assert.ok(chosen.includes('class="learning-day-records"'));
 assert.ok(chosen.includes('aria-pressed="true"'));
 assert.ok(chosen.includes(dateKey(now)));
 const empty=render(LearningAnalysis,{...props,day:'2026-12-08'});
 assert.ok(empty.includes('완료한 학습 기록이 없어요.'));
});

test('web and app count completed reviews independently of help and align the week on Korean midnight',async()=>{
  const app=await import('../mobile/src/learning/model.ts');
  const review=session(22,{attempt_mode:'review',state:{solved:true,hint_count:1},
    events:[event({state_after:{solved:true,hint_count:1}})]});
  const activity={session_id:22,mode:'review',status:'completed',completed_at:'2026-12-06 15:00:00',
    outcome:{code:'review_assisted_complete',assisted:true,verified_complete:true,independent_verified:false}};
  const p=path({history:[activity]});
  const sessions=[session(),review,session(23,{state:{visual_tutoring:{status:'completed'}}})];
  const tests=[{id:10,number:1,created_at:'2026-12-06 01:00:00',submitted_at:'2026-12-07 15:01:00'}];
  const summary=weekSummary(sessions,[p],tests,now);
  assert.deepEqual(summary,app.weekSummary(sessions,[p],tests,now));
  assert.deepEqual([...summary.activeDays],['2026-12-07','2026-12-08']);
  assert.deepEqual([summary.assisted,summary.unaided,summary.reviews,summary.assistedReviews,summary.independent],[1,0,1,1,0]);
  assert.equal(notes(sessions,[p],now).find(n=>n.session.id===10).help,'힌트 1회');
  assert.deepEqual(questionHistory(sessions),app.questionHistory(sessions));
  assert.deepEqual(growthCards(sessions,[p]),app.growthCards(sessions,[p]));
  assert.equal(growthCards(sessions,[p])[0].evidence[0].title,'복습 완료 · 도움 사용');
  const html=render(LearningWeek,{data:data(sessions,[p]),tests,now,day:'2026-12-08',onDay(){},onEvidence(){}});
  assert.match(html,/그중 1문제는 도움을 받았어요/);
  assert.match(html,/레벨테스트 · 1회차 결과 보기/);
  const failed=path({history:[{...activity,outcome:{code:'incorrect'}}]});
  assert.equal(weekSummary(sessions,[failed],tests,now).reviews,0);
});

test('verified solution, auxiliary calculations, student question and a later answer stay separate on both clients',async()=>{
  const app=await import('../mobile/src/learning/model.ts');
  const submitted=event({steps:[step(),{...step('8÷2=4'),id:'check'},{...step('왜 양쪽을 나누나요?'),id:'ask'}],
    student_text:'왜 양쪽을 나누나요?',response:{...event().response,verification:{...event().response.verification,
      steps:[{step_id:'check',auxiliary:true}]}}});
  const record=session(10,{events:[submitted,event({id:2,intent:'answer',steps:[],student_text:'',response:{action:'answer',message:'양변을 2로 나눠요.'}})]});
  const result=storedSolution(record);
  assert.deepEqual(result,app.storedSolution(record));
  assert.equal(result.answer,'x=4');
  assert.deepEqual(result.steps,['x=4']);
  assert.deepEqual(result.checks,['8÷2=4']);
  assert.equal(result.explanation,'양변을 2로 나눠요.');
  const html=render(LearningRecordBody,{session:record,status:'저장한 문제',description:'',solution:true,busy:false,onShow(){},onReveal(){}});
  assert.match(html,/검산·보조 계산/);
  assert.equal(html.split('왜 양쪽을 나누나요?').length,2);
  const legacy=session(10,{events:[event({steps:[step(),{...step('2×4+3=11'),id:'check'}]})]});
  assert.equal(storedSolution(legacy).answer,'x=4');
  assert.deepEqual(storedSolution(legacy).checks,['2×4+3=11']);
  const numeric=session(10,{events:[event({steps:[step('2+3=5'),{...step('5×2=10'),id:'final'}]})]});
  assert.equal(storedSolution(numeric).answer,'5×2=10');
});

test('server assessment overrides a contradictory legacy submit and AI inspection never confers independent credit',async()=>{
  const app=await import('../mobile/src/learning/model.ts');
  const old=session(12,{state:{solved:true},tutoring_status:{status:'in_progress',reason:null},
    events:[event({verified_complete:false})]});
  const visual=session(13,{state:{solved:false,visual_tutoring:{status:'completed'}},
    tutoring_status:{status:'completed',reason:'solved'},events:[{
      ...event(),state_after:undefined,verified_complete:false,response:{action:'tutor_complete',message:'AI 검토 완료'},
    }]});
  for (const target of [app,{questionHistory,weekSummary,storedSolution,performance}]) {
    assert.equal(target.storedSolution(old),null);
    assert.equal(target.questionHistory([old])[0].status,'진행중');
    assert.equal(target.performance(old),'풀이 중');
    assert.equal(target.performance(visual),'풀이 검토 완료');
    const [entry]=target.questionHistory([visual]);
    assert.equal(entry.badge,'풀이 검토 완료');
    assert.equal(entry.explanation,'풀이를 검토했어요.');
    const report=target.weekSummary([old,visual],[],[],now);
    assert.deepEqual(report.activities.map(item=>item.kind),['풀이 검토 완료']);
    assert.equal(report.unaided+report.assisted+report.independent,0);
  }
});

test('home and learning history retain assistance at solve time after opening an explanation', async()=>{
  const {sessionResultLabel}=await import('./src/learning-report.ts');
  const app=await import('../mobile/src/learning/model.ts');
  const answer=event({id:2,intent:'answer',response:{action:'answer',message:'양변을 2로 나눠요.'},
    state_after:{solved:true,assisted:true,answer_revealed:true}});
  for (const helped of [false,true]) {
    const state={solved:true,assisted:helped,learning_status:helped?'solved_with_help':'solved_without_recorded_help'};
    const first=event({state_after:state});
    const solved=session(10,{state:{...state,assisted:true,answer_revealed:true},events:[first,answer]});
    const expected=helped?'도움받아 해결':'혼자 해결';
    for (const record of [solved,{...solved,events:[]}]) {
      assert.equal(sessionResultLabel(record),expected);
      assert.equal(app.questionHistory([record])[0].explanation,expected);
      assert.equal(questionHistory([record])[0].status,'완료');
    }
    assert.equal(weekSummary([solved],[],[],now).assisted,Number(helped));
  }
  const closed=session(12,{state:{session_end:{reason:'student'}},can_submit:false});
  assert.equal(notes([closed],[],now)[0].description,'튜터링 종료');
  assert.equal(app.notes([closed],[],now)[0].description,sessionResultLabel(closed));
  const unresolved=session(13,{state:{solved:true,learning_status:'solved_with_help'},
    tutoring_status:{status:'in_progress',reason:null}});
  assert.equal(questionHistory([unresolved])[0].status,'진행중');
  assert.equal(sessionResultLabel(unresolved),'튜터링을 이어서 할 수 있어요');
});

test('student-friendly recommendations keep the reason and difficulty qualification',async()=>{
  const {learningReason}=await import('./src/learning-copy.ts');
  const reason='같은 유형의 새 문제를 풀어 봐요. 난이도 등급 미확정';
  const legacy='이번 풀이의 AI 검토는 독립 성공이나 복습 완료로 세지 않아요. '+reason;
  assert.equal(learningReason(reason),reason);
  assert.equal(learningReason(legacy),'이번 풀이는 혼자 푼 문제나 복습 완료 기록에 포함되지 않아요. '+reason);
});
