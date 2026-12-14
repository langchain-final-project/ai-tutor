import { learningCopy } from './learning-copy';
import { levelTestRoundHref, type LevelTestSummary } from './level-test-api';
import type { ReactNode } from 'react';
import type { HomeRecords, HomeStudyItem } from './student-home-model';
import { questionFrequency } from './student-home-model';
import { practiceSemesters } from './practice-navigation';
import { weekSummary, dateKey, formatRecordDate, growthCards, independentSuccess, notes, performance, recommendation, semesterOf, type Evidence } from './web-learning-model';
import { growthHref, noteHref, notesHref, type LearningRoute } from './web-learning-navigation';
import { LearningMath } from './LearningMath';
import { MathText } from './MathText';
import { StudentIcon } from './StudentIcon';
import { readablePlainText } from './content-display';

export function LearningPill({text}:{text:string}) {
  return <span className={`learning-pill${text==='복습 완료'?' is-done':text==='복습할 차례'?' is-due':''}`}>{text}</span>;
}
export function LearningEmpty({title,children}:{title:string;children:ReactNode}) {
  return <div className="learning-card learning-empty"><StudentIcon name="history"/><h2>{title}</h2><p>{children}</p><a className="learning-button" href="#tutor/new?origin=learning&fresh=1">새 문제 질문하기</a></div>;
}
export function LearningAnalysis({data,route,now,day,onDay,onEvidence,onOpen,opening,openError}:{
  data:HomeRecords;route:LearningRoute;now:number;day:string|null;onDay(day:string):void;onEvidence(e:Evidence):void;
  onOpen(item?:HomeStudyItem):void;opening:boolean;openError:string;
}) {
  const {sessions,paths}=data, next=recommendation(sessions,paths,route.guide,now);
  return <>
    <label className="learning-select"><span className="learning-sr-only">학습 안내 선택</span><select value={route.guide} aria-label="학습 안내 선택" onChange={e=>{location.hash=`#history/analysis?guide=${e.target.value}`;}}>
      <option value="next">다음 학습 추천</option><option value="continue">이어서 풀기</option><option value="today">오늘 복습</option>
    </select><StudentIcon name="chevron"/></label>
    <section className="learning-card learning-goal" aria-labelledby="learning-goal-title">
      <p className="learning-caption">오늘의 한 문제</p><h2 id="learning-goal-title"><MathText text={next.title}/></h2>
      <dl>{[['현재',next.current],['이번 목표',next.goal],['다음 학습',next.next]].map(([label,text])=><div key={label}><dt>{label}</dt><dd>{text}</dd></div>)}</dl>
      {next.reason&&<p className="learning-caption"><MathText text={next.reason}/></p>}
      <div className="learning-goal-action"><button className="learning-button" type="button" disabled={opening||next.item?.disabled} onClick={()=>onOpen(next.item)}>{opening?'문제를 불러오고 있어요…':next.button}<StudentIcon name="arrow"/></button></div>
      {next.item?.disabled&&<p className="learning-caption">{next.item.reason||'다음 학습을 확인하고 있어요.'}</p>}
      {!!openError&&<p role="alert" className="learning-error-text">{openError}</p>}
    </section>
    <LearningWeek data={data} now={now} day={day} onDay={onDay} onEvidence={onEvidence}/>
  </>;
}
export function LearningWeek({data, now, day, onDay, onEvidence, tests=[]}:{
  data:HomeRecords;now:number;day:string|null;onDay(day:string):void;onEvidence(e:Evidence):void;tests?:LevelTestSummary[];
}) {
  const {sessions,paths}=data;
  const {week, activities, activeDays, diagnostics, independent, unaided, assisted, reviews, assistedReviews}=weekSummary(sessions,paths,tests,now);
  const selected=activities.filter(a=>dateKey(a.at)===day), growth=growthCards(sessions,paths)[0];
  const selectedTests=diagnostics.filter(t=>dateKey(t.submitted_at ?? t.created_at)===day);
  return <>
    <div className="learning-analysis-grid">
      <section className="learning-card" aria-labelledby="learning-week-title">
        <div className="learning-row"><h2 id="learning-week-title">이번 주 발자국</h2><span className="learning-caption">{activeDays.size}일 학습</span></div>
        <div className="learning-week">{week.map(d=>{const done=activeDays.has(d.date);return <button key={d.date} type="button" aria-label={`${d.date} ${d.label}요일 ${done?'학습 완료':'완료 기록 없음'}`} aria-pressed={day===d.date} onClick={()=>onDay(d.date)} className={`learning-day${done?' is-done':''}${day===d.date?' is-selected':''}`}><span>{d.label}</span><strong aria-hidden="true">{Number(d.date.slice(-2))}</strong></button>;})}</div>
        <div className="learning-week-summary">{[['도움 없이 해결',unaided],['도움받아 해결',assisted],['복습 완료',reviews]].map(([label,count])=>
          <div key={label}><span>{label}</span><strong>{count}문제</strong></div>)}</div>
        <p className="learning-caption">{learningCopy.reviewTotals(assistedReviews)}</p>
        {day && <div className="learning-day-records" aria-live="polite"><p className="learning-caption">{day}</p>{selected.length||selectedTests.length?<ul>{selected.map(a=><li key={a.session.id}><span>{a.kind} · <MathText text={a.session.type_match?.selected_type?.source_topic_name||'수학 문제'}/></span></li>)}{selectedTests.map(round=><li key={`test-${round.id}`}><a href={levelTestRoundHref(round.id)}>레벨테스트 · {round.number}회차 결과 보기</a></li>)}</ul>:<p>완료한 학습 기록이 없어요.</p>}</div>}
      </section>
      <section className="learning-card" aria-labelledby="learning-growth-title">
        <LearningPill text="성장 발자국"/><h2 id="learning-growth-title"><MathText text={growth?.title||'성장 발자국을 쌓고 있어요'}/></h2>
        {growth?<><div className="learning-evidence-list">{growth.evidence.map((e,i)=><button key={`${e.sessionId}-${i}`} type="button" onClick={()=>onEvidence(e)} aria-label={`${e.title}, ${learningCopy.learningDetail}`}><span className="learning-dot" aria-hidden="true"/><span><small>{formatRecordDate(e.at)}</small><strong>{e.title}</strong></span><StudentIcon name="chevron"/></button>)}</div><p className="learning-caption">단계를 누르면 당시 쓴 식과 받은 안내를 확인할 수 있어요.</p></>:<p className="learning-caption">확인된 풀이와 복습 결과가 쌓이면 변화 과정을 보여드려요.</p>}
      </section>
    </div>
    <a className="learning-card learning-more" href={growthHref()}><div><h2>{learningCopy.weeklyFirstTry(independent)}</h2><p>성장 기록 더 보기</p></div><StudentIcon name="arrow"/></a>
  </>;
}
export function LearningNotes({data,route,now}:{data:HomeRecords;route:LearningRoute;now:number}) {
  const items=notes(data.sessions,data.paths,now).filter(n=>route.semester==='all'||semesterOf(n.session)===route.semester);
  return <>
    <label className="learning-select"><span className="learning-sr-only">학기 선택</span><select aria-label="학기 선택" value={route.semester} onChange={e=>{location.hash=notesHref(e.target.value as LearningRoute['semester']);}}>
      <option value="all">전체 학기</option>{practiceSemesters.map(s=><option value={s.id} key={s.id}>{s.label}</option>)}<option value="unknown">학기 확인 중</option>
    </select><StudentIcon name="chevron"/></label>
    <div className="learning-row learning-notes-heading"><h2>복습 노트</h2><span className="learning-caption">{items.length}문제</span></div>
    {items.length?<div className="learning-notes-grid">{items.map(n=><a className="learning-card learning-note" key={n.session.id} href={noteHref(n.session.id,{...route,fromGrowth:false,type:undefined})}>
      <div className="learning-row"><LearningPill text={n.scheduled?'복습 예정':n.status}/>{n.help&&<span className="learning-pill is-due">{n.help}</span>}<time className="learning-caption">{formatRecordDate(n.session.created_at)}</time><StudentIcon name="chevron"/></div>
      <h3><MathText text={n.session.type_match?.selected_type?.source_topic_name||'유형 확인 중'}/></h3><div className="learning-note-preview"><LearningMath text={n.session.target_text}/></div><p className="learning-caption">{n.description}</p>
    </a>)}</div>:<LearningEmpty title="저장된 문제가 없어요">{data.sessions.length?'다른 학기를 선택해 보세요.':'문제를 질문하고 풀이를 시작하면 여기에 모아둘게요.'}</LearningEmpty>}
  </>;
}
export function LearningGrowth({data,route,onEvidence}:{data:HomeRecords;route:LearningRoute;onEvidence(e:Evidence):void}) {
  const {sessions,paths}=data, frequency=questionFrequency(sessions), total=frequency.reduce((n,t)=>n+t.count,0), max=Math.max(1,...frequency.map(t=>t.count));
  const independent=sessions.filter(s=>independentSuccess(s,paths)), growth=growthCards(sessions,paths);
  const selected=frequency.find(t=>t.code===route.type);
  return <>
    <a className="learning-back" href="#history/analysis">← 학습 기록</a>
    <section className="learning-card"><LearningPill text="풀이 기록"/><div className="learning-row"><h2>질문한 유형</h2><span>총 {total}문제</span></div><p className="learning-caption">직접 질문한 문제 수예요. 질문 횟수만으로 취약한 유형을 판단하지 않아요.</p>
      {!frequency.length?<p className="learning-caption">아직 질문한 문제 기록이 없어요.</p>:<div className="learning-chart">{frequency.map(t=><a key={t.code} className={`learning-bar-row${selected?.code===t.code?' is-selected':''}`} href={growthHref(selected?.code===t.code?undefined:t.code)} aria-label={`${readablePlainText(t.title)}, ${t.count}문제, 관련 문제 보기`} aria-current={selected?.code===t.code?'true':undefined}>
        <MathText text={t.title}/><span className="learning-bar-track" aria-hidden="true"><span style={{width:`${t.count/max*100}%`}}/></span><strong>{t.count}<small>문제</small></strong>
      </a>)}</div>}
      {selected&&<div className="learning-related"><h3><MathText text={selected.title}/> · 관련 문제</h3>{selected.sessions.map(s=><a key={s.id} href={noteHref(s.id,{semester:'all',fromGrowth:true,type:selected.code})}><LearningMath text={s.target_text}/><span className="learning-caption">{performance(s)}　›</span></a>)}</div>}
    </section>
    <section className="learning-card"><LearningPill text={learningCopy.firstTry}/><h2>{independent.length}문제</h2><p className="learning-caption">{learningCopy.firstTryDetail}</p>
      {!independent.length?<p>새 문제 혼자 풀기를 마치면 여기에 기록돼요.</p>:<div className="learning-related">{independent.map(s=><a key={s.id} href={noteHref(s.id,{semester:'all',fromGrowth:true})}><strong><MathText text={s.type_match?.selected_type?.source_topic_name||'수학 문제'}/></strong><LearningMath text={s.target_text}/><span className="learning-caption">{performance(s)}　›</span></a>)}</div>}
    </section>
    {growth.map(g=><section className="learning-card" key={g.path.id}><LearningPill text="성장 발자국"/><h2><MathText text={g.title}/></h2><div className="learning-evidence-list">{g.evidence.map((e,i)=><button key={`${e.sessionId}-${i}`} type="button" onClick={()=>onEvidence(e)}><span className="learning-dot" aria-hidden="true"/><span><strong>{e.title}</strong><small>{learningCopy.learningDetail}</small></span><StudentIcon name="chevron"/></button>)}</div></section>)}
  </>;
}
