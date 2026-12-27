import { learningCopy } from './learning-copy';
import { useCallback, useEffect, useRef, useState } from "react";
import { HomeOverview } from "./HomeOverview";
import { BookWriting } from "./BookWriting";
import { ApiError } from "./auth";
import { StudentIcon as Icon } from "./StudentIcon";
import { homeApi } from "./student-home-api";
import { sessionResultLabel } from "./learning-report";
import { continueStudy, questionFrequency, todayStudy } from "./student-home-model";
import type { HomeRecords, HomeStudyItem } from "./student-home-model";
import "./student-home.css";
import { WebStudyList } from "./WebStudyList";
import { LearningMath } from './LearningMath';
import { MathText } from './MathText';
import { localStudyDraft } from "./web-study-draft";
import { studyTutorHref } from "./web-study-navigation";

function browserDraft(userId:string) {try {return localStudyDraft(window.sessionStorage,userId);} catch {return null;}}

export type HomeView = "overview" | "today" | "continue" | "types";
export function StudentHome({ view, typeCode, loginUrl, userId }: { view: HomeView; typeCode?: string; loginUrl: string; userId: string }) {
  const [draft,setDraft] = useState<HomeStudyItem|null>(() => browserDraft(userId));
  const [data, setData] = useState<HomeRecords | null>(null), [error, setError] = useState("");
  const [loading, setLoading] = useState(true), [now, setNow] = useState(() => Date.now());
  const [opening, setOpening] = useState<string | null>(null), [openError, setOpenError] = useState("");
  const current = useRef<AbortController | null>(null), mutation = useRef<AbortController | null>(null);
  const lock = useRef(false);
  const load = useCallback(() => {
    if (lock.current) return;
    setDraft(browserDraft(userId));
    current.current?.abort(); const controller = new AbortController(); current.current = controller;
    setLoading(true);
    homeApi.records(controller.signal, 'home').then(result => {
      if (!controller.signal.aborted) { setData(result); setError(""); setNow(Date.now()); }
    }).catch(e => {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) { location.replace(loginUrl); return; }
      setError("학습 기록을 불러오지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.");
    }).finally(() => { if (!controller.signal.aborted) { current.current = null; setLoading(false); } });
  }, [loginUrl,userId]);
  useEffect(() => {
    load();
    const visible = () => { if (!document.hidden && !current.current) load(); };
    window.addEventListener("focus", visible); document.addEventListener("visibilitychange", visible);
    const timer = window.setInterval(() => setNow(Date.now()), 60000);
    return () => { current.current?.abort(); mutation.current?.abort(); window.removeEventListener("focus", visible); document.removeEventListener("visibilitychange", visible); window.clearInterval(timer); };
  }, [load]);
  async function open(item: HomeStudyItem) {
    if (lock.current || item.disabled) return;
    lock.current = true; setOpening(item.key); setOpenError("");
    const controller = new AbortController(); mutation.current = controller;
    try {
      if (item.localDraft) { location.hash = "tutor/new?origin=continue"; return; }
      const sessionId = item.pathId ? await homeApi.openPath(item.pathId, controller.signal, view === "today") : item.sessionId;
      if (!sessionId) throw new Error("문제를 찾을 수 없어요. 목록을 다시 확인해 주세요.");
      if (!controller.signal.aborted) location.hash = studyTutorHref(sessionId,view === "today" || today.some(review => review.key === item.key) ? "today" : "continue");
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) location.replace(loginUrl);
      else setOpenError(e instanceof Error && !(e instanceof ApiError) && !/Invalid|fetch|network|Failed/i.test(e.message) ? e.message : "문제를 열지 못했어요. 목록을 새로고침한 뒤 다시 시도해 주세요.");
    } finally { lock.current = false; if (!controller.signal.aborted) setOpening(null); }
  }
  const today = todayStudy(data?.paths ?? [], now), ongoing = continueStudy(data ?? { sessions: [], paths: [] },draft);
  const groups = questionFrequency(data?.sessions ?? []);
  const items = view === "today" ? today : ongoing;
  const selected = typeCode ? groups.find(g => g.code === typeCode) : undefined;
  const state = <>
    {loading && <p className="dashboard-status" role="status">학습 기록을 불러오고 있어요…</p>}
    {!!error && <div className="dashboard-error" role="alert"><p>{error}</p><button type="button" disabled={loading} onClick={load}>다시 불러오기</button></div>}
    {data?.limited && <p className="dashboard-status">{learningCopy.limited}</p>}
  </>;
  if (view === "today" || view === "continue") return <WebStudyList kind={view} items={items} loading={loading} error={error} limited={data?.limited} opening={opening} openError={openError} onRefresh={load} onOpen={item => {void open(item);}}/>;
  const refresh = <button className="dashboard-refresh" type="button" onClick={load} disabled={loading}>{loading ? "불러오는 중" : "새로고침"}</button>;

  if (view === "overview") return <>
    <div className={`student-dashboard${!loading && !error && today.length > 0 ? " has-review" : ""}`}>
      {!loading && !error && today.length > 0 && <section className="dashboard-review" aria-label="오늘의 복습 추천">
        <div className="dashboard-heading"><h2>오늘의 복습</h2><a href="#home/today">전체 보기 · {today.length}개</a></div>
        <div className="dashboard-frequency-card"><h3><MathText text={today[0].title}/></h3><p><MathText text={today[0].reviewGoal || "같은 유형의 새 문제로 배운 내용을 확인해요."}/></p>
          {today[0].disabled && <p>{today[0].reason}</p>}
          <button type="button" className="dashboard-start" disabled={!!opening || today[0].disabled} onClick={() => void open(today[0])}>{opening ? "복습을 준비하고 있어요…" : "복습 문제 풀기"}</button>
          {openError && <p role="alert">{openError}</p>}
        </div>
      </section>}
      <nav className="dashboard-shortcuts" aria-label="홈 학습 바로가기">
        <a className="dashboard-shortcut is-today" href="#home/today"><span className="dashboard-shortcut-icon"><Icon name="calendar"/></span><strong>오늘 할 학습</strong>{data && !error && !loading && today.length > 0 && <span className="dashboard-count">복습 {today.length}개</span>}<Icon name="arrow"/></a>
        <a className="dashboard-shortcut" href="#home/continue"><span className="dashboard-shortcut-icon"><Icon name="resume"/></span><strong>이어서 풀기</strong>{data && !error && !loading && ongoing.length > 0 && <span className="dashboard-count">{ongoing.length}개</span>}<Icon name="arrow"/></a>
        <a className="dashboard-shortcut" href="#practice"><span className="dashboard-shortcut-icon"><Icon name="practice"/></span><strong>단원 연습하기</strong><Icon name="arrow"/></a>
      </nav>
      <section className="dashboard-problem" aria-labelledby="dashboard-problem-title"><h2 id="dashboard-problem-title">문제 풀기</h2><BookWriting/><a className="dashboard-start" href="#tutor/new?fresh=1">사진 선택 · 수식 입력</a></section>
      <section className="dashboard-frequency" aria-labelledby="dashboard-frequency-title"><div className="dashboard-heading"><h2 id="dashboard-frequency-title"><Icon name="tutor"/>자주 질문한 유형</h2><a href="#home/types">전체 보기</a></div><div className="dashboard-frequency-card">{state}{!loading && !error && (groups.length ? <ol>{groups.slice(0,3).map((g,i) => <li key={g.code}><a href={`#home/types/${g.code}`}><span className="dashboard-rank">{i+1}</span><strong><MathText text={g.title}/></strong><span>{g.count}문제</span></a></li>)}</ol> : <div className="dashboard-empty"><p>아직 질문한 문제가 없어요</p><span>첫 문제를 질문하면 여기에 유형이 쌓여요.</span></div>)}</div></section>
    </div>
    <HomeOverview userId={userId} />
  </>;

  return <div className="dashboard-detail"><div className="dashboard-heading"><a href="#home">← 홈으로</a>{refresh}</div>{state}
      <p className="dashboard-description">직접 질문한 문제 수예요. 유형을 선택하면 관련 문제를 볼 수 있어요.</p>
      {!loading && !error && !groups.length && <Empty title="아직 질문한 문제가 없어요"/>}
      <div className="dashboard-type-list">{!error && groups.map(g => <a key={g.code} className={selected?.code === g.code ? "is-selected" : ""} aria-current={selected?.code === g.code ? "true" : undefined} href={`#home/types/${g.code}`}><MathText text={g.title}/><span>{g.count}문제</span></a>)}</div>
      {selected && <section className="dashboard-study-list"><h2><MathText text={selected.title}/></h2>{selected.sessions.map(s => <a className="dashboard-study-item" href={`#tutor/${s.id}`} key={s.id}><span className="dashboard-stage">{sessionResultLabel(s)}</span><LearningMath text={s.target_text}/><span className="dashboard-open">문제와 기록 보기 →</span></a>)}</section>}
    <a className="dashboard-legacy" href="#history/solutions">사진·수식으로 등록한 기존 문제 기록 보기 →</a>
  </div>;
}

function Empty({title}:{title:string}) {return <div className="dashboard-empty dashboard-empty-card"><p>{title}</p><a className="dashboard-start" href="#tutor/new?fresh=1">새 문제 질문하기</a></div>;}
