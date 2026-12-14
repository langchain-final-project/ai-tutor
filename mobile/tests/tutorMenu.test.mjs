import * as tutorCopy from '../../frontend/src/tutor-session-copy.ts';
import * as reviewState from '../src/question/state.ts';
import * as feedback from '../src/question/stepFeedback.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const compiled = ts.transpileModule(readFileSync(new URL('../src/screens/QuestionScreen.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
function setup({ locked = false, events = [] } = {}) {
  let cursor = 0;
  const slots = [], calls = [];
  const flow = { hydrated: true, locked, busy: '', running: false,
    draft: { stage: 'solve', sessionId:42, followUp:'', origin: 'question', entry: 'x = 4', steps: [{ id: 'step-1', text: '2x = 8', state: 'active' }] },
    snapshot: { id: 42, is_current: true, target_text: '2x + 3 = 11', source_text: '원본 문제', state: {}, events: events.map(e=>({steps:[], student_text:'',...e})) },
    send: intent => calls.push(['send', intent]), deleteStep: id => calls.push(['delete', id]),
    update() {}, reset: async () => calls.push(['reset']), setError() {}, setNotice() {},
  };
  const react = { useState(initial) { const i = cursor++; if (!(i in slots)) slots[i] = initial; return [slots[i], value => { slots[i] = value; }]; }, useRef: current => ({ current }), useCallback: fn => fn, useEffect() {} };
  const native = Object.fromEntries(['View', 'Text', 'TextInput', 'Pressable', 'ScrollView', 'Modal', 'ActivityIndicator', 'KeyboardAvoidingView'].map(name => [name, name]));
  Object.assign(native, { StyleSheet: { create: value => value }, Platform: { OS: 'android' }, Alert: { alert: (...args) => calls.push(['alert', ...args]) } });
  const rowCode = ts.transpileModule(readFileSync(new URL('../src/question/WorkLine.tsx', import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX }
  }).outputText;
  const rows={};
  const jsx=(type,props)=>({type,props});
  new Function('require','exports',rowCode)(id=>id==='react/jsx-runtime'?{jsx,jsxs:jsx}:id==='react-native'?native:id.endsWith('tutor-session-copy.ts')?tutorCopy:{colors:{},fonts:{}},rows);
  const module = { exports: {} };
  new Function('require', 'exports', '__DEV__', compiled)(id => {
    if (id === 'react') return react;
    if (id === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) };
    if (id === 'react-native') return native;
    if (id === 'expo-router') return { useLocalSearchParams: () => ({}), router: { navigate: url => calls.push(['navigate', url]) } };
    if (id === 'react-native-safe-area-context') return { useSafeAreaInsets: () => ({ top: 0 }) };
    if (id === '../auth/SessionProvider') return { useSession: () => ({ teacherName: '딛고' }) };
    if (id === '../theme') return { colors: {}, fonts: {} };
    if (id === '../question/state') return reviewState;
    if (id === '../question/stepFeedback') return feedback;
    if (id === '../question/WorkLine') return rows;
    if (id === '../study/model') return { formatStudyDate: () => '' };
    return {};
  }, module.exports, false);
  return { calls, flow, render() { cursor = 0; return module.exports.QuestionScreenContent({ flow }); } };
}
function nodes(root) { if(root?.type?.name==='WorkLine') return nodes(root.type(root.props)); return !root || typeof root !== 'object' ? [] : [root, ...[root.props?.children].flat(Infinity).flatMap(nodes)]; }
const find = (tree, label) => nodes(tree).find(n => n.props?.label === label || n.props?.accessibilityLabel === label);

