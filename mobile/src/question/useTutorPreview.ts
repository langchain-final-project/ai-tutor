import { useCallback, useState } from 'react';
import catalog from '../practice/generated/m1-s1.json';
import { emptyDraft, type QuestionDraft } from './state';
import type { TutorEvent, TutorIntent, TutorSnapshot } from './types';
import type { QuestionScreenFlow } from '../screens/QuestionScreen';

// Reuse an existing authored exercise; preview messages are never model judgements.
const exercises = catalog.data['m1_s1_u03_exercises.json'].by_concept_id;
const exercise = Object.values(exercises).flat().find(item =>
  'solution' in item && item.solution.length > 1 && !('choices' in item),
)!;
const solution = exercise.solution.map(line => [line.text, line.latex ? `\\(${line.latex}\\)` : ''].filter(Boolean).join('\n'));
const source = exercise.question;
const initialDraft = (): QuestionDraft => ({ ...emptyDraft(), stage: 'solve', mode: 'text',
  text: source, reviewText: source, targetText: source, sessionId: 1, submissionId: 1 });
const initialSnapshot = (): TutorSnapshot => ({ id: 1, submission_id: 1, input_version_number: 1,
  subject: 'math', source_text: source, target_text: source, input_kind: 'text', revision: 0,
  is_current: true, can_submit: true, created_at: '', state: {}, events: [] });

export function useTutorPreview(): QuestionScreenFlow {
  const [draft, setDraft] = useState(initialDraft);
  const [snapshot, setSnapshot] = useState(initialSnapshot);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('개발용 미리보기 · AI 호출과 학습 기록 저장 없이 화면만 확인합니다.');
  const update = useCallback((changes: Partial<QuestionDraft>) => setDraft(current => ({ ...current, ...changes })), []);
  const unavailable = useCallback(async () => { setNotice('미리보기에서는 서버 요청과 사진 업로드를 하지 않아요.'); }, []);
  const reset = useCallback(async () => { setDraft(initialDraft()); setSnapshot(initialSnapshot()); setError(''); }, []);
  const send = async (intent: TutorIntent) => {
    const steps = intent === 'submit' && draft.entry.trim()
      ? [...draft.steps, { id: `preview-${snapshot.revision}`, text: draft.entry.trim(), state: 'active' as const }]
      : draft.steps;
    const index = Math.min(snapshot.state.hint_count ?? 0, solution.length - 1);
    const event: TutorEvent = {
      id: snapshot.revision + 1, request_id: `preview-${snapshot.revision + 1}`, intent,
      student_text: '', steps, created_at: '', state_after: {},
      response: { action: intent === 'answer' ? 'answer' : intent === 'submit' ? 'check' : 'concept_hint',
        reason: 'ui_preview', policy_version: 'ui-preview',
        message: intent === 'submit' ? '미리보기 안내예요. 실제 풀이의 정오를 판정하거나 저장하지 않았어요.'
          : intent === 'answer' ? solution.join('\n\n') : solution[index],
        guidance: { kind: intent === 'submit' ? 'notice' : 'hint', next_hint_intent: 'more_help' },
        verification: null, model: null, usage: {} },
    };
    setDraft(current => ({ ...current, steps, entry: '' }));
    setSnapshot(current => ({ ...current, revision: current.revision + 1,
      events: [...current.events, event], state: { ...current.state,
        hint_count: (current.state.hint_count ?? 0) + (intent === 'hint' || intent === 'more_help' ? 1 : 0) } }));
  };
  return {
    draft, snapshot, hydrated: true, storageError: '', busy: '', locked: false, running: false,
    submission: null, targets: null, asset: null, path: null, availability: null, pathError: '', error, notice,
    update, setError, setNotice, send, reset, refresh: unavailable, advance: unavailable,
    openSession: unavailable, choosePhoto: unavailable, recognize: unavailable, textReview: unavailable,
    confirm: unavailable, chooseTarget: unavailable, run: unavailable, discardFailed() {},
    read: () => draft, restoreSession: async () => null, commit: async changes => update(changes),
    deleteStep: id => update({ steps: draft.steps.map(step => step.id === id ? { ...step, state: 'deleted' } : step) }),
    addPhotoSteps: unavailable,
  };
}
