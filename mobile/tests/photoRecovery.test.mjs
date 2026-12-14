import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as jsx from 'react/jsx-runtime';
import ts from 'typescript';
import { emptyDraft, parseDraft, newQuestionAction } from '../src/question/state.ts';
import { recoverProblemPhoto, selectedProblemPhoto } from '../src/question/photo-recovery.ts';

const now = Date.parse('2026-12-13T12:00:00Z');
const photo = { uri: 'file:///data/user/0/com.didgo.student/cache/camera.jpg', width: 2000, height: 3000, fileSize: 2345678, mimeType: 'image/jpeg' };
const draft = () => ({ ...emptyDraft(), origin: 'learning', photoRequestedAt: now });

test('a destroyed camera activity restores its photo, original destination and OCR-ready input', async () => {
  const recovered = await recoverProblemPhoto(parseDraft(JSON.stringify(draft())), async () => ({ canceled: false, assets: [photo] }), now);
  assert.equal(recovered.stage, 'input'); assert.equal(recovered.mode, 'photo');
  assert.equal(recovered.origin, 'learning'); assert.deepEqual(recovered.photoAsset, photo);
  assert.equal(recovered.photoRecovered, true); assert.equal(recovered.photoRequestedAt, undefined);
  assert.deepEqual(parseDraft(JSON.stringify(recovered)), recovered);
  assert.equal(newQuestionAction(recovered, null), 'confirm');
});

test('recovery never consumes another account or an unrelated work-photo picker result', async () => {
  let consumed = 0;
  const saved = { ...emptyDraft(), text: '현재 계정의 작성 중인 문제' };
  assert.equal(await recoverProblemPhoto(saved, async () => { consumed++; return { canceled: false, assets: [photo] }; }, now), saved);
  assert.equal(consumed, 0);
});

test('cancelling capture preserves earlier input and returns to the question screen', async () => {
  const saved = { ...draft(), text: '이전 입력', steps: [{ id: 's1', text: 'x=4', state: 'active' }] };
  const recovered = await recoverProblemPhoto(saved, async () => ({ canceled: true, assets: null }), now);
  assert.equal(recovered.text, saved.text); assert.deepEqual(recovered.steps, saved.steps);
  assert.equal(recovered.photoRequestedAt, undefined); assert.equal(recovered.photoRecovered, true);
});

test('native errors and missing images preserve the draft and offer an explicit retry message', async () => {
  for (const result of [null, { code: 'ERR_CAMERA', message: 'native error' }, { canceled: false, assets: [{ ...photo, fileSize: 31 * 1024 * 1024 }] }]) {
    const recovered = await recoverProblemPhoto({ ...draft(), text: '보존할 입력' }, async () => result, now);
    assert.equal(recovered.text, '보존할 입력'); assert.match(recovered.photoRecoveryNotice, /다시 선택하거나 촬영/);
    assert.equal(recovered.photoRequestedAt, undefined);
  }
});

test('expired picker requests cannot restore a stale image as the current problem', async () => {
  let consumed = false;
  const recovered = await recoverProblemPhoto({ ...draft(), photoRequestedAt: now - 3600000 }, async () => { consumed = true; return null; }, now);
  assert.equal(consumed, false); assert.equal(recovered.photoAsset, undefined);
  assert.match(recovered.photoRecoveryNotice, /오래된 촬영 결과/);
});

test('a normal successful selection also survives a full app restart without an OCR submission', () => {
  const selected = selectedProblemPhoto(draft(), photo);
  const restored = parseDraft(JSON.stringify(selected));
  assert.deepEqual(restored.photoAsset, photo); assert.equal(restored.submissionId, undefined);
  assert.equal(restored.photoRequestedAt, undefined); assert.equal(restored.photoRecovered, undefined);
  assert.throws(() => selectedProblemPhoto(draft(), { ...photo, uri: 'https://untrusted.example/photo.jpg' }));
});

function entry(profile, value, hydrated) {
  const code = ts.transpileModule(readFileSync(new URL('../src/app/index.tsx', import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const deps = { 'react/jsx-runtime': jsx, 'expo-router': { Redirect: 'Redirect' }, 'react-native': { ActivityIndicator: 'Loading' },
    '../auth/SessionProvider': { useSession: () => ({ profile }) }, '../question/QuestionProvider': { useQuestionDraft: () => ({ draft: value, hydrated }) } };
  const exports = {};
  new Function('require', 'exports', code)(name => deps[name], exports);
  return exports.default();
}

test('app entry waits for photo recovery before choosing home or the restored question', () => {
  assert.equal(entry({ user_id: 'student' }, emptyDraft(), false).type, 'Loading');
  assert.equal(entry({ user_id: 'student' }, { ...emptyDraft(), photoRecovered: true }, true).props.href, '/(tabs)/question');
  assert.equal(entry({ user_id: 'student' }, emptyDraft(), true).props.href, '/(tabs)');
  assert.equal(entry(null, { ...emptyDraft(), photoRecovered: true }, true).props.href, '/login');
});

test('the real draft provider consumes a pending camera result once and persists it across effect remounts', async () => {
  const capturedAt = Date.now();
  const disk = new Map();
  const namespace = 'didgo.question.v1:https://api.example.test:student-a';
  disk.set(namespace, JSON.stringify({ ...draft(), photoRequestedAt: capturedAt }));
  let consumed = 0, writes = 0, index = 0;
  const slots = [], effects = [];
  const react = {
    createContext: () => ({ Provider: 'DraftProvider' }), useCallback: fn => fn,
    useEffect: fn => { effects.push(fn); },
    useRef: value => slots[index++] ??= { current: value },
    useState(value) {
      const i = index++; if (!(i in slots)) slots[i] = typeof value === 'function' ? value() : value;
      return [slots[i], next => { slots[i] = typeof next === 'function' ? next(slots[i]) : next; }];
    },
  };
  const deps = {
    react, 'react/jsx-runtime': jsx,
    '@react-native-async-storage/async-storage': { __esModule: true, default: { getItem: async key => disk.get(key) ?? null,
      multiSet: async pairs => { writes++; pairs.forEach(([key, value]) => disk.set(key, value)); } } },
    'expo-image-picker': { getPendingResultAsync: async () => { consumed++; return { canceled: false, assets: [photo] }; } },
    '../api': { draftOrigin: 'https://api.example.test' },
    '../auth/SessionProvider': { useSession: () => ({ profile: { user_id: 'student-a' } }) },
    './state': await import('../src/question/state.ts'), './draft-storage': await import('../src/question/draft-storage.ts'),
    './photo-recovery': await import('../src/question/photo-recovery.ts'),
  };
  const code = ts.transpileModule(readFileSync(new URL('../src/question/QuestionProvider.tsx', import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const exports = {};
  new Function('require', 'exports', code)(name => deps[name], exports);
  const scoped = exports.QuestionProvider({ children: null });
  const render = () => { index = 0; return scoped.type(scoped.props).props.value; };
  assert.equal(render().hydrated, false);
  effects[0]()(); // Strict Mode cleanup before the first native result resolves.
  const cleanup = effects[0]();
  await new Promise(resolve => setImmediate(resolve));
  const restored = render();
  assert.equal(restored.hydrated, true); assert.deepEqual(restored.draft.photoAsset, photo);
  assert.equal(restored.draft.photoRecovered, true); assert.equal(restored.draft.photoRequestedAt, undefined);
  assert.equal(consumed, 1); assert.equal(writes, 1);
  assert.deepEqual(JSON.parse(disk.get(namespace)).photoAsset, photo);
  cleanup();
});
