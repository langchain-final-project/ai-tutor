import { learningCopy } from './learning-copy';
import type { HomeStudyItem } from "./student-home-model";
import { studyDateLabel } from "./student-home-model";
import { ReviewRounds } from "./ReviewRounds";
import { StudentIcon } from "./StudentIcon";
import { LearningMath } from "./LearningMath";
import { MathText } from "./MathText";
import "./web-study.css";
export function WebStudyList({kind,items,loading,error,limited,opening,openError,onRefresh,onOpen}:{
  kind:"today"|"continue";items:HomeStudyItem[];loading:boolean;error:string;limited?:boolean;
  opening:string|null;openError:string;onRefresh():void;onOpen(item:HomeStudyItem):void;
}) {
  const today=kind==="today";
  const visible=error?items.filter(item=>item.localDraft):items;
  return <div className={`web-study-page${today?" is-review":""}`}>
    <div className="study-toolbar"><a href="#home">← 홈으로</a><button type="button" disabled={loading||!!opening} onClick={onRefresh}>{loading?"불러오는 중…":"새로고침"}</button></div>
    <header className="study-introduction"><p>{today?"오늘의 복습":"저장된 학습"}</p><h2>{today?"배운 내용을 복습해봅시다":"풀던 문제를 이어가요"}</h2>
      {!loading&&!error&&items.length>0&&<span>{today?`복습할 문제 ${items.length}개가 있어요.`:"중단했던 문제와 풀이 단계에서 계속할 수 있어요."}</span>}
    </header>
    {limited&&<p className="study-caption">{learningCopy.limited}</p>}
    {loading&&<p className="study-loading" role="status">저장된 학습을 불러오고 있어요…</p>}
    {!!error&&<div className="study-error" role="alert"><p>{error}</p><button type="button" disabled={loading||!!opening} onClick={onRefresh}>다시 불러오기</button></div>}
    {!!openError&&<p className="study-error" role="alert">{openError}</p>}
    {!loading&&!error&&!items.length&&<div className="study-empty"><span className="study-empty-icon"><StudentIcon name={today?"calendar":"resume"}/></span><h3>{today?"복습할 문제가 없는 날이에요":"이어서 풀 문제가 없어요"}</h3><p>{today?"복습할 차례가 되면 여기에 모아둘게요.":"궁금한 문제를 사진이나 수식으로 질문해 보세요."}</p><a href="#tutor/new?fresh=1">새 문제 질문하기</a></div>}
    {visible.length>0&&<div className="study-cards">{visible.map((item,index)=>{
      const date=studyDateLabel(item.dueAt);
      const button=item.localDraft?"입력 계속하기":today?item.sessionId?"복습 이어서 풀기":"복습 시작하기":item.stage==="다음 학습 확인"?"다음 학습 확인하기":"이어서 풀기";
      return <article key={item.key} className="study-card"><span className="study-card-number">{String(index+1).padStart(2,"0")}</span>
        <div className="study-card-heading"><h3>{today?"오늘 복습할 문제":<MathText text={item.title}/>}</h3><span className={`study-stage${item.overdue?" is-overdue":""}`}>{item.overdue?"지난 복습":item.stage}</span></div>
        {today&&<p className="study-concept"><MathText text={item.title}/></p>}
        {item.reviewGoal&&<p className="study-caption">이번 복습 목표 · <MathText text={item.reviewGoal}/></p>}
        {item.text&&<div className="study-problem"><LearningMath text={item.text}/></div>}
        {today&&!item.text&&<p className="study-caption">복습을 시작하면 같은 개념의 문제를 준비해요.</p>}
        {item.reviewRound&&<ReviewRounds completed={item.completedReviews??0} current={item.reviewRound}/>}
        {date&&<p className="study-caption">복습 예정일 · {date}</p>}
        {item.localDraft&&<p className="study-caption">이 브라우저에서 작성 중인 내용이에요.</p>}
        {item.disabled&&<p className="study-caption">{item.reason}</p>}
        <button className={`study-action${today?" is-review":""}`} type="button" disabled={loading||!!opening||item.disabled} onClick={()=>onOpen(item)}>{opening===item.key?"문제를 불러오고 있어요…":button}<span aria-hidden="true">→</span></button>
      </article>;
    })}</div>}
  </div>;
}
