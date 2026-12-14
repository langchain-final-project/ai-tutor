import type { Step } from "./api/solutionFlow";
import type { TutorEvent, TutorResponse, TutorSnapshot } from "./api/tutorSession";

import { sameWork } from "./work-document.ts";
import { sameReview, verifiedResult } from "./tutor-work-result.ts";
export { sameWork, writtenWork } from "./work-document.ts";
export { prepareTutorTurn as prepareWebTurn } from "./tutor-turn.ts";
export function matchingResponse(snapshot: TutorSnapshot, steps: Step[], studentText: string) {
  return [...snapshot.events].reverse().find(e => e.intent !== "answer" && sameWork(e.steps,steps) && e.student_text.trim() === studentText.trim());
}
// Unlike a hint, grading must never fall back to a matching but older submission.
export function matchingSubmission(snapshot: TutorSnapshot | null, steps: Step[], studentText: string) {
  const event = [...(snapshot?.events ?? [])].reverse().find(e => e.intent === "submit");
  return event && sameWork(event.steps, steps) && event.student_text.trim() === studentText.trim() ? event : null;
}
export function practiceStepResponse(snapshot: TutorSnapshot | null, submission: TutorEvent | null, paused: boolean) {
  if (!snapshot?.is_current || (snapshot.attempt_mode ?? "practice") !== "practice" || paused) return undefined;
  const response = submission?.response;
  return response?.verification || Array.isArray(response?.step_feedback) ? response : undefined;
}
export function verifiedWebWork(snapshot: TutorSnapshot, steps: Step[], entry: string, studentText: string) {
  if (!snapshot.state.solved || entry.trim() || snapshot.is_current === false) return false;
  const response = matchingSubmission(snapshot, steps, studentText)?.response;
  return response?.tool_supported !== false && verifiedResult(response?.verification);
}

export function reviewedWebCompletion(snapshot: TutorSnapshot, steps: Step[], entry: string, studentText: string) {
  if (entry.trim() || snapshot.is_current === false || snapshot.state.visual_tutoring?.status !== "completed") return false;
  return sameReview(snapshot.state.visual_tutoring, matchingSubmission(snapshot, steps, studentText)?.response.visual_tutoring);
}
export function readQuestionEntry(value: unknown, fresh = false) {
  const item = !fresh && value && typeof value === "object" ? value as Record<string,unknown> : {};
  return {question: typeof item.question === "string" ? item.question.slice(0,10000) : "", mode: item.mode === "text" ? "text" as const : "photo" as const, ...(item.reviewingInput === true ? {reviewingInput:true} : {}), ...(typeof item.sourceId === "number" && Number.isSafeInteger(item.sourceId) && item.sourceId > 0 ? {sourceId:item.sourceId} : {})};
}

export function savedWebAnswer(snapshot: Pick<TutorSnapshot,"events"> | null) {
  return [...(snapshot?.events ?? [])].reverse().find(event => event.intent === "answer" && event.response.action === "answer" && !!event.response.message.trim());
}

type GuidanceEvent = {
  intent: string;
  response: Pick<TutorResponse, 'message' | 'guidance'> & {
    action?: string; reason?: string; verification?: { judgement: string; completion?: string } | null;
  };
};

export function guidanceKind(event: GuidanceEvent | null | undefined): 'hint' | 'notice' | null {
  if (!event || event.intent === 'answer' || !event.response.message.trim()) return null;
  if (event.response.guidance) return event.response.guidance.kind;
  if (['ask_confirmation', 'unsupported', 'request_attempt', 'retry', 'undetermined', 'select_target', 'tutor_complete', 'work_confirmation'].includes(event.response.action ?? '')) return 'notice';
  if (event.intent === 'hint' || event.intent === 'more_help' || ['error_hint', 'check_understanding'].includes(event.response.action ?? '') || event.response.verification?.judgement === 'incorrect') return 'hint';
  const { action, verification } = event.response;
  if (verification?.judgement === 'correct') {
    if (verification.completion === 'incomplete' && action === 'next_step') return 'hint';
    if (verification.completion === 'incomplete' && action === 'continue') return 'notice';
    return null;
  }
  if (['next_step', 'scaffold'].includes(action ?? '') && verification?.judgement === 'undetermined') return 'hint';
  return 'notice';
}

export function nextHintIntent(event: GuidanceEvent | null | undefined): 'hint' | 'more_help' | null {
  const response = event?.response;
  if (response?.guidance) return response.guidance.next_hint_intent;
  if (['complete', 'tutor_complete'].includes(response?.action ?? '')) return null;
  if (response?.reason === 'scaffold_already_shown') return null;
  if (response?.action === 'scaffold' && response.reason !== 'student_follow_up' && response.reason !== 'verified_concept_follow_up') return null;
  return guidanceKind(event) === 'hint' ? 'more_help' : 'hint';
}

// A fresh question opens a blank editor. Keep the last unfinished problem
// separately so its text/photo can be recovered on a later visit.
export function previousQuestion(prefix: string, fresh: boolean) {
  try {
    const key = prefix + ":previous";
    if (fresh) {
      const old = readQuestionEntry(JSON.parse(sessionStorage.getItem(prefix + ":entry") ?? "null"));
      const photoId = Number(sessionStorage.getItem(prefix + ":photo"));
      const sourceId = old.sourceId ?? (Number.isSafeInteger(photoId) && photoId > 0 ? photoId : undefined);
      if (old.question.trim() || sourceId) {
        sessionStorage.setItem(key, JSON.stringify({ ...old, sourceId }));
        sessionStorage.removeItem(prefix + ":photo");
      }
    }
    return readQuestionEntry(JSON.parse(sessionStorage.getItem(key) ?? "null"));
  } catch { return null; }
}
