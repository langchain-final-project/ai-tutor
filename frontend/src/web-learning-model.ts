// Keep analysis evidence consistent with mobile/src/learning/model.ts.
import type { LearningPath } from './api/learningPath';
import type { TutorEvent, TutorSnapshot } from './api/tutorSession';
import { continueStudy, todayStudy, studyTimestamp, studyDateLabel, type HomeStudyItem as StudyItem } from './student-home-model';
import { tutoringStatus } from './tutoring-status';
export const dateKey=(value:string|number)=>{const at=typeof value==='number'?value:studyTimestamp(value);return Number.isFinite(at)?new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(at):'';};
const formatStudyDate=studyDateLabel;
const isReviewFinished=(p:LearningPath)=>p.status==='completed'||p.mobile_review?.status==='completed'||(!p.mobile_review&&(p.review_count??0)>=3);
const reviewDueAt = (path?: LearningPath) => path?.mobile_review?.due_at ?? path?.review_due_at ?? path?.next_action.available_at;
export type SemesterFilter = 'all' | 'unknown' | `m${number}-s${number}`;
export type Evidence = { title: string; at?: string; before?: string; hint?: string; after?: string; sessionId: number };
export type Growth = { path: LearningPath; title: string; evidence: Evidence[] };
export const recordTimestamp = (value: string) => /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(value) ? value.replace(' ','T')+'Z' : value;
const time = (value?: string | null) => value ? new Date(recordTimestamp(value)).getTime() || 0 : 0;
export const formatRecordDate = (value?: string | null) => value ? formatStudyDate(recordTimestamp(value)) : '';
const ordered = (s: TutorSnapshot) => [...s.events].sort((a,b) => time(a.created_at)-time(b.created_at) || a.id-b.id);
const complete = (e: TutorEvent) => e.intent === 'submit' && e.response.verification?.judgement === 'correct' && e.response.verification.completion === 'complete' && e.state_after.solved === true;
const incorrect = (e: TutorEvent) => e.intent === 'submit' && e.response.verification?.judgement === 'incorrect';
const hintActions = new Set(['first_hint', 'guide', 'error_hint', 'next_step', 'scaffold']);
const deliveredHint = (event: TutorEvent) => hintActions.has(event.response.action);
const work = (e: TutorEvent) => [e.student_text, ...e.steps.filter(s => s.state === 'active').map(s => s.text)].filter(Boolean).filter((s,i,a) => a.indexOf(s) === i).join('\n');
const outcomeLabels = {
  answer: '정답 확인 후 해결', hint: '힌트 받고 해결', assisted: '도움 받고 해결',
  first: '첫 시도 정답', corrected: '제출 뒤 직접 수정', continued: '제출 뒤 혼자 해결',
} as const;
type SolveOutcome = keyof typeof outcomeLabels;
const independentActivityLabels = {first:'독립 풀이', corrected:'무힌트 자력 수정', continued:'제출 뒤 혼자 해결'};
const independentGrowthLabels = {first:'새 문제 혼자 해결', corrected:'새 문제 무힌트 자력 수정', continued:'새 문제 제출 뒤 혼자 해결'};
const withoutHelp = (outcome: SolveOutcome): outcome is keyof typeof independentActivityLabels => outcome in independentActivityLabels;

function solveOutcome(events: TutorEvent[], solved: TutorEvent): SolveOutcome {
  const before = events.slice(0, events.indexOf(solved));
  if (solved.state_after.answer_revealed || before.some(e => e.response.action === 'answer')) return 'answer';
  if ((solved.state_after.hint_count ?? 0) > 0 || before.some(deliveredHint)) return 'hint';
  if (solved.state_after.assisted) return 'assisted';
  if (before.some(e => incorrect(e) && !e.response.verification?.earliest_unresolved_step_id)) return 'corrected';
  return before.some(e => e.intent === 'submit') ? 'continued' : 'first';
}

type Activity = LearningPath['history'][number];
function activityWasAssisted(activity?: Activity) {
  return activity?.outcome?.assisted === true || activity?.outcome?.code === 'assisted_complete';
}

function independentlySolved(s: TutorSnapshot, activity: Activity | undefined, solved: TutorEvent) {
  return s.attempt_mode === 'independent' && activity?.is_new_question === true && !activityWasAssisted(activity)
    && activity.outcome?.independent_verified !== false && solved.state_after.independent_verified === true;
}

