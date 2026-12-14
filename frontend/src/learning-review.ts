import type { TutorEvent, TutorSnapshot, TutorTurn } from './api/tutorSession';

type Work = Pick<TutorEvent, 'student_text' | 'steps'> & {
  response?: {
    verification?: {steps?: {step_id: string; auxiliary?: boolean; skipped?: boolean; reason_code?: string}[]} | null;
    visual_review?: { steps?: {step_id:string; role?:string}[] };
  };
};
type RecordSnapshot = Pick<TutorSnapshot, 'revision' | 'pending_request'> & {
  events: (Work & Pick<TutorEvent, 'intent' | 'request_id'>)[];
};

// student_text is a separate question field. Older clients also copied a step there.
function activeSteps(event: Work) {
  return event.steps.filter(step => step.state === 'active' && !step.id.startsWith('ink-image-') && step.text.trim());
}
const questionLine = (text: string) => /[?？]\s*$|^(?:질문|궁금한 점)\s*[:：]/.test(text.trim());
const checkLine = (text: string) => /^(?:검산|확인식|대입\s*확인)(?:$|\s|[:：()])/u.test(text.trim());
// Legacy records may have no per-step role. Recognize a numeric substitution
// only if it matches the original equation and follows an isolated solution.
function isSubstitution(source: string, solution: string, candidate: string) {
  const compact = (value: string) => value.replace(/\\(?:cdot|times)|[×·]/g, '*').replace(/\s/g, '')
    .replace(/−/g, '-').replace(/(\d)(?=[a-zA-Z(])/g, '$1*');
  const assignment = /^([a-zA-Z])=(-?\d+(?:\.\d+)?)$/.exec(compact(solution));
  if (!assignment) return false;
  const [,name,value] = assignment;
  const equation = compact(source);
  return equation.includes(name) && /^[-\d.+*/()]+=[-\d.+*/()]+$/.test(compact(candidate))
    && [value, '('+value+')'].some(number => equation.replaceAll(name,number) === compact(candidate));
}
function questionIds(event: Work) {
  return new Set(event.response?.visual_review?.steps?.filter(row => row.role === 'question').map(row => row.step_id));
}
export function reviewWork(event: Work, source = '') {
  const questions = questionIds(event);
  const proof = new Map(event.response?.verification?.steps?.map(row => [row.step_id,row]));
  const steps: string[] = [], checks: string[] = [];
  for (const step of activeSteps(event)) {
    if (questions.has(step.id) || questionLine(step.text)) continue;
    const row = proof.get(step.id);
    if (row?.skipped) continue;
    if (row?.auxiliary || row?.reason_code === 'verified_auxiliary_calculation' || checkLine(step.text)
        || (!row && isSubstitution(source,steps.at(-1) ?? '',step.text))) {
      checks.push(step.text);
    } else {
      steps.push(step.text);
    }
  }
  return { steps, checks, answer: steps.at(-1) ?? '' };
}
export function reviewSteps(event: Work) {
  return reviewWork(event).steps;
}

export function reviewQuestions(events: readonly Work[]) {
  const questions = new Set<string>();
  for (const event of events) {
    const ids = questionIds(event);
    for (const row of activeSteps(event)) {
      if (ids.has(row.id) || questionLine(row.text)) questions.add(row.text.trim());
    }
    const question = event.student_text?.trim();
    if (!question || event.steps.some(step => step.text.trim() === question)) continue;
    if (activeSteps(event).map(step => step.text).join('\n').trim() !== question) questions.add(question);
  }
  return [...questions];
}

export function reviewAnswerTurn(fresh: RecordSnapshot, local: TutorTurn | null, newId: () => string): TutorTurn {
  const server = fresh.pending_request;
  if (server?.status === 'running' && (server.intent !== 'answer' || server.expected_revision === undefined)) {
    throw new Error('풀이 확인이 진행 중이에요. 완료된 뒤 다시 확인해 주세요.');
  }
  if (server?.intent === 'answer' && server.status !== 'stale' && server.expected_revision !== undefined &&
      (server.status === 'running' || server.expected_revision === fresh.revision)) {
    // The server compares a digest of the entire request. Keep its original fields
    // without resending response metadata (status, lease expiry or error).
    return {
      request_id: server.request_id, expected_revision: server.expected_revision, intent: 'answer',
      student_text: server.student_text ?? '', steps: server.steps ?? [],
      ...(server.notebook !== undefined && { notebook: server.notebook }),
      ...(server.notebook_ref !== undefined && { notebook_ref: server.notebook_ref }),
      ...(server.notebook_reset !== undefined && { notebook_reset: server.notebook_reset }),
      ...(server.work_input_mode !== undefined && { work_input_mode: server.work_input_mode }),
      ...(server.schedule_review !== undefined && { schedule_review: server.schedule_review }),
    };
  }
  if (local?.intent === 'answer' && local.expected_revision === fresh.revision &&
      local.request_id !== server?.request_id && !fresh.events.some(e => e.request_id === local.request_id)) return local;
  const last = [...fresh.events].reverse().find(e => e.intent === 'submit');
  return {
    request_id: newId(), expected_revision: fresh.revision, intent: 'answer',
    student_text: last?.student_text ?? '', steps: last?.steps ?? [],
  };
}
