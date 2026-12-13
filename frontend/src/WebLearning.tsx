import { useEffect, useRef, useState } from 'react';
import { ApiError } from './auth';
import type { HomeStudyItem } from './student-home-model';
import { homeApi } from './student-home-api';
import { useLearningRecords } from './useLearningRecords';
import { type Evidence } from './web-learning-model';
import { readLearningLocation } from './web-learning-navigation';
import { studyTutorHref } from './web-study-navigation';
import { LearningAnalysis, LearningEmpty, LearningGrowth, LearningNotes } from './WebLearningViews';
import { LearningRecord, learningMessage } from './LearningRecord';
import { LearningMath } from './LearningMath';
import { QuestionDialog } from './QuestionDialog';
import './web-learning.css';

export function WebLearning({loginUrl,userId}:{loginUrl:string;userId:string}) {
  const [hash,setHash]=useState(()=>location.hash),[chosenDay,setDay]=useState<string|null>(null),[evidence,setEvidence]=useState<Evidence|null>(null);
  const [opening,setOpening]=useState(false),[openError,setOpenError]=useState(''),[recordRefresh,setRecordRefresh]=useState(0);
  const {data,error,loading,now,refresh}=useLearningRecords(loginUrl,userId);
  const route=readLearningLocation(hash),lock=useRef(false),current=useRef<AbortController|null>(null);
  useEffect(()=>{const sync=()=>{setHash(location.hash);setEvidence(null);setOpenError('');};window.addEventListener('hashchange',sync);return()=>{window.removeEventListener('hashchange',sync);current.current?.abort();};},[]);
  useEffect(()=>{document.querySelector('.student-content')?.scrollTo({top:0});},[route.view,route.id]);
  async function open(item?:HomeStudyItem){
    if(lock.current||item?.disabled)return;
    lock.current=true;setOpening(true);setOpenError('');const controller=new AbortController();current.current=controller;
    try{
      const id=item?.pathId?await homeApi.openPath(item.pathId,controller.signal,route.guide==='today'):item?.sessionId;
      if(!controller.signal.aborted)location.hash=id?studyTutorHref(id,'learning'):'#tutor/new?origin=learning';
    }catch(e){if(!controller.signal.aborted){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setOpenError(learningMessage(e));}}
    finally{lock.current=false;if(!controller.signal.aborted)setOpening(false);}
  }
  function refreshAll(){if(lock.current)return;refresh();setRecordRefresh(value=>value+1);}
  const notebook=route.view==='notes'||route.view==='record';
  return <div className="web-learning">
    <div className="learning-topbar"><nav className="learning-tabs" aria-label="내 학습 메뉴"><a href="#history/analysis" aria-current={!notebook?'page':undefined}>학습 분석</a><a href="#history/notes" aria-current={notebook?'page':undefined}>복습 노트</a></nav><button type="button" className="learning-refresh" disabled={loading||opening} onClick={refreshAll}>{loading?'불러오는 중':'새로고침'}</button></div>
    {!!error&&<div className="learning-alert" role="alert"><p>{error}</p><button type="button" className="learning-button is-plain" disabled={loading} onClick={refreshAll}>다시 불러오기</button></div>}
    {data?.limited&&<p className="learning-status">서버가 제공하는 최근 100개 기록을 기준으로 표시해요.</p>}
    {route.view==='record'?(route.id&&!route.invalidRecord?<LearningRecord key={`${userId}:${route.id}`} id={route.id} reloadKey={recordRefresh} route={route} data={data} recordsError={error} refresh={refresh} loginUrl={loginUrl} userId={userId}/>:<><a href="#history/notes" className="learning-back">← 복습 노트</a><LearningEmpty title="문제를 다시 선택해 주세요">문제 주소를 확인하지 못했어요. 복습 노트에서 문제를 선택해 주세요.</LearningEmpty></>)
      :!data&&loading?<p className="learning-status" role="status">학습 기록을 불러오고 있어요…</p>
        :data&&!error?<>{route.view==='notes'?<LearningNotes data={data} route={route} now={now}/>:route.view==='growth'?<LearningGrowth data={data} route={route} onEvidence={setEvidence}/>:<LearningAnalysis data={data} route={route} now={now} day={chosenDay} onDay={setDay} onEvidence={setEvidence} onOpen={item=>{void open(item);}} opening={opening} openError={openError}/>}</>:null}
    <QuestionDialog open={!!evidence} title={evidence?.title||'풀이 근거'} close={()=>setEvidence(null)}>{evidence&&<div className="learning-evidence-detail">{evidence.before&&<section><h3>학생이 쓴 식</h3><LearningMath text={evidence.before}/></section>}{evidence.hint&&<section className="learning-math-box"><h3>당시 받은 안내</h3><LearningMath text={evidence.hint}/></section>}{evidence.after&&<section><h3>확인된 풀이</h3><LearningMath text={evidence.after}/></section>}</div>}</QuestionDialog>
  </div>;
}
