import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from './auth';
import { AccountModal } from './AccountModal';
import { webAccountApi } from './web-account-api';
const categories=[{id:'learning',label:'학습'},{id:'account',label:'계정'},{id:'other',label:'기타'}];
export function AccountInquiry({loginUrl,onClose,onHistoryRefresh}:{loginUrl:string;onClose():void;onHistoryRefresh?():void}) {
  const [pending,setPending]=useState(false),[submitted,setSubmitted]=useState(false),[error,setError]=useState('');
  const lock=useRef(false),controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();if(lock.current)return;const form=event.currentTarget,values=new FormData(form);
    const category=String(values.get('category')??''),title=String(values.get('title')??'').trim(),body=String(values.get('body')??'').trim();
    if(!categories.some(c=>c.id===category)||!title||!body||title.length>200||body.length>10000){setError('문의 유형, 제목, 내용을 모두 확인해 주세요.');return;}
    lock.current=true;setPending(true);setError('');const c=new AbortController();controller.current=c;
    try{
      await webAccountApi.inquiry(category,title,body,c.signal);if(c.signal.aborted)return;
      form.reset();setSubmitted(true);onHistoryRefresh?.();
    }catch(e){
      if(c.signal.aborted)return;const status=e instanceof ApiError?e.status:undefined;
      if(status===401){location.replace(loginUrl);return;}
      setError(status===429?'문의 요청이 많아요. 잠시 후 다시 시도해 주세요.':status===403?'학생 계정에서 문의를 접수할 수 있어요.':status===422?'문의 유형, 제목, 내용을 확인해 주세요.':'문의 접수 결과를 확인하지 못했어요. 아래 내 문의에서 접수 여부를 확인해 주세요.');
      if(status===undefined||status>=500)onHistoryRefresh?.();
    }finally{lock.current=false;if(!c.signal.aborted)setPending(false);}
  }
  return <section className="student-settings account-inquiry" aria-labelledby="inquiry-title"><p className="web-account-caption">고객지원</p><h2 id="inquiry-title">문의하기</h2>
    <form className="account-form" onSubmit={e=>{void submit(e);}} aria-busy={pending}>
      <label className="field"><span>문의 유형</span><select name="category" defaultValue="learning" required disabled={pending}>{categories.map(c=><option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
      <label className="field"><span>제목</span><input name="title" maxLength={200} required disabled={pending} placeholder="문의 제목을 입력해 주세요"/></label>
      <label className="field"><span>내용</span><textarea name="body" rows={6} maxLength={10000} required disabled={pending} placeholder="문의 내용을 자세히 적어 주세요"/></label>
      {!!error&&<p className="web-account-error" role="alert">{error}</p>}
      <button type="submit" className="web-account-button" disabled={pending}>{pending?'접수 중…':'문의 보내기'}</button><button type="button" className="web-account-button is-plain" onClick={onClose} disabled={pending}>취소</button>
    </form>
    <AccountModal open={submitted} title="문의를 보냈어요" close={()=>setSubmitted(false)}><p>아래 내 문의에서 접수 상태와 답변을 확인할 수 있어요.</p><button className="web-account-button" type="button" onClick={()=>setSubmitted(false)}>확인</button></AccountModal>
  </section>;
}
