import { studentApiPath, bytesBase64, type WebFetchRequest } from './protocol.ts';

type Dependencies = {
  response(path:string,init:RequestInit):Promise<Response>;
  multipart(parts:NonNullable<WebFetchRequest['parts']>):Promise<{body:FormData;dispose():void}>;
  send(message:unknown):void;
};
export function createTutorTransport(deps:Dependencies) {
  const requests=new Map<string,AbortController>();
  let generation=0;
  return {
    abort(id:string){requests.get(id)?.abort();},
    dispose(){generation++;for(const controller of requests.values())controller.abort();requests.clear();},
    async fetch(request:WebFetchRequest){
      if(requests.has(request.id))return;
      const path=studentApiPath(request.path);if(!path)return;
      const controller=new AbortController();requests.set(request.id,controller);
      // 종료된 WebView의 늦은 응답을 새 화면에 전달하지 않도록 세대 번호 확인
      const current=generation;
      const send=(message:unknown)=>{if(current===generation)deps.send(message);};
      const timer=setTimeout(()=>controller.abort(),15*60*1000);
      let files:Awaited<ReturnType<Dependencies['multipart']>>|undefined;
      let reader:ReadableStreamDefaultReader<Uint8Array>|undefined;
      const cancel=()=>{void reader?.cancel().catch(()=>{});};
      controller.signal.addEventListener('abort',cancel,{once:true});
      try {
        const headers={...request.headers};
        if(request.parts){files=await deps.multipart(request.parts);delete headers['content-type'];}
        if(controller.signal.aborted)throw new Error('Aborted');
        const response=await deps.response(path,{method:request.method,headers,body:files?.body??request.body,signal:controller.signal});
        send({type:'response-start',id:request.id,status:response.status,headers:{'content-type':response.headers.get('content-type')??'application/json'}});
        // OCR 진행 상황을 즉시 표시할 수 있도록 전체 응답을 기다리지 않고 조각별 전송
        reader=response.body?.getReader();
        if(reader)for(;;){
          const {done,value}=await reader.read();if(done)break;
          if(controller.signal.aborted)throw new Error('Aborted');
          for(let offset=0;offset<value.length;offset+=49152)send({type:'response-chunk',id:request.id,data:bytesBase64(value.subarray(offset,offset+49152))});
        }
        if(controller.signal.aborted)throw new Error('Aborted');
        send({type:'response-end',id:request.id});
      }catch(error){
        send({type:'response-error',id:request.id,aborted:controller.signal.aborted,message:controller.signal.aborted?'요청을 중단했어요.':error instanceof Error?error.message:'서버 연결을 확인해 주세요.'});
      }finally{
        clearTimeout(timer);controller.signal.removeEventListener('abort',cancel);reader?.releaseLock();files?.dispose();if(requests.get(request.id)===controller)requests.delete(request.id);
      }
    },
  };
}
