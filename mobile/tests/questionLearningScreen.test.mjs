import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as jsx from 'react/jsx-runtime';
import ts from 'typescript';
import * as state from '../src/question/state.ts';
import * as feedback from '../src/question/stepFeedback.ts';
import { formatStudyDate } from '../src/study/model.ts';

// Render the real screen and buttons, replacing only native modules and the hook's I/O.
const code = ts.transpileModule(readFileSync(new URL('../src/screens/QuestionScreen.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const step = { id: 'answer', text: 'x=40°', state: 'active' };
const completion = { status: 'completed', input_key: 'input-1', work_fingerprint: 'work-1', source: 'ai_review', verified: false };
const event = { id: 1, intent: 'submit', student_text: '', steps: [step], response: {
  action: 'tutor_complete', message: '이번 문제의 튜터링을 마쳤어요.', visual_tutoring: completion,
  verification: { judgement: 'undetermined', completion: 'unknown', steps: [] },
  visual_review: { steps: [{ step_id: 'answer', role: 'final_answer', judgement: 'correct', reason: '답 검토' }],
    item_reviews: [{ item_id: 'a', label: '(1)', judgement: 'correct', complete: true, reason: '제출한 답을 확인했어요.' }] },
} };
const snapshot = { id: 7, is_current: true, alternative_practice: true, can_submit: true, target_text: '각 x의 크기', attempt_mode: 'practice',
  state: { solved: false, independent_verified: false, visual_tutoring: completion }, events: [event] };
const available = { available: false, bank_recommendations: { items: [{ question_id: 'bank-1' }] } };

function render(overrides = {}) {
  const calls = [];
  const flow = { draft: { ...state.emptyDraft(), stage: 'solve', sessionId: 7, steps: [step] }, snapshot,
    busy: '', locked: false, hydrated: true, availability: available, path: null, learningLoading: false,
    openBankRecommendation: async id => { calls.push(['bank', id]); }, advance: async () => { calls.push(['advance']); },
    refreshLearning: () => { calls.push(['refresh']); }, ...overrides };
  const deps = {
    'react/jsx-runtime': jsx,
    react: { useCallback: fn => fn, useEffect() {}, useRef: value => ({ current: value }), useState: value => [value, () => {}] },
    'react-native': { ...Object.fromEntries(['ActivityIndicator', 'KeyboardAvoidingView', 'Modal', 'Pressable', 'ScrollView', 'Text', 'TextInput', 'View'].map(name => [name, name])),
      StyleSheet: { create: value => value }, Platform: { OS: 'android' }, Alert: { alert() {} } },
    'expo-router': { router: {}, useLocalSearchParams: () => ({}) },
    'react-native-safe-area-context': { useSafeAreaInsets: () => ({ top: 0, bottom: 0 }) },
    '../auth/SessionProvider': { useSession: () => ({ teacherName: '선생님' }) },
    '../theme': { colors: {}, fonts: {} }, '../components/Icon': { Icon: () => null },
    '../question/MathText': { MathText: ({ text }) => jsx.jsx('Text', { children: text }) },
    '../question/ReadableEditor': { ReadableEditor: ({ value }) => jsx.jsx('Text', { children: value }) },
    '../question/WorkLine': { WorkLine: ({ text }) => jsx.jsx('Text', { children: text }) },
    '../question/stepFeedback': feedback,
    '../question/Photo': { ProblemPhoto: () => null }, '../question/WorkPhotoModal': { WorkPhotoModal: () => null },
    '../question/CameraCaptureModal': { CameraCaptureModal: () => null },
    '../question/api': { questionMessage: error => error.message }, '../question/state': state,
    '../question/useQuestionFlow': { useQuestionFlow: () => flow }, '../study/model': { formatStudyDate },
  };
  const exports = {};
  new Function('require', 'exports', '__DEV__', code)(name => {
    assert.ok(name in deps, `Unexpected native dependency: ${name}`); return deps[name];
  }, exports, false);
  const nodes = [];
  const walk = node => {
    if (Array.isArray(node)) return node.forEach(walk);
    if (!node || typeof node !== 'object') return;
    if (typeof node.type === 'function') return walk(node.type(node.props));
    nodes.push(node); walk(node.props?.children);
  };
  walk(exports.QuestionScreen());
  const content = node => Array.isArray(node) ? node.map(content).join('') : node && typeof node === 'object' ? content(node.props?.children) : node == null || typeof node === 'boolean' ? '' : String(node);
  return { calls, text: nodes.filter(node => node.type === 'Text').map(content).join('\n'),
    button: label => nodes.find(node => node.type === 'Pressable' && content(node.props.children) === label) };
}

test('the native screen exposes server-approved alternative practice without claiming verified success', () => {
  const screen = render();
  assert.match(screen.text, /다른 문제로 확인해요/);
  assert.doesNotMatch(screen.text, /문제를 해결했어요!/);
  const button = screen.button('대체 문제로 검산하기');
  assert.ok(button); assert.equal(button.props.disabled, false); button.props.onPress();
  assert.deepEqual(screen.calls, [['advance']]);
  assert.match(screen.text, /독립 성공으로 기록하지 않아요/);
});

test('an existing scheduled learning path retains its real availability reason', () => {
  const screen = render({ path: { id: 9, policy_version: 'help-review-1-3-7-v1', review_count: 0,
    review_due_at: '2026-12-14T00:00:00Z', next_action: { available: false, reason: '예약한 날짜에 복습해요.' },
    review_goal: { round: 1, title: '개념 적용', description: '같은 개념을 새 문제에 적용해요.' }, history: [] } });
  assert.match(screen.text, /예약한 날짜에 복습해요/);
  assert.match(screen.text, /독립 성공으로 기록하지 않아요/);
  assert.equal(screen.button('예약한 복습 시작하기'), undefined);
});

test('editing a completed solution removes the completion and next-problem button', () => {
  const screen = render({ draft: { ...state.emptyDraft(), stage: 'solve', sessionId: 7, steps: [{ ...step, text: 'x=50°' }] } });
  assert.equal(screen.button('비슷한 문제 풀기'), undefined);
  assert.doesNotMatch(screen.text, /이번 문제의 튜터링을 마쳤어요/);
});

test('busy and pending tutor requests prevent another alternative opening', () => {
  assert.equal(render({busy:'준비 중'}).button('대체 문제로 검산하기').props.disabled,true);
  assert.equal(render({snapshot:{...snapshot,pending_request:{status:'running'}}}).button('대체 문제로 검산하기'),undefined);
});

test('unavailable recommendations show their real reason without opening another problem', () => {
  const screen = render({ availability: { available: false, reason: '유형 확인 후 다음 문제를 추천해요.' } });
  assert.match(screen.text, /유형 확인 후 다음 문제를 추천해요/);
  assert.deepEqual(screen.calls, []);
});

test('verified legacy tutoring retains its original next-learning route', () => {
  const screen = render({ snapshot: { ...snapshot, alternative_practice:false, state: { solved: true }, events: [{ ...event,
    response: { message: '확인했어요.', verification: { judgement: 'correct', completion: 'complete' } } }] },
    availability: { available: true } });
  assert.match(screen.text, /현재 문제의 풀이를 확인했어요/);
  screen.button('비슷한 문제 풀기').props.onPress();
  assert.deepEqual(screen.calls, [['advance']]);
});
