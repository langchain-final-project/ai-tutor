import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { todayStudy,continueStudy,studyTimestamp,studyDateLabel } from './src/student-home-model.ts';
import { localStudyDraft } from './src/web-study-draft.ts';
import { studyOrigin,studyListHref,studyTutorHref } from './src/web-study-navigation.ts';
import { readQuestionEntry } from './src/web-question-state.ts';
const apiBundle=await build({stdin:{contents:'export {createHomeApi} from "./src/student-home-api";export {ApiError} from "./src/auth";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'esm',platform:'node'});
const {createHomeApi,ApiError}=await import('data:text/javascript;base64,'+Buffer.from(apiBundle.outputFiles[0].text).toString('base64'));
const viewBundle=await build({stdin:{contents:'export {WebStudyList} from "./src/WebStudyList";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'}});
const mathlive=await import('mathlive/ssr'), require=createRequire(import.meta.url);
const module={exports:{}};new Function('require','module','exports',viewBundle.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),module,module.exports);
const {WebStudyList,createElement,renderToStaticMarkup}=module.exports;
const now=Date.parse('2026-12-07T12:00:00+09:00');
const p=(extra={})=>({id:1,revision:3,source_session_id:10,type:{code:'7103047',name:'일차방정식의 풀이'},phase:'review_due',status:'review_scheduled',review_count:0,review_due_at:'2026-12-07T00:00:00Z',active_session_id:null,history:[],next_action:{available:true,reason:'복습할 차례예요',label:'복습 시작'},...extra});
const s=(id,extra={})=>({id,submission_id:id,target_text:'2x+3=11',is_current:true,state:{solved:false},events:[],created_at:'2026-12-07T00:00:00Z',...extra});

test('scheduled reviews show the type and round without presenting a previous independent question as new',()=>{
  const item=todayStudy([p({active_session_id:22,history:[{session_id:22,mode:'independent',status:'completed',question_text:'OLD INDEPENDENT QUESTION'}]})],now)[0];
  assert.equal(item.text,'');assert.equal(item.sessionId,undefined);assert.equal(item.reviewRound,1);
});
test('only an active review is restored and the next round uses the automatic due date',()=>{
  const active=p({phase:'review',active_session_id:30,history:[{session_id:30,mode:'review',status:'active',question_text:'x+2=7'}]});
  const current=todayStudy([active],now)[0];
  assert.equal(current.text,'x+2=7');assert.equal(current.sessionId,30);
  const dueAt='2026-12-08T00:00:00Z';
  const scheduled=p({mobile_review:{status:'review_due',review_count:1,due_at:dueAt,last_completed_session_id:31},history:[{session_id:31,mode:'review',status:'completed',question_text:'x+3=8'}]});
  assert.deepEqual(todayStudy([scheduled],now),[]);
  const next=todayStudy([scheduled],Date.parse(dueAt))[0];
  assert.equal(next.completedReviews,1);assert.equal(next.reviewRound,2);assert.equal(next.sessionId,undefined);assert.equal(next.text,'');
});
test('future, third-completed and superseded reviews stay out; unavailable due reviews remain visible',()=>{
  assert.equal(todayStudy([p({review_due_at:'2026-12-08T00:00:00Z'}),p({review_count:3}),p({status:'source_changed'}),p({mobile_review:{status:'completed',review_count:3}})],now).length,0);
  const unavailable=todayStudy([p({next_action:{available:false,reason:'검수된 문제를 확인 중이에요'},active_session_id:22,history:[{session_id:22,mode:'independent',status:'completed',question_text:'old'}]})],now)[0];assert.equal(unavailable.disabled,true);assert.equal(unavailable.text,'');
});
test('Korean dates distinguish earlier today from overdue and normalize SQLite UTC timestamps',()=>{
  const earlier=todayStudy([p({review_due_at:'2026-12-07 00:00:00'})],now)[0];assert.equal(earlier.overdue,false);
  assert.equal(todayStudy([p({review_due_at:'2026-12-06T14:59:00Z'})],now)[0].overdue,true);
  assert.equal(studyTimestamp('2026-12-07 00:00:00'),Date.parse('2026-12-07T00:00:00Z'));
  assert.equal(studyDateLabel('2026-12-06T15:00:00Z'),'12월 7일');assert.equal(studyDateLabel('invalid'),'');
});
test('continue omits a scheduled review and preserves solved originals awaiting their next learning action',()=>{
  const path=p({phase:'review_due',mobile_review:{status:'review_due',due_at:'2026-12-08T00:00:00Z',last_completed_session_id:30},history:[{session_id:30,status:'completed',question_text:'x=3'}]});
  const items=continueStudy({paths:[path],sessions:[s(10),s(30),s(50,{state:{solved:true}}),s(51,{state:{solved:true},attempt_mode:'review'}),s(52,{is_current:false})]});
  assert.deepEqual(items.map(i=>i.key),['session-50']);assert.equal(items[0].stage,'다음 학습 확인');
});
test('local draft lookup is confined to the current account and never mutates saved work',()=>{
  const values=new Map([['didgo:tutor:one:new:entry',JSON.stringify({question:'2x=8',mode:'text',reviewingInput:true})],['didgo:tutor:two:new:entry',JSON.stringify({question:'private',mode:'text'})]]);const reads=[];const storage={getItem:key=>{reads.push(key);return values.get(key)??null;}};
  const draft=localStudyDraft(storage,'one');assert.equal(draft.text,'2x=8');assert.equal(draft.stage,'문제 내용 확인');assert.ok(reads.every(key=>key.startsWith('didgo:tutor:one:')));assert.equal(values.size,2);
  assert.equal(continueStudy({paths:[],sessions:[]},draft)[0].localDraft,true);
});
test('saved photo and malformed/unavailable storage are handled without inventing a server session',()=>{
  const storage={getItem:key=>key.endsWith(':photo')?'42':'{invalid'};const draft=localStudyDraft(storage,'one');assert.equal(draft.localDraft,true);assert.equal(draft.sessionId,undefined);
  assert.equal(localStudyDraft({getItem:()=>{throw new Error('storage unavailable');}},'one'),null);
  assert.equal(localStudyDraft({getItem:()=>null},'one'),null);
});
test('entry confirmation stage restores only a positive source id belonging to the scoped draft',()=>{
  assert.equal(readQuestionEntry({question:'2x=8',mode:'text',reviewingInput:true,sourceId:12}).sourceId,12);
  assert.equal(readQuestionEntry({sourceId:-1}).sourceId,undefined);assert.equal(readQuestionEntry({sourceId:'other'}).sourceId,undefined);
});
test('list origin survives a reload and only local return destinations are allowed',()=>{
  const href=studyTutorHref(42,'today');assert.equal(href,'#tutor/42?origin=today');assert.equal(studyOrigin(new URLSearchParams(href.split('?')[1]).get('origin')),'today');
  assert.equal(studyListHref('today'),'#home/today');assert.equal(studyListHref('continue'),'#home/continue');assert.equal(studyListHref(),'#home');assert.equal(studyOrigin('https://other.example'),undefined);assert.throws(()=>studyTutorHref(-1,'today'));
});
test('today open never reuses an old independent question and posts next only once',async()=>{
  const calls=[];const api=createHomeApi(async(url,signal,body)=>{calls.push({url,body});return body?p({phase:'review',active_session_id:31,history:[{session_id:31,mode:'review',status:'active',question_text:'new'}]}):p({active_session_id:22,history:[{session_id:22,mode:'independent',status:'completed',question_text:'old'}]});});
  assert.equal(await api.openPath(1,undefined,true),31);assert.equal(calls.filter(c=>c.body).length,1);assert.deepEqual(calls[1].body,{expected_revision:3});
});
test('an in-progress review reopens without a new POST; changed review state cannot open unrelated work',async()=>{
  let calls=0;const api=createHomeApi(async()=>{calls++;return p({phase:'review',active_session_id:31,history:[{session_id:31,mode:'review',status:'active'}]});});assert.equal(await api.openPath(1,undefined,true),31);assert.equal(calls,1);
  await assert.rejects(createHomeApi(async()=>p({phase:'independent'})).openPath(1,undefined,true),/복습 상태/);
});
test('review conflict recovery still validates that the recovered question is a review',async()=>{
  let count=0;const api=createHomeApi(async(url,signal,body)=>{count++;if(body)throw new ApiError(409,'changed');return count===1?p():p({phase:'independent',active_session_id:55,history:[{session_id:55,mode:'independent',status:'active'}]});});await assert.rejects(api.openPath(1,undefined,true),e=>e.status===409);assert.equal(count,3);
});
const markup=(items=[],extra={})=>renderToStaticMarkup(createElement(WebStudyList,{kind:'today',items,loading:false,error:'',opening:null,openError:'',onRefresh:()=>{},onOpen:()=>{},...extra}));
test('복습 및 이어 풀기 카드에서 유형명, 목표, 문제의 수식을 읽을 수 있다',()=>{
  const item={key:'session-4',title:'원주율 \\pi',reviewGoal:'\\frac{4}{3} 배 확인하기',
    text:'원기둥의 부피 = \\pi \\cdot r^2 \\cdot h',stage:'풀이 중'};
  for(const kind of ['today','continue']){
    const html=markup([item],{kind});
    assert.match(html,/class="mfrac"/);
    assert.match(html,/<msup>/);
    assert.doesNotMatch(html.replace(/<annotation\b[^>]*>.*?<\/annotation>/gs,''),/\\(?:pi|frac|cdot)|r\^2/);
  }
});
test('empty or failed review lists never create sample questions',()=>{
  const empty=markup();assert.match(empty,/복습할 문제가 없는 날이에요/);assert.ok(!empty.includes('study-card-number'));
  const failed=markup([],{error:'연결 실패'});assert.match(failed,/role="alert"/);assert.ok(!failed.includes('복습할 문제가 없는 날이에요'));
});
test('rendered progress counts the completed round and opens a fresh review when due',()=>{
  const item=todayStudy([p({mobile_review:{status:'review_due',review_count:1,last_completed_session_id:31,due_at:'2026-12-06T00:00:00Z'},history:[{session_id:31,mode:'review',status:'completed',question_text:'x=4'}]})],now)[0];
  const html=markup([item]);
  assert.equal((html.match(/class="is-done"/g)??[]).length,1);assert.match(html,/2차<span[^>]*> 복습할 차례/);
  assert.match(html,/복습 시작하기/);assert.doesNotMatch(html,/복습 완료 확인하기|x=4/);assert.match(html,/지난 복습/);
});
test('question preview text is escaped; a cached input remains available when server records fail',()=>{
  const html=markup([{key:'local-draft',localDraft:true,title:'작성 중',text:'<script>private</script>',stage:'입력 중'}],{kind:'continue',error:'서버 연결 실패'});
  assert.ok(!html.includes('<script>'));assert.match(html,/&lt;script&gt;/);assert.match(html,/입력 계속하기/);assert.match(html,/서버 연결 실패/);
});