test('B layout exposes all common actions without a hidden menu or resume shortcut', () => {
  const screen = setup(), tree = screen.render();
  assert.ok(find(tree, '풀이 확인'));
  assert.ok(find(tree, '힌트 보기'));
  assert.ok(find(tree, '정답과 풀이 보기'));
  assert.ok(find(tree, '이전 풀이와 안내'));
  assert.ok(find(tree, '원본 문제와 입력 내용'));
  assert.ok(find(tree, '새 문제 질문하기'));
  assert.equal(find(tree, '튜터 더보기'), undefined);
  const composer = nodes(tree).find(n => n.props?.testID === 'tutor-composer');
  assert.ok(find(composer, '풀이 확인'));
  assert.ok(find(composer, '힌트 보기'));
  assert.equal(find(composer, '정답과 풀이 보기'), undefined);
  assert.equal(find(tree, '정답과 풀이 보기').props.accessibilityRole, 'tab');
  const scroll = nodes(tree).find(n => n.type === 'ScrollView');
  assert.ok(!nodes(scroll).includes(composer));
  assert.equal(find(screen.render(), '풀던 문제 불러오기'), undefined);
  assert.deepEqual(screen.calls, []);
});
test('main actions retain the submit and hint intents and their locks', () => {
  const screen = setup();
  find(screen.render(), '풀이 확인').props.onPress();
  find(screen.render(), '힌트 보기').props.onPress();
  assert.deepEqual(screen.calls, [['send', 'submit'], ['send', 'hint']]);
  const locked = setup({ locked: true }), tree = locked.render();
  assert.equal(find(tree, '풀이 확인').props.disabled, true);
  assert.equal(find(tree, '힌트 보기').props.disabled, true);
  assert.equal(find(tree, '정답과 풀이 보기').props.disabled, true);
  assert.equal(find(tree, '1번째 풀이 지우기').props.disabled, true);
  assert.equal(find(tree, '풀이 사진 첨부').props.disabled, true);
});
test('answer action requests the existing answer intent, but cached answers need no new request', () => {
  const screen = setup();
  find(screen.render(), '정답과 풀이 보기').props.onPress();
  assert.deepEqual(screen.calls, [['send', 'answer']]);
  find(screen.render(), '내 풀이로 돌아가기').props.onPress();
  assert.ok(find(screen.render(), '풀이 확인'));
  assert.deepEqual(screen.calls, [['send', 'answer']]);
  const cached = setup({ locked: true, events: [{ id: 1, intent: 'answer', response: { action: 'answer', message: '저장된 해설' } }] });
  const item = find(cached.render(), '정답과 풀이 보기');
  assert.equal(item.props.disabled, false);
  item.props.onPress();
  assert.deepEqual(cached.calls, []);
});
test('original and history remain accessible without submitting or changing work', () => {
  const screen = setup({ events: [{ id: 7, intent: 'hint', response: { message: '저장된 힌트' } }] });
  find(screen.render(), '이전 풀이와 안내').props.onPress();
  assert.ok(nodes(screen.render()).some(n => n.props?.text === '저장된 힌트'));
  find(screen.render(), '원본 문제와 입력 내용').props.onPress();
  assert.ok(nodes(screen.render()).some(n => n.props?.text === '원본 문제'));
  assert.ok(nodes(screen.render()).some(n => n.props?.testID === 'inline-original'));
  assert.ok(nodes(screen.render()).some(n => n.props?.testID === 'inline-history'));
  assert.ok(!nodes(screen.render()).some(n => n.props?.title === '원본 문제와 입력 내용'));
  find(screen.render(), '이전 풀이와 안내').props.onPress();
  assert.ok(!nodes(screen.render()).some(n => n.props?.testID === 'inline-history'));
  assert.deepEqual(screen.calls, []);
});

test('answer tabs preserve unfinished writing and repeated selection does not send twice', () => {
  const screen = setup();
  find(screen.render(), '정답과 풀이 보기').props.onPress();
  find(screen.render(), '정답과 풀이 보기').props.onPress();
  assert.deepEqual(screen.calls, [['send', 'answer']]);
  assert.equal(screen.flow.draft.entry, 'x = 4');
  assert.ok(!nodes(screen.render()).some(n => n.props?.testID === 'tutor-composer'));
  find(screen.render(), '내 풀이로 돌아가기').props.onPress();
  assert.ok(find(screen.render(), '풀이 확인'));
  assert.equal(screen.flow.draft.steps[0].id, 'step-1');
});
test('step deletion is available next to work and preserves the original step ID', () => {
  const screen = setup();
  find(screen.render(), '1번째 풀이 지우기').props.onPress();
  assert.deepEqual(screen.calls, [['delete', 'step-1']]);
});
test('new question still asks before discarding unfinished input', () => {
  const screen = setup();
  find(screen.render(), '새 문제 질문하기').props.onPress();
  assert.equal(screen.calls[0][0], 'alert');
  assert.equal(screen.calls[0][1], '새 문제를 질문할까요?');
  assert.ok(!screen.calls.some(call => call[0] === 'reset'));
});

