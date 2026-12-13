// Real, isolated Chromium check of the exact HTML bundled in the APK.
// All API responses are fixtures: no paid model calls or user records are changed.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {tutorHtml} from '../src/tutor-web/html.ts';
import {tutorJs,tutorCss} from '../src/tutor-web/generated/bundle.ts';
const folder=resolve(dirname(fileURLToPath(import.meta.url)),'../../.venv/tutor-web-check');mkdirSync(folder,{recursive:true});
const browser=spawn('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',['--headless=new','--disable-gpu','--disable-background-networking','--disable-extensions','--no-first-run','--no-default-browser-check','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--remote-debugging-port=0','--user-data-dir='+resolve(folder,'profile'),'about:blank'],{windowsHide:true,stdio:'ignore'});
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));let socket;
const errors=[],messages=[],storage={};let cleanupBrowser;
let releaseTutorStart;
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
const snapshot={id:78,submission_id:146,input_version_number:1,subject:'mathematics',source_text:'방정식 $2x+3=7$을 풀어라.',target_text:'방정식 $2x+3=7$을 풀어라.\n\\begin{enumerate}\n\\item $x=1$\n\\item $x=2$\n\\end{enumerate}',input_kind:'photo',problem_visuals:[{id:'source',kind:'source'}],revision:0,is_current:true,can_submit:true,attempt_mode:'practice',created_at:'2026-12-14T00:00:00Z',state:{solved:false},events:[],type_match:null,pending_request:null};
let reviewSubmission={id:146,input_kind:'photo',review_status:'needs_review',image_orientation:{status:'uncertain',rotation_ccw:0},ocr_review:{attempt_count:1,selected_attempt:1,selection_reason:'trained',review_warnings:[{code:'orientation_uncertain',message:'사진 방향을 확실히 판별하지 못했어요. 원본 방향을 확인해 주세요.'}]},latest_input:{content_text:snapshot.target_text,version_number:1,confirmed_at:null}};
reviewSubmission.type_match={input_version_number:1,status:'needs_review',method:'auto',candidates:[],reasons:['본문·그림의 AI 유형 판단과 문제은행 유형 후보가 일치했어요.'],crosscheck:{status:'agreed',observation:{concept_name:'원뿔의 부피'}}};
async function main(){
  let targets;
  for(let i=0;i<80;i++){try{const port=readFileSync(resolve(folder,'profile/DevToolsActivePort'),'utf8').split('\n')[0];targets=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();if(targets.some(x=>x.type==='page'))break;}catch{}await wait(100);}
  socket=new WebSocket(targets.find(x=>x.type==='page').webSocketDebuggerUrl);await new Promise((ok,fail)=>{socket.onopen=ok;socket.onerror=fail;});
  let sequence=0;const pending=new Map();
  const call=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const value=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(value.exceptionDetails)throw Error(value.exceptionDetails.text);return value.result.value;};
  const reply=message=>evaluate(`window.didgoTutorReceive(${JSON.stringify(message)})`);
  cleanupBrowser=()=>call('Browser.close').catch(()=>{});
  socket.onmessage=async({data})=>{
    const item=JSON.parse(data),task=pending.get(item.id);if(task){pending.delete(item.id);item.error?task.reject(Error(item.error.message)):task.resolve(item.result);return;}
    if(item.method==='Runtime.exceptionThrown')errors.push(item.params.exceptionDetails.text);
    if(item.method==='Fetch.requestPaused'){
      const html=tutorHtml({userId:'test-student',hash:'#tutor/78',storage},tutorJs,tutorCss);
      await call('Fetch.fulfillRequest',{requestId:item.params.requestId,responseCode:200,responseHeaders:[{name:'content-type',value:'text/html'}],body:Buffer.from(html).toString('base64')});
    }
    if(item.method==='Runtime.bindingCalled'){
      const message=JSON.parse(item.params.payload);messages.push(message);
      if(message.type==='storage'){if(message.value===null)delete storage[message.key];else storage[message.key]=message.value;}
      if(message.type==='fetch'){
        let value={},status=200;
        if(message.path==='/api/tutor-sessions/78')value=snapshot;
        else if(message.path==='/api/tutor-sessions/79')value={...snapshot,id:79,submission_id:147,input_kind:'text',problem_visuals:[],events:[],state:{solved:false},alternative_practice:false};
        else if(message.path==='/api/tutor-sessions/78/learning-availability')value={available:true,reason:'같은 유형의 문제',bank_recommendations:{items:[{question_id:'similar-001',question_text:'비슷한 문제',type_code:'test',type_name:'연습',selection_reason:'같은 유형'}]}};
        else if(message.path==='/api/tutor-sessions/78/bank-recommendations/similar-001/open')value={session_id:79,submission_id:147};
        else if(message.path.startsWith('/api/me/preferences'))value={teacher_name:'딛고'};
        else if(message.path.includes('learning-records'))value={sessions:[snapshot],paths:[],next_session_id:null,next_path_id:null};
        else if(message.path==='/api/submissions'||message.path.startsWith('/api/submissions?'))value=[];
        else if(message.path.includes('learning-path')){value={detail:'No path'};status=404;}
        else if(message.path==='/api/tutor-types')value=[];
        else if(message.path==='/api/submissions/146')value=reviewSubmission;
        else if(message.path==='/api/submissions/146/input/history')value=[{origin:'ocr',content_text:snapshot.target_text}];
        else if(message.path==='/api/submissions/146/tutor-targets')value={submission_id:146,input_version_number:reviewSubmission.latest_input.version_number,status:'single_equation',normalized_text:reviewSubmission.latest_input.content_text,choices:[],message:''};
        else if(message.path==='/api/submissions/146/confirm'){
          const body=JSON.parse(message.body);assert.equal(body.expected_version_number,1);
          reviewSubmission={...reviewSubmission,review_status:'confirmed',latest_input:{content_text:body.content_text,version_number:2,confirmed_at:'2026-12-14T00:00:00Z'}};value=reviewSubmission;
        }else if(message.path==='/api/submissions/146/tutor-sessions'){
          const body=JSON.parse(message.body);assert.equal(body.expected_input_version_number,2);snapshot.input_version_number=2;value=snapshot;
          await new Promise(resolve=>{releaseTutorStart=resolve;});
        }
        const photo=message.path.startsWith('/api/submissions/146/photo')||message.path==='/api/tutor-sessions/78/visuals/source',bytes=photo?Buffer.from(png,'base64'):Buffer.from(JSON.stringify(value));
        await reply({type:'response-start',id:message.id,status,headers:{'content-type':photo?'image/png':'application/json'}});
        await reply({type:'response-chunk',id:message.id,data:bytes.toString('base64')});await reply({type:'response-end',id:message.id});
      }
      if(message.type==='pick')await reply({type:'rpc-result',id:message.id,value:{name:'problem.png',mime:'image/png',data:png}});
      if(message.type==='microphone')await reply({type:'rpc-result',id:message.id,value:true});
      if(message.type==='ui-error')errors.push(message.message);
    }
  };
  await call('Runtime.enable');await call('Page.enable');await call('Runtime.addBinding',{name:'__nativePost'});
  await call('Page.addScriptToEvaluateOnNewDocument',{source:'window.ReactNativeWebView={postMessage:window.__nativePost};'});
  await call('Fetch.enable',{patterns:[{urlPattern:'https://didgo.tutor.local/*',resourceType:'Document'}]});
  await call('Emulation.setDeviceMetricsOverride',{width:1280,height:760,deviceScaleFactor:1,mobile:true});
  await call('Page.navigate',{url:'https://didgo.tutor.local/'});
  for(let i=0;i<100;i++){if(await evaluate('!!document.querySelector("canvas")'))break;await wait(100);}
  assert.equal(await evaluate('!!document.querySelector("canvas")'),true,'handwriting canvas');
  for(const width of [1280,600,360]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:760,deviceScaleFactor:1,mobile:true});await wait(100);
    assert.equal(await evaluate(`(()=>{const actions=document.querySelector('.q-primary-actions'),buttons=[...actions.querySelectorAll('button.q-button')],rects=buttons.map(button=>button.getBoundingClientRect());return rects.length===3&&rects.every(rect=>Math.abs(rect.width-rects[0].width)<2&&Math.abs(rect.height-rects[0].height)<2&&Math.abs(rect.top-rects[0].top)<2);})()`),true,`equal action buttons share one row at ${width}px`);
  }
  await call('Emulation.setDeviceMetricsOverride',{width:1280,height:760,deviceScaleFactor:1,mobile:true});await wait(100);
  const solveButtonStyle=await evaluate(`(()=>{const style=getComputedStyle(document.querySelector('.q-primary-actions>.is-navy'));return Object.fromEntries(['backgroundColor','color','borderColor','borderRadius','fontSize','lineHeight','fontWeight','padding','minHeight'].map(key=>[key,style[key]]));})()`);
  assert.equal(await evaluate(`(()=>{const image=document.querySelector('.q-problem-card .tutor-source-photo');return image.getBoundingClientRect().width>=image.parentElement.getBoundingClientRect().width-2&&getComputedStyle(image).maxHeight==='none';})()`),true,'source photo fills the problem card without a height cap');
  await evaluate(`document.querySelector('.tutor-voice-question button.q-button').click()`);
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.tutor-voice-stop')`))break;await wait(80);}
  await wait(500);
  assert.equal(await evaluate(`!!document.querySelector('.tutor-voice-stop')`),true,'fake microphone remains recording until explicitly cancelled');
  await evaluate(`document.querySelector('.tutor-voice-question .q-text-button').click()`);await wait(100);
  assert.equal(messages.some(message=>message.type==='fetch'&&message.path.includes('voice-question')),false,'cancelling recording never uploads audio');
  assert.equal(await evaluate(`(()=>{const end=document.querySelector('.q-session-end'),answer=document.querySelector('.q-session-actions .q-answer');const a=end.getBoundingClientRect(),b=answer.getBoundingClientRect();return a.right<=b.left&&Math.abs((a.top+a.bottom-b.top-b.bottom)/2)<2&&getComputedStyle(end).backgroundColor.startsWith('rgba');})()`),true,'soft red end button sits directly left of the answer');
  assert.equal(await evaluate(`document.querySelector('.q-work-response')===null`),true,'no empty hint placeholder');
  assert.equal(await evaluate(`(()=>{const modes=document.querySelector('.q-notebook-modes').getBoundingClientRect(),tools=document.querySelector('.handwriting-toolbar').getBoundingClientRect();return tools.top-modes.bottom<32;})()`),true,'toolbar sits under the mode tabs without reserved hint space');
  assert.equal(await evaluate(`(()=>{const tools=document.querySelector('.handwriting-toolbar'),fold=tools.querySelector('[aria-label="필기 접기"]'),expand=tools.querySelector('[aria-label="필기판 확대"]'),page=tools.querySelector('.handwriting-page-label'),menu=tools.querySelector('[aria-label="페이지 관리"]');const bounds=[fold,expand,page,menu].map(node=>node.getBoundingClientRect());return bounds.every((rect,index)=>index===0||rect.left>=bounds[index-1].right)&&Math.abs(fold.getBoundingClientRect().top-tools.querySelector('[aria-label="펜"]').getBoundingClientRect().top)<4;})()`),true,'fold, expand and page menu share the tablet toolbar row');
  snapshot.events=[{id:50,request_id:'hint-layout',intent:'hint',steps:[],student_text:'',created_at:'2026-12-14T00:00:00Z',
    response:{action:'first_hint',message:'주어진 각의 관계를 먼저 확인해 보세요.',verification:{action:'unsupported',judgement:'undetermined',steps:[]},guidance:{kind:'hint',next_hint_intent:'more_help'}}}];
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.q-work-response .q-hint')`))break;await wait(80);}
  assert.equal(await evaluate(`(()=>{const hint=document.querySelector('.q-work-response .q-hint');if(!hint)return false;const a=document.querySelector('.q-notebook-modes').getBoundingClientRect(),b=hint.getBoundingClientRect(),c=document.querySelector('.handwriting-toolbar').getBoundingClientRect();return a.bottom<=b.top&&b.bottom<=c.top&&document.querySelectorAll('.q-hint').length===1;})()`),true,'hint opens between input mode tabs and handwriting tools');
  const layoutShot=await call('Page.captureScreenshot',{format:'png'});writeFileSync(resolve(folder,'approved-hint-layout.png'),Buffer.from(layoutShot.data,'base64'));
  snapshot.events=[];
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('canvas')&&!document.querySelector('.q-work-response')`))break;await wait(80);}
  await evaluate(`document.querySelector('button[title="필기판을 화면 가득 열기"]')?.click()`);
  assert.equal(await evaluate('!!document.querySelector(".didgo-pad-expanded")'),true,'in-app notebook expansion');
  await evaluate('document.exitFullscreen()');
  assert.equal(await evaluate(`new Promise((ok,fail)=>{const img=new Image();img.onload=()=>ok(img.naturalWidth===1&&img.src.startsWith('blob:'));img.onerror=()=>fail(Error('Protected image failed'));img.src='/api/submissions/146/photo';})`),true,'protected diagram loads through native bridge');
  assert.equal(await evaluate(`new Promise((ok,fail)=>{const input=document.createElement('input');input.type='file';input.onchange=async()=>{try{const file=input.files[0];ok(file.name==='problem.png'&&file.type==='image/png'&&(await file.arrayBuffer()).byteLength>10);}catch(e){fail(e);}};document.body.appendChild(input);input.click();})`),true,'native camera/gallery return real browser File');
  assert.equal(await evaluate('document.body.innerText.includes("\\\\begin")'),false,'no raw LaTeX list');
  const pad=await evaluate(`(()=>{const c=document.querySelector('canvas');c.parentElement.scrollIntoView({block:'center'});const r=c.parentElement.getBoundingClientRect();return {x:r.left+60,y:Math.max(0,r.top)+60};})()`);
  await call('Input.dispatchMouseEvent',{type:'mousePressed',x:pad.x,y:pad.y,button:'left',clickCount:1});
  for(let i=1;i<12;i++)await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:pad.x+i*6,y:pad.y+i*3,button:'left',buttons:1});
  await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:pad.x+66,y:pad.y+33,button:'left',clickCount:1});
  await wait(150);
  const notebooks=Object.entries(storage).filter(([key])=>key.endsWith(':notebook'));
  assert.ok(notebooks.some(([,value])=>JSON.parse(value).pages.some(page=>page.strokes.length>0)),'stroke persisted');
  await evaluate(`document.querySelector('button[title^="마지막 작업 되돌리기"]')?.click()`);await wait(100);
  assert.ok(Object.entries(storage).filter(([key])=>key.endsWith(':notebook')).every(([,value])=>JSON.parse(value).pages.every(page=>page.strokes.length===0)),'undo stroke');
  await evaluate(`document.querySelector('button[title^="취소한 작업 다시 실행"]')?.click()`);await wait(100);
  assert.ok(Object.entries(storage).filter(([key])=>key.endsWith(':notebook')).some(([,value])=>JSON.parse(value).pages.some(page=>page.strokes.length>0)),'redo stroke');
  const beforeFold=Object.entries(storage).find(([key])=>key.endsWith(':notebook'))?.[1];
  await evaluate(`document.querySelector('button[aria-label="필기 접기"]').click()`);await wait(80);
  assert.equal(await evaluate(`document.querySelector('.handwriting-viewport').hidden&&!!document.querySelector('button[aria-label="필기 다시 열기"]')`),true,'folded notebook keeps an accessible reopen button');
  await evaluate(`document.querySelector('button[aria-label="필기 다시 열기"]').click()`);await wait(80);
  assert.equal(await evaluate(`!document.querySelector('.handwriting-viewport').hidden`),true,'plus reopens the notebook');
  assert.equal(Object.entries(storage).find(([key])=>key.endsWith(':notebook'))?.[1],beforeFold,'folding never changes stored handwriting');
  await evaluate(`document.querySelector('summary[aria-label="페이지 관리"]').click();[...document.querySelectorAll('.handwriting-page-options button')].find(button=>button.textContent.includes('페이지 추가')).click()`);await wait(80);
  assert.equal(await evaluate(`document.querySelector('.handwriting-page-actions .handwriting-page-label').textContent`),'2페이지','page label tracks new pages in the right toolbar');
  await evaluate(`document.querySelector('summary[aria-label="페이지 관리"]').click();const select=document.querySelector('select[aria-label="필기 페이지 선택"]');select.value='0';select.dispatchEvent(new Event('change',{bubbles:true}));`);await wait(80);
  assert.equal(await evaluate(`document.querySelector('canvas').getAttribute('aria-label')`),'1페이지 손글씨 필기판','page menu restores the original ink page');
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`(()=>{const c=document.querySelector('canvas');if(!c)return false;const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;for(let i=0;i<data.length;i+=4)if(data[i]===23&&data[i+1]===37&&data[i+2]===84)return true;return false;})()`))break;await wait(80);}
  assert.equal(await evaluate(`(()=>{const c=document.querySelector('canvas');const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;for(let i=0;i<data.length;i+=4)if(data[i]===23&&data[i+1]===37&&data[i+2]===84)return true;return false;})()`),true,'ink rendered after reload');
  const features=await evaluate(`({text:document.body.innerText,buttons:[...document.querySelectorAll('button')].map(x=>({label:x.textContent,aria:x.getAttribute('aria-label')})),secure:isSecureContext,voice:!!navigator.mediaDevices?.getUserMedia})`);
  await evaluate(`location.hash='#tutor/new'`);await wait(150);
  await evaluate(`document.getElementById('question-tab-text')?.click()`);await wait(100);
  await evaluate(`[...document.querySelectorAll('button')].find(x=>x.textContent.includes('수식 키보드'))?.click()`);
  for(let i=0;i<100;i++){if(await evaluate('!!document.querySelector("math-field")'))break;await wait(80);}
  assert.equal(await evaluate('!!document.querySelector("math-field")'),true,'offline MathLive keyboard');
  await evaluate('document.querySelector("dialog[open] button[aria-label=닫기]")?.click()');
  assert.equal(await evaluate(`[...document.querySelectorAll('summary')].some(x=>/단원과 유형 직접 선택|풀던 문제 이어서 풀기/.test(x.textContent))`),false,'extra dropdowns are absent');
  await evaluate(`location.hash='#tutor/from-submission/146'`);
  for(let i=0;i<100;i++){if(await evaluate(`!![...document.querySelectorAll('button')].find(x=>x.textContent==='풀이 시작'&&!x.disabled)`))break;await wait(80);}
  assert.equal(await evaluate(`!![...document.querySelectorAll('button')].find(x=>x.textContent==='풀이 시작'&&!x.disabled)`),true,'single start action has the requested short label');
  assert.deepEqual(await evaluate(`(()=>{const style=getComputedStyle(document.querySelector('.review-start'));return Object.fromEntries(['backgroundColor','color','borderColor','borderRadius','fontSize','lineHeight','fontWeight','padding','minHeight'].map(key=>[key,style[key]]));})()`),solveButtonStyle,'OCR start matches the solution-check button style');
  assert.equal(await evaluate(`document.querySelector('[aria-labelledby="review-type-title"]').hidden&&getComputedStyle(document.querySelector('[aria-labelledby="review-type-title"]')).display==='none'`),true,'classification results remain hidden even when type data exists');
  assert.equal(await evaluate(`document.body.innerText.includes('사진 방향을 확인')||document.body.innerText.includes('원본과 비교해서 확인할 부분이 있어요')`),false,'orientation-only warnings are hidden');
  assert.equal(await evaluate(`document.body.innerText.includes('원본과 비교한 뒤 문제 내용 확인을 완료해 주세요.')`),false,'extra confirmation instruction removed');
  assert.equal(await evaluate(`!!document.querySelector('.review-save')`),false,'one confirmation action for tutor entry');
  await evaluate(`[...document.querySelectorAll('button')].find(x=>x.textContent==='풀이 시작').click()`);
  for(let i=0;i<100;i++){if(releaseTutorStart)break;await wait(80);}
  assert.equal(typeof releaseTutorStart,'function','tutor opening is held to inspect the preparation state');
  assert.equal(await evaluate(`document.querySelector('.review-start').disabled&&document.querySelector('.review-start').textContent==='풀이 준비 중…'&&getComputedStyle(document.querySelector('.review-start')).opacity==='0.45'`),true,'preparing button retains the same navy button style with disabled feedback');
  assert.deepEqual(await evaluate(`(()=>{const style=getComputedStyle(document.querySelector('.review-start'));return Object.fromEntries(['backgroundColor','color','borderColor','borderRadius','fontSize','lineHeight','fontWeight','padding','minHeight'].map(key=>[key,style[key]]));})()`),solveButtonStyle,'preparing state keeps the same solution-check styling');
  releaseTutorStart();
  for(let i=0;i<100;i++){if(messages.some(x=>x.type==='fetch'&&x.path==='/api/submissions/146/tutor-sessions'))break;await wait(80);}
  assert.equal(messages.filter(x=>x.type==='fetch'&&x.path==='/api/submissions/146/confirm').length,1,'confirm once before starting');
  assert.equal(messages.filter(x=>x.type==='fetch'&&x.path==='/api/submissions/146/tutor-sessions').length,1,'start from confirmed version');
  for(let i=0;i<60;i++){if(await evaluate(`location.hash==='#tutor/78'`))break;await wait(80);}
  reviewSubmission.ocr_review.review_warnings.push({code:'low_ocr_confidence',message:'수식 일부를 원본과 확인해 주세요.'});
  await evaluate(`location.hash='#tutor/from-submission/146?case=other'`);
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.review-quality-warning')`))break;await wait(80);}
  assert.equal(await evaluate(`document.querySelector('.review-quality-warning').hidden&&getComputedStyle(document.querySelector('.review-quality-warning')).display==='none'&&!document.body.innerText.includes('원본과 비교해서 확인할 부분이 있어요')&&!document.body.innerText.includes('수식 일부를 원본과 확인해 주세요.')`),true,'the full OCR comparison warning panel is hidden without changing stored warnings');
  assert.equal(await evaluate(`document.body.innerText.includes('사진 방향을 확실히 판별하지 못했어요.')`),false,'orientation warning stays hidden in a mixed warning list');
  // Reopening an AI-reviewed geometry solution must show its saved row verdicts.
  for(const key of Object.keys(storage))delete storage[key];
  const geometrySteps=['각 COB=90°','각 COD=a','각 AOB=5a','세 각의 합=180°','90+a+5a=180°','6a=90°','a=15°','각 AOB=75°'].map((text,index)=>({id:'geometry-'+index,text,state:'active'}));
  const aiCompletion={status:'completed',source:'ai_review',verified:false,hints_delivered:1};
  snapshot.state={solved:false,independent_verified:false,visual_tutoring:aiCompletion};
  snapshot.alternative_practice=true;
  snapshot.events=[{id:1,request_id:'geometry-review',intent:'submit',steps:geometrySteps,student_text:'',
    created_at:'2026-12-14T00:00:00Z',state_after:snapshot.state,response:{action:'tutor_complete',reason:'visual_tutoring_complete',
      verification:{action:'unsupported',judgement:'undetermined',completion:'unknown',steps:[]},
      visual_tutoring:aiCompletion,step_feedback:geometrySteps.map(step=>({step_id:step.id,status:'ai_correct',label:'AI 검토: 맞음'})),
      message:'AI 검토를 마쳤어요.'}}];
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-ai-correct').length===8`))break;await wait(80);}
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-ai-correct').length`),8,'all saved AI-reviewed lines are visible');
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-uncertain,.tutor-reviewed-line.is-review').length`),0,'correct AI-reviewed rows do not cascade into yellow warnings');
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line .tutor-review-mark[aria-label="맞음"]').length`),8,'each correct row has an O mark');
  assert.equal(await evaluate(`[...document.querySelectorAll('.tutor-reviewed-line .tutor-review-mark')].every(mark=>mark.textContent.trim()==='O')`),true,'correct marks contain only O');
  assert.equal(await evaluate(`document.querySelector('.tutor-step-review').textContent.includes('AI 검토')`),false,'row review has no AI verdict wording');
  assert.equal(await evaluate(`[...document.querySelectorAll('.tutor-reviewed-line')].every(row=>getComputedStyle(row).borderLeftStyle==='solid'&&row.getBoundingClientRect().height<64)`),true,'compact rows keep solid borders');
  assert.equal(await evaluate(`document.querySelector('h2')?.textContent`),'AI 검토를 마쳤어요','completion heading matches AI review');
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.q-completion .q-learning-actions .q-button')`))break;await wait(80);}
  assert.equal(await evaluate(`(()=>{const completion=document.querySelector('.q-completion'),button=completion.querySelector('.q-learning-actions .q-button'),help=document.querySelector('.q-primary-actions>.is-yellow');return button.textContent==='비슷한 문제 더 풀어보기'&&getComputedStyle(button).backgroundColor===getComputedStyle(help).backgroundColor&&getComputedStyle(button).borderRadius===getComputedStyle(help).borderRadius&&getComputedStyle(completion).color==='rgb(17, 17, 17)'&&getComputedStyle(completion).backgroundColor==='rgb(225, 231, 242)';})()`),true,'completed tutor has a darker notice, black text and the matching yellow practice action');
  assert.equal(await evaluate(`!!document.querySelector('.q-next-learning,.tutor-learning-path')`),false,'next-learning dropdown and separate card are absent');
  assert.equal(await evaluate(`[...document.querySelectorAll('.q-completion h3,.q-completion p')].every(node=>getComputedStyle(node).color==='rgb(17, 17, 17)')`),true,'completion title, hint count and captions use black text');
  await evaluate(`document.querySelector('.q-completion').scrollIntoView({block:'center'})`);await wait(100);
  const completionShot=await call('Page.captureScreenshot',{format:'png'});writeFileSync(resolve(folder,'approved-completion-actions.png'),Buffer.from(completionShot.data,'base64'));
  await evaluate(`document.querySelector('.q-completion .q-learning-actions .q-button').click()`);
  for(let i=0;i<100;i++){if(await evaluate(`location.hash==='#tutor/79'`))break;await wait(80);}
  assert.equal(await evaluate(`location.hash`),'#tutor/79','similar-problem button opens the actual follow-up tutor route');
  const openings=messages.filter(message=>message.type==='fetch'&&message.path==='/api/tutor-sessions/78/bank-recommendations/similar-001/open');
  assert.equal(openings.length,1,'recommendation opens exactly once');assert.deepEqual(JSON.parse(openings[0].body),{start_tutor:true},'follow-up preserves native bank-opening API semantics');
  writeFileSync(resolve(folder,'features.json'),JSON.stringify({features,errors,messages:messages.filter(x=>x.type!=='storage')},null,2));
  assert.equal(features.secure,true);assert.ok(features.text.includes('튜터링 종료'));assert.ok(features.text.includes('음성으로 질문'));
  const shot=await call('Page.captureScreenshot',{format:'png'});writeFileSync(resolve(folder,'tutor.png'),Buffer.from(shot.data,'base64'));
  assert.deepEqual(errors,[]);
  console.log('PASS: shared tutor, handwriting/restore/expansion, native images/files, MathLive, OCR warning filtering, hidden dropdowns, one-click confirmed tutor start; no JavaScript errors.');
  await call('Browser.close');
}
main().catch(error=>{writeFileSync(resolve(folder,'failure.json'),JSON.stringify({message:error.message,errors,messages},null,2));console.error(error);process.exitCode=1;}).finally(async()=>{await cleanupBrowser?.();socket?.close();browser.kill();});
