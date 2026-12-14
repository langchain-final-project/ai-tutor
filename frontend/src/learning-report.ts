// One read-only interpretation of saved evidence for the browser and the native app.
import type { LearningPath as WebPath } from './api/learningPath';
import type { TutorEvent as WebEvent, TutorSnapshot as WebSession } from './api/tutorSession';
import { continueStudy, isReviewFinished, questionFrequency, todayStudy, type HomeStudyItem as StudyItem } from './student-home-model.ts';
import { tutoringStatus } from './tutoring-status.ts';
import { learningCopy, learningReason } from './learning-copy.ts';
import { reviewSteps, reviewWork } from './learning-review.ts';
import { dateKey, recordTimestamp, studyTimestamp, formatRecordDate, weekDays } from './learning-dates.ts';

type State = Pick<WebSession['state'], 'solved'|'learning_status'|'independent_verified'|'assisted'|'answer_revealed'|'hint_count'> & {
  session_end?: { reason: string };
  visual_tutoring?: { status: string; outcome?: string };
  photo_explanations_viewed?: number;
};
type TutorEvent = Pick<WebEvent, 'id'|'intent'|'student_text'|'steps'|'created_at'> & {
  verified_complete?: boolean;
  state_after: State;
  response: Pick<WebEvent['response'], 'action'|'message'|'verification'|'tool_supported'>;
};
type Session = Pick<WebSession,'id'|'submission_id'|'created_at'|'attempt_mode'|'learning_context'|'is_current'|'target_text'|'can_submit'> & {
  state: State;
  events: TutorEvent[];
  tutoring_status?: { status: 'completed'|'in_progress'; reason: 'solved'|'student'|null };
  type_match?: { scope?: { grade?: number|null; semester?: number|null; unit_name?: string }|null;
    selected_type?: { source_topic_code: string; source_topic_name: string }|null;
    crosscheck?: { status: string } } | null;
};
type Path = Omit<WebPath, 'review_goal'> & {review_goal?: {description:string}|null};
export type SemesterFilter = 'all' | 'unknown' | `m${number}-s${number}`;
export type Recommendation = { title: string; current: string; goal: string; next: string; button: string; reason?: string; item?: StudyItem };
export type Evidence = { title: string; at?: string; before?: string; hint?: string; after?: string; sessionId: number };
type Activity = Path['history'][number];
const time = (value?: string|null) => studyTimestamp(value) || 0;
const ordered = (s: Session) => [...s.events].sort((a,b) => time(a.created_at)-time(b.created_at) || a.id-b.id);
const complete = (e: TutorEvent) => {
  // The current summary API projects the same verdict used to advance the path.
  // Legacy records and full snapshots still carry the original proof.
  if (typeof e.verified_complete === 'boolean') return e.intent === 'submit' && e.verified_complete;
  const proof = e.response.verification;
  return e.intent === 'submit' && e.state_after?.solved === true && e.response.tool_supported !== false
    && proof?.judgement === 'correct' && proof.completion === 'complete'
    && !proof.first_error_step_id && !proof.earliest_unresolved_step_id;
};
const incorrect = (e: TutorEvent) => e.intent === 'submit' && e.response.verification?.judgement === 'incorrect';
const hintActions = new Set(['first_hint', 'guide', 'error_hint', 'next_step', 'scaffold', 'check_understanding']);
const deliveredHint = (event: TutorEvent) => hintActions.has(event.response.action);
const work = (e: TutorEvent) => reviewSteps(e).join('\n');
const outcomeLabels = {
  answer: '정답을 본 뒤 해결', hint: '힌트 받고 해결', assisted: learningCopy.assisted,
  first: '첫 시도 정답', corrected: '혼자 고친 풀이', continued: '다시 도전해 혼자 해결',
} as const;
type SolveOutcome = keyof typeof outcomeLabels;
const independentActivityLabels = {first:'혼자 풀기', corrected:outcomeLabels.corrected, continued:outcomeLabels.continued};
const independentGrowthLabels = {first:'새 문제 혼자 해결', corrected:'새 문제 풀이를 혼자 고쳤어요', continued:'새 문제에 다시 도전해 혼자 해결'};
const withoutHelp = (outcome: SolveOutcome): outcome is keyof typeof independentActivityLabels => outcome in independentActivityLabels;

