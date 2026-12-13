import type {QuestionDraft} from '../question/state';
import type {TutorValues} from './storage';
export function nativeTutorHash(draft:QuestionDraft){
  const path=draft.sessionId?`tutor/${draft.sessionId}`:draft.stage==='review'&&draft.submissionId?`tutor/from-submission/${draft.submissionId}`:'tutor/new';
  return '#'+path+(draft.origin&&draft.origin!=='question'?`?origin=${draft.origin}`:'');
}
export function migrateTutorDraft(values:TutorValues,draft:QuestionDraft,userId:string):TutorValues{
  const result={...values},prefix=`didgo:tutor:${userId}:${draft.sessionId??'new'}`;
  // One-time migration. An existing web draft is always more recent.
  if(result[`${prefix}:mobile-migrated`])return result;
  if(!draft.sessionId){
    result[`${prefix}:entry`]??=JSON.stringify({question:draft.text,mode:draft.mode,...(draft.submissionId?{sourceId:draft.submissionId,reviewingInput:true}:{})});
  }else if(draft.steps.length||draft.entry||draft.followUp||draft.pending){
    result[`${prefix}:draft`]??=JSON.stringify({steps:draft.steps,entry:draft.entry,studentText:draft.followUp||draft.pending?.student_text||'',inputMode:'keyboard'});
    if(draft.pending)result[`${prefix}:pending`]??=JSON.stringify({body:draft.pending,startedAt:Date.now()});
    if(draft.ignoredRequestId)result[`${prefix}:ignored`]??=JSON.stringify(draft.ignoredRequestId);
  }
  result[`${prefix}:mobile-migrated`]='true';return result;
}
