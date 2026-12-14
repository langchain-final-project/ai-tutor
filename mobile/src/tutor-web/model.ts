import type {QuestionDraft} from '../question/state';
import type {TutorValues} from './storage';

// Keep the home/continue list aware of a new, unsubmitted WebView question.
// Never copy work, OCR corrections or session requests into another draft.
export function newQuestionMetadata(draft: QuestionDraft, userId: string, key: string, raw: string | null): Partial<QuestionDraft> | null {
  if (draft.stage !== 'input' || draft.sessionId) return null;
  const prefix = `didgo:tutor:${userId}:new:`;
  if (key === prefix + 'photo') {
    const id = raw === null ? undefined : Number(raw);
    if (id !== undefined && (!Number.isSafeInteger(id) || id < 1 || String(id) !== raw)) return null;
    return id === draft.submissionId ? null : { submissionId: id, reviewText: '' };
  }
  if (key !== prefix + 'entry') return null;
  try {
    const entry = raw === null ? { question: '', mode: 'photo' } : JSON.parse(raw);
    if (typeof entry?.question !== 'string' || entry.question.length > 10000 ||
        (entry.mode !== 'text' && entry.mode !== 'photo')) return null;
    const id = entry.sourceId ?? draft.submissionId;
    if (id !== undefined && (!Number.isSafeInteger(id) || id < 1)) return null;
    if (entry.question === draft.text && entry.mode === draft.mode && id === draft.submissionId) return null;
    return { text: entry.question, mode: entry.mode, submissionId: id, reviewText: '' };
  } catch { return null; }
}

export function nativeTutorHash(draft:QuestionDraft){
  const path=draft.sessionId?`tutor/${draft.sessionId}`:draft.stage==='review'&&draft.submissionId?`tutor/from-submission/${draft.submissionId}`:'tutor/new';
  return '#'+path+(draft.origin&&draft.origin!=='question'?`?origin=${draft.origin}`:'');
}
export const newQuestionHash='#tutor/new?fresh=1';
export function tutorEntryHash(params:{session?:string;origin?:string;fresh?:string;resume?:string},draft:QuestionDraft){
  if(params.fresh==='1')return newQuestionHash;
  if(/^\d+$/.test(params.session??'')&&Number.isSafeInteger(Number(params.session))&&Number(params.session)>0){
    const origin=['today','continue','learning'].includes(params.origin??'')?`?origin=${params.origin}`:'';
    return `#tutor/${Number(params.session)}${origin}`;
  }
  return params.resume==='1'?nativeTutorHash(draft):newQuestionHash;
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
