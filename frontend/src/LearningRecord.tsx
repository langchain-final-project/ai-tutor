import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from './auth';
import { tutorMessage, type TutorSnapshot, type TutorTurn } from './api/tutorSession';
import type { HomeRecords } from './student-home-model';
import { learningApi, learningAnswerKey, readLearningAnswer } from './web-learning-api';
import { formatRecordDate, notes, scopeLabel, storedSolution, titleOf } from './web-learning-model';
import { noteHref, recordBackHref, type LearningRoute } from './web-learning-navigation';
import { LearningMath } from './LearningMath';
import { recordDescription } from './learning-report';
import { reviewQuestions } from './learning-review';
import { MathText } from './MathText';
import { LearningPill } from './WebLearningViews';
import type { LearningPath } from './api/learningPath';

export const learningMessage = (e: unknown) => e instanceof ApiError ? tutorMessage(e) : e instanceof Error && /[가-힣]/.test(e.message) ? e.message : '기록을 불러오지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.';
function ProblemPhoto({id,current}:{id:number;current:boolean}) {
  const [failed,setFailed]=useState(false);
  return failed?<p className="learning-caption">문제 사진을 불러오지 못했어요. 아래 저장된 문제 내용을 확인해 주세요.</p>
    :<img className="learning-problem-photo" src={`/api/submissions/${id}/photo${current?"?corrected=true&selected=true":""}`} alt={current?"저장한 문제 사진":"업로드한 원본 문제 사진"} onError={()=>setFailed(true)}/>;
}
export function LearningRecordBody({session,status,description,solution,busy,onShow,onReveal,path,onRecheck,rechecking}:{
  session:TutorSnapshot;status:string;description:string;solution:boolean;busy:boolean;onShow():void;onReveal():void;
  path?:LearningPath;onRecheck?():void;rechecking?:boolean;
}) {
  const stored=storedSolution(session);
  const questions=reviewQuestions(session.events);
  return <>
    <header className="learning-record-heading"><p className="learning-caption">{scopeLabel(session,path)}</p><h2><MathText text={titleOf(session,path)}/></h2><div className="learning-row"><LearningPill text={status}/><span className="learning-caption">{formatRecordDate(session.created_at)}</span></div><p className="learning-caption">{description}</p>
      {onRecheck&&<button type="button" className="learning-button is-plain" disabled={busy} onClick={onRecheck}>{rechecking?'유형 확인 중…':'유형 다시 확인'}</button>}
    </header>
    <div className={`learning-record-grid${solution?' has-solution':''}`}>
      <section className="learning-card learning-numbered"><span className="learning-section-number" aria-hidden="true">01</span><h3>저장한 문제</h3>
        {session.input_kind==='photo'&&<ProblemPhoto key={session.submission_id} id={session.submission_id} current={session.is_current}/>}
        <div className="learning-math-box"><LearningMath text={session.target_text}/></div>
        {session.source_text!==session.target_text&&<details className="learning-source"><summary>확인한 원문 보기</summary><LearningMath text={session.source_text}/></details>}
        {!!questions.length&&<div><h4 className="learning-caption">당시 내 질문</h4>{questions.map(question=><LearningMath key={question} text={question}/>)}</div>}
        {!stored&&session.is_current&&session.can_submit!==false&&!solution&&<p className="learning-caption">정답·풀이를 새로 불러오면 정답을 확인한 기록으로 남아요.</p>}
        <button className={`learning-button${solution?' is-plain':''}`} type="button" disabled={busy} aria-expanded={solution} aria-controls="learning-record-solution" onClick={onShow}>{busy?'정답과 풀이를 불러오고 있어요…':solution?'풀이 접기':'풀이 보기'}</button>
      </section>
      {solution&&<section id="learning-record-solution" className="learning-card learning-numbered" aria-labelledby="learning-record-solution-title"><span className="learning-section-number" aria-hidden="true">02</span><h3 id="learning-record-solution-title">정답과 풀이</h3>
        {busy?<p role="status">정답과 풀이를 불러오고 있어요…</p>:stored?<>
          {stored.kind==='verified'?<><div className="learning-math-box"><p className="learning-caption">정답 · 확인된 나의 풀이</p><LearningMath text={stored.answer}/></div><ol className="learning-solution-steps">{stored.steps.map((step,i)=><li key={i}><span aria-hidden="true">{i+1}</span><LearningMath text={step}/></li>)}</ol>
          {!!stored.checks.length&&<section className="learning-math-box"><h4>검산·보조 계산</h4>{stored.checks.map((text,index)=><LearningMath key={index} text={text}/>)}</section>}
          {!!stored.explanation&&<section><h4>저장된 해설</h4><LearningMath text={stored.explanation} generated/></section>}
          {!!stored.text&&<div><p className="learning-caption">당시 선생님의 확인</p><LearningMath text={stored.text} generated/></div>}</>:<LearningMath text={stored.text} generated/>}
          <p className="learning-caption">저장된 풀이 기록이에요. 내용을 확인한 것만으로 복습이 완료되지는 않아요.</p>
        </>:<><p>아직 저장된 정답·풀이가 없어요.</p>{session.is_current&&session.can_submit!==false?<><p className="learning-caption">정답을 요청하면 도움을 받은 기록으로 남아요.</p><button className="learning-button" type="button" onClick={onReveal}>정답과 풀이 불러오기</button></>:<p className="learning-caption">이전 버전의 문제는 저장된 기록만 볼 수 있어요.</p>}</>}
      </section>}
    </div>
  </>;
}
export function LearningRecord({id,route,data,recordsError,refresh,loginUrl,userId,reloadKey}:{
  id:number;reloadKey:number;route:LearningRoute;data:HomeRecords|null;recordsError:string;refresh():void;loginUrl:string;userId:string;
}) {
  const [session,setSession]=useState<TutorSnapshot|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false);
  const [rechecking,setRechecking]=useState(false);
  const current=useRef<AbortController|null>(null),lock=useRef(false),pending=useRef<TutorTurn|null>(null);
  const clearPending=useCallback(()=>{
    pending.current=null;
    try{sessionStorage.removeItem(learningAnswerKey(userId,id));}catch{/* The server response remains authoritative. */}
  },[userId,id]);
  const load=useCallback(()=>{
    if(lock.current)return;
    current.current?.abort();const controller=new AbortController();current.current=controller;
    setLoading(true);setError('');
    learningApi.session(id,controller.signal).then(value=>{
      if(controller.signal.aborted)return;
      setSession(value);
      if(pending.current && storedSolution(value)) clearPending();
      else if(value.pending_request?.intent==='answer'&&value.pending_request.status==='running')
        setError('정답과 풀이를 준비하고 있어요. 잠시 후 저장 상태를 다시 확인해 주세요.');
    }).catch(e=>{
      if(controller.signal.aborted)return;
      if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setError(learningMessage(e));
    }).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
  },[id,loginUrl,clearPending]);
  useEffect(()=>{try{pending.current=readLearningAnswer(sessionStorage,userId,id);}catch{/* Storage is optional. */}load();const visible=()=>{if(!document.hidden)load();};window.addEventListener('focus',visible);return()=>{current.current?.abort();window.removeEventListener('focus',visible);};},[load,id,userId]);
  useEffect(()=>{if(reloadKey>0)load();},[reloadKey,load]);
  async function reveal(){
    if(lock.current||!session)return;
    lock.current=true;setBusy(true);setError('');const signal=current.current?.signal;
    try{
      const value=await learningApi.reveal(id,pending.current,body=>{pending.current=body;try{sessionStorage.setItem(learningAnswerKey(userId,id),JSON.stringify(body));}catch{/* Keep the pending request in memory. */}},signal);
      if(signal?.aborted)return;
      setSession(value);
      if(storedSolution(value)){clearPending();refresh();}
      else setError(value.pending_request?.status==='running'?'정답과 풀이를 준비하고 있어요. 잠시 후 저장 상태를 다시 확인해 주세요.':'정답·풀이 응답을 확인하지 못했어요. 저장 상태를 다시 확인해 주세요.');
    }catch(e){if(!signal?.aborted){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setError(learningMessage(e));}}
    finally{lock.current=false;if(!signal?.aborted)setBusy(false);}
  }
  function show(){
    location.hash=noteHref(id,route,!route.solution);
    if(!route.solution&&session&&!storedSolution(session)&&session.is_current&&session.can_submit!==false)void reveal();
  }
  const linked=data?.paths.find(p=>p.source_session_id===id||p.history.some(h=>h.session_id===id));
  const source=session?.id===linked?.source_session_id?session:data?.sessions.find(s=>s.id===linked?.source_session_id)??session;
  const note=source&&data&&!recordsError?notes([source],data.paths)[0]:null;
  async function recheckType(){
    if(lock.current||!session)return;
    lock.current=true;setBusy(true);setRechecking(true);setError('');const signal=current.current?.signal;
    try{
      const result=await learningApi.recheckType(id,signal);
      if(!signal?.aborted){setSession(result);refresh();if(!result.type_match?.selected_type)setError('유형을 확정하지 못했어요. 원본 문제와 인식된 내용을 확인해 주세요.');}
    }catch(e){if(!signal?.aborted)setError(learningMessage(e));}
    finally{lock.current=false;if(!signal?.aborted){setBusy(false);setRechecking(false);}}
  }
  return <>
    <a className="learning-back" href={recordBackHref(route)}>← {route.fromGrowth?'성장 기록':'복습 노트'}</a>
    {!!error&&<div className="learning-alert" role="alert"><p>{error}</p><button type="button" className="learning-button is-plain" disabled={busy||loading} onClick={()=>{load();if(session&&route.solution)refresh();}}>{session&&route.solution?'저장 상태 다시 확인':'다시 불러오기'}</button></div>}
    {loading&&<p className="learning-status" role="status">문제 기록을 불러오고 있어요…</p>}
    {session&&<LearningRecordBody session={session} path={linked} status={!data||recordsError?'복습 상태 확인 중':note?.status||'저장한 문제'} description={note?.description||recordDescription(session)} solution={route.solution} busy={busy||loading} onShow={show} onReveal={()=>{void reveal();}} rechecking={rechecking} onRecheck={(note?.needsTypeReview??!session.type_match?.selected_type)&&session.is_current&&!session.learning_context&&session.attempt_mode==='practice'?()=>{void recheckType();}:undefined}/>}
  </>;
}
