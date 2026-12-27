import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
const bundle=await build({stdin:{contents:'export * from "./src/web-account-api";export {ApiError} from "./src/auth";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'esm',platform:'node'});
const {createWebAccountApi,cleanAccountEmail,emailError,accountPasswordError,teacherNameError,webAccountMessage,currentAccountStorageKeys,clearWithdrawnDrafts,clearWithdrawnDeviceData,ApiError}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].text).toString('base64'));
const views=await build({stdin:{contents:'export {AccountSettings,SettingsOverview,PasswordSettings,readSettingsView} from "./src/AccountSettings";export {AccountRecovery,recoveryTitle,recoverySeconds} from "./src/AccountRecovery";export {AccountInquiry} from "./src/AccountInquiry";export {AccountInquiryHistory} from "./src/AccountInquiryHistory";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty','.svg':'dataurl'}});
const compiled={exports:{}};const require=createRequire(import.meta.url);
new Function('require','module','exports',views.outputFiles[0].text)(require,compiled,compiled.exports);
const {AccountSettings,SettingsOverview,PasswordSettings,readSettingsView,AccountRecovery,recoveryTitle,recoverySeconds,AccountInquiry,AccountInquiryHistory,createElement,renderToStaticMarkup}=compiled.exports;
const render=(view,props)=>renderToStaticMarkup(createElement(view,props));
const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
const empty=()=>new Response(null,{status:204});
const challenge='a'.repeat(48);
globalThis.location={hash:'#settings',search:''};

