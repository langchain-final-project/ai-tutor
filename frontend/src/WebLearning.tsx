import { learningCopy } from './learning-copy';
import { useEffect, useState } from 'react';
import { useLearningRecords } from './useLearningRecords';
import { type Evidence } from './web-learning-model';
import { readLearningLocation } from './web-learning-navigation';
import { LearningEmpty, LearningGrowth, LearningNotes, LearningWeek } from './WebLearningViews';
import { LearningHistory } from './LearningHistory';
import { LearningRecord } from './LearningRecord';
import { LearningMath } from './LearningMath';
import { QuestionDialog } from './QuestionDialog';
import { LevelTestHistory, useLevelTestOverview } from './LevelTestScreen';
import './web-learning.css';

export function WebLearning({loginUrl,userId}:{loginUrl:string;userId:string}) {
  const [hash,setHash]=useState(()=>location.hash),[evidence,setEvidence]=useState<Evidence|null>(null);
  const [day,setDay]=useState<string|null>(null);
  const [recordRefresh,setRecordRefresh]=useState(0);
  const {data,error,loading,now,refresh}=useLearningRecords(loginUrl,userId);
  const levelTests=useLevelTestOverview(loginUrl,recordRefresh);
  const route=readLearningLocation(hash);
  useEffect(()=>{const sync=()=>{setHash(location.hash);setEvidence(null);};window.addEventListener('hashchange',sync);return()=>{window.removeEventListener('hashchange',sync);};},[]);
  useEffect(()=>{document.querySelector('.student-content')?.scrollTo({top:0});},[route.view,route.id]);
  function refreshAll(){refresh();setRecordRefresh(value=>value+1);}
  const notebook=route.view==='notes'||route.view==='record';
  const tests=route.view==='tests';
  const results=levelTests.data?.results ?? [];
  return <div className="web-learning">
    <div className="learning-topbar">
      <nav className="learning-tabs" aria-label="내 학습 메뉴">
        <a href="#history/analysis" aria-current={!notebook&&!tests?'page':undefined}>학습 요약</a>
        <a href="#history/notes" aria-current={notebook?'page':undefined}>복습 노트</a>
        <a href="#history/tests" aria-current={tests?'page':undefined}>테스트 결과</a>
      </nav>
      <button type="button" className="learning-refresh" disabled={!tests&&loading} onClick={tests?levelTests.retry:refreshAll}>{!tests&&loading?'불러오는 중':'새로고침'}</button>
    </div>
    {!tests&&!!error&&<div className="learning-alert" role="alert"><p>{error}</p><button type="button" className="learning-button is-plain" disabled={loading} onClick={refreshAll}>다시 불러오기</button></div>}
    {!tests&&data?.limited&&<p className="learning-status">{learningCopy.limited}</p>}
    {tests?<LevelTestHistory results={results} loading={!levelTests.data} error={levelTests.error} retry={levelTests.retry}/>
      :route.view==='record'?(route.id&&!route.invalidRecord?<LearningRecord key={`${userId}:${route.id}`} id={route.id} reloadKey={recordRefresh} route={route} data={data} recordsError={error} refresh={refresh} loginUrl={loginUrl} userId={userId}/>:<><a href="#history/notes" className="learning-back">← 복습 노트</a><LearningEmpty title="문제를 다시 선택해 주세요">문제 주소를 확인하지 못했어요. 복습 노트에서 문제를 선택해 주세요.</LearningEmpty></>)
      :!data&&loading?<p className="learning-status" role="status">학습 기록을 불러오고 있어요…</p>
        :data&&!error?<>{route.view==='notes'?<LearningNotes data={data} route={route} now={now}/>:route.view==='growth'?<LearningGrowth data={data} route={route} onEvidence={setEvidence}/> :<>
            <LearningWeek data={data} now={now} day={day} onDay={setDay} tests={results} onEvidence={setEvidence}/>
            <LearningHistory data={data} levelTests={results}/>
          </>}</>
          :results.length>0&&route.view==='analysis'?<LearningHistory data={{sessions:[],paths:[],limited:false}} levelTests={results}/>:null}
    <QuestionDialog open={!!evidence} title={evidence?.title||'풀이 기록'} close={()=>setEvidence(null)}>{evidence&&<div className="learning-evidence-detail">{evidence.before&&<section><h3>내가 쓴 식</h3><LearningMath text={evidence.before}/></section>}{evidence.hint&&<section className="learning-math-box"><h3>당시 받은 안내</h3><LearningMath text={evidence.hint} generated/></section>}{evidence.after&&<section><h3>확인된 풀이</h3><LearningMath text={evidence.after}/></section>}</div>}</QuestionDialog>
  </div>;
}