function solveOutcome(events: TutorEvent[], solved: TutorEvent): SolveOutcome {
  const before = events.slice(0, events.indexOf(solved));
  if (solved.state_after.answer_revealed || before.some(e => e.response.action === 'answer')) return 'answer';
  if ((solved.state_after.hint_count ?? 0) > 0 || before.some(deliveredHint) || deliveredHint(solved)) return 'hint';
  if (solved.state_after.assisted || solved.state_after.photo_explanations_viewed) return 'assisted';
  if (before.some(e => incorrect(e) && !e.response.verification?.earliest_unresolved_step_id)) return 'corrected';
  return before.some(e => e.intent === 'submit') ? 'continued' : 'first';
}

function activityWasAssisted(activity?: Activity) {
  return activity?.outcome?.assisted ??
    ['assisted_complete', 'review_assisted_complete', 'independent_assisted_complete'].includes(activity?.outcome?.code ?? '');
}

function independentlySolved(s: Session, activity: Activity | undefined, solved: TutorEvent) {
  return s.attempt_mode === 'independent' && activity?.is_new_question === true && !activityWasAssisted(activity)
    && activity.outcome?.independent_verified !== false && solved.state_after.independent_verified === true;
}

function reviewCompleted(path: Path | undefined, activity: Activity | undefined) {
  return activity?.mode === 'review' && activity.status === 'completed'
    && path?.mobile_review?.pending_session_id !== activity.session_id
    && (!activity.outcome?.code || ['review_pass','review_assisted_complete'].includes(activity.outcome.code))
    && activity.outcome?.verified_complete !== false;
}

function helpBadge(session?: Session, activity?: Activity) {
  const state = session?.state;
  if (state?.answer_revealed) return '정답 확인';
  if (state?.hint_count) return `힌트 ${state.hint_count}회`;
  if (state?.assisted || state?.photo_explanations_viewed || activityWasAssisted(activity)
      || state?.visual_tutoring?.outcome === 'completed_with_help') return '도움 사용';
  return '';
}

const solvedStates = new Set(['solved_with_help', 'solved_without_recorded_help', 'independent_verified', 'review_verified']);
function recordCompletion(session: Session) {
  const result = tutoringStatus(session);
  // The home projection omits turns. Require a saved outcome in addition
  // to the solved flag and never override an explicit server status.
  if (!session.tutoring_status && !session.events.length && result.status !== 'completed' &&
      session.state.solved && solvedStates.has(session.state.learning_status ?? '')) {
    return {status:'completed' as const, reason:'solved' as const};
  }
  return result;
}

export function sessionResultLabel(session: Session) {
  const { reason } = recordCompletion(session);
  const state = session.state;
  if (reason === 'student') return learningCopy.ended;
  if (reason === 'solved') {
    const events = ordered(session);
    const solved = events.find(complete);
    if (!solved && state.visual_tutoring?.status === 'completed') return learningCopy.reviewed;
    // Reading the answer after solving does not change how the work was solved.
    const assisted = solved ? !withoutHelp(solveOutcome(events, solved))
      : solvedStates.has(state.learning_status ?? '') ? state.learning_status === 'solved_with_help' : !!helpBadge(session);
    return assisted ? learningCopy.assisted : learningCopy.solo;
  }
  if (state.answer_revealed) return '정답 및 풀이 확인';
  return session.is_current ? '튜터링을 이어서 할 수 있어요' : '이전 버전의 문제 기록';
}

function performance(s: Session) {
  if (tutoringStatus(s).reason === 'student') return '풀이 확인 전 종료';
  const events = ordered(s);
  const solved = s.tutoring_status?.status !== 'in_progress' && events.find(complete);
  if (solved) return outcomeLabels[solveOutcome(events, solved)];
  if (s.tutoring_status?.status !== 'in_progress' && s.state.visual_tutoring?.status === 'completed') return learningCopy.reviewed;
  if (s.state.answer_revealed || events.some(e => e.response.action === 'answer')) return '정답 및 풀이 확인';
  return '풀이 중';
}

export function recordDescription(s: Session) {
  const result = performance(s);
  return result === learningCopy.reviewed ? learningCopy.reviewedMessage : result;
}

function storedSolution(s: Session) {
  const latest = ordered(s).reverse();
  const event = latest.find(complete);
  const answer = latest.find(e => e.intent === 'answer' && e.response.action === 'answer' && !!e.response.message.trim());
  if (event) {
    const result = reviewWork(event,s.target_text);
    if (result.steps.length) return {kind:'verified' as const,text:event.response.message,...result,at:event.created_at,explanation:answer?.response.message};
  }
  if (answer) return {kind:'answer' as const,text:answer.response.message,steps:[],answer:'',checks:[],at:answer.created_at};
  return null;
}

