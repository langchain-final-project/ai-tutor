import { useEffect, useRef, useState } from "react";
import { ApiError, auth } from "./auth";
import { watchWebSession } from "./web-session";
import type { Profile } from "./auth";
import { AccountSettings } from "./AccountSettings";
import { SolutionWorkspace } from "./SolutionWorkspace";
import { TutorWorkspace } from "./TutorWorkspace";
import { PracticeArea } from "./PracticeArea";
import { DiagnosticLearning } from "./DiagnosticLearning";
import { WebLearning } from "./WebLearning";
import { LevelTestScreen } from "./LevelTestScreen";
import { levelTestReturnHref } from "./conceptLinks";
import { levelTestItemToken, levelTestRouteToken, readLevelTestPractice } from "./level-test-api";
import logo from "./assets/didgo.svg";
import "./home.css";
import "./solution-workspace.css";

import { StudentIcon as Icon } from "./StudentIcon";
import { studyOrigin } from "./web-study-navigation";
import { StudentHome, type HomeView } from "./StudentHome";

type Category = {
  id: "home" | "tutor" | "practice" | "history" | "settings" | "level-test" | "diagnostic";
  label: string;
  title?: string;
  children?: readonly { id: string; label: string }[];
};

const categories: readonly Category[] = [
  { id: "home", label: "홈", title: "오늘은 무엇을 풀어볼까요?" },
  { id: "tutor", label: "질문하기", title: "질문하기" },
  {
    id: "practice", label: "단원 연습", children: [
      { id: "grades", label: "중간·기말고사 대비하기" },
      { id: "concepts", label: "개념과 예제 익히기" },
    ],
  },
  {
    id: "history", label: "내 학습", children: [
      { id: "analysis", label: "학습 기록" },
      { id: "notes", label: "복습 노트" },
      { id: "tests", label: "테스트 결과" },
    ],
  },
  { id: "diagnostic", label: "틀린 유형 연습하기", title: "틀린 유형 연습하기" },
  { id: "settings", label: "설정" },
  { id: "level-test", label: "레벨 테스트" },
];
const mainNavigation = categories.filter((entry): entry is Category & { id: "home" | "tutor" | "practice" | "history" } => entry.id === "home" || entry.id === "tutor" || entry.id === "practice" || entry.id === "history");

