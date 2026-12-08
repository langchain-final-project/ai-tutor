import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi, ConnectionError } from '../src/api/client.ts';
import { createQuestionApi } from '../src/question/api.ts';
import { createStudyApi } from '../src/study/api.ts';
import { emptyDraft, newQuestionAction } from '../src/question/state.ts';
import { notes, recommendation } from '../src/learning/model.ts';
const json=(v,status=200,headers={})=>new Response(JSON.stringify(v),{status,headers});
const verified={id:1,intent:'submit',student_text:'',steps:[{id:'line',text:'x=4',state:'active'}],created_at:'2026-12-07T12:00:00Z',response:{verification:{judgement:'correct',completion:'complete'}},state_after:{solved:true}};
const snapshot={id:1,submission_id:1,created_at:'2026-12-07T12:00:00Z',target_text:'2x+3=11',is_current:true,can_submit:true,state:{solved:true},events:[verified],type_match:{selected_type:{source_topic_name:'일차방정식',source_topic_code:'7103001'}}};
const path=(extra={})=>({id:7,revision:1,phase:'remediation',source_session_id:1,status:'in_progress',type:{name:'일차방정식'},next_action:{available:true,label:'비슷한 문제 풀기'},history:[],mobile_review:{status:'learning'},...extra});
test('an old account response cannot expose data or sign out the newly logged-in account',async()=>{
  for(const status of [200,401]){
    let stored=null,release,logins=0,invalidations=0;
    const api=createApi('https://api.example.test',{read:async()=>stored,save:async v=>stored=v,clear:async()=>{stored=null;}},async(url,init)=>{
      if(url.endsWith('/auth/login'))return json({},200,{'set-cookie':`didgo_session=token${++logins}; Max-Age=3600`});
      if(url.endsWith('/delayed'))return new Promise(r=>release=()=>r(json({old_account_data:'hidden'},status)));
      return json({user_id:init.headers.Cookie.endsWith('token2')?'two':'one'});
    });
    api.onInvalidated(()=>invalidations++);
    await api.login('one@example.test','test-passphrase',true);
    const delayed=api.get('/delayed').catch(e=>e);
    await api.login('two@example.test','test-passphrase',true);release();
    assert(await delayed instanceof ConnectionError);assert.equal((await api.get('/me')).user_id,'two');assert.equal(invalidations,0);assert.equal(JSON.parse(stored).token,'token2');
  }
});
test('the first similar-problem click creates, adopts and opens the next problem',async()=>{
  const writes=[];const api=createStudyApi({get:async()=>path(),post:async(route)=>{writes.push(route);return route.endsWith('/next')?path({active_session_id:22,history:[{session_id:22,status:'active'}]}):path();}});
  assert.equal((await api.startSource(1)).sessionId,22);
  assert.deepEqual(writes,['/tutor-sessions/1/learning-path','/learning-paths/7/next']);
});
test('remediation remains visible before advancing when it was explicitly requested',async()=>{
  const writes=[];const api=createStudyApi({post:async(route)=>{writes.push(route);return path();},get:async()=>assert.fail('No next problem should be opened')});
  const result=await api.startSource(1,true);assert.equal(result.sessionId,null);assert.deepEqual(writes,['/tutor-sessions/1/learning-path']);
});
test('home and review lists read the same complete paginated records as my learning',async()=>{
  let pages=0;const api=createStudyApi({get:async()=>({sessions:[{id:++pages}],paths:[],next_session_id:pages===1?2:null,next_path_id:null}),post:async()=>null});
  const data=await api.list();assert.equal(data.sessions.length,2);assert.equal(data.limited,false);
});
test('new-question entry clears only clean or completed work and preserves active drafts',()=>{
  assert.equal(newQuestionAction(emptyDraft(),null),'reset');
  assert.equal(newQuestionAction({...emptyDraft(),text:'unfinished question'},null),'confirm');
  assert.equal(newQuestionAction(emptyDraft(),null,true),'confirm');
  const draft={...emptyDraft(),stage:'solve',sessionId:1,steps:verified.steps};
  assert.equal(newQuestionAction(draft,snapshot),'reset');assert.equal(newQuestionAction({...draft,entry:'unsubmitted change'},snapshot),'confirm');
  assert.equal(newQuestionAction({...draft,pending:{request_id:'pending'}},snapshot),'blocked');
});
test('old question versions do not advertise a stale future review schedule',()=>{
  const item=notes([{...snapshot,is_current:false}],[path({status:'source_changed',review_due_at:'2026-12-09T12:00:00Z'})])[0];
  assert.equal(item.status,'저장한 문제');assert.equal(item.description,'이전 버전의 문제 기록');
});
test('a solved original problem without a learning path is not lost from next-learning guidance',()=>{
  const result=recommendation([snapshot],[],'next');assert.equal(result.item.sessionId,1);assert.equal(result.button,'이어서 풀기');
});

test('the question screen saved-session list uses paginated history too',async()=>{
 let pages=0;const api=createQuestionApi({get:async()=>({sessions:[{id:++pages}],paths:[],next_session_id:pages===1?4:null,next_path_id:null})});
 assert.equal((await api.sessions()).length,2);
});
