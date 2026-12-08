import { useEffect, useRef, type ReactNode } from 'react';
export function AccountModal({open,title,busy=false,close,children}:{open:boolean;title:string;busy?:boolean;close():void;children:ReactNode}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current;if(open&&!dialog?.open)dialog?.showModal();else if(!open&&dialog?.open)dialog.close();},[open]);
  return <dialog ref={ref} className="web-account-dialog" aria-label={title} onCancel={e=>{e.preventDefault();if(!busy)close();}} onClose={()=>{if(open&&!busy)close();}}>
    <header><h2>{title}</h2><button type="button" aria-label="닫기" disabled={busy} onClick={close}>×</button></header><div className="web-account-dialog-body">{children}</div>
  </dialog>;
}