function getSelection() {
  if (/^#history\/questions(?:\/|$)/.test(location.hash)) {
    history.replaceState(history.state, "", location.hash.replace(/^#history\/questions/, "#history/solutions"));
  }
  const [categoryId, itemId, submissionId, sourceId, conceptId, previousId] = location.hash.slice(1).split("?")[0].split("/");
  const category = categories.find(({ id }) => id === categoryId) ?? categories[0];
  const item = category.children?.find(({ id }) => id === itemId);
  const inHistory = category.id === "history" && itemId === "solutions";
  const fromTutor = category.id === "practice" && item?.id === "concepts" && !!conceptId;
  const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const homeView: HomeView = category.id === "home" && ["today", "continue", "types"].includes(itemId) ? itemId as HomeView : "overview";
  const tutorOrigin = category.id === "tutor" || fromTutor ? studyOrigin(params.get("origin")) : undefined;
  return { category, item, legacyHistory: inHistory, homeView, tutorOrigin, homeType: homeView === "types" ? submissionId : undefined,
    submissionId: inHistory && submissionId !== "from-photo" ? submissionId ?? null : null,
    sourcePhotoId: inHistory && submissionId === "from-photo" ? sourceId ?? "" : null,
    tutorSessionId: category.id === "tutor" && itemId && !["new", "from-photo", "from-submission"].includes(itemId) ? itemId : null,
    tutorSourceId: category.id === "tutor" && (itemId === "from-photo" || itemId === "from-submission") ? submissionId ?? "" : null,
    returnTutorId: fromTutor && /^[1-9]\d*$/.test(previousId ?? "") && Number.isSafeInteger(Number(previousId)) ? previousId : undefined,
    levelTestId: category.id === "level-test" ? levelTestRouteToken(itemId) : undefined,
    levelTestItem: category.id === "level-test" ? levelTestItemToken(params.get("item")) : undefined,
    returnLevelTest: fromTutor && previousId === "level-test" ? levelTestReturnHref(params) : undefined,
    diagnostic: category.id === "diagnostic" ? readLevelTestPractice(itemId, params) : undefined,
  };
}

export function HomePage({ loginUrl, adminUrl }: { loginUrl: string; adminUrl: string }) {
  const content = useRef<HTMLElement | null>(null);
  const canLeaveLevelTest = useRef<(() => boolean) | null>(null);
  const [selection, setSelection] = useState(getSelection);
  const [expanded, setExpanded] = useState<Category["id"] | null>(
    () => selection.category.children ? selection.category.id : null,
  );
  const [session, setSession] = useState<Profile | "checking" | "unavailable">("checking");
  const [canOpenAdmin, setCanOpenAdmin] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let stop: (() => void) | undefined;
    auth.profile(controller.signal).then((profile) => {
      if (controller.signal.aborted) return;
      stop = watchWebSession(profile.user_id, () => {
        controller.abort();
        setSession("checking");
        setCanOpenAdmin(false);
        location.replace(loginUrl);
      });
      setSession(profile);
      auth.adminSession(controller.signal).then(() => {
        if (!controller.signal.aborted) setCanOpenAdmin(true);
      }).catch(() => {
        // 서버 권한 확인 전 관리자 링크 숨김
      });
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        location.replace(loginUrl);
      } else {
        setSession("unavailable");
      }
    });
    return () => { controller.abort(); stop?.(); };
  }, [loginUrl]);

  useEffect(() => {
    function syncSelection(event: HashChangeEvent) {
      // 미저장 답안의 이탈을 취소하면 시험 화면을 유지하고 주소만 복원
      if (canLeaveLevelTest.current?.() === false) {
        history.replaceState(history.state, "", event.oldURL);
        return;
      }
      const next = getSelection();
      setSelection(next);
      if (next.category.children) setExpanded(next.category.id);
    }
    window.addEventListener("hashchange", syncSelection);
    return () => window.removeEventListener("hashchange", syncSelection);
  }, []);

  const { category, item } = selection;
  const homeTitles = { overview: "오늘은 무엇을 공부할까요?", today: "오늘 할 학습", continue: "이어서 풀기", types: "자주 질문한 유형" };
  const title = category.id === "home" ? homeTitles[selection.homeView] : selection.legacyHistory ? "학습 풀이 기록" : category.id === "history" ? "내 학습" : item?.label ?? category.title ?? category.label;
  useEffect(() => { content.current?.scrollTo({ top: 0 }); }, [category.id, item?.id, selection.homeView]);
  const profile = typeof session === "object" ? session : null;
  const workspaceView = selection.legacyHistory ? "solutions" : null;
  const inSettings = category.id === "settings";

  return (
    <div className="student-page">
      <a className="student-skip" href="#student-title" onClick={event => { event.preventDefault(); document.getElementById("student-title")?.focus(); }}>본문으로 바로가기</a>
      <header className="student-header">
        <a className="student-brand" href="#home" aria-label="딛고 학습 홈"><img src={logo} alt="" /></a>
        <span className="student-header-title">{category.id === "home" && selection.homeView !== "overview" ? title : category.id === "tutor" && selection.tutorOrigin === "today" ? "오늘 할 학습" : category.label}</span>
        <div className="student-header-actions">
          <span className="subject">중학 수학</span>
          {profile && <a className="student-settings-link" href="#settings" aria-label="설정" aria-current={inSettings ? "page" : undefined}><Icon name="settings" /></a>}
          {canOpenAdmin && <a className="student-admin-link" href={adminUrl}>관리자 페이지</a>}
        </div>
      </header>

      {profile && (
        <>
          <nav className="student-sidebar" aria-label="웹 주요 메뉴">
            <ul>
              {mainNavigation.map((entry) => (
                <li key={entry.id}>
                  {entry.children ? (
                    <>
                      <button className={`student-menu-entry${category.id === entry.id ? " is-active" : ""}`} type="button" aria-expanded={expanded === entry.id}
                        aria-controls={`student-menu-${entry.id}`}
                        onClick={() => {
                          setExpanded((open) => open === entry.id ? null : entry.id);
                          if (category.id !== entry.id) location.hash = entry.id;
                        }}>
                        <Icon name={entry.id} />{entry.label}<span className="student-disclosure"><Icon name="chevron" /></span>
                      </button>
                      <ul className="student-submenu" id={`student-menu-${entry.id}`} hidden={expanded !== entry.id}>
                        {entry.children.map((child) => (
                          <li key={child.id}>
                            <a href={`#${entry.id}/${child.id}`} aria-current={category.id === entry.id && item?.id === child.id ? "page" : undefined}>
                              {child.label}
                            </a>
                          </li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <a className="student-menu-entry" href={`#${entry.id}`} aria-current={category.id === entry.id ? "page" : undefined}>
                      <Icon name={entry.id} />{entry.label}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </nav>
          <nav className="student-tabs" aria-label="앱 주요 메뉴">
            {mainNavigation.map((entry) => (
              <a key={entry.id} href={`#${entry.id}`} aria-current={category.id === entry.id ? "page" : undefined}>
                <Icon name={entry.id} />{entry.label}
              </a>
            ))}
          </nav>
        </>
      )}

      <main ref={content} className={`student-content${category.id === "home" && selection.homeView === "overview" ? " student-content--home" : ""}${inSettings ? " student-content--settings" : ""}${category.id === "history" && !selection.legacyHistory ? " student-content--learning" : ""}${category.id === "tutor" ? " student-content--question" : ""}${category.id === "practice" ? " student-content--practice" : ""}${category.id === "home" && (selection.homeView === "today" || selection.homeView === "continue") ? " student-content--study" : ""}`} aria-labelledby="student-title">
        {category.id === "home" && selection.homeView === "overview" && <p className="home-overview-eyebrow">학습 홈</p>}
        <h1 id="student-title" tabIndex={-1}>{title}</h1>
        {session === "checking" && <p role="status">로그인 상태를 확인하고 있어요.</p>}
        {session === "unavailable" && (
          <div className="student-settings">
            <p className="error" role="alert">로그인 상태를 확인할 수 없어요.</p>
            <button type="button" className="primary" onClick={() => location.reload()}>다시 시도</button>
          </div>
        )}
        {profile && (
          <>
            {category.id !== "practice" && category.id !== "history" && !item && category.children && (
              <nav className="student-category-links" aria-label={`${category.label} 하위 메뉴`}>
                {category.children.map((child) => (
                  <a key={child.id} href={`#${category.id}/${child.id}`}>
                    <span>{child.label}</span><Icon name="chevron" />
                  </a>
                ))}
              </nav>
            )}
            {category.id === "diagnostic" && <DiagnosticLearning
              key={`${profile.user_id}:${selection.diagnostic?.assessmentId ?? "list"}:${selection.diagnostic?.roundId ?? ""}:${selection.diagnostic?.typeCode ?? ""}:${selection.diagnostic?.conceptId ?? ""}`}
              entry={selection.diagnostic}
            />}
            {category.id === "level-test" && <LevelTestScreen
              key={profile.user_id} userId={profile.user_id} id={selection.levelTestId}
              returnItem={selection.levelTestItem} loginUrl={loginUrl} canLeave={canLeaveLevelTest}
            />}
            {category.id === "home" && <StudentHome key={`${profile.user_id}:${selection.homeView}`} view={selection.homeView} typeCode={selection.homeType} loginUrl={loginUrl} userId={profile.user_id} />}
            {workspaceView && <SolutionWorkspace
              key={`${profile.user_id}:${workspaceView}:${selection.submissionId ?? "list"}:${selection.sourcePhotoId ?? ""}`}
              view={workspaceView} submissionId={selection.submissionId} loginUrl={loginUrl}
              sourcePhotoId={selection.sourcePhotoId}
            />}
            {category.id === "tutor" && <TutorWorkspace
              key={`${profile.user_id}:${selection.tutorSessionId ?? "new"}:${selection.tutorSourceId ?? ""}`}
              sessionId={selection.tutorSessionId} sourceSubmissionId={selection.tutorSourceId}
              loginUrl={loginUrl} userId={profile.user_id} origin={selection.tutorOrigin} freshStart={new URLSearchParams(location.hash.split("?")[1] ?? "").get("fresh") === "1"}
            />}
            {category.id === "practice" && <PracticeArea key={profile.user_id} userId={profile.user_id} returnTutorId={selection.returnTutorId} returnTutorOrigin={selection.tutorOrigin} returnLevelTest={selection.returnLevelTest} />}
            {category.id === "history" && !selection.legacyHistory && <WebLearning key={profile.user_id} userId={profile.user_id} loginUrl={loginUrl} />}
            {inSettings && <AccountSettings key={profile.user_id} loginUrl={loginUrl} email={profile.email} userId={profile.user_id} />}
          </>
        )}
      </main>
    </div>
  );
}
