import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import * as jsx from 'react/jsx-runtime';
import { dragPhotoCrop, photoCropHandle, photoCropPixels, wholePhoto } from '../src/question/photo-crop.ts';

const source = file => ts.transpileModule(readFileSync(new URL(`../src/question/${file}`, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

test('each corner changes its own two edges and keeps the opposite corner fixed', () => {
  const crop = { x: 0.2, y: 0.2, width: 0.5, height: 0.5 };
  for (const handle of ['nw', 'ne', 'sw', 'se']) {
    const next = dragPhotoCrop(crop, handle, 0.1, 0.1);
    assert.ok(next.width > 0 && next.height > 0);
    assert.equal(Math.round((handle.endsWith('w') ? next.x + next.width : next.x) * 100), handle.endsWith('w') ? 70 : 20);
    assert.equal(Math.round((handle.startsWith('n') ? next.y + next.height : next.y) * 100), handle.startsWith('n') ? 70 : 20);
  }
});

test('corner crossing, moving outside the photo and letterboxed touches stay bounded', () => {
  const crop = { x: 0.2, y: 0.2, width: 0.5, height: 0.5 };
  for (const handle of ['nw', 'ne', 'sw', 'se', 'move']) for (const delta of [-10, 10]) {
    const next = dragPhotoCrop(crop, handle, delta, delta);
    assert.ok(next.x >= 0 && next.y >= 0 && next.x + next.width <= 1.000001 && next.y + next.height <= 1.000001);
    assert.ok(next.width >= 0.03999 && next.height >= 0.03999);
  }
  assert.equal(photoCropHandle(crop, 0.2, 0.2, 0.02, 0.02), 'nw');
  assert.equal(photoCropHandle(crop, 0.7, 0.2, 0.02, 0.02), 'ne');
  assert.equal(photoCropHandle(crop, 0.2, 0.7, 0.02, 0.02), 'sw');
  assert.equal(photoCropHandle(crop, 0.7, 0.7, 0.02, 0.02), 'se');
  assert.equal(photoCropHandle(crop, 0.4, 0.4, 0.02, 0.02), 'move');
  assert.equal(photoCropHandle(crop, -0.1, 0.4, 0.02, 0.02), null);
});

test('selection maps to bounded original pixels without depending on tablet orientation', () => {
  const photo = { width: 2448, height: 3264 };
  assert.deepEqual(photoCropPixels(photo, wholePhoto), { originX: 0, originY: 0, width: 2448, height: 3264 });
  assert.deepEqual(photoCropPixels(photo, { x: 0.25, y: 0.25, width: 0.5, height: 0.5 }), { originX: 612, originY: 816, width: 1224, height: 1632 });
  const edge = photoCropPixels(photo, { x: 0.9999, y: 0.9999, width: 0.0001, height: 0.0001 });
  assert.ok(edge.width >= 1 && edge.height >= 1 && edge.originX + edge.width <= photo.width && edge.originY + edge.height <= photo.height);
  assert.throws(() => photoCropPixels(photo, { ...wholePhoto, x: NaN }));
  assert.throws(() => photoCropPixels(photo, { ...wholePhoto, width: 2 }));
});

test('native crop saves only the selected pixels and releases bitmap memory on success and failure', async () => {
  const calls = [], output = { uri: 'file:///cache/cropped.jpg', width: 1224, height: 1632 };
  let failed = false;
  const image = { saveAsync: async options => { calls.push(['save', options]); if (failed) throw new Error('disk full'); return output; }, release: () => calls.push(['release-image']) };
  const context = { crop: rect => calls.push(['crop', rect]), renderAsync: async () => image, release: () => calls.push(['release-context']) };
  const exports = {};
  new Function('require', 'exports', source('crop-photo.ts'))(name => {
    if (name === './photo-crop') return { photoCropPixels };
    if (name === 'expo-image-manipulator') return { ImageManipulator: { manipulate: uri => { calls.push(['source', uri]); return context; } }, SaveFormat: { JPEG: 'jpeg' } };
    throw new Error(name);
  }, exports);
  const photo = { uri: 'file:///cache/original.jpg', width: 2448, height: 3264, fileSize: 2000000 };
  assert.equal(await exports.cropPhoto(photo, wholePhoto), photo);
  assert.deepEqual(calls, []);
  const crop = { x: 0.25, y: 0.25, width: 0.5, height: 0.5 };
  const saved = await exports.cropPhoto(photo, crop);
  assert.equal(saved.uri, output.uri); assert.equal(saved.width, 1224); assert.equal(saved.fileSize, undefined);
  assert.deepEqual(calls[1], ['crop', { originX: 612, originY: 816, width: 1224, height: 1632 }]);
  assert.deepEqual(calls.slice(-2), [['release-image'], ['release-context']]);
  failed = true;
  await assert.rejects(exports.cropPhoto(photo, crop), /disk full/);
  assert.deepEqual(calls.slice(-2), [['release-image'], ['release-context']]);
});

test('real crop view maps a corner drag and a move across letterboxing and rotation', () => {
  const slots = []; let index = 0, props = { photo: { uri: 'file:///test.jpg', width: 2000, height: 1000 }, crop: wholePhoto, disabled: false };
  props.change = crop => { props = { ...props, crop }; };
  const react = {
    useState(value) { const i = index++; if (!(i in slots)) slots[i] = value; return [slots[i], next => { slots[i] = typeof next === 'function' ? next(slots[i]) : next; }]; },
    useRef(value) { return slots[index++] ??= { current: value }; },
  };
  const exports = {};
  new Function('require', 'exports', source('PhotoCropView.tsx'))(name => {
    if (name === 'react') return react;
    if (name === 'react/jsx-runtime') return jsx;
    if (name === 'react-native') return { View: 'View', Image: 'Image', StyleSheet: { create: x => x } };
    if (name === '../theme') return { colors: {} };
    if (name === './photo-crop') return { dragPhotoCrop, photoCropHandle };
    throw new Error(name);
  }, exports);
  function render() { index = 0; return exports.PhotoCropView(props).props; }
  render().onLayout({ nativeEvent: { layout: { width: 848, height: 648 } } });
  let view = render(); // Image is 800x400, offset 24,124.
  view.onResponderGrant({ nativeEvent: { locationX: 24, locationY: 124, pageX: 24, pageY: 124 } });
  view.onResponderMove({ nativeEvent: { pageX: 224, pageY: 224, touches: [{}] } }); view.onResponderRelease();
  assert.deepEqual(props.crop, { x: 0.25, y: 0.25, width: 0.75, height: 0.75 });
  view = render();
  view.onResponderGrant({ nativeEvent: { locationX: 500, locationY: 350, pageX: 500, pageY: 350 } });
  view.onResponderMove({ nativeEvent: { pageX: 420, pageY: 310, touches: [{}] } }); view.onResponderRelease();
  assert.equal(props.crop.x, 0.15); assert.equal(props.crop.y, 0.15);
  const selectedPixels = photoCropPixels(props.photo, props.crop);
  render().onLayout({ nativeEvent: { layout: { width: 448, height: 848 } } });
  render();
  assert.deepEqual(photoCropPixels(props.photo, props.crop), selectedPixels);
  props = { ...props, disabled: true };
  assert.equal(render().onStartShouldSetResponder(), false);
});
