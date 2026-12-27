import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
export function QuestionDialog({open,title,locked=false,close,children,className}:{open:boolean;title:string;locked?:boolean;close():void;children:ReactNode;className?:string}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current;if(open&&!dialog?.open)dialog?.showModal();else if(!open&&dialog?.open)dialog.close();},[open]);
  return <dialog ref={ref} className={className ? `question-dialog ${className}` : "question-dialog"} aria-label={title} onCancel={event=>{event.preventDefault();if(!locked)close();}} onClose={()=>{if(open&&!locked)close();}}>
    <header><h2>{title}</h2><button type="button" aria-label="닫기" disabled={locked} onClick={close}>×</button></header><div className="question-dialog-content">{children}</div>
  </dialog>;
}
