import {readPending} from '../../frontend/src/work-draft.ts';
// This UI is bundled in the APK. Network access and credentials stay native.
export function installBridge(config) {
  const post = message => window.ReactNativeWebView.postMessage(JSON.stringify(message));
  const pending = new Map(); let sequence = 0;
  const next = () => `w_${++sequence}`;
  const encode = bytes => { let text = ''; for (let i=0;i<bytes.length;i+=8192) text+=String.fromCharCode(...bytes.subarray(i,i+8192)); return btoa(text); };
  const decode = text => Uint8Array.from(atob(text), ch=>ch.charCodeAt(0));
  window.didgoTutorReceive = message => {
    const task = pending.get(message.id); if (!task) return;
    if (message.type==='response-start') {
      const stream = new ReadableStream({start(controller){task.controller=controller;},cancel(){post({type:'abort',id:message.id});task.cleanup();}});
      task.resolve(new Response([204,205,304].includes(message.status)?null:stream,{status:message.status,headers:message.headers}));
    } else if (message.type==='response-chunk') task.controller?.enqueue(decode(message.data));
    else if (message.type==='response-end') {task.controller?.close();task.cleanup();}
    else if (message.type==='response-error') {
      const error=message.aborted?new DOMException('Aborted','AbortError'):new TypeError(message.message);
      task.reject(error);task.controller?.error(error);task.cleanup();
    } else if (message.type==='rpc-result') {message.error?task.reject(new Error(message.error)):task.resolve(message.value);task.cleanup();}
  };
  function task(id,signal) {
    let resolve,reject; const result=new Promise((ok,fail)=>{resolve=ok;reject=fail;});
    const cleanup=()=>{signal?.removeEventListener('abort',abort);pending.delete(id);};
    const item={resolve,reject,cleanup};
    const abort=()=>{const error=new DOMException('Aborted','AbortError');reject(error);item.controller?.error(error);post({type:'abort',id});cleanup();};
    pending.set(id,item);signal?.addEventListener('abort',abort,{once:true});
    return {result,abort};
  }
  function rpc(type,values={}) {const id=next();const call=task(id);post({type,id,...values});return call.result;}
  window.fetch=async (input,init={})=>{
    const path=new URL(typeof input==='string'?input:input.url,location.href);
    if(path.origin!==location.origin||!path.pathname.startsWith('/api/'))throw new TypeError('허용되지 않은 서버 주소예요.');
    const signal=init.signal??(input instanceof Request?input.signal:undefined);
    if(signal?.aborted)throw new DOMException('Aborted','AbortError');
    const body=init.body;let parts;
    if(body instanceof FormData){
      parts=[];
      for(const [field,value] of body.entries()) {
        if(typeof value==='string')parts.push({field,text:value});
        else {if(value.size>30*1024*1024)throw new Error('파일은 30MB 이하로 선택해 주세요.');parts.push({field,name:value.name||'upload',mime:value.type||'image/jpeg',data:encode(new Uint8Array(await value.arrayBuffer()))});}
      }
    }
    if(signal?.aborted)throw new DOMException('Aborted','AbortError');
    const id=next(),call=task(id,signal);
    const headers=Object.fromEntries(new Headers(init.headers??(input instanceof Request?input.headers:undefined)));
    post({type:'fetch',id,path:path.pathname+path.search,method:(init.method??(input instanceof Request?input.method:'GET')).toUpperCase(),headers,
      ...(parts?{parts}:body!=null?{body:String(body)}:{})});
    return call.result;
  };
  // Protect image requests too. Blob URLs also keep notebook canvases readable.
  const imageSrc=Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');
  const imageVersions=new WeakMap();const imageBlobs=new WeakMap();
  function image(element,value){
    const url=new URL(String(value),location.href);
    if(url.origin!==location.origin||!url.pathname.startsWith('/api/')){imageSrc.set.call(element,value);return;}
    const version={};imageVersions.set(element,version);
    fetch(url.href).then(response=>{if(!response.ok)throw new Error('사진을 불러오지 못했어요.');return response.blob();}).then(blob=>{
      if(imageVersions.get(element)!==version)return;
      const old=imageBlobs.get(element);if(old)URL.revokeObjectURL(old);
      const src=URL.createObjectURL(blob);imageBlobs.set(element,src);imageSrc.set.call(element,src);
    }).catch(()=>{if(imageVersions.get(element)===version)element.dispatchEvent(new Event('error'));});
  }
  Object.defineProperty(HTMLImageElement.prototype,'src',{get:imageSrc.get,set(value){image(this,value);},configurable:true});
  const setAttribute=Element.prototype.setAttribute;
  Element.prototype.setAttribute=function(name,value){if(this instanceof HTMLImageElement&&name.toLowerCase()==='src')image(this,value);else setAttribute.call(this,name,value);};
  // A chooser stays in this Android activity, avoiding Samsung camera process loss.
  let choosing=false;
  async function choose(input){
    if(choosing)return;choosing=true;
    try{
      const value=await rpc('pick',{camera:input.hasAttribute('capture')});
      if(!value){input.dispatchEvent(new Event('cancel',{bubbles:true}));return;}
      const file=new File([decode(value.data)],value.name,{type:value.mime});
      const files=new DataTransfer();files.items.add(file);input.files=files.files;
      input.dispatchEvent(new Event('change',{bubbles:true}));
    }catch(error){window.alert(error.message);}finally{choosing=false;}
  }
  const click=HTMLInputElement.prototype.click;
  HTMLInputElement.prototype.click=function(){if(this.type==='file')void choose(this);else click.call(this);};
  document.addEventListener('click',event=>{const input=event.target;if(input instanceof HTMLInputElement&&input.type==='file'){event.preventDefault();void choose(input);}},true);
  if(navigator.mediaDevices?.getUserMedia){
    const acquire=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia=async constraints=>{
      if(constraints.video||!constraints.audio)throw new DOMException('Audio only','NotAllowedError');
      if(!await rpc('microphone'))throw new DOMException('마이크 권한을 허용해 주세요.','NotAllowedError');
      return acquire(constraints);
    };
  }
  const values={...config.storage};
  const storage={getItem:key=>values[key]??null,setItem:(key,value)=>{values[key]=String(value);post({type:'storage',key,value:String(value)});},removeItem:key=>{delete values[key];post({type:'storage',key,value:null});}};
  window.__DIDGO_TUTOR_STORAGE=storage;
  window.didgoTutorImport=entries=>{for(const [key,value]of Object.entries(entries))if(storage.getItem(key)===null)storage.setItem(key,value);};
  window.didgoTutorNavigate=hash=>{location.hash=hash;};
  window.didgoTutorFresh=origin=>{
    const id=/^#tutor\/(\d+)/.exec(location.hash)?.[1]??'new',prefix=`didgo:tutor:${config.userId}:${id}`;
    if(readPending(prefix)){alert('이전 요청의 저장 상태를 먼저 확인해 주세요.');return;}
    let entry;
    try{entry=JSON.parse(storage.getItem(prefix+':entry')??'null');}catch{/* Invalid data must not trap a student in this view. */}
    if((id!=='new'||entry?.question?.trim?.()||entry?.sourceId||storage.getItem(prefix+':photo'))&&!confirm('새 문제를 입력할까요? 현재 문제의 작성 내용은 보관됩니다.'))return;
    const from=['today','continue','learning'].includes(origin)?'&origin='+origin:'';
    location.hash='#tutor/new?fresh=1&entry='+Date.now()+from;
  };
  let nativeHidden=false;
  const hidden=Object.getOwnPropertyDescriptor(Document.prototype,'hidden');
  Object.defineProperty(document,'hidden',{get:()=>nativeHidden||hidden?.get?.call(document)||false});
  window.addEventListener('didgo-native-visibility',event=>{nativeHidden=!event.detail;document.dispatchEvent(new Event('visibilitychange'));if(!nativeHidden)window.dispatchEvent(new Event('focus'));});
  // Android WebView's native fullscreen surface is intended for video. Keep a
  // notebook expansion inside the app instead, so canvas/tools remain attached.
  let expandedPad=null;
  const fullscreen=Object.getOwnPropertyDescriptor(Document.prototype,'fullscreenElement');
  const requestFullscreen=Element.prototype.requestFullscreen,exitFullscreen=document.exitFullscreen?.bind(document);
  Object.defineProperty(document,'fullscreenElement',{get:()=>expandedPad??fullscreen?.get?.call(document)??null});
  Object.defineProperty(document,'fullscreenEnabled',{get:()=>true});
  Element.prototype.requestFullscreen=function(options){
    if(!this.classList.contains('tutor-handwriting-pad'))return requestFullscreen?.call(this,options)??Promise.reject(new Error('이 화면은 확대할 수 없어요.'));
    expandedPad=this;this.classList.add('didgo-pad-expanded');document.body.classList.add('didgo-pad-open');
    document.dispatchEvent(new Event('fullscreenchange'));return Promise.resolve();
  };
  document.exitFullscreen=()=>{
    if(!expandedPad)return exitFullscreen?.()??Promise.resolve();
    expandedPad.classList.remove('didgo-pad-expanded');expandedPad=null;document.body.classList.remove('didgo-pad-open');
    document.dispatchEvent(new Event('fullscreenchange'));return Promise.resolve();
  };
  window.addEventListener('hashchange',()=>{if(expandedPad)void document.exitFullscreen();});
  window.addEventListener('didgo-native-back',()=>{
    if(document.fullscreenElement){void document.exitFullscreen();return;}
    const dialog=document.querySelector('dialog[open]');
    if(dialog){dialog.dispatchEvent(new Event('cancel',{cancelable:true}));return;}
    post({type:'navigation',href:location.origin+'/#home'});
  });
  document.addEventListener('click',event=>{
    const link=event.target.closest?.('a[href]');if(!link)return;
    const url=new URL(link.href,location.href);event.preventDefault();
    if(url.origin===location.origin&&url.hash.startsWith('#tutor/')){location.hash=url.hash;}
    else if(url.origin===location.origin&&url.pathname==='/review'){location.hash='#tutor/from-submission/'+url.searchParams.get('submission');}
    else post({type:'navigation',href:url.href});
  });
  window.addEventListener('unhandledrejection',event=>post({type:'ui-error',message:String(event.reason?.message??event.reason)}));
  window.addEventListener('pagehide',()=>{for(const id of pending.keys())post({type:'abort',id});});
  return {post,storage};
}
