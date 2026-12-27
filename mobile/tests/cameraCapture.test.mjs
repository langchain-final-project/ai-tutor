import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as jsx from 'react/jsx-runtime';
import ts from 'typescript';
import { pictureSizeForOcr } from '../src/question/camera.ts';
import { wholePhoto } from '../src/question/photo-crop.ts';

const code = ts.transpileModule(readFileSync(new URL('../src/question/CameraCaptureModal.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const picture = { uri: 'file:///cache/camera-test.jpg', width: 2448, height: 3264 };
async function settle() { for (let i = 0; i < 8; i++) await Promise.resolve(); }

function mount({ permission = { granted: true, canAskAgain: true }, take = async () => picture, select = async () => {}, cropPhoto = async photo => photo, purpose } = {}) {
  const slots = [], listeners = new Set(), captures = [], selected = [], crops = [];
  let index = 0, closed = 0, requested = 0;
  const nativeCamera = { getAvailablePictureSizesAsync: async () => ['8000x6000', '3264x2448', '1920x1080'],
    takePictureAsync: async options => { captures.push(options); return take(); } };
  const react = {
    useRef: value => slots[index++] ??= { current: value },
    useState(value) { const i = index++; if (!(i in slots)) slots[i] = typeof value === 'function' ? value() : value;
      return [slots[i], next => { slots[i] = typeof next === 'function' ? next(slots[i]) : next; }]; },
    useEffect(fn) { const i = index++; slots[i] ??= { cleanup: fn() }; },
  };
  const deps = {
    react, 'react/jsx-runtime': jsx,
    'expo-camera': { CameraView: 'CameraView', useCameraPermissions: () => [permission, async () => { requested++; permission.granted = true; }] },
    'react-native': { ...Object.fromEntries(['ActivityIndicator', 'Image', 'Modal', 'Pressable', 'Text', 'View'].map(name => [name, name])),
      StyleSheet: { create: value => value }, AppState: { currentState: 'active', addEventListener: (_name, listener) => { listeners.add(listener); return { remove: () => listeners.delete(listener) }; } } },
    'react-native-safe-area-context': { useSafeAreaInsets: () => ({ top: 0, bottom: 0 }) },
    '../theme': { colors: {}, fonts: {} }, './api': { questionMessage: error => error.message }, './camera': { pictureSizeForOcr },
    './PhotoCropView': { PhotoCropView: 'PhotoCropView' }, './photo-crop': { wholePhoto },
    './crop-photo': { cropPhoto: async (photo, crop) => { crops.push(crop); return cropPhoto(photo, crop); } },
  };
  const exports = {};
  new Function('require', 'exports', code)(name => { assert.ok(name in deps, name); return deps[name]; }, exports);
  function render() {
    index = 0; const nodes = [];
    function visit(node) { if (Array.isArray(node)) return node.forEach(visit); if (!node || typeof node !== 'object') return; nodes.push(node); visit(node.props?.children); }
    visit(exports.CameraCaptureModal({ close: () => { closed++; }, select: async photo => { selected.push(photo); await select(photo); }, purpose }));
    const text = node => Array.isArray(node) ? node.map(text).join('') : node && typeof node === 'object' ? text(node.props?.children) : node == null || typeof node === 'boolean' ? '' : String(node);
    const camera = nodes.find(node => node.type === 'CameraView');
    if (camera) camera.props.ref.current = nativeCamera;
    return { camera, nodes, crop: nodes.find(node => node.type === 'PhotoCropView'), button: label => nodes.find(node => node.type === 'Pressable' && text(node) === label), text: nodes.filter(node => node.type === 'Text').map(text).join('\n') };
  }
  return { render, captures, selected, crops, closed: () => closed, requested: () => requested,
    background: () => listeners.forEach(fn => fn('background')), foreground: () => listeners.forEach(fn => fn('active')) };
}
async function ready(view) { view.render().camera.props.onCameraReady(); await settle(); }

test('capture stays inside the app, releases the preview and waits for explicit photo confirmation', async () => {
  const view = mount();
  assert.equal(view.render().nodes.find(node => node.type === 'Modal').props.hardwareAccelerated, true);
  assert.equal(view.render().button('촬영하기').props.disabled, true);
  await ready(view);
  assert.equal(view.render().camera.props.pictureSize, '3264x2448');
  view.render().button('촬영하기').props.onPress(); await settle();
  assert.equal(view.render().camera, undefined);
  assert.ok(view.render().crop);
  assert.equal(view.selected.length, 0); assert.equal(view.closed(), 0);
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.equal(view.selected.length, 1); assert.equal(view.selected[0].uri, picture.uri);
  assert.equal(view.selected[0].width, picture.width); assert.equal(view.closed(), 1);
  assert.deepEqual(view.captures, [{ quality: 1, base64: false, exif: false, skipProcessing: false }]);
});

test('rapid shutter presses cannot start two camera captures', async () => {
  const pending = Promise.withResolvers(); const view = mount({ take: () => pending.promise });
  await ready(view); const shutter = view.render().button('촬영하기');
  shutter.props.onPress(); shutter.props.onPress();
  assert.equal(view.captures.length, 1);
  pending.resolve(picture); await settle();
  assert.ok(view.render().button('이 범위 사용'));
});

test('a failed draft save keeps the captured image for retry instead of returning home', async () => {
  let attempts = 0; const view = mount({ select: async () => { if (++attempts === 1) throw new Error('저장 공간을 확인해 주세요.'); } });
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.equal(view.closed(), 0); assert.match(view.render().text, /저장 공간/);
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.equal(view.closed(), 1); assert.equal(view.captures.length, 1);
});

test('a photo finishing after backgrounding cannot overwrite the current question', async () => {
  const pending = Promise.withResolvers(); const view = mount({ take: () => pending.promise });
  await ready(view); view.render().button('촬영하기').props.onPress();
  view.background(); pending.resolve(picture); await settle();
  assert.equal(view.render().camera, undefined); assert.equal(view.render().button('이 범위 사용'), undefined);
  assert.equal(view.selected.length, 0);
  view.foreground(); assert.ok(view.render().camera);
  assert.equal(view.render().button('촬영하기').props.disabled, true);
});

test('retaking and written-work capture reuse the same in-app camera without selecting an old image', async () => {
  const view = mount({ purpose: 'work' });
  assert.match(view.render().text, /풀이 촬영/);
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  view.render().button('다시 촬영').props.onPress();
  assert.ok(view.render().camera); assert.equal(view.selected.length, 0);
  assert.equal(view.render().button('이 범위 사용'), undefined);
});

test('confirmation selects the cropped file, not the original camera photo', async () => {
  const cropped = { ...picture, uri: 'file:///cache/selected-problem.jpg', width: 1224, height: 1632 };
  const view = mount({ cropPhoto: async () => cropped });
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  const crop = { x: 0.1, y: 0.2, width: 0.5, height: 0.5 };
  view.render().crop.props.change(crop);
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.deepEqual(view.crops, [crop]);
  assert.equal(view.selected[0].uri, cropped.uri);
  assert.equal(view.selected[0].width, 1224);
  assert.equal(view.closed(), 1);
});

test('crop failure keeps the photo and selection available for another attempt', async () => {
  let attempts = 0;
  const view = mount({ cropPhoto: async photo => { if (++attempts === 1) throw new Error('사진을 자르지 못했어요.'); return photo; } });
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  const crop = { x: 0.2, y: 0.1, width: 0.6, height: 0.7 };
  view.render().crop.props.change(crop);
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.match(view.render().text, /자르지 못했어요/);
  assert.equal(view.selected.length, 0); assert.equal(view.closed(), 0);
  assert.deepEqual(view.render().crop.props.crop, crop);
  view.render().button('이 범위 사용').props.onPress(); await settle();
  assert.equal(view.closed(), 1);
});

test('full selection and retake reset the crop instead of reusing a previous problem boundary', async () => {
  const view = mount();
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  view.render().crop.props.change({ x: 0.2, y: 0.1, width: 0.6, height: 0.7 });
  view.render().button('전체 선택').props.onPress();
  assert.deepEqual(view.render().crop.props.crop, wholePhoto);
  view.render().crop.props.change({ x: 0.2, y: 0.1, width: 0.6, height: 0.7 });
  view.render().button('다시 촬영').props.onPress();
  await ready(view); view.render().button('촬영하기').props.onPress(); await settle();
  assert.deepEqual(view.render().crop.props.crop, wholePhoto);
});

test('permission denial has an explicit action and never opens a camera preview', async () => {
  const view = mount({ permission: { granted: false, canAskAgain: true } });
  assert.equal(view.render().camera, undefined);
  view.render().button('카메라 권한 허용').props.onPress(); await settle();
  assert.equal(view.requested(), 1); assert.ok(view.render().camera);
  const denied = mount({ permission: { granted: false, canAskAgain: false } });
  assert.equal(denied.render().button('카메라 권한 허용').props.disabled, true);
  assert.match(denied.render().text, /태블릿 설정/);
});

test('OCR uses a supported document resolution while bounding bitmap memory', () => {
  assert.equal(pictureSizeForOcr(['8000x6000', '3264x2448', '1920x1080']), '3264x2448');
  assert.equal(pictureSizeForOcr(['3840x2160', '1920x1080']), '3840x2160');
  assert.equal(pictureSizeForOcr(['1920x1080', '640x480']), '1920x1080');
  assert.equal(pictureSizeForOcr(['8000x6000', '4000x3000']), '4000x3000');
  assert.equal(pictureSizeForOcr(['bad', '0x0']), undefined);
});
