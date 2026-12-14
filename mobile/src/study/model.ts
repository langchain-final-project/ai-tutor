import type { LearningPath, TutorSnapshot } from '../question/types';
import type { QuestionDraft } from '../question/state';

import { continueStudy, type HomeStudyItem as StudyItem } from '../../../frontend/src/student-home-model.ts';
export { isReviewFinished, todayStudy as todayItems, type HomeStudyItem as StudyItem } from '../../../frontend/src/student-home-model.ts';
export { dateKey, formatRecordDate as formatStudyDate } from '../../../frontend/src/learning-dates.ts';

export function continueItems(paths: LearningPath[], sessions: TutorSnapshot[], draft?: QuestionDraft): StudyItem[] {
  const items = continueStudy({paths,sessions});
  if (draft && !draft.sessionId && draft.stage !== 'solve' && (draft.text.trim() || draft.submissionId || draft.jobId)) {
    items.unshift({ key: 'local-draft', localDraft:true, title: '작성 중인 문제', text: draft.reviewText || draft.text || '문제 사진 인식 중', stage: draft.stage === 'review' ? '문제 내용 확인' : draft.jobId ? '문제 인식 확인' : '문제 입력 중' });
  }
  return items;
}

type StudyOrigin = 'today'|'continue'|'learning';
export function newStudyQuestionParams(origin: StudyOrigin) {
  return {session:'', origin, fresh:'1', resume:''};
}

// Expo Router may retain params from the previous question. A missing path
// session must never fall through to whichever draft is open on this device.
export function studyQuestionParams(item: StudyItem, origin: StudyOrigin, sessionId?: number) {
  if (item.localDraft && origin === 'continue' && !item.pathId && !item.sessionId && sessionId === undefined) {
    return { session:'', origin, fresh:'', resume:'1' };
  }
  if (item.localDraft || !sessionId || !Number.isSafeInteger(sessionId) || sessionId < 1) return null;
  if (!item.pathId && sessionId !== item.sessionId) return null;
  return { session:String(sessionId), origin, fresh:'', resume:'' };
}
