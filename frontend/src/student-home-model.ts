import type { LearningPath } from "./api/learningPath";
import type { TutorSnapshot } from "./api/tutorSession";
export type HomePath = LearningPath & {created_at?:string;updated_at?:string};
export type HomeRecords = {sessions:TutorSnapshot[];paths:HomePath[];limited:boolean};
export type HomeStudyItem = {key:string;title:string;text:string;stage:string;pathId?:number;sessionId?:number;dueAt?:string|null;disabled?:boolean;reason?:string;reviewRound?:number;completedReviews?:number;overdue?:boolean;awaitingFinish?:boolean;localDraft?:boolean};
export function studyTimestamp(value?:string|null) {
  if(!value)return NaN;
  const normalized=/^\d{4}-\d\d-\d\d[ T]\d\d:\d\d/.test(value)&&!/(?:Z|[+-]\d\d:\d\d)$/i.test(value)?value.replace(" ","T")+"Z":value;
  return Date.parse(normalized);
}
const day=(value:number)=>Number.isFinite(value)?new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Seoul",year:"numeric",month:"2-digit",day:"2-digit"}).format(value):"";
export function studyDateLabel(value?:string|null) {const stamp=studyTimestamp(value);return Number.isFinite(stamp)?new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",month:"long",day:"numeric"}).format(stamp):"";}
const finished=(p:HomePath)=>p.status==="completed"||p.mobile_review?.status==="completed"||(!p.mobile_review&&(p.review_count??0)>=3);
const stale=(p:HomePath)=>["source_changed","activity_changed"].includes(p.status);
const activeId=(p:HomePath)=>p.mobile_review?.pending_session_id??p.active_session_id;
const due=(p:HomePath)=>p.mobile_review?.due_at??p.review_due_at??p.next_action.available_at;
export function reviewSession(p:HomePath) {
  if(p.mobile_review?.status==="awaiting_review_finish"&&p.mobile_review.pending_session_id)return p.mobile_review.pending_session_id;
  const activity=p.history.find(h=>h.session_id===p.active_session_id);
  return (p.phase==="review"||p.mobile_review?.status==="review_active")&&activity?.status==="active"&&(!activity.mode||activity.mode==="review")?p.active_session_id:null;
}
export function todayStudy(paths:HomePath[],now=Date.now()):HomeStudyItem[] {
  return paths.filter(p=>!finished(p)&&!stale(p)&&(!!reviewSession(p)||((p.phase==="review_due"||p.mobile_review?.status==="review_due")&&studyTimestamp(due(p))<=now))).map(p=>{
    const sessionId=reviewSession(p)??undefined;
    const count=Math.max(0,Math.min(3,p.mobile_review?.review_count??p.review_count??0));
    const awaiting=p.mobile_review?.status==="awaiting_review_finish";
    return {key:`path-${p.id}`,pathId:p.id,sessionId,title:p.type.name||"수학 문제",text:sessionId?p.history.find(h=>h.session_id===sessionId)?.question_text??"":"",stage:awaiting?"복습 완료 확인":sessionId?"복습 이어서 풀기":`${Math.min(3,count+1)}차 복습`,dueAt:due(p),reviewRound:Math.min(3,count+1),completedReviews:count,awaitingFinish:awaiting,overdue:!!day(studyTimestamp(due(p)))&&day(studyTimestamp(due(p)))<day(now),disabled:!sessionId&&!p.next_action.available,reason:p.next_action.reason};
  }).sort((a,b)=>(studyTimestamp(a.dueAt)||0)-(studyTimestamp(b.dueAt)||0));
}
export function continueStudy({paths,sessions}:Pick<HomeRecords,"paths"|"sessions">,draft?:HomeStudyItem|null):HomeStudyItem[] {
  const covered=new Set<number>(),items:HomeStudyItem[]=[];
  for(const p of paths) {
    covered.add(p.source_session_id);p.history.forEach(h=>covered.add(h.session_id));
    if(finished(p)||stale(p))continue;
    const id=activeId(p),activity=p.history.find(h=>h.session_id===id);
    if(id&&(activity?.status==="active"||p.mobile_review?.pending_session_id))items.push({key:`path-${p.id}`,pathId:p.id,sessionId:id,title:p.type.name,text:activity?.question_text??"",awaitingFinish:p.mobile_review?.status==="awaiting_learning_finish"||p.mobile_review?.status==="awaiting_review_finish",stage:p.mobile_review?.status==="awaiting_learning_finish"?"학습 완료 확인":p.mobile_review?.status==="awaiting_review_finish"?"복습 완료 확인":id===p.source_session_id?"질문한 문제 이어서 풀기":p.phase==="review"?"복습 중":p.phase==="independent"?"힌트 없이 풀기":"비슷한 문제 풀기"});
    else if(p.phase!=="review_due"&&p.next_action.available)items.push({key:`path-${p.id}`,pathId:p.id,title:p.type.name,text:p.history.at(-1)?.question_text??"",stage:p.next_action.label});
    else if(p.phase==="remediation"&&!id) {
      const source=sessions.find(s=>s.id===p.source_session_id&&s.is_current&&s.can_submit!==false&&!s.state.solved);
      if(source)items.push({key:`session-${source.id}`,sessionId:source.id,title:p.type.name,text:source.target_text,stage:"질문한 문제 이어서 풀기"});
    }
  }
  for(const s of sessions) {
    if(covered.has(s.id)||!s.is_current||s.can_submit===false)continue;
    if(s.state.solved&&(s.learning_context||s.attempt_mode&&s.attempt_mode!=="practice"))continue;
    items.push({key:`session-${s.id}`,sessionId:s.id,title:s.type_match?.selected_type?.source_topic_name||"질문한 문제",text:s.target_text,stage:s.state.solved?"다음 학습 확인":s.attempt_mode==="review"?"복습 중":s.attempt_mode==="independent"?"힌트 없이 풀기":"문제 풀이 중"});
  }
  return draft?[draft,...items]:items;
}

export function questionFrequency(sessions: TutorSnapshot[]) {
  const uploads = new Set<number>();
  const groups = new Map<string, { code: string; title: string; count: number; sessions: TutorSnapshot[] }>();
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