export function createLearningReport<S extends Session, P extends Path>() {
  function originalSessions(sessions: S[]) {
    return sessions.filter(s => !s.learning_context && (!s.attempt_mode || s.attempt_mode === 'practice')).sort((a,b) => time(b.created_at)-time(a.created_at) || b.id-a.id);
  }
  function questionHistory(sessions: S[]) {
    return originalSessions(sessions).map(session => {
      const label = sessionResultLabel(session);
      const status = recordCompletion(session).status === 'completed' ? '완료' : '진행중';
      const reviewed = label === learningCopy.reviewed;
      return { session, status, badge: reviewed ? label : status === '완료' ? '완료' : '진행 중',
        explanation: reviewed ? learningCopy.reviewedMessage : label };
    });
  }
  function learningHistory<T extends {created_at:string;submitted_at?:string|null}>(sessions:S[], tests:T[]) {
    return [
      ...questionHistory(sessions).map(item => ({kind:'tutor' as const, at:item.session.created_at, item})),
      ...tests.map(item => ({kind:'test' as const, at:item.submitted_at ?? item.created_at, item})),
    ].sort((left,right) => time(right.at)-time(left.at));
  }
  function pathType(s: S, path?: P) {
    // Only a usable, current learning path can supply a missing display label.
    // A legacy or disputed type must still be rechecked against the original.
    if (!s.is_current || !path || path.source_session_id !== s.id
        || ['source_changed','activity_changed','needs_type','unavailable'].includes(path.status)
        || (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status))) return undefined;
    return /^[789][12]\d{5}$/.test(path.type.code) ? path.type : undefined;
  }
  function needsTypeReview(s: S) {
    return !s.type_match?.selected_type?.source_topic_name
      || !!s.type_match.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status);
  }
  function semesterOf(s: S, path?: P): SemesterFilter {
    if (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status)) return 'unknown';
    const fallback = !s.type_match?.selected_type && pathType(s, path);
    if (fallback) return `m${Number(fallback.code[0])-6}-s${Number(fallback.code[1])}`;
    const scope = s.type_match?.scope;
    if (scope && typeof scope.grade==='number' && typeof scope.semester==='number' && [1,2,3].includes(scope.grade) && [1,2].includes(scope.semester)) return `m${scope.grade}-s${scope.semester}`;
    const code = s.type_match?.selected_type?.source_topic_code;
    return code && /^[789][12]\d{5}$/.test(code) ? `m${Number(code[0])-6}-s${Number(code[1])}` : 'unknown';
  }
  function scopeLabel(s: S, path?: P) {
    if (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status)) return '유형 재확인 필요';
    const term = semesterOf(s, path);
    const unit = !s.type_match?.selected_type && pathType(s, path) ? undefined : s.type_match?.scope?.unit_name;
    return term === 'unknown' ? '학기·유형 미확인' : `중${term[1]} · ${term[4]}학기${unit ? ' > '+unit : ''}`;
  }
  function titleOf(s: S, path?: P) {
    if (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status)) return '유형 재확인 필요';
    return s.type_match?.selected_type?.source_topic_name || pathType(s, path)?.name || '유형 미확인';
  }
  const questionedTypes = (sessions: S[]) => questionFrequency(sessions);
  function notes(sessions: S[], paths: P[], now=Date.now()) {
    const bySource = new Map(paths.map(p => [p.source_session_id,p]));
    const bySession = new Map(sessions.map(s => [s.id,s]));
    const due = new Set(todayStudy(paths,now).map(p => p.pathId));
    return originalSessions(sessions).map(session => {
      const path = bySource.get(session.id);
      const finished = !!path && isReviewFinished(path);
      const archived = !session.is_current || !!path && ['source_changed','activity_changed'].includes(path.status);
      const ready = !archived && !!path && due.has(path.id);
      const date = reviewDueAt(path);
      const review = path?.history?.slice().reverse().find(h => h.mode === 'review' && h.status === 'completed');
      const help = review ? helpBadge(bySession.get(review.session_id),review) : helpBadge(session);
      const completion = recordCompletion(session);
      const description = completion.reason === 'student' ? learningCopy.ended :
        completion.reason === 'solved' && session.state.visual_tutoring?.status === 'completed' && !session.events.some(complete) ? learningCopy.reviewedMessage :
        completion.reason === 'solved' ? '다음 학습을 이어갈 수 있어요' :
        session.state.answer_revealed ? '정답 및 풀이 확인' : '문제 풀이 진행 중';
      return { session, path, help, title: titleOf(session, path), semester: semesterOf(session, path), needsTypeReview: needsTypeReview(session), scheduled: !!date && !finished && !ready && !archived, status: finished ? '복습 완료' : ready ? '복습할 차례' : '저장한 문제',
        description: finished ? '3차 복습까지 마쳤어요' : archived ? '이전 버전의 문제 기록' : ready ? `${Math.min(3,(path?.mobile_review?.review_count ?? path?.review_count ?? 0)+1)}차 복습 · ${date && dateKey(date)<dateKey(now) ? '지난 복습' : '오늘 예정'}` : date ? `${formatRecordDate(date)} 복습 예정` : description };
    });
  }
  const reviewDueAt = (path?: P) => path?.mobile_review?.due_at ?? path?.review_due_at ?? path?.next_action.available_at;
  function independentSuccess(s: S, paths: P[]) {
    if (s.attempt_mode !== 'independent') return false;
    const events = ordered(s);
    const first = events.find(e => e.intent === 'submit');
    if (!first || !complete(first)) return false;
    const activity = paths.flatMap(p => p.history).find(h => h.session_id === s.id);
    return withoutHelp(solveOutcome(events, first)) && independentlySolved(s, activity, first);
  }

  function completedActivities(sessions: S[], paths: P[]) {
    const bySession = new Map(paths.flatMap(path => path.history.map(activity => [activity.session_id,{activity,path}] as const)));
    return sessions.flatMap(s => {
      const { activity, path } = bySession.get(s.id) ?? {};
      const events = ordered(s);
      const event = events.find(complete);
      const review = s.attempt_mode === 'review';
      const visual = events.find(e => e.intent === 'submit' && (e.response.action === 'tutor_complete' || e.state_after?.visual_tutoring?.status === 'completed'));
      if (!event && visual && s.state.visual_tutoring?.status === 'completed') {
        if (review && !(activity?.status === 'completed' && activity.outcome?.code === 'review_tutoring_complete'
            && path?.mobile_review?.pending_session_id !== s.id)) return [];
        return [{ session: s, event: visual, at: recordTimestamp(activity?.completed_at || visual.created_at || s.created_at),
          kind: review ? '복습 · ' + learningCopy.reviewed : learningCopy.reviewed, review, assisted: !!helpBadge(s,activity),
          verified: false, independent: false }];
      }
      if (!event || (review && !reviewCompleted(path,activity))) return [];
      const outcome = solveOutcome(events, event);
      const assisted = !withoutHelp(outcome) || activityWasAssisted(activity);
      const independent = !assisted && independentlySolved(s, activity, event) && events.find(e => e.intent === 'submit') === event;
      let kind = '연습';
      if (review) kind = assisted ? '복습 · 도움 사용' : '복습';
      else if (withoutHelp(outcome) && independentlySolved(s, activity, event)) kind = independentActivityLabels[outcome];
      else if (!withoutHelp(outcome)) kind = outcomeLabels[outcome];
      else if (assisted) kind = outcomeLabels.assisted;
      return [{session:s,event,at:recordTimestamp(activity?.completed_at || event.created_at),kind,
        verified: true, review, assisted, independent}];
    }).sort((a,b) => time(b.at)-time(a.at));
  }

  function weekSummary<T extends { created_at: string; submitted_at?: string|null }>(
    sessions: S[], paths: P[], tests: T[], now = Date.now(),
  ) {
    const week = weekDays(now);
    const days = new Set(week.map(d => d.date));
    const activities = completedActivities(sessions,paths).filter(a => days.has(dateKey(a.at)));
    const diagnostics = tests.filter(round => days.has(dateKey(round.submitted_at ?? round.created_at)));
    const activeDays = new Set([...activities.map(a => dateKey(a.at)),
      ...diagnostics.map(round => dateKey(round.submitted_at ?? round.created_at))]);
    return { week, activities, diagnostics, activeDays,
      independent: activities.filter(a => a.independent).length,
      assisted: activities.filter(a => a.assisted && a.verified).length,
      reviews: activities.filter(a => a.review).length,
      assistedReviews: activities.filter(a => a.review && a.assisted).length,
      unaided: activities.filter(a => !a.assisted && a.verified).length,
    };
  }
  function growthCards(sessions: S[], paths: P[]){
    const bySession = new Map(sessions.map(s => [s.id,s]));
    return paths.flatMap(path => {
      const source = bySession.get(path.source_session_id); if (!source) return [];
      const evidence: Evidence[] = [];
      const sourceEvents = ordered(source);
      const wrong = sourceEvents.find(incorrect);
      if (wrong) evidence.push({title:'다시 살펴본 풀이',at:recordTimestamp(wrong.created_at),before:work(wrong),hint:deliveredHint(wrong)?wrong.response.message:undefined,sessionId:source.id});
      const corrected = sourceEvents.find(e => complete(e) && (!wrong || time(e.created_at) >= time(wrong.created_at)));
      if (corrected) {
        const hint = sourceEvents.slice(0, sourceEvents.indexOf(corrected)).reverse().find(deliveredHint);
        evidence.push({title:outcomeLabels[solveOutcome(sourceEvents, corrected)],at:recordTimestamp(corrected.created_at),before:wrong?work(wrong):undefined,hint:hint?.response.message,after:work(corrected),sessionId:source.id});
      }
      for (const h of path.history) {
        const s = bySession.get(h.session_id);
        if (!s) continue;
        const events = ordered(s);
        const pass = events.find(complete);
        if (!pass) continue;
        const outcome = solveOutcome(events, pass);
        if (withoutHelp(outcome) && independentlySolved(s, h, pass)) {
          const title = independentGrowthLabels[outcome];
          evidence.push({title,at:recordTimestamp(pass.created_at),after:work(pass),sessionId:s.id});
        }
        if (h.mode === 'review' && reviewCompleted(path, h)) {
          evidence.push({title:!withoutHelp(outcome)||activityWasAssisted(h)?'복습 완료 · 도움 사용':'복습 완료',at:recordTimestamp(h.completed_at || pass.created_at),after:work(pass),sessionId:s.id});
        }
      }
      return evidence.length ? [{path,title:path.type.name || titleOf(source),evidence}] : [];
    }).sort((a,b) => time(b.evidence.at(-1)?.at)-time(a.evidence.at(-1)?.at));
  }
  function recommendation(sessions: S[], paths: P[], view='next', now=Date.now()): Recommendation {
    const due=todayStudy(paths,now); const active=continueStudy({paths,sessions});
    if(view==='next'&&!active.length){const source=originalSessions(sessions).find(s=>s.is_current&&s.state.solved&&s.can_submit!==false&&!paths.some(p=>p.source_session_id===s.id));if(source)active.push({key:`session-${source.id}`,sessionId:source.id,title:titleOf(source),text:source.target_text,stage:'다음 학습 이어가기'});}
    const item=view==='today'?due[0]:view==='continue'?active[0]:due[0] || active[0];
    if (item) {
      const path=paths.find(p => p.id===item.pathId); const review=!!path && due.some(d => d.pathId===path.id);
      const independent=path?.phase==='independent'||/도움 없이|혼자|독립|힌트 없이/.test(item.stage);
      const activePractice = path?.history.find(h => h.session_id === item.sessionId && h.mode === 'practice' && h.status === 'active');
      const reason = !review && !independent && (activePractice?.selection_reason || (!item.sessionId && path?.next_action.available && path.next_action.reason));
      return {title:item.title,current:item.stage,goal:review?'오늘 복습 1문제 풀기':independent?'새 문제 1개를 힌트 없이 풀기':'풀던 문제를 한 단계씩 이어가기',next:review?'복습 완료 후 다음 일정을 확인해요':independent?'이 활동의 풀이를 완료하면 복습이 예약돼요':'비슷한 문제를 연습한 뒤 혼자 풀어 봐요',button:review?'오늘 복습 1문제':independent&&!item.sessionId?'새 문제 혼자 풀기':'이어서 풀기',reason:learningReason(reason || undefined),item};
    }
    const waiting=paths.filter(p => !isReviewFinished(p) && !['source_changed','activity_changed'].includes(p.status) && studyTimestamp(reviewDueAt(p))>now).sort((a,b) => studyTimestamp(reviewDueAt(a))-studyTimestamp(reviewDueAt(b)))[0];
    return {title: view==='today'?'오늘 복습을 확인했어요':view==='continue'?'이어서 풀 문제가 없어요':sessions.length?'다음 학습을 시작해 볼까요?':'학습을 시작해 볼까요?',current:sessions.length?'저장된 학습 기록을 확인했어요':'아직 풀이 학습 기록이 없어요',goal:'궁금한 수학 문제 하나를 풀어봐요',next:waiting?`${formatRecordDate(reviewDueAt(waiting))}에 다음 복습이 있어요`:'첫 풀이 다음 학습 추천으로 이어져요',button:sessions.length?'새 문제 질문하기':'첫 문제 풀기'};
  }
  return { learningHistory, recommendation, semesterOf, scopeLabel, titleOf, originalSessions, questionHistory, questionedTypes, notes, performance,
    independentSuccess, completedActivities, weekSummary, growthCards, storedSolution, isReviewFinished, reviewDueAt };
}
