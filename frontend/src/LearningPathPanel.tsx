import { useEffect, useRef, useState } from "react";
import { ApiError } from "./auth";
import { learningPathApi, learningPathMessage, readLearningState } from "./api/learningPath";
import type { LearningAvailability, LearningPath } from "./api/learningPath";
import type { TutorSnapshot } from "./api/tutorSession";
import { pathMessage } from "./tutor-session-copy";
import { ReviewRounds } from "./ReviewRounds";
import { studyDateLabel } from "./student-home-model";
import { studyTutorHref, studyListHref, type StudyOrigin } from "./web-study-navigation";
import { webLearningFlow } from "./web-learning-flow";
import { tutorConceptHref } from "./conceptLinks";
import { TutorText } from "./components/TutorText";

const phaseLabels: Record<string, string> = {
  remediation: "개념 보충", practice: "유사 문제 연습", independent: "독립 풀이", review_due: "복습 대기", review: "복습",
};
const outcomeLabels: Record<string, string> = {
  pending: "풀이 전", in_progress: "학습 중", incorrect: "다시 시도", undetermined: "확인 필요",
  review_tutoring_complete: "기존 튜터링 복습 완료", independent_assisted_complete: "도움을 받아 풀이 완료", practice_complete: "연습 풀이 확인", independent_pass: "이번 독립 풀이 확인", review_pass: "이번 복습 풀이 확인",
  review_assisted_complete: "도움을 받아 복습 완료", assisted_complete: "도움을 받아 해결", activity_changed: "문항 변경 후 다시 배정",
};
function dueLabel(value?: string | null) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function needsLogin(error: unknown, loginUrl: string) {
  if (error instanceof ApiError && error.status === 401) { location.replace(loginUrl); return true; }
  return error instanceof Error && error.name === "AbortError";
}

export type LearningPathStatus = "idle" | "busy" | "failed";
type LearningPathProps = {
  origin?: StudyOrigin;
  snapshot: TutorSnapshot;
  disabled: boolean;
  loginUrl: string;
  verified?: boolean;
  alternative?: boolean;
  compact?: boolean;
  conceptsOnly?: boolean;
  refreshKey?: number;
  onStatusChange?: (status: LearningPathStatus) => void;
};