test('expanding the problem keeps the same server text and makes no AI request', () => {
  const screen = setup();
  const toggle = find(screen.render(), '문제 펼치기·접기');
  assert.equal(toggle.props.accessibilityState.expanded, false);
  toggle.props.onPress();
  assert.equal(find(screen.render(), '문제 펼치기·접기').props.accessibilityState.expanded, true);
  assert.ok(nodes(screen.render()).some(n => n.props?.text === screen.flow.snapshot.target_text));
  find(screen.render(), '문제 펼치기·접기').props.onPress();
  assert.equal(find(screen.render(), '문제 펼치기·접기').props.accessibilityState.expanded, false);
  assert.deepEqual(screen.calls, []);
});

test('the header new-problem action remains disabled during pending work', () => {
  const screen = setup();
  screen.flow.draft.pending = { intent: 'submit' };
  assert.equal(find(screen.render(), '새 문제 질문하기').props.disabled, true);
});
test('Gil layout retains local verified feedback, follow-up and hides stale colors',()=>{
  const screen=setup(), {draft,snapshot}=screen.flow;
  draft.entry='';
  draft.steps=['2x=8','x=5','x=4'].map((text,i)=>({id:'s'+i,text,state:'active'}));
  snapshot.events=[{id:5,request_id:'r',student_text:'',intent:'submit',steps:structuredClone(draft.steps),
    response:{action:'retry',message:'다시 확인해 주세요',verification:{action:'unsupported',steps:[]},step_feedback:['correct','first_error','review'].map((status,i)=>({status,step_id:'s'+i,label:status}))}}];
  const statuses=()=>nodes(screen.render()).filter(n=>n.props?.accessibilityLabel?.includes('풀이 지우기')).length;
  assert.equal(statuses(),3);
  const labels=()=>nodes(screen.render()).filter(n=>['맞음','틀림','확인 필요','검토 전'].includes(n.props?.accessibilityLabel)).map(n=>n.props.children);
  assert.deepEqual(labels(),['O','X','?']);
  assert.ok(find(screen.render(),'궁금한 점 물어보기'));
  snapshot.attempt_mode='independent';
  assert.deepEqual(labels(),[]);
  snapshot.attempt_mode='practice'; draft.steps[1].text='x=4';
  assert.deepEqual(labels(),[]);
});

test('follow-up questions stay separate from work, retain drafts and respect the session lock', () => {
  const screen = setup();
  const { draft } = screen.flow;
  screen.flow.sendFollowUp = () => screen.calls.push(['question', draft.followUp]);
  const toggle = () => find(screen.render(), '궁금한 점 물어보기').props.onPress();
  assert.equal(find(screen.render(), '질문 보내기'), undefined);
  toggle();
  assert.equal(find(screen.render(), '질문 보내기').props.disabled, true);
  draft.followUp = '양변에 왜 같은 수를 더하나요?';
  toggle();
  toggle();
  assert.equal(find(screen.render(), '질문 내용').props.value, draft.followUp);
  find(screen.render(), '질문 보내기').props.onPress();
  assert.deepEqual(screen.calls, [['question', draft.followUp]]);
  assert.equal(draft.entry, 'x = 4');
  screen.flow.locked = true;
  assert.equal(find(screen.render(), '질문 내용').props.editable, false);
  assert.equal(find(screen.render(), '질문 보내기').props.disabled, true);
  screen.flow.snapshot.id++;
  draft.followUp = '';
  assert.equal(find(screen.render(), '질문 보내기'), undefined);
});
