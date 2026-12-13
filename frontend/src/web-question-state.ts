import type { Step } from "./api/solutionFlow";
import type { TutorIntent, TutorResponse, TutorSnapshot, TutorTurn } from "./api/tutorSession";

export const writtenWork = (steps: Step[]) => steps.filter(s => s.text.trim() || s.state === "uncertain");
export function sameWork(a: Step[], b: Step[]) {
  // Server-added image review markers are evidence, not student text edits.
  const left = writtenWork(a).filter(s => !s.id.startsWith('ink-image-'));
  const right = writtenWork(b).filter(s => !s.id.startsWith('ink-image-'));
  return left.length === right.length && left.every((s,i) => s.id === right[i].id && s.text === right[i].text && s.state === right[i].state);
}
export function prepareWebTurn(snapshot: TutorSnapshot, steps: Step[], entry: string, studentText: string, intent: TutorIntent, requestId: string, stepId: string, drawingStepId?: string): TutorTurn {
  const work = writtenWork(steps);
  if (intent === "submit" && entry.trim()) work.push({id: stepId, text: entry.trim(), state: "active"});
  // Keep the structured graph together with its preceding calculations, even after edits.
  if (intent === "submit" && drawingStepId) {
    const at = work.findIndex(step => step.id === drawingStepId && step.state === "active");
    if (at >= 0 && at !== work.length - 1) work.push(...work.splice(at, 1));
  }
  if (work.length > 100 || work.reduce((n,s) => n+s.text.length,studentText.trim().length) > 24000) throw new Error("풀이를 100줄, 24,000자 이내로 입력해 주세요.");
  if (intent === "submit" && !work.some(s => s.state !== "deleted" && s.text.trim()) && !studentText.trim()) throw new Error("풀이 한 줄을 입력해 주세요. 막혔다면 힌트 보기를 눌러 주세요.");
  return {request_id: requestId, expected_revision: snapshot.revision, intent, student_text: studentText.trim(), steps: work};
}
export function matchingResponse(snapshot: TutorSnapshot, steps: Step[], studentText: string) {
  return [...snapshot.events].reverse().find(e => e.intent !== "answer" && sameWork(e.steps,steps) && e.student_text.trim() === studentText.trim());
}
export function verifiedWebWork(snapshot: TutorSnapshot, steps: Step[], entry: string, studentText: string) {
  if (!snapshot.state.solved || entry.trim()) return false;
  const event = [...snapshot.events].reverse().find(e => e.intent === "submit");
  return !!event && sameWork(event.steps,steps) && event.student_text.trim() === studentText.trim()
    && event.response.verification?.judgement === "correct" && event.response.verification.completion === "complete";
}

export function reviewedWebCompletion(snapshot: TutorSnapshot, steps: Step[], entry: string, studentText: string) {
  if (entry.trim() || snapshot.is_current === false || snapshot.state.visual_tutoring?.status !== "completed") return false;
  const event = [...snapshot.events].reverse().find(e => e.intent === "submit");
  return !!event && event.response.visual_tutoring?.status === "completed" && sameWork(event.steps, steps)
    && event.student_text.trim() === studentText.trim();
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