export function LearningPathPanel({ snapshot, disabled, loginUrl, verified = false, alternative = false,
  compact = false, conceptsOnly = false, origin, refreshKey, onStatusChange }: LearningPathProps) {
  const [path, setPath] = useState<LearningPath | null>(null);
  const [availability, setAvailability] = useState<LearningAvailability | null>(null);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [information, setInformation] = useState("");
  const [refresh, setRefresh] = useState(0);
  const busy = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const alive = useRef(false);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; mutation.current?.abort(); };
  }, []);
  useEffect(() => {
    onStatusChange?.(loading || pending ? "busy" : error ? "failed" : "idle");
    return () => onStatusChange?.("idle");
  }, [loading, pending, error, onStatusChange]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(""); setInformation("");
    readLearningState(snapshot.id, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      setPath(result.path);
      setAvailability(result.availability);
    }).catch(reason => {
      if (!controller.signal.aborted && !needsLogin(reason, loginUrl)) setError(learningPathMessage(reason));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [snapshot.id, snapshot.revision, snapshot.type_match?.crosscheck?.status, snapshot.type_match?.selected_type?.source_topic_code, refresh, refreshKey, loginUrl]);

  async function advance() {
    if (busy.current || disabled || !snapshot.is_current) return;
    busy.current = true; setPending(true); setError(""); setInformation("");
    const controller = new AbortController();
    mutation.current = controller;
    try {
      if (path?.next_action.alternative_practice) {
        if (!alternative) return;
        const next = await webLearningFlow.replaceAssessment(path, snapshot.id, controller.signal);
        if (!alive.current) return;
        setPath(next);
        if (next.active_session_id && next.active_session_id !== snapshot.id)
          location.hash = studyTutorHref(next.active_session_id, origin);
        return;
      }
      const opened = await webLearningFlow.advance(snapshot.id,path,!!availability?.remediation_suggestion,controller.signal);
      if (!alive.current) return;
      setPath(opened.path);
      if (opened.legacy) setInformation("현재 서버에서는 기존 웹의 복습 방식으로 이어져요.");
      if (opened.sessionId && opened.sessionId !== snapshot.id) location.hash = studyTutorHref(opened.sessionId,origin);
    } catch (reason) {
      if (!alive.current || needsLogin(reason, loginUrl)) return;
      if (reason instanceof ApiError && reason.status === 422) setInformation(learningPathMessage(reason));
      else setError(learningPathMessage(reason));
    } finally {
      busy.current = false;
      if (alive.current) setPending(false);
      if (mutation.current === controller) mutation.current = null;
    }
  }

  async function openBank(questionId: string) {
    if (busy.current || disabled || !snapshot.is_current) return;
    busy.current = true; setPending(true); setError("");
    const controller = new AbortController();
    mutation.current = controller;
    try {
      const opened = await learningPathApi.openBankRecommendation(snapshot.id, questionId, controller.signal, true);
      if (alive.current) {
        if (opened.session_id) location.hash = studyTutorHref(opened.session_id, origin);
        else if (opened.review_required) location.assign(`/review?submission=${opened.submission_id}`);
        else throw new Error("다음 문제를 준비하지 못했어요. 다시 시도해 주세요.");
      }
    } catch (reason) {
      if (alive.current && !needsLogin(reason, loginUrl)) setError(learningPathMessage(reason));
    } finally {
      busy.current = false;
      if (alive.current) setPending(false);
      if (mutation.current === controller) mutation.current = null;
    }
  }

  const eligible = verified || alternative;
  const blocked = disabled || loading || pending || !!error || !snapshot.is_current || (!!snapshot.alternative_practice && !alternative)
    || (!!path?.next_action.alternative_practice && (!alternative || path.active_session_id !== snapshot.id));
  const dueAt = path?.mobile_review?.due_at ?? path?.review_due_at ?? path?.next_action.available_at;
  const due = dueLabel(dueAt);
  const finishedHere = path?.mobile_review?.last_completed_session_id === snapshot.id ||
    path?.history.some(item => item.session_id === snapshot.id && item.status === "completed" &&
      (item.outcome.code === "review_tutoring_complete" || item.outcome.code === "independent_pass" || item.outcome.code === "independent_assisted_complete" || item.outcome.code === "review_pass" || item.outcome.code === "review_assisted_complete"));
  const related = (path?.concept_links ?? availability?.concept_links ?? [])
    .find(card => tutorConceptHref(card.concept_id, snapshot.id, origin));
  const shortcut = related && snapshot.is_current && !loading && !error && (
    <a className="q-concept-shortcut" href={tutorConceptHref(related.concept_id,snapshot.id,origin)!}>
      <TutorText inline text={related.title} /><span>개념과 예제 보기 →</span>
    </a>
  );
  if (conceptsOnly) return <>{!disabled && shortcut}</>;
  if (compact) {
    const finished = !loading && path && finishedHere && (path.phase === "review_due" || path.status === "completed");
    const bankQuestion = availability?.bank_recommendations?.items[0];
    const continuing = path?.active_session_id && path.active_session_id !== snapshot.id;
    const canAdvance = path ? (eligible || path.phase === "remediation") && path.next_action.available
      : !!bankQuestion || !!availability?.remediation_suggestion || !!availability?.available;
    return <div className="q-learning-actions" aria-busy={loading || pending}>
      {loading && <p className="q-caption" role="status">저장된 학습 경로를 확인하고 있어요…</p>}
      {error && <div role="alert"><p>{error}</p><button type="button" className="q-text-button" disabled={pending} onClick={() => setRefresh(value => value + 1)}>학습 경로 다시 확인</button></div>}
      {!path?.remediation && shortcut}
      {information && <p className="q-caption" role="status">{information}</p>}
      {finished ? <>
        <p className="q-caption">{path.status === "completed" || path.mobile_review?.status === "completed" ? "이 학습의 복습 일정이 모두 끝났어요." : dueAt ? `다음 복습 예정일 · ${studyDateLabel(dueAt)}` : "이번 풀이를 저장했어요."}</p>
        <a className="q-button is-yellow" href={studyListHref(origin ?? (snapshot.attempt_mode === "review" ? "today" : undefined))}>{origin === "learning" ? "내 학습으로" : origin === "continue" ? "이어서 풀기 목록으로" : snapshot.attempt_mode === "review" ? "오늘 할 학습으로" : "홈으로"}</a>
      </> : <>
        {path?.phase === "remediation" && path.remediation && <div className="tutor-remediation">
          <h3><TutorText inline text={path.remediation.title} /></h3><TutorText text={path.remediation.text}/>
          {path.remediation.concept_cards?.map(card => <details key={card.concept_id} className="tutor-details"><summary><TutorText inline text={card.title} /></summary><p><TutorText inline text={card.definition} /></p>
            {!!card.rules?.length && <ul>{card.rules.map(rule => <li key={rule}><TutorText inline text={rule} /></li>)}</ul>}
            <ConceptLink conceptId={card.concept_id} sessionId={snapshot.id} origin={origin}/>
          </details>)}
        </div>}
        {continuing ? <a className="q-button is-yellow" href={studyTutorHref(path.active_session_id!, origin)}>비슷한 문제 더 풀어보기</a>
          : !loading && canAdvance && <button type="button" className="q-button is-yellow" disabled={blocked} onClick={() => void (bankQuestion && !path ? openBank(bankQuestion.question_id) : advance())}>{pending ? "문제를 준비하고 있어요…" : "비슷한 문제 더 풀어보기"}</button>}
        {!loading && !error && !canAdvance && !continuing && <p className="q-caption" role="status">{path?.next_action.reason ? pathMessage(path.next_action.reason) : (snapshot.state.visual_tutoring?.status === "completed" && availability?.reason?.startsWith("원본 표에서") ? "비슷한 문제를 추천하려면 원본 표의 도수를 추가로 확인해야 해요." : availability?.reason)}</p>}
        {path && !path.next_action.available && <button type="button" className="q-text-button" disabled={loading || pending} onClick={() => setRefresh(value => value + 1)}>학습 경로 새로 확인</button>}
      </>}
    </div>;
  }
  if (!loading && path && finishedHere && (path.phase === "review_due" || path.status === "completed")) {
    const review = snapshot.attempt_mode === "review";
    const count = path.mobile_review?.review_count ?? path.review_count ?? 0;
    const completed = path.mobile_review?.status === "completed" || path.status === "completed";
    return <section className="solution-card study-completion">
      <h3>{completed ? "세 번의 복습을 모두 마쳤어요" : review ? `${count}차 복습을 마쳤어요` : "독립 풀이를 마쳤어요"}</h3>
      {review && <ReviewRounds completed={count}/>}
      {completed ? <p className="study-caption">이 학습의 복습 일정이 모두 끝났어요.</p>
        : dueAt && <p className="study-caption">다음 복습 예정일 · {studyDateLabel(dueAt)}</p>}
      <a className={`study-action${review ? " is-review" : ""}`} href={studyListHref(origin ?? (review ? "today" : undefined))}>{origin === "learning" ? "내 학습으로" : origin === "continue" ? "이어서 풀기 목록으로" : review ? "오늘 할 학습으로" : "홈으로"}</a>
      <details className="study-completion-details"><summary>저장된 학습 경로 보기</summary><a href={studyTutorHref(path.source_session_id,origin)}>처음 질문한 문제</a>{path.history.map(item => <a key={item.session_id} href={studyTutorHref(item.session_id,origin)}>{phaseLabels[item.mode] ?? "학습"} · {outcomeLabels[item.outcome.code] ?? "저장된 풀이"}</a>)}</details>
    </section>;
  }
  return <section className="solution-card tutor-learning-path" aria-busy={loading || pending}>
    <h2>{path?.mobile_review?.status === "completed" ? "복습을 모두 마쳤어요" : "다음 학습"}</h2>
    {alternative && <p className="solution-help">새 문제를 직접 풀어 보세요. 이번 검토만으로 복습이 완료되지는 않아요.</p>}
    {!path?.remediation && shortcut}
    {path && <p className="solution-help">개념 보충 → 유사 문제 → 독립 풀이 → 복습을 작은 학습 경로로 이어가요.</p>}
    {loading && <p role="status">저장된 학습 경로를 확인하고 있어요…</p>}
    {error && <div className="solution-notice is-error" role="alert"><p>{error}</p>
      <button type="button" className="solution-button is-secondary" disabled={pending} onClick={() => setRefresh((value) => value + 1)}>학습 경로 다시 확인</button></div>}
    {information && <p className="solution-notice" role="status">{information}</p>}
    {path ? <>
      <p><strong><TutorText inline text={path.type.name} /></strong> · {phaseLabels[path.phase] ?? "다음 학습 확인"}</p>
      {snapshot.type_match?.selected_type?.source_topic_code && snapshot.type_match.selected_type.source_topic_code !== path.type.code &&
        <p className="solution-help">이번에 선택한 식에 맞는 연습 유형으로 이어가요. 원문의 참고 유형과 다를 수 있어요.</p>}
      <p className="solution-help"><TutorText inline text={pathMessage(path.next_action.reason)} /></p>
      {path.remediation && <div className="tutor-remediation">
        <h3><TutorText inline text={path.remediation.title} /></h3><TutorText text={path.remediation.text}/>
        {path.remediation.concept_cards?.map((card) => <details key={card.concept_id} className="tutor-details">
          <summary><TutorText inline text={card.title} /></summary>
          <p><TutorText inline text={card.definition} /></p>
          {!!card.rules?.length && <ul>{card.rules.map((rule) => <li key={rule}><TutorText inline text={rule} /></li>)}</ul>}
          <ConceptLink conceptId={card.concept_id} sessionId={snapshot.id} origin={origin} />
        </details>)}
      </div>}
      {due && <p className="solution-help">복습 예정: {due}</p>}
      {path.source_session_id !== snapshot.id && <a className="solution-inline-link" href={studyTutorHref(path.source_session_id,origin)}>처음 문제와 학습 경로 보기 →</a>}
      {path.active_session_id && path.active_session_id !== snapshot.id && <a className="solution-button is-secondary" href={studyTutorHref(path.active_session_id,origin)}>진행 중인 학습 열기</a>}
      {<button type="button" className="solution-button" disabled={blocked || !eligible && path.phase !== "remediation" || !path.next_action.available} onClick={() => void advance()}>{pending ? "학습을 준비하고 있어요…" : path.next_action.label.replace("보충 확인 후 유사 문제 풀기","비슷한 문제 풀기").replace("새 문제 도움 없이 풀기","힌트 없이 풀기")}</button>}
      {!path.next_action.available && <button type="button" className="solution-button is-secondary" disabled={loading || pending} onClick={() => setRefresh((value) => value + 1)}>학습 경로 새로 확인</button>}
      {!!path.history.length && <details className="tutor-details"><summary>학습 경로와 풀이 이력</summary>
        <ol className="tutor-path-history">{path.history.map((item) => <li key={item.session_id}>
          <a href={studyTutorHref(item.session_id,origin)}>{phaseLabels[item.mode] ?? "학습"} · {outcomeLabels[item.outcome.code] ?? "학습 결과 확인"}</a>
          <TutorText text={item.question_text} />{item.selection_reason && <p className="solution-help"><TutorText inline text={item.selection_reason} /></p>}
        </li>)}</ol></details>}
      <p className="solution-help">독립 풀이와 복습은 이번 문제에서의 수행 기록이에요. 개념 전체의 숙달 여부는 더 많은 학습으로 확인해요.</p>
    </> : !loading && availability && (availability.bank_recommendations?.items.length ? <>
      <p className="solution-help">비슷한 유형의 문제를 한 번 더 풀어볼까요?</p>
      <button type="button" className="solution-button" disabled={blocked}
        onClick={() => void openBank(availability.bank_recommendations!.items[0].question_id)}>
        {pending ? "문제를 준비하고 있어요…" : alternative ? "대체 문제로 검산하기" : "비슷한 문제 풀기"}
      </button>
    </> : availability.remediation_suggestion ? <>
      <p className="solution-notice" role="status"><TutorText inline text={availability.remediation_suggestion} /></p>
      <button type="button" className="solution-button" disabled={blocked} onClick={() => void advance()}>
        {pending ? "학습을 준비하고 있어요…" : "보충 학습 보기"}
      </button>
    </> : availability.available ? <>
      {eligible ? <><p className="solution-help">현재 문제의 결과를 바탕으로 지원되는 유형의 다음 학습을 확인할 수 있어요.</p>
        <button type="button" className="solution-button" disabled={blocked} onClick={() => void advance()}>{pending ? "학습을 준비하고 있어요…" : alternative ? "대체 문제로 검산하기" : "비슷한 문제 풀기"}</button></> :
        <details className="tutor-details"><summary>막힌 개념부터 보충할래요</summary>
          <p className="solution-help">현재 문제가 어렵다면 지원되는 유형에서 개념을 보충하고 다른 유사 문제로 연습할 수 있어요.</p>
          <button type="button" className="solution-button is-secondary" disabled={blocked} onClick={() => void advance()}>{pending ? "학습을 준비하고 있어요…" : "보충 학습 시작하기"}</button>
        </details>}
    </> : <p className="solution-help" role="status">
      {snapshot.state.visual_tutoring?.status === "completed" && availability.reason?.startsWith("원본 표에서")
        ? "비슷한 문제를 추천하려면 원본 표의 도수를 추가로 확인해야 해요."
        : availability.reason}
    </p>)}
  </section>;
}