function reviewCompleted(path: LearningPath | undefined, activity: Activity | undefined, outcome: SolveOutcome) {
  return activity?.status === 'completed' && path?.mobile_review?.pending_session_id !== activity.session_id
    && activity.outcome?.independent_verified !== false && !activityWasAssisted(activity) && withoutHelp(outcome);
}
export function originalSessions(sessions: TutorSnapshot[]) {
  return sessions.filter(s => !s.learning_context && (!s.attempt_mode || s.attempt_mode === 'practice')).sort((a,b) => time(b.created_at)-time(a.created_at) || b.id-a.id);
}
export function questionHistory(sessions: TutorSnapshot[]) {
  return originalSessions(sessions).map(session => {
    const completion = tutoringStatus(session);
    return { session, status: completion.status === 'completed' ? '완료' : '진행중',
      explanation: completion.reason === 'student' ? '학생이 직접 종료' : completion.reason === 'solved'
        ? session.state.visual_tutoring?.status === 'completed' && !session.state.solved ? '튜터링 종료 · 정답 미확정' : '풀이 확인 완료'
        : session.is_current ? '튜터링을 이어서 할 수 있어요' : '이전 버전의 문제 기록' };
  });
}
export function semesterOf(s: TutorSnapshot): SemesterFilter {
  if (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status)) return 'unknown';
  const scope = s.type_match?.scope;
  if (scope && typeof scope.grade==='number' && typeof scope.semester==='number' && [1,2,3].includes(scope.grade) && [1,2].includes(scope.semester)) return `m${scope.grade}-s${scope.semester}`;
  const code = s.type_match?.selected_type?.source_topic_code;
  return code && /^[789][12]\d{5}$/.test(code) ? `m${Number(code[0])-6}-s${Number(code[1])}` : 'unknown';
}
export function scopeLabel(s: TutorSnapshot) {
  if (s.type_match?.crosscheck && !['agreed','corrected'].includes(s.type_match.crosscheck.status)) return '유형 확인 중';
  const term = semesterOf(s); const unit = s.type_match?.scope?.unit_name;
  return term === 'unknown' ? '학기·유형 확인 중' : `중${term[1]} · ${term[4]}학기${unit ? ' > '+unit : ''}`;
}
export function titleOf(s: TutorSnapshot) { return s.type_match?.selected_type?.source_topic_name || '유형 확인 중'; }
export function questionedTypes(sessions: TutorSnapshot[]) {
  const uploads = new Set<number>(); const result = new Map<string, { code: string; title: string; count: number; sessions: TutorSnapshot[] }>();
  for (const s of originalSessions(sessions)) {
    if (uploads.has(s.submission_id)) continue; uploads.add(s.submission_id);
    const code = s.type_match?.selected_type?.source_topic_code || 'unknown';
    const item = result.get(code) ?? { code, title: titleOf(s), count: 0, sessions: [] };
    item.count++; item.sessions.push(s); result.set(code,item);
  }
  return [...result.values()].sort((a,b) => b.count-a.count || a.title.localeCompare(b.title));
}
export function notes(sessions: TutorSnapshot[], paths: LearningPath[], now=Date.now()) {
  const due = new Set(todayStudy(paths,now).map(p => p.pathId));
  return originalSessions(sessions).map(session => {
    const path = paths.find(p => p.source_session_id===session.id);
    const finished = !!path && isReviewFinished(path);
    const archived = !session.is_current || !!path && ['source_changed','activity_changed'].includes(path.status);
    const ready = !archived && !!path && due.has(path.id);
    const date = reviewDueAt(path);
    return { session, path, status: finished ? '복습 완료' : ready ? '복습할 차례' : '저장한 문제',
      description: finished ? '3차 복습까지 마쳤어요' : archived ? '이전 버전의 문제 기록' : ready ? `${Math.min(3,(path?.mobile_review?.review_count ?? path?.review_count ?? 0)+1)}차 복습 · ${date && dateKey(date)<dateKey(now) ? '지난 복습' : '오늘 예정'}` : date ? `${formatStudyDate(date)} 복습 예정` : session.state.solved ? '다음 학습을 이어갈 수 있어요' : session.is_current ? '문제 풀이 진행 중' : '이전 버전의 문제 기록' };
  });
}
export function performance(s: TutorSnapshot) {
  const events = ordered(s);
  const solved = events.find(complete);
  return solved ? outcomeLabels[solveOutcome(events, solved)] : '풀이 중';
}
export function independentSuccess(s: TutorSnapshot, paths: LearningPath[]) {
  if (s.attempt_mode !== 'independent') return false;
  const events = ordered(s);
  const first = events.find(e => e.intent === 'submit');
  if (!first || !complete(first)) return false;
  const activity = paths.flatMap(p => p.history).find(h => h.session_id === s.id);
  return withoutHelp(solveOutcome(events, first)) && independentlySolved(s, activity, first);
}
export function weekDays(now=Date.now()) {
  const today = dateKey(now); const midday = new Date(today+'T12:00:00+09:00');
  const weekday = (midday.getUTCDay()+6)%7;
  return Array.from({length:7},(_,i) => ({date:dateKey(midday.getTime()+(i-weekday)*86400000),label:['월','화','수','목','금','토','일'][i]}));
}
export function completedActivities(sessions: TutorSnapshot[], paths: LearningPath[]) {
  return sessions.flatMap(s => {
    const events = ordered(s);
    const event = events.find(complete);
    if (!event) return [];
    const path = paths.find(p => p.history.some(h => h.session_id === s.id));
    const activity = path?.history.find(h => h.session_id === s.id);
    const outcome = solveOutcome(events, event);
    let kind = '연습';
    if (s.attempt_mode === 'review') {
      if (!reviewCompleted(path, activity, outcome)) return [];
      kind = '복습';
    } else if (withoutHelp(outcome) && independentlySolved(s, activity, event)) {
      kind = independentActivityLabels[outcome];
    } else if (!withoutHelp(outcome)) {
      kind = outcomeLabels[outcome];
    } else if (activityWasAssisted(activity)) {
      kind = outcomeLabels.assisted;
    }
    return [{session:s,event,at:recordTimestamp(activity?.completed_at || event.created_at),kind}];
  }).sort((a,b) => time(b.at)-time(a.at));
}
export function growthCards(sessions: TutorSnapshot[], paths: LearningPath[]): Growth[] {
  return paths.flatMap(path => {
    const source = sessions.find(s => s.id===path.source_session_id); if (!source) return [];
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
      const s = sessions.find(s => s.id === h.session_id);
      if (!s) continue;
      const events = ordered(s);
      const pass = events.find(complete);
      if (!pass) continue;
      const outcome = solveOutcome(events, pass);
      if (withoutHelp(outcome) && independentlySolved(s, h, pass)) {
        const title = independentGrowthLabels[outcome];
        evidence.push({title,at:recordTimestamp(pass.created_at),after:work(pass),sessionId:s.id});
      }
      if (h.mode === 'review' && reviewCompleted(path, h, outcome)) {
        evidence.push({title:'복습 완료',at:recordTimestamp(h.completed_at || pass.created_at),after:work(pass),sessionId:s.id});
      }
    }
    return evidence.length ? [{path,title:path.type.name || titleOf(source),evidence}] : [];
  }).sort((a,b) => time(b.evidence.at(-1)?.at)-time(a.evidence.at(-1)?.at));
}
export type Recommendation = { title: string; current: string; goal: string; next: string; button: string; reason?: string; item?: StudyItem };
export function recommendation(sessions: TutorSnapshot[], paths: LearningPath[], view='next', now=Date.now()): Recommendation {
  const due=todayStudy(paths,now); const active=continueStudy({paths,sessions});
  if(view==='next'&&!active.length){const source=originalSessions(sessions).find(s=>s.is_current&&s.state.solved&&s.can_submit!==false&&!paths.some(p=>p.source_session_id===s.id));if(source)active.push({key:`session-${source.id}`,sessionId:source.id,title:titleOf(source),text:source.target_text,stage:'다음 학습 이어가기'});}
  const item=view==='today'?due[0]:view==='continue'?active[0]:due[0] || active[0];
  if (item) {
    const path=paths.find(p => p.id===item.pathId); const review=!!path && due.some(d => d.pathId===path.id);
    const independent=path?.phase==='independent'||/도움 없이|혼자|독립|힌트 없이/.test(item.stage);
    const activePractice = path?.history.find(h => h.session_id === item.sessionId && h.mode === 'practice' && h.status === 'active');
    const reason = !review && !independent && (activePractice?.selection_reason || (!item.sessionId && path?.next_action.available && path.next_action.reason));
    return {title:item.title,current:item.stage,goal:review?'오늘 복습 1문제 풀기':independent?'새 문제 1개를 힌트 없이 풀기':'풀던 문제를 한 단계씩 이어가기',next:review?'복습 완료 후 다음 일정을 확인해요':independent?'이 활동의 풀이를 완료하면 복습이 예약돼요':'비슷한 문제와 독립 풀이로 이어져요',button:review?'오늘 복습 1문제':independent&&!item.sessionId?'새 문제 혼자 풀기':'이어서 풀기',reason:reason || undefined,item};
  }
  const waiting=paths.filter(p => !isReviewFinished(p) && !['source_changed','activity_changed'].includes(p.status) && time(reviewDueAt(p))>now).sort((a,b) => time(reviewDueAt(a))-time(reviewDueAt(b)))[0];
  return {title: view==='today'?'오늘 복습을 확인했어요':view==='continue'?'이어서 풀 문제가 없어요':sessions.length?'다음 학습을 시작해 볼까요?':'학습을 시작해 볼까요?',current:sessions.length?'저장된 학습 기록을 확인했어요':'아직 풀이 학습 기록이 없어요',goal:'궁금한 수학 문제 하나를 풀어봐요',next:waiting?`${formatRecordDate(reviewDueAt(waiting))}에 다음 복습이 있어요`:'첫 풀이 다음 학습 추천으로 이어져요',button:sessions.length?'새 문제 질문하기':'첫 문제 풀기'};
}
export function storedSolution(s: TutorSnapshot) {
  const answer=ordered(s).reverse().find(e => e.intent==='answer' && e.response.action==='answer' && !!e.response.message.trim());
  if (answer) return {kind:'answer' as const,text:answer.response.message,steps:[],answer:'',at:answer.created_at};
  const event=ordered(s).reverse().find(complete);
  if (!event) return null;
  const steps=event.steps.filter(step => step.state==='active').map(step => step.text);
  if (event.student_text.trim() && !steps.includes(event.student_text)) steps.push(event.student_text);
  return {kind:'verified' as const,text:event.response.message,steps,answer:steps.at(-1) || '',at:event.created_at};
}