test('emails are normalized while invalid or oversized input is rejected',()=>{
  assert.equal(cleanAccountEmail('  Student@EXAMPLE.com '),'student@example.com');
  assert.equal(emailError('student@example.com'),'');
  for(const input of ['','missing-at','a@','a b@example.com','a'.repeat(255)+'@example.com'])assert.ok(emailError(input));
});
test('teacher names are nonempty, limited to 20 characters and free of control characters',()=>{
  assert.equal(teacherNameError(' 디딤 '),'');
  for(const input of [' ','a'.repeat(21),'선생님\t이름','name\u007f'])assert.ok(teacherNameError(input));
});
test('password validation preserves spaces and requires matching values with at least eight characters',()=>{
  assert.ok(accountPasswordError('1234567','1234567'));assert.ok(accountPasswordError('12345678','different'));
  assert.equal(accountPasswordError(' pass word ',' pass word '),'');assert.ok(accountPasswordError('a'.repeat(1025),'a'.repeat(1025)));
});
test('preferences use the authenticated backend and save trimmed teacher names',async()=>{
  const calls=[];const api=createWebAccountApi(async(path,options)=>{calls.push({path,...options});return json({teacher_name:'디딤'});});
  assert.deepEqual(await api.preferences(),{teacher_name:'디딤'});assert.deepEqual(await api.saveTeacher(' 디딤 '),{teacher_name:'디딤'});
  assert.equal(calls[0].path,'/me/preferences');assert.equal(calls[0].method,'GET');assert.equal(calls[1].method,'PATCH');assert.deepEqual(JSON.parse(calls[1].body),{teacher_name:'디딤'});
});
test('password change, logout and withdrawal follow existing endpoint contracts and 204 responses',async()=>{
  const calls=[];const api=createWebAccountApi(async(path,options)=>{calls.push({path,...options});return empty();});
  await api.changePassword(' old password ',' new password ',' new password ');await api.logout();await api.withdraw(' actual password ');
  assert.deepEqual(calls.map(c=>[c.path,c.method]),[['/me/password','PATCH'],['/auth/logout','POST'],['/me/withdrawal','POST']]);
  assert.deepEqual(JSON.parse(calls[0].body),{current_password:' old password ',new_password:' new password ',password_confirmation:' new password '});
  assert.deepEqual(JSON.parse(calls[2].body),{password:' actual password '});assert.equal(calls[1].body,undefined);
});
test('account operations surface failures rather than treating them as success',async()=>{
  const api=createWebAccountApi(async()=>json({detail:'Incorrect current password'},403));
  await assert.rejects(()=>api.withdraw('wrong'),e=>e instanceof ApiError&&e.status===403);
  await assert.rejects(()=>api.changePassword('wrong','new-password','new-password'));
  assert.equal(webAccountMessage(new ApiError(403,'Incorrect current password')),'현재 비밀번호가 일치하지 않아요.');
});
test('inquiries keep the three categories and trimmed content, and require a confirmed receipt',async()=>{
  let sent;const api=createWebAccountApi(async(path,options)=>{sent={path,...options};return json({inquiry_id:'inquiry-1',status:'pending'},201);});
  const value=await api.inquiry('learning',' 제목 ',' 내용 ');assert.equal(value.inquiry_id,'inquiry-1');
  assert.equal(sent.path,'/me/inquiries');assert.deepEqual(JSON.parse(sent.body),{category:'learning',title:'제목',body:'내용'});
  const invalid=createWebAccountApi(async()=>json({message:'unknown'}));await assert.rejects(()=>invalid.inquiry('learning','제목','내용'));
});
test('ID lookup displays the server result and does not turn a missing email into a successful lookup',async()=>{
  let body;const api=createWebAccountApi(async(path,options)=>{assert.equal(path,'/auth/account-id');body=JSON.parse(options.body);return json({email:'saved@example.com'});});
  assert.equal((await api.findId(' STUDENT@example.com ')).email,'saved@example.com');assert.deepEqual(body,{email:'student@example.com'});
  const missing=createWebAccountApi(async()=>json({detail:'Account email not found'},404));await assert.rejects(()=>missing.findId('missing@example.com'));
  assert.ok(webAccountMessage(new ApiError(404,'Account email not found')).includes('등록된 이메일을 찾지 못했어요'));
});
test('password recovery exchanges a challenge, six-digit code and reset grant through the existing APIs',async()=>{
  const calls=[];const api=createWebAccountApi(async(path,options)=>{
    calls.push({path,...options});
    if(path.endsWith('/request'))return json({challenge_id:challenge,expires_in:600,resend_after:60},202);
    if(path.endsWith('/verify'))return json({reset_token:'reset-grant',expires_in:600});
    return empty();
  });
  const c=await api.requestReset(' Student@example.com '),grant=await api.verify(c.challenge_id,'000123');await api.reset(grant.reset_token,'new-password','new-password');
  assert.deepEqual(calls.map(c=>c.path),['/auth/password-reset/request','/auth/password-reset/verify','/auth/password-reset/confirm']);
  assert.deepEqual(JSON.parse(calls[1].body),{challenge_id:challenge,code:'000123'});
  assert.deepEqual(JSON.parse(calls[2].body),{reset_token:'reset-grant',new_password:'new-password',password_confirmation:'new-password'});
  assert.ok(calls.every(c=>!c.path.includes('reset-grant')&&!c.path.includes('new-password')));
});
test('failed or malformed recovery responses cannot create an apparent sent code or reset grant',async()=>{
  for(const payload of [{},{challenge_id:challenge,expires_in:0,resend_after:60},{challenge_id:'invalid',expires_in:600,resend_after:60}]){
    await assert.rejects(()=>createWebAccountApi(async()=>json(payload)).requestReset('student@example.com'));
  }
  await assert.rejects(()=>createWebAccountApi(async()=>json({reset_token:'',expires_in:600})).verify(challenge,'123456'));
  await assert.rejects(()=>createWebAccountApi(async()=>json({detail:'Password recovery email is not configured'},503)).requestReset('student@example.com'));
});
test('email configuration, delivery, throttling and expired-code errors have distinct messages',()=>{
  assert.ok(webAccountMessage(new ApiError(503,'Password recovery email is not configured')).includes('발송 설정'));
  assert.ok(webAccountMessage(new ApiError(503,'Unable to send recovery email')).includes('메일을 보내지 못했어요'));
  assert.ok(webAccountMessage(new ApiError(400,'Invalid or expired verification code')).includes('인증번호가 틀렸거나 만료'));
  assert.ok(webAccountMessage(new ApiError(400,'Invalid or expired reset token')).includes('이메일 인증부터'));
  assert.ok(webAccountMessage(new ApiError(429,'Wait before requesting another code')).includes('잠시 후'));
});
test('default transport uses same-origin credentials without storing credentials in a URL',async()=>{
  const previous=globalThis.fetch;let sent;
  globalThis.fetch=async(url,options)=>{sent={url,...options};return empty();};
  try{await createWebAccountApi().logout();assert.equal(sent.url,'/api/auth/logout');assert.equal(sent.credentials,'same-origin');}finally{globalThis.fetch=previous;}
});
test('request abort signals pass through to the backend request',async()=>{
  const c=new AbortController();let signal;const api=createWebAccountApi(async(path,options)=>{signal=options.signal;return json({teacher_name:'딛고'});});
  await api.preferences(c.signal);assert.equal(signal,c.signal);
});
test('withdrawal cleanup selects only the current account drafts and never clears other users or unrelated data',()=>{
  const keys=['didgo:tutor:alice:new:entry','didgo:tutor:alice:10:pending','didgo:tutor:alice2:10:pending','didgo:tutor:bob:new:entry','didgo.practice.semester.v1:alice','didgo.learning.answer.v1:alice:10','didgo.learning.answer.v1:bob:10','didgo-exam-v1-example','unrelated'];
  assert.deepEqual(currentAccountStorageKeys(keys,'alice'),[keys[0],keys[1],keys[4],keys[5]]);
  const map=new Map(keys.map(k=>[k,'value']));const storage={get length(){return map.size;},key:i=>[...map.keys()][i]??null,removeItem:key=>map.delete(key)};
  assert.equal(clearWithdrawnDrafts(storage,'alice'),true);assert.equal(map.size,5);assert.ok(map.has(keys[3]));assert.ok(map.has('unrelated'));
  assert.equal(clearWithdrawnDrafts({get length(){throw new Error('blocked');}},'alice'),false);
});
test('탈퇴하면 현재 계정의 브라우저 필기와 세션 임시 저장을 모두 정리한다',()=>{
  const store=keys=>({keys,get length(){return this.keys.length;},key(i){return this.keys[i];},removeItem(key){this.keys=this.keys.filter(k=>k!==key);}});
  const tab=store(['didgo.learning.answer.v1:a:1','didgo:tutor:a:new:entry','didgo:tutor:b:new:entry']);
  const device=store(['didgo:tutor:a:1:notebook','didgo:tutor:a:1:draft','didgo:tutor:ab:1:draft']);
  assert.equal(clearWithdrawnDeviceData('a',[()=>tab,()=>device]),true);
  assert.deepEqual(tab.keys,['didgo:tutor:b:new:entry']);
  assert.deepEqual(device.keys,['didgo:tutor:ab:1:draft']);
  device.keys.push('didgo:tutor:a:2:draft');
  assert.equal(clearWithdrawnDeviceData('a',[()=>{throw Error('blocked');},()=>device]),false);
  assert.deepEqual(device.keys,['didgo:tutor:ab:1:draft']);
});
test('settings and recovery navigation recover safely from unsupported subpages',()=>{
  assert.equal(readSettingsView('#settings/password'),'password');assert.equal(readSettingsView('#settings/inquiry?anything=1'),'inquiry');assert.equal(readSettingsView('#settings/unknown'),'overview');
  assert.equal(recoveryTitle(false,'email'),'아이디를 확인해요');assert.equal(recoveryTitle(true,'verify'),'이메일 인증');assert.equal(recoveryTitle(true,'reset'),'새 비밀번호를 입력해 주세요');
});
test('recovery cooldown and expiration stop at zero and do not depend on the local timezone',()=>{
  assert.equal(recoverySeconds(61000,1000),60);assert.equal(recoverySeconds(1000,1001),0);assert.equal(recoverySeconds(2000,1001),1);
});
test('settings overview includes the saved teacher name and all account actions',()=>{
  const html=render(SettingsOverview,{email:'student@example.com',teacher:'디딤',loading:false,loadError:'',busy:false,refresh(){},save:async()=>{},onLogout(){},onWithdraw(){}});
  for(const text of ['student@example.com','선생님 이름','비밀번호 변경','문의하기','로그아웃','회원 탈퇴'])assert.ok(html.includes(text));
  assert.doesNotMatch(html,/AI 선생님 이름/);
  assert.ok(html.includes('value="디딤"'));assert.ok(html.includes('href="#settings/password"'));assert.ok(html.includes('href="#settings/inquiry"'));
});
test('password change form has current, new and confirmation password fields with visibility controls',()=>{
  const html=render(PasswordSettings,{loginUrl:'/login'});
  assert.equal((html.match(/type="password"/g)||[]).length,3);assert.ok(html.includes('autoComplete="current-password"'));assert.equal((html.match(/autoComplete="new-password"/g)||[]).length,2);
  assert.ok(html.includes('모든 기기에서 로그아웃'));assert.ok(html.includes('비밀번호 확인 보기'));
});
test('ID and password lookup are real form pages, with an ID result modal rather than placeholder notices',()=>{
  const id=render(AccountRecovery,{passwordMode:false,loginUrl:'/login'}),password=render(AccountRecovery,{passwordMode:true,loginUrl:'/login'});
  assert.ok(id.includes('가입 이메일'));assert.ok(id.includes('아이디 확인'));assert.ok(id.includes('aria-label="아이디를 확인했어요"'));
  assert.ok(password.includes('인증번호 받기'));assert.ok(password.includes('등록된 이메일인 경우 인증번호를 보내드려요.'));
  for(const html of [id,password]){assert.ok(html.includes('class="web-account-recovery"'));assert.ok(!html.includes('준비 중이에요'));}
});
test('inquiry form preserves real categories, field limits and sent-receipt modal',()=>{
  const html=render(AccountInquiry,{loginUrl:'/login',onClose(){}});
  for(const text of ['학습','계정','기타','문의 보내기','문의를 보냈어요'])assert.ok(html.includes(text));
  assert.ok(html.includes('maxLength="200"'));assert.ok(html.includes('maxLength="10000"'));assert.equal((html.match(/<option /g)||[]).length,3);
});
test('embedded inquiry history remains available inside the inquiry page without a duplicate settings return',()=>{
  const html=render(AccountInquiryHistory,{loginUrl:'/login',embedded:true,onClose(){}});
  assert.ok(html.includes('내 문의'));assert.ok(html.includes('내 문의 새로고침'));assert.ok(!html.includes('설정으로 돌아가기'));
});
test('viewing settings does not submit logout, withdrawal or other account mutations',()=>{
  const previous=globalThis.fetch;let calls=0;globalThis.fetch=()=>{calls++;throw new Error('No live account requests allowed');};
  try{const html=render(AccountSettings,{email:'student@example.com',userId:'alice',loginUrl:'/login'});assert.equal(calls,0);assert.ok(html.includes('정말 탈퇴하시겠어요?'));assert.ok(html.includes('name="withdrawal_password"'));}finally{globalThis.fetch=previous;}
});