function ConceptLink({ conceptId, sessionId, origin }: { conceptId: string; sessionId: number; origin?: StudyOrigin }) {
  const href = tutorConceptHref(conceptId, sessionId, origin);
  return href ? <a className="solution-inline-link" href={href}>개념 설명과 예제 보기 →</a> : null;
}

export function LearningPathList({ loginUrl }: { loginUrl: string }) {
  const [paths, setPaths] = useState<LearningPath[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    learningPathApi.list(controller.signal).then((value) => { if (!controller.signal.aborted) setPaths(value); }).catch((reason) => {
      if (!needsLogin(reason, loginUrl) && !controller.signal.aborted) setError(learningPathMessage(reason));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refresh, loginUrl]);
  return <section className="solution-card tutor-learning-path"><h2>이어가는 학습 경로</h2>
    {loading && <p role="status">학습 경로를 불러오고 있어요…</p>}
    {error && <><p className="solution-help" role="status">{error}</p><button type="button" className="solution-button is-secondary" onClick={() => setRefresh((value) => value + 1)}>다시 확인</button></>}
    {!loading && !error && !paths.length && <p className="solution-empty">문제를 푼 뒤 유사 문제와 독립 풀이를 이어갈 수 있어요.</p>}
    <ul className="solution-list">{paths.map((path) => <li key={path.id}><a className="solution-list-item" href={`#tutor/${path.active_session_id ?? path.source_session_id}`}>
      <span><TutorText inline text={path.type.name} /> · {phaseLabels[path.phase] ?? "학습 경로"}</span>
      <span className="solution-meta"><TutorText inline text={pathMessage(path.next_action.reason)} />{dueLabel(path.next_action.available_at) && ` · 복습 예정 ${dueLabel(path.next_action.available_at)}`}</span>
    </a></li>)}</ul>
  </section>;
}
