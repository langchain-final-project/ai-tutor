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
const chrome = process.env.CHROME_PATH || (process.platform === 'darwin'
  ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  : process.platform === 'win32' ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'google-chrome');
const browser=spawn(chrome,['--headless=new','--disable-gpu','--disable-background-networking','--disable-extensions','--no-first-run','--no-default-browser-check','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--remote-debugging-port=0','--user-data-dir='+resolve(folder,'profile'),'about:blank'],{windowsHide:true,stdio:'ignore'});
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));let socket;
const errors=[],messages=[],storage={};let cleanupBrowser;
let releaseTutorStart, refreshBarrier;
let sessionStatus=200;
let recommendationReady=true;
const volumeLines=[
  'r=12. h=24', '원기둥의 부피 = \\pi \\cdot r^2 \\cdot h', '= \\pi \\cdot (12)^2 \\cdot 24',
  'r=12', '구의 부피 = \\pi \\cdot \\frac{4}{3} \\cdot r^3',
  '= \\frac{4}{3} \\cdot (12)^3 \\cdot \\pi', '이 두 값으로 답을 어떻게 구하지?',
];
const angleLines=[
  '\\overline{AD} \\perp \\overline{BC}', '\\angle ADB=\\angle ADC=90^\\circ',
  '\\angle BAD=x^{\\circ}, \\angle CAD=y^{\\circ}', '\\triangle ABD \\sim \\triangle CBA',
  '\\sin x=\\frac{3}{5}', '\\sin y=\\frac{4}{5}', '\\therefore \\sin x-\\sin y=-\\frac{1}{5}',
];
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
        if(message.path==='/api/tutor-sessions/78'){
          if(refreshBarrier)await refreshBarrier;
          status=sessionStatus;
          value=status===200?snapshot:{detail:'Unavailable'};
        }
        else if(message.path==='/api/tutor-sessions/79')value={...snapshot,id:79,submission_id:147,input_kind:'text',problem_visuals:[],events:[],state:{solved:false},alternative_practice:false};
        else if(['/api/tutor-sessions/80','/api/tutor-sessions/81'].includes(message.path)){
          const angle=message.path.endsWith('/81'), lines=angle?angleLines:volumeLines;
          const problem=angle
            ? '\\angle BAC=90\\degree인 직각삼각형 ABC에서 \\overline{AB}=6, \\overline{AC}=8이고 \\overline{AD}\\perp\\overline{BC}입니다.\n\\angle BAD=x^\\circ, \\angle CAD=y^\\circ일 때, \\sin x-\\sin y의 값은?'
            : '물이 가득 찬 원기둥 모양의 그릇에 반지름이 12 cm인 쇠공을 넣었다가 꺼냈습니다. 남은 물의 높이를 구하세요.';
          value={...snapshot,id:angle?81:80,submission_id:angle?149:148,source_text:problem,target_text:problem,input_kind:'text',problem_visuals:[],events:[],
            state:{solved:false,last_steps:lines.map((text,index)=>({id:'example-'+index,text,state:'active',source:'keyboard'}))},alternative_practice:false};
        }
        // Leave the last fixture pending to inspect the disabled fields before closing the browser.
        else if(['/api/tutor-sessions/79/turns','/api/tutor-sessions/80/turns'].includes(message.path))return;
        else if(message.path==='/api/tutor-sessions/78/learning-availability')value=recommendationReady
          ? {available:true,reason:'같은 유형의 문제',bank_recommendations:{items:[{question_id:'similar-001',question_text:'비슷한 문제',type_code:'test',type_name:'연습',selection_reason:'같은 유형'}]}}
          : {available:false,reason:'추천 문제 준비 중'};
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
  const refreshButton=`document.querySelector('.q-return-links button.q-session-refresh[aria-label="새로고침"]')`;
  const checkRefreshReads=(start,expectPath)=>{
    const reads=messages.slice(start).filter(m=>m.type==='fetch');
    const paths=reads.map(m=>m.path);
    assert.ok(reads.every(m=>m.method==='GET'&&/^\/api\/tutor-sessions\/78(?:\/learning-(?:path(?:\?include_availability=true)?|availability))?$/.test(m.path)),
      'refresh reads only saved session and learning data, without OCR, new turns or opening a problem');
    assert.ok(paths.includes('/api/tutor-sessions/78'));
    assert.equal(new Set(paths).size,paths.length,'one request per resource even on a double tap');
    if(expectPath)assert.equal(paths.length,3,'a missing path must also recheck availability');
  };
  for(const width of [1280,600,360]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:760,deviceScaleFactor:1,mobile:true});await wait(100);
    assert.equal(await evaluate(`(()=>{
      const buttons=[...document.querySelectorAll('.q-session-nav :is(a, button)')];
      return !!${refreshButton} && buttons.length===3 && buttons.every(button=>{
        const box=button.getBoundingClientRect();
        return box.width>=44 && box.height>=44 && box.left>=0 && box.right<=innerWidth;
      });
    })()`),true,`navigation and refresh controls fit at ${width}px`);
    assert.equal(await evaluate(`(()=>{
      const modes=[...document.querySelectorAll('.q-notebook-modes button')];
      const tools=[...document.querySelectorAll('.handwriting-toolbar .handwriting-tool,.handwriting-page-menu summary')];
      const summary=document.querySelector('.q-origin > summary');
      const controls=[...modes,...tools,summary];
      return modes.length===3 && modes.every(button=>button.querySelector('.student-icon')) &&
        modes.filter(button=>button.getAttribute('aria-pressed')==='true').length===1 &&
        tools.length>=6 && tools.every(tool=>tool.hasAttribute('aria-label')) &&
        controls.every(control=>{
          const box=control.getBoundingClientRect();
          const card=control.closest('.q-card').getBoundingClientRect();
          return box.width>=44 && box.height>=44 && box.left>=card.left-1 && box.right<=card.right+1;
        });
    })()`),true,`input modes, handwriting controls and disclosure fit the card at ${width}px`);
    if(width!==600){
      const header=await call('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width,height:width===360?148:178,scale:1}});
      writeFileSync(resolve(folder,`tutor-header-${width}.png`),Buffer.from(header.data,'base64'));
    }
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
  // A resizable question can retain a pixel width after dragging or rotating the tablet.
  // Exercise the real pending form, including the progress card and all three actions.
  snapshot.pending_request={request_id:'check-layout',intent:'submit',status:'running'};
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.q-work-form .operation-progress')`))break;await wait(60);}
  await evaluate(`(()=>{
    const field=document.querySelector('.q-work-form textarea.q-input');
    field.closest('details').open=true;
    field.style.cssText='width:665px;height:48px';
  })()`);
  for(const width of [1200,900,768,360,1280]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:760,deviceScaleFactor:1,mobile:true});
    await wait(80);
    const bounds=await evaluate(`(()=>{
      const form=document.querySelector('.q-work-form'),card=form.closest('.q-work-card');
      const style=getComputedStyle(card),box=card.getBoundingClientRect();
      const right=box.right-parseFloat(style.paddingRight)-parseFloat(style.borderRightWidth);
      const controls=[form.querySelector('.operation-progress'),form.querySelector('.q-primary-actions'),
        ...form.querySelectorAll('.q-primary-actions button.q-button'),form.querySelector('textarea.q-input')];
      return {right,edges:controls.map(el=>el.getBoundingClientRect().right),
        resize:getComputedStyle(controls.at(-1)).resize};
    })()`);
    assert.equal(bounds.edges.length,6);
    assert.ok(bounds.edges.every(edge=>edge>0&&edge<=bounds.right+1),
      `work controls overflow at ${width}px: ${JSON.stringify(bounds)}`);
    assert.ok(['vertical','none'].includes(bounds.resize));
  }
  snapshot.pending_request=null;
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
  // A manual refresh must preserve the live draft, even while the server is slow.
  const questionField=`document.querySelector('textarea[aria-label="궁금한 점과 내 생각"]')`;
  await evaluate(`(()=>{
    const field=${questionField};
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(field,'왜 양쪽을 나눠요?');
    field.dispatchEvent(new Event('input',{bubbles:true}));
  })()`);
  const beforeRefresh=messages.length;
  let releaseRefresh;
  refreshBarrier=new Promise(resolve=>{releaseRefresh=resolve;});
  await evaluate(`(()=>{const button=${refreshButton};button.click();button.click();})()`);
  for(let i=0;i<50&&!await evaluate(`${refreshButton}?.disabled`);i++)await wait(40);
  assert.equal(await evaluate(`${refreshButton}?.disabled`),true,'refresh is disabled during its pending request');
  releaseRefresh();refreshBarrier=null;
  for(let i=0;i<100;i++){
    if(await evaluate(`${refreshButton}?.disabled===false&&!document.querySelector('.q-learning-actions[aria-busy="true"]')`))break;
    await wait(50);
  }
  assert.equal(await evaluate(`${refreshButton}?.disabled`),false,'refresh is usable again');
  checkRefreshReads(beforeRefresh,false);
  assert.equal(await evaluate(`${questionField}.value`),'왜 양쪽을 나눠요?','refresh preserves the question draft');
  assert.equal(Object.entries(storage).find(([key])=>key.endsWith(':notebook'))?.[1],beforeFold,'refresh preserves unsent handwriting');
  const beforeFailure=messages.length;
  sessionStatus=530;
  await evaluate(`${refreshButton}.click()`);
  for(let i=0;i<80&&!await evaluate(`!!document.querySelector('.q-error button')`);i++)await wait(50);
  checkRefreshReads(beforeFailure,false);
  assert.equal(await evaluate(`${questionField}.value`),'왜 양쪽을 나눠요?','a failed refresh keeps the draft');
  const beforeRetry=messages.length;
  sessionStatus=200;
  await evaluate(`document.querySelector('.q-error button').click()`);
  for(let i=0;i<80&&await evaluate(`!!document.querySelector('.q-error')||${refreshButton}.disabled`);i++)await wait(50);
  assert.equal(await evaluate(`!!document.querySelector('.q-error')`),false,'a read-only retry clears the connection error');
  checkRefreshReads(beforeRetry,false);
  assert.equal(Object.entries(storage).find(([key])=>key.endsWith(':notebook'))?.[1],beforeFold,'a read-only retry keeps the notebook');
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
  await evaluate("document.querySelector('.q-session-back').click()");await wait(80);
  assert.equal(await evaluate("location.hash"),'#tutor/78','a native destination leaves the current workspace mounted');
  assert.ok(messages.some(m=>m.type==='navigation'&&m.href.endsWith('#home')));
  await evaluate("window.__DIDGO_TUTOR_STORAGE.setItem('didgo:tutor:test-student:new:entry',JSON.stringify({mode:'text',question:'prior draft'}));document.querySelector('.q-session-new').click()");
  await wait(180);
  assert.equal(await evaluate("document.getElementById('question-entry').value"),'','explicit new question starts blank');
  await evaluate("[...document.querySelectorAll('.q-notice button')].find(b=>b.textContent==='이전 문제 이어서 작성').click()");await wait(100);
  assert.equal(await evaluate("document.getElementById('question-entry').value"),'prior draft','previous entry is recoverable');
  assert.equal(await evaluate(`!!${refreshButton}`),false,'a new unsaved question has no session to refresh');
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
  recommendationReady=false;
  snapshot.events=[{id:1,request_id:'geometry-review',intent:'submit',steps:geometrySteps,student_text:'',
    created_at:'2026-12-14T00:00:00Z',state_after:snapshot.state,response:{action:'tutor_complete',reason:'visual_tutoring_complete',
      verification:{action:'unsupported',judgement:'undetermined',completion:'unknown',steps:[]},
      visual_tutoring:aiCompletion,step_feedback:geometrySteps.map(step=>({step_id:step.id,status:'ai_correct',label:'AI 검토: 맞음'})),
      message:'AI 검토를 마쳤어요.'}}];
  await call('Page.reload');
  for(let i=0;i<100;i++){if(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-ai-correct').length===8`))break;await wait(80);}
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-ai-correct').length`),8,'all saved AI-reviewed lines are visible');
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line.is-uncertain,.tutor-reviewed-line.is-review').length`),0,'correct AI-reviewed rows do not cascade into yellow warnings');
  assert.equal(await evaluate(`document.querySelectorAll('.tutor-reviewed-line .tutor-review-mark[aria-label="검토 완료"]').length`),8,'each AI row has a review mark');
  assert.equal(await evaluate(`[...document.querySelectorAll('.tutor-reviewed-line .tutor-review-mark')].every(mark=>mark.textContent.trim()==='✓')`),true,'AI opinions do not use verified O marks');
  assert.equal(await evaluate(`[...document.querySelectorAll('.tutor-reviewed-line')].some(row=>row.textContent.includes('AI 검토'))`),false,'row review has no AI verdict wording');
  assert.equal(await evaluate(`[...document.querySelectorAll('.tutor-reviewed-line')].every(row=>getComputedStyle(row).borderLeftStyle==='solid'&&row.getBoundingClientRect().height<64)`),true,'compact rows keep solid borders');
  assert.equal(await evaluate(`document.querySelector('h2')?.textContent`),'풀이를 검토했어요.','completion heading matches review');
  assert.equal(await evaluate(`document.querySelector('.q-completion h3')?.textContent`),'다음 학습','completion card focuses on the next action');
  assert.equal(await evaluate(`document.querySelector('.q-completion .q-result-badge')?.textContent`),'힌트 1회','assistance stays visible');
  assert.equal(await evaluate(`document.querySelector('.q-eyebrow')?.textContent.includes('풀이 검토 완료')`),true);
  assert.equal(await evaluate(`document.body.innerText.split('AI 검토 결과').length - 1`),1,'one source label, no repeated verdict');
  assert.equal(await evaluate(`/정답이에요|독립 성공|풀이가 맞는 것으로 보여요|마이크로 질문하면/.test(document.body.innerText)`),false);
  // Recommendations can change independently of the saved session revision.
  const waitingForPath=`document.querySelector('.q-completion .q-learning-actions')?.textContent.includes('추천 문제 준비 중')`;
  for(let i=0;i<100&&!await evaluate(waitingForPath);i++)await wait(50);
  assert.equal(await evaluate(waitingForPath),true,'initially there is no recommended question');
  recommendationReady=true;
  const beforePathRefresh=messages.length;
  await evaluate(`${refreshButton}.click()`);
  for(let i=0;i<100;i++){if(await evaluate(`!!document.querySelector('.q-completion .q-learning-actions .q-button')`))break;await wait(80);}
  checkRefreshReads(beforePathRefresh,true);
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
  await evaluate("document.querySelectorAll('.q-notebook-modes button')[1].click()");await wait(80);
  await evaluate("(()=>{const input=document.querySelector('.q-entry-field input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'x=4');input.dispatchEvent(new Event('input',{bubbles:true}));})()");
  await wait(80);
  await evaluate("document.querySelector('.q-primary-actions button.is-yellow').click()");await wait(150);
  const typedHint=messages.filter(m=>m.type==='fetch'&&m.path==='/api/tutor-sessions/79/turns');
  assert.equal(typedHint.length,1);
  assert.deepEqual(JSON.parse(typedHint[0].body).steps.map(row=>row.text),['x=4'],'the current line is included exactly once in a hint');
  const beforeMath=messages.length;
  await evaluate("location.hash='#tutor/81'");
  for(let i=0;i<100&&!await evaluate("!!document.querySelector('.q-line-field .overline')");i++)await wait(50);
  await evaluate("[...document.querySelectorAll('.q-notebook-modes button')].find(b=>b.textContent==='직접 입력').click()");
  await wait(100);
  const geometry=await evaluate("[...document.querySelectorAll('.q-line-field .katex-html')].map(el=>el.textContent).join('')");
  for(const symbol of ['⊥','∠','90°','△','∼','∴'])assert.ok(geometry.includes(symbol),symbol);
  assert.doesNotMatch(geometry,/[\\{}^]/);
  assert.deepEqual(await evaluate("[...document.querySelectorAll('.q-line-field input')].map(el=>el.value)"),angleLines);
  await evaluate("document.querySelector('.q-solve-grid').scrollIntoView({behavior:'instant',block:'start'})");
  const geometryShot=await call('Page.captureScreenshot',{format:'png'});
  writeFileSync(resolve(folder,'math-geometry.png'),Buffer.from(geometryShot.data,'base64'));
  await evaluate("location.hash='#tutor/80'");
  const fields="document.querySelectorAll('.q-line-field input')";
  for(let i=0;i<100&&!await evaluate(`${fields}[0]?.value==='r=12. h=24'`);i++)await wait(50);
  assert.deepEqual(await evaluate(`[...${fields}].map(input=>input.value)`),volumeLines);
  await evaluate(`[...document.querySelectorAll('.q-notebook-modes button')].find(b=>b.textContent==='직접 입력').click()`);
  await wait(100);
  const checkVolume=async()=>{
    assert.equal(await evaluate("document.querySelectorAll('.q-line-field .q-math-preview .mfrac').length"),2);
    assert.equal(await evaluate("document.querySelectorAll('.q-line-field .q-math-preview').length"),6,'plain prose has no duplicate preview');
    assert.equal(await evaluate(`[...${fields}].slice(0,6).every(el=>getComputedStyle(el).clipPath!=='none')`),true,'raw math hidden');
    assert.equal(await evaluate(`[...document.querySelectorAll('.q-line-field .q-math-preview')].every(el=>el.offsetHeight>0 && !el.querySelector('.readable-math-fallback'))`),true);
  };
  await checkVolume();
  const fifth=`${fields}[4]`;
  await evaluate(`${fifth}.closest('label').scrollIntoView({block:'center',behavior:'instant'})`);
  const point=await evaluate(`(()=>{const r=${fifth}.closest('label').querySelector('.mfrac').getBoundingClientRect();
    return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
  await call('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]});
  await call('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await wait(350);
  const editState=await evaluate(`(()=>{const e=${fifth};return {focused:document.activeElement===e,
    disabled:e.disabled,clip:getComputedStyle(e).clipPath,active:document.activeElement.tagName}})()`);
  assert.deepEqual(editState,{focused:true,disabled:false,clip:'none',active:'INPUT'},'tap fraction to edit source');
  const revised=volumeLines[4].replace('r^3','(12)^3');
  await evaluate(`(()=>{const field=${fifth};
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,${JSON.stringify(revised)});
    field.dispatchEvent(new Event('input',{bubbles:true}));
  })()`);
  assert.equal(await evaluate(`${fifth}.closest('label').querySelector('annotation').textContent.includes('(12)^3')`),true,'live preview');
  await evaluate(`${fifth}.blur()`);
  await checkVolume();
  for(const width of [360,1280]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:860,deviceScaleFactor:1,mobile:true});
    await wait(100);
    // The minus button deliberately extends its invisible hit area by 8px.
    // Measure visible controls and the viewport, independently of that pseudo-element.
    const overflow=await evaluate(`[...document.querySelectorAll('.q-line-field')].flatMap(field=>{
      const row=field.closest('.q-work-line').getBoundingClientRect();
      return [...field.querySelectorAll('.q-math-preview, input')].map(el=>el.getBoundingClientRect())
        .filter(rect=>rect.left<Math.max(0,row.left)-1||rect.right>Math.min(innerWidth,row.right)+1)
        .map(rect=>[rect.left,rect.right,row.left,row.right,innerWidth]);
    })`);
    assert.deepEqual(overflow,[],'math stays within '+width);
    assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth+1'),true,'no page overflow');
  }
  assert.ok(messages.slice(beforeMath).every(m=>m.type!=='fetch'||m.method==='GET'),'rendering and editing are local');
  await evaluate("document.querySelector('.q-primary-actions button').click()");
  const submissions=()=>messages.filter(m=>m.type==='fetch'&&m.path==='/api/tutor-sessions/80/turns');
  for(let i=0;i<60&&!submissions().length;i++)await wait(50);
  assert.equal(submissions().length,1);
  assert.deepEqual(JSON.parse(submissions()[0].body).steps.map(step=>step.text),volumeLines.map((text,i)=>i===4?revised:text),'submit LaTeX, never HTML');
  await checkVolume();
  assert.equal(await evaluate(`${fifth}.disabled`),true);
  await evaluate("document.querySelector('.q-notebook-modes').scrollIntoView({block:'start'})");
  await wait(300);
  const mathShot=await call('Page.captureScreenshot',{format:'png'});
  writeFileSync(resolve(folder,'math-lines.png'),Buffer.from(mathShot.data,'base64'));
  assert.deepEqual(errors,[]);
  console.log('PASS: geometry symbols, fraction editing and submission, read-only refresh, recovery, recommendations, shared tutor, handwriting/restore/expansion, native images/files, MathLive, OCR warning filtering, hidden dropdowns, one-click confirmed tutor start; no JavaScript errors.');
  await call('Browser.close');
}
main().catch(error=>{writeFileSync(resolve(folder,'failure.json'),JSON.stringify({message:error.message,errors,messages},null,2));console.error(error);process.exitCode=1;}).finally(async()=>{await cleanupBrowser?.();socket?.close();browser.kill();});
