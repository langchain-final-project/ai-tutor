import type { LearningPath, TutorSnapshot } from '../question/types';
import type { QuestionDraft } from '../question/state';

export type StudyItem = {
  key: string; title: string; text: string; stage: string; pathId?: number; sessionId?: number;
  dueAt?: string | null; reviewRound?: number; overdue?: boolean; disabled?: boolean; reason?: string;
};
export const dateKey = (value: string | number) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).format(date);
};
const title = (path: LearningPath) => path.type.name || '수학 문제';
const current = (p: LearningPath) => p.history.find(h => h.session_id === p.active_session_id);
export function isReviewFinished(p: LearningPath) {
  return p.mobile_review?.status === 'completed' || (!p.mobile_review && (p.review_count ?? 0) >= 3) || p.status === 'completed';
}
export function todayItems(paths: LearningPath[], now = Date.now()): StudyItem[] {
  return paths.filter(p => {
    if (isReviewFinished(p) || ['source_changed', 'activity_changed'].includes(p.status)) return false;
    if (p.phase === 'review' && current(p)?.status === 'active') return true;
    const due = p.mobile_review?.due_at ?? p.review_due_at ?? p.next_action.available_at;
    return p.phase === 'review_due' && !!due && new Date(due).getTime() <= now;
  }).map(p => {
    const dueAt = p.mobile_review?.due_at ?? p.review_due_at ?? p.next_action.available_at;
    return {
      key: `path-${p.id}`, pathId: p.id, sessionId: p.phase === 'review' && current(p)?.status === 'active' ? p.active_session_id ?? undefined : undefined,
      title: title(p), text: p.phase === 'review' ? current(p)?.question_text ?? '' : '',
      stage: p.phase === 'review' ? '복습 이어서 풀기' : '오늘 복습',
      reviewRound: Math.min(3, (p.mobile_review?.review_count ?? p.review_count ?? 0) + 1), dueAt,
      overdue: !!dueAt && !!dateKey(dueAt) && dateKey(dueAt) < dateKey(now),
      disabled: !(p.phase === 'review' && current(p)?.status === 'active') && !p.next_action.available,
      reason: p.next_action.reason,
    };
  }).sort((a, b) => (a.dueAt ? new Date(a.dueAt).getTime() : 0) - (b.dueAt ? new Date(b.dueAt).getTime() : 0));
}
export function continueItems(paths: LearningPath[], sessions: TutorSnapshot[], draft?: QuestionDraft): StudyItem[] {
  const covered = new Set<number>(); const items: StudyItem[] = [];
  for (const p of paths) {
    covered.add(p.source_session_id); p.history.forEach(h => covered.add(h.session_id));
    if (isReviewFinished(p) || ['source_changed', 'activity_changed'].includes(p.status)) continue;
    const active = p.active_session_id;
    if (active && sessions.find(s => s.id === active)?.state.session_end?.reason === 'student') continue;
    if (active) {
      const history = p.history.find(h => h.session_id === active);
      if (history?.status === 'active') {
        items.push({ key: `path-${p.id}`, pathId: p.id, sessionId: active, title: title(p), text: history?.question_text ?? '',
          stage: p.phase === 'review' ? '복습 중' : p.phase === 'independent' ? '힌트 없이 풀기' : '비슷한 문제 풀기' });
        continue;
      }
    }
    if (p.phase !== 'review_due' && p.next_action.available) items.push({ key: `path-${p.id}`, pathId: p.id, title: title(p), text: p.history.at(-1)?.question_text ?? '', stage: p.next_action.label });
    else if (p.phase === 'remediation' && !active) {
      const original = sessions.find(s => s.id === p.source_session_id && s.is_current && s.can_submit !== false && !s.state.solved);
      if (original) items.push({ key: `session-${original.id}`, sessionId: original.id, title: title(p), text: original.target_text, stage: '질문한 문제 이어서 풀기' });
    }
  }
  for (const s of sessions) {
    if (covered.has(s.id) || !s.is_current || s.can_submit === false || s.state.session_end?.reason === 'student') continue;
    if (s.state.solved && (s.learning_context || s.attempt_mode && s.attempt_mode !== 'practice')) continue;
    items.push({ key: `session-${s.id}`, sessionId: s.id, title: s.type_match?.selected_type?.source_topic_name || '질문한 문제', text: s.target_text,
      stage: s.state.solved || s.state.visual_tutoring?.status === 'completed' ? '다음 학습 확인' : s.attempt_mode === 'review' ? '복습 중' : s.attempt_mode === 'independent' ? '힌트 없이 풀기' : '문제 풀이 중' });
  }
  if (draft && draft.stage !== 'solve' && (draft.text.trim() || draft.submissionId || draft.jobId)) {
    items.unshift({ key: 'local-draft', title: '작성 중인 문제', text: draft.reviewText || draft.text || '문제 사진 인식 중', stage: draft.stage === 'review' ? '문제 내용 확인' : draft.jobId ? '문제 인식 확인' : '문제 입력 중' });
  }
  return items;
}
export function formatStudyDate(value?: string | null) {
  if (!value || !dateKey(value)) return '';
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric' }).format(new Date(value));
}
