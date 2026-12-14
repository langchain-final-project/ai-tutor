import type { LearningPath } from "./api/learningPath";
import type { TutorSnapshot } from "./api/tutorSession";
export type HomePath = LearningPath & {created_at?:string;updated_at?:string};
export type HomeRecords = {sessions:TutorSnapshot[];paths:HomePath[];limited:boolean};
export type HomeStudyItem = {key:string;title:string;text:string;stage:string;pathId?:number;sessionId?:number;dueAt?:string|null;disabled?:boolean;reason?:string;reviewRound?:number;completedReviews?:number;overdue?:boolean;localDraft?:boolean;reviewGoal?:string};
type StudyPath = Omit<LearningPath, 'review_goal'> & { review_goal?: {description:string}|null };
type StudySession = Pick<TutorSnapshot, 'id'|'submission_id'|'created_at'|'is_current'|'target_text'|'can_submit'|'attempt_mode'|'learning_context'> & {
  state: {solved?:boolean;session_end?:{reason:string};visual_tutoring?:{status:string}};
  type_match?: {selected_type?: {source_topic_name:string;source_topic_code:string}|null}|null;
};
import { learningReason } from './learning-copy.ts';
import { dateKey as day, studyTimestamp } from './learning-dates.ts';
export { studyTimestamp, formatRecordDate as studyDateLabel } from './learning-dates.ts';
export const isReviewFinished=(p:StudyPath)=>p.status==="completed"||p.mobile_review?.status==="completed"||(!p.mobile_review&&(p.review_count??0)>=3);
const stale=(p:StudyPath)=>["source_changed","activity_changed"].includes(p.status);
const due=(p:StudyPath)=>p.mobile_review?.due_at??p.review_due_at??p.next_action.available_at;
export function reviewSession(p:StudyPath) {
  const activity=p.history.find(h=>h.session_id===p.active_session_id);
  return (p.phase==="review"||p.mobile_review?.status==="review_active")&&activity?.status==="active"&&(!activity.mode||activity.mode==="review")?p.active_session_id:null;
}
export function todayStudy(paths:StudyPath[],now=Date.now()):HomeStudyItem[] {
  return paths.filter(p=>!isReviewFinished(p)&&!stale(p)&&(!!reviewSession(p)||((p.phase==="review_due"||p.mobile_review?.status==="review_due")&&studyTimestamp(due(p))<=now))).map(p=>{
    const sessionId=reviewSession(p)??undefined;
    const count=Math.max(0,Math.min(3,p.mobile_review?.review_count??p.review_count??0));
    return {key:`path-${p.id}`,pathId:p.id,sessionId,title:p.type.name||"수학 문제",text:sessionId?p.history.find(h=>h.session_id===sessionId)?.question_text??"":"",stage:sessionId?"복습 이어서 풀기":`${Math.min(3,count+1)}차 복습`,dueAt:due(p),reviewRound:Math.min(3,count+1),completedReviews:count,overdue:!!day(studyTimestamp(due(p)))&&day(studyTimestamp(due(p)))<day(now),disabled:!sessionId&&!p.next_action.available,reason:learningReason(p.next_action.reason),reviewGoal:p.review_goal?.description};
  }).sort((a,b)=>(studyTimestamp(a.dueAt)||0)-(studyTimestamp(b.dueAt)||0));
}
export function continueStudy({paths,sessions}:{paths:StudyPath[];sessions:StudySession[]},draft?:HomeStudyItem|null):HomeStudyItem[] {
  const covered=new Set<number>(),items:HomeStudyItem[]=[];
  for(const p of paths) {
    covered.add(p.source_session_id);p.history.forEach(h=>covered.add(h.session_id));
    if(isReviewFinished(p)||stale(p))continue;
    const id=p.active_session_id,activity=p.history.find(h=>h.session_id===id);
    if(id&&sessions.find(s=>s.id===id)?.state.session_end?.reason==="student")continue;
    if(id&&activity?.status==="active")items.push({key:`path-${p.id}`,pathId:p.id,sessionId:id,title:p.type.name,text:activity?.question_text??"",stage:id===p.source_session_id?"질문한 문제 이어서 풀기":p.phase==="review"?"복습 중":p.phase==="independent"?"힌트 없이 풀기":"비슷한 문제 풀기"});
    else if(p.phase!=="review_due"&&p.next_action.available)items.push({key:`path-${p.id}`,pathId:p.id,title:p.type.name,text:p.history.at(-1)?.question_text??"",stage:p.next_action.label});
    else if(p.phase==="remediation"&&!id) {
      const source=sessions.find(s=>s.id===p.source_session_id&&s.is_current&&s.can_submit!==false&&!s.state.solved);
      if(source)items.push({key:`session-${source.id}`,sessionId:source.id,title:p.type.name,text:source.target_text,stage:"질문한 문제 이어서 풀기"});
    }
  }
  for(const s of sessions) {
    if(covered.has(s.id)||!s.is_current||s.can_submit===false||s.state.session_end?.reason==="student")continue;
    if(s.state.solved&&(s.learning_context||s.attempt_mode&&s.attempt_mode!=="practice"))continue;
    items.push({key:`session-${s.id}`,sessionId:s.id,title:s.type_match?.selected_type?.source_topic_name||"질문한 문제",text:s.target_text,stage:s.state.solved||s.state.visual_tutoring?.status==="completed"?"다음 학습 확인":s.attempt_mode==="review"?"복습 중":s.attempt_mode==="independent"?"힌트 없이 풀기":"문제 풀이 중"});
  }
  return draft?[draft,...items]:items;
}

export function questionFrequency<S extends StudySession>(sessions: S[]) {
  const uploads = new Set<number>();
  const groups = new Map<string, { code: string; title: string; count: number; sessions: S[] }>();
  const originals = sessions.filter(s => !s.learning_context && (!s.attempt_mode || s.attempt_mode === "practice"))
    .sort((a,b) => (studyTimestamp(b.created_at)||0) - (studyTimestamp(a.created_at)||0) || b.id - a.id);
  for (const session of originals) {
    if (uploads.has(session.submission_id)) continue;
    uploads.add(session.submission_id);
    const type = session.type_match?.selected_type, code = type?.source_topic_code || "unknown";
    const group = groups.get(code) ?? { code, title: type?.source_topic_name || "유형 확인 중", count: 0, sessions: [] };
    group.count++; group.sessions.push(session); groups.set(code, group);
  }
  return [...groups.values()].sort((a,b) => b.count - a.count || a.title.localeCompare(b.title));
}
