// This is the request contract shared by WebView, web and native entry points.
// Authentication, retry storage and notebook references belong to the caller.
import type { Step } from './api/solutionFlow';
import type { TutorIntent, TutorTurn } from './api/tutorSession';
import { writtenWork } from './work-document.ts';

export function prepareTutorTurn(snapshot: {revision:number}, steps: Step[], entry: string, studentText: string, intent: TutorIntent, requestId: string, stepId: string, drawingStepId?: string): TutorTurn {
  const work = writtenWork(steps);
  if (intent !== "answer" && entry.trim()) work.push({id: stepId, text: entry.trim(), state: "active"});
  // Keep the structured graph together with its preceding calculations, even after edits.
  if (intent !== "answer" && drawingStepId) {
    const at = work.findIndex(step => step.id === drawingStepId && step.state === "active");
    if (at >= 0 && at !== work.length - 1) work.push(...work.splice(at, 1));
  }
  if (work.length > 100 || work.reduce((n,s) => n+s.text.length,studentText.trim().length) > 24000) throw new Error("풀이를 100줄, 24,000자 이내로 입력해 주세요.");
  if (intent === "submit" && !work.some(s => s.state !== "deleted" && s.text.trim()) && !studentText.trim()) throw new Error("풀이 한 줄을 입력해 주세요. 막혔다면 힌트 보기를 눌러 주세요.");
  return {request_id: requestId, expected_revision: snapshot.revision, intent, student_text: studentText.trim(), steps: work};
}
