import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi, ApiError } from '../src/api/client.ts';
import { createAccountApi, accountMessage } from '../src/account/api.ts';
import { accountStorageKeys, clearAccountStorage } from '../src/account/storage.ts';
import { createTutorStorage } from '../src/tutor-web/storage.ts';

const json=(body,status=200)=>new Response(JSON.stringify(body),{status});
function fixture(handler) {
  let saved=JSON.stringify({token:'isolated-token',expiresAt:Date.now()+600000});
  let invalidations=0;const calls=[];
  const api=createApi('https://api.example.test',{read:async()=>saved,save:async v=>{saved=v;},clear:async()=>{saved=null;}},async(url,init)=>{calls.push({url,init});return url.endsWith('/me')?json({user_id:'learner',name:'Test',email:'learner@example.test'}):handler(url,init);});
  api.onInvalidated(()=>invalidations++);
  return {api,account:createAccountApi(api),calls,saved:()=>saved,invalidations:()=>invalidations};
}
test('password change uses existing PATCH contract and clears credentials only on success',async()=>{
  const f=fixture(()=>new Response(null,{status:204}));await f.api.restore();
  await f.account.changePassword('old password','new password','new password');
  const {url,init}=f.calls[1];assert.ok(url.endsWith('/me/password'));assert.equal(init.method,'PATCH');
  assert.deepEqual(JSON.parse(init.body),{current_password:'old password',new_password:'new password',password_confirmation:'new password'});
  assert.equal(init.headers.Cookie,'didgo_session=isolated-token');assert.equal(f.saved(),null);assert.equal(f.invalidations(),1);
  const failed=fixture(()=>json({detail:'Incorrect current password'},403));await failed.api.restore();
  await assert.rejects(failed.account.changePassword('wrong','new password','new password'),e=>e.status===403);
  assert.ok(failed.saved());assert.equal(failed.invalidations(),0);
});
test('withdrawal confirms password using existing endpoint; never adds a target user id',async()=>{
  const f=fixture(()=>new Response(null,{status:204}));await f.api.restore();await f.account.withdraw('original password');
  assert.ok(f.calls[1].url.endsWith('/me/withdrawal'));assert.deepEqual(JSON.parse(f.calls[1].init.body),{password:'original password'});assert.equal(f.saved(),null);
});
test('recovery is public, normalized, and never persists codes, grants or passwords',async()=>{
  const f=fixture(url=>url.endsWith('/confirm')?new Response(null,{status:204}):json({email:'learner@example.test',reset_token:'one-use-grant'}));await f.api.restore();const original=f.saved();
  await f.account.findId(' LEARNER@EXAMPLE.TEST ');await f.account.requestReset(' LEARNER@EXAMPLE.TEST ');
  await f.account.verify('challenge-id',' 123456 ');await f.account.reset('one-use-grant','new password','new password');
  for(const call of f.calls.slice(1))assert.equal(call.init.headers.Cookie,undefined);
  assert.deepEqual(JSON.parse(f.calls[1].init.body),{email:'learner@example.test'});
  assert.deepEqual(JSON.parse(f.calls[3].init.body),{challenge_id:'challenge-id',code:'123456'});
  assert.equal(f.saved(),original);assert.equal(f.invalidations(),0);
});
test('preferences save trimmed teacher name and inquiries include every page and reply',async()=>{
  const f=fixture(url=>url.includes('/me/preferences')?json({teacher_name:'수학쌤'}):url.includes('cursor=')?json({items:[{inquiry_id:'second'}],next_cursor:null}):json({items:[{inquiry_id:'first'}],next_cursor:'next cursor'}));await f.api.restore();
  assert.deepEqual(await f.account.saveTeacher(' 수학쌤 '),{teacher_name:'수학쌤'});assert.deepEqual(JSON.parse(f.calls[1].init.body),{teacher_name:'수학쌤'});
  assert.deepEqual((await f.account.listInquiries()).map(v=>v.inquiry_id),['first','second']);assert.ok(f.calls.at(-1).url.includes('cursor=next%20cursor'));
  const repeated=fixture(()=>json({items:[],next_cursor:'same'}));await assert.rejects(repeated.account.listInquiries(),/cursor/);
});
test('withdrawal cleanup scopes exact server and account; keeps other accounts and servers',()=>{
  const origin='http://localhost:8000',user='learner';const draft=`didgo.question.v1:${origin}:${user}`;const practice=`didgo.practice.v1:${encodeURIComponent(origin)}:${user}`;
  const owned=[draft,draft+':session:1',practice,practice+':exam'];const foreign=[draft+'2',practice+'2',`didgo.question.v1:http://other:8000:${user}`,`didgo.practice.v1:${encodeURIComponent(origin)}:other`,'didgo.session.host'];
  assert.deepEqual(accountStorageKeys([...owned,...foreign],origin,user),owned);
});
test('탈퇴 시 연결 주소 변경 전후 계정의 저장 중인 필기와 고아 조각까지 지우고 다른 사용자는 보존한다',async()=>{
  const first='https://old.example',next='https://new.example',foreign='https://foreign.example';
  const data=new Map([['didgo.web-tutor.v1:'+first+':a:index:orphan:1','old'],['didgo.question.v1:'+next+':a:session:5','draft']]);
  const storage={
    getItem:async key=>data.get(key)??null,
    setItem:async(key,value)=>{await Promise.resolve();data.set(key,value);},
    removeItem:async key=>data.delete(key),
    getAllKeys:async()=>[...data.keys()],
    multiRemove:async keys=>keys.forEach(key=>data.delete(key)),
  };
  const tutor=(origin,user)=>createTutorStorage(storage,origin+':'+user);
  await tutor(first,'ab').write('draft','other user');
  await tutor(foreign,'a').write('draft','other server');
  const keep=[...data.keys()].slice(2);
  const session=tutor(first,'a');
  await Promise.all([
    session.write('draft','교정한 풀이'),
    session.write('notebook','1'.repeat(520000)),
    tutor(next,'a').write('draft','다른 페이지'),
    clearAccountStorage(storage,'a',[first,next]),
  ]);
  assert.deepEqual([...data.keys()],keep);
  assert.deepEqual(await tutor(first,'a').read(),{});
  assert.deepEqual(await tutor(first,'ab').read(),{draft:'other user'});
  assert.deepEqual(await tutor(foreign,'a').read(),{draft:'other server'});
});
test('recovery and current-password errors are actionable without exposing server details',()=>{
  assert.match(accountMessage(new ApiError(403,'Incorrect current password')),/현재 비밀번호/);
  assert.match(accountMessage(new ApiError(503,'Password recovery email is not configured')),/발송 설정/);
  assert.match(accountMessage(new ApiError(400,'Invalid or expired reset token')),/이메일 인증/);
  assert.ok(!accountMessage(new Error('private backend detail')).includes('private'));
});
