import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {studentApiPath,webFetchRequest,base64Bytes,bytesBase64,tutorWebRoute} from '../src/tutor-web/protocol.ts';
import {createTutorTransport} from '../src/tutor-web/transport.ts';
import {createTutorStorage} from '../src/tutor-web/storage.ts';
import {migrateTutorDraft,nativeTutorHash} from '../src/tutor-web/model.ts';
import {tutorHtml} from '../src/tutor-web/html.ts';
import {emptyDraft} from '../src/question/state.ts';
import {createApi} from '../src/api/client.ts';
const request={id:'w_1',type:'fetch',path:'/api/tutor-sessions/78',method:'GET',headers:{}};
test('only student API requests can cross the native bridge',()=>{
  for(const path of ['/api/tutor-sessions/78','/api/submissions/146/package','/api/mobile/learning-records?limit=50','/api/me/preferences'])assert.ok(studentApiPath(path));
  for(const path of ['https://attacker.test/api/me','//attacker.test/api/me','/api/admin','/api/auth/login','/api/submissions/%2fadmin','/api/submissions/%5cadmin','/api/me#fragment'])assert.equal(studentApiPath(path),null,path);
  assert.deepEqual(webFetchRequest({...request,headers:{Cookie:'secret',Authorization:'token',Accept:'application/json'}}).headers,{accept:'application/json'});
  assert.equal(webFetchRequest({...request,method:'CONNECT'}),null);
  assert.equal(webFetchRequest({...request,parts:[{field:'file',name:'a.html',mime:'text/html',data:'YQ=='}]}),null);
  assert.ok(webFetchRequest({...request,method:'POST',parts:[{field:'file',name:'question.webm',mime:'audio/webm;codecs=opus',data:'YQ=='}]}));
});
test('binary OCR packages and streamed progress survive the native bridge without credentials',async()=>{
  const messages=[],bytes=Uint8Array.from({length:120000},(_,i)=>i%256);
  const transport=createTutorTransport({response:async()=>new Response(bytes,{headers:{'content-type':'application/zip','set-cookie':'secret'}}),send:m=>messages.push(m),multipart:async()=>{throw Error('Unexpected');}});
  await transport.fetch(request);
  assert.equal(messages[0].type,'response-start');assert.deepEqual(messages[0].headers,{'content-type':'application/zip'});
  assert.deepEqual(Uint8Array.from(messages.filter(m=>m.type==='response-chunk').flatMap(m=>[...base64Bytes(m.data)])),bytes);
  assert.equal(messages.at(-1).type,'response-end');assert.equal(JSON.stringify(messages).includes('secret'),false);
});
test('abort closes a pending response and releases temporary upload files',async()=>{
  const messages=[];let disposed=false,started;
  const ready=new Promise(resolve=>started=resolve);
  const transport=createTutorTransport({send:m=>{messages.push(m);if(m.type==='response-start')started();},multipart:async()=>({body:new FormData(),dispose:()=>disposed=true}),response:async()=>new Response(new ReadableStream({start(){},cancel(){}}))});
  const operation=transport.fetch({...request,method:'POST',parts:[]});await ready;transport.abort(request.id);await operation;
  assert.equal(messages.at(-1).type,'response-error');assert.equal(messages.at(-1).aborted,true);assert.equal(disposed,true);
});
test('old WebView responses cannot overwrite a new view after reload',async()=>{
  const messages=[];let release;
  const transport=createTutorTransport({response:()=>new Promise(resolve=>release=resolve),send:m=>messages.push(m),multipart:async()=>{throw Error('Unexpected');}});
  const operation=transport.fetch(request);transport.dispose();release(new Response('old'));await operation;
  assert.equal(messages.length,0);
});
const memory=()=>{const values=new Map();return {values,getItem:async k=>values.get(k)??null,setItem:async(k,v)=>{values.set(k,v);},removeItem:async k=>{values.delete(k);}};};
test('five-page handwriting drafts persist in small atomic chunks and stay account-scoped',async()=>{
  const io=memory(),store=createTutorStorage(io,'server:alice'),key='didgo:tutor:alice:78:notebook',notebook='필기'.repeat(300000);
  await store.read();await store.write(key,notebook);
  assert.ok([...io.values.values()].every(v=>v.length<=200000));
  assert.equal((await createTutorStorage(io,'server:alice').read())[key],notebook);
  assert.deepEqual(await createTutorStorage(io,'server:bob').read(),{});
  await store.write(key,null);assert.deepEqual(await store.read(),{});
});
test('failed notebook writes keep the last durable draft readable',async()=>{
  const io=memory(),store=createTutorStorage(io,'alice');await store.read();await store.write('draft','before');
  const write=io.setItem;io.setItem=async(k,v)=>{if(k.endsWith(':index'))throw Error('disk full');return write(k,v);};
  await assert.rejects(store.write('draft','after'),/disk full/);
  io.setItem=write;assert.equal((await createTutorStorage(io,'alice').read()).draft,'before');
});
test('native keyboard work and pending request migrate once without overwriting newer web work',()=>{
  const draft={...emptyDraft(),stage:'solve',sessionId:78,steps:[{id:'a',text:'x=2',state:'active'}],entry:'next'};
  const values=migrateTutorDraft({},draft,'alice'),key='didgo:tutor:alice:78:draft';
  assert.equal(JSON.parse(values[key]).entry,'next');assert.equal(JSON.parse(values[key]).inputMode,'keyboard');
  values[key]='newer';assert.equal(migrateTutorDraft(values,draft,'alice')[key],'newer');
  assert.equal(nativeTutorHash(draft),'#tutor/78');assert.equal(nativeTutorHash({...emptyDraft(),stage:'review',submissionId:146}),'#tutor/from-submission/146');
});
test('offline HTML escapes injected content and blocks direct networking',()=>{
  const html=tutorHtml({userId:'</script><script>secret',hash:'#tutor/new',storage:{}},'var ok=true','body{}');
  assert.ok(html.includes("connect-src 'none'"));assert.ok(html.includes('\\u003c/script>'));assert.ok(!html.includes('<script>secret'));
});
test('native web transport keeps the real login cookie native and preserves abort signals',async()=>{
  const calls=[],token='native-only',api=createApi('https://api.test',{read:async()=>JSON.stringify({token,expiresAt:Date.now()+60000}),save:async()=>{},clear:async()=>{}},async(url,init)=>{calls.push(init);return new Response('{}');});
  await api.restore();const signal=new AbortController().signal;
  const response=await api.webResponse('/tutor-sessions/78',{signal,headers:{Cookie:'malicious',Authorization:'malicious',Accept:'application/json'}});
  assert.ok(response instanceof Response);const init=calls.at(-1);assert.equal(init.headers.Cookie,'didgo_session='+token);assert.equal(init.headers.Authorization,undefined);assert.equal(init.signal,signal);assert.equal(init.redirect,'error');
});
test('web navigation preserves tutor IDs and routes student destinations natively',()=>{
  assert.deepEqual(tutorWebRoute('https://didgo.tutor.local/#tutor/78?origin=today'),{kind:'tutor',session:78,origin:'today'});
  assert.equal(tutorWebRoute('https://didgo.tutor.local/#home/continue').path,'continue');
  assert.equal(tutorWebRoute('https://bad.test/#tutor/78'),null);
});
test('shared tutor bundle stays synchronized with the student web sources',()=>{
  const manifest=JSON.parse(readFileSync(new URL('../src/tutor-web/generated/manifest.json',import.meta.url),'utf8'));
  for(const [path,hash]of Object.entries(manifest.sources))assert.equal(createHash('sha256').update(readFileSync(new URL('../'+path,import.meta.url))).digest('hex'),hash,`Run npm run build:tutor: ${path}`);
  for(const component of ['TutorWorkspace.tsx','TutorHandwritingPad.tsx','TutorVisualAnswer.tsx','MathPad.tsx','TutorVoiceQuestion.tsx','ProblemReviewPage.tsx','LearningPathPanel.tsx'])assert.ok(Object.keys(manifest.sources).some(p=>p.endsWith('/'+component)),component);
});
