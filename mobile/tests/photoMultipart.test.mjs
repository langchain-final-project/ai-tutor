import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import { photoBody } from '../src/question/api.ts';

// Exercise the installed Expo serializer that rejected the previous URI-only part.
const source = readFileSync(new URL('../node_modules/expo/src/winter/fetch/convertFormData.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const module = { exports: {} };
new Function('require', 'exports', compiled)(() => ({ blobToArrayBufferAsync: blob => blob.arrayBuffer() }), module.exports);

test('Expo serializes the actual photo bytes and Unicode filename instead of rejecting a URI object', async () => {
  const asset = { uri: 'file:///cache/photo.jpg', fileName: '평면도형의성질_1.jpg', mimeType: 'image/jpeg', width: 1322, height: 958 };
  const jpeg = new Uint8Array([255, 216, 255, 0, 1, 2, 255, 217]);
  const form = await photoBody(asset, 'files', () => new Blob([jpeg], { type: asset.mimeType }));
  const { body } = await module.exports.convertFormDataAsync(form, 'test-boundary');
  const text = new TextDecoder().decode(body);
  assert.match(text, /name="files"/);
  assert.ok(text.includes(encodeURIComponent(asset.fileName)));
  assert.match(text, /content-type: image\/jpeg/);
  assert.ok(Buffer.from(body).includes(Buffer.from(jpeg)));
  await assert.rejects(module.exports.convertFormDataAsync({ entries: () => [['files', { uri: asset.uri }]] }), /Unsupported FormDataPart/);
});

test('native file input is passed directly without the unsupported ArrayBuffer-to-Blob conversion', async () => {
  const apiSource = readFileSync(new URL('../src/question/api.ts', import.meta.url), 'utf8');
  const apiCode = ts.transpileModule(apiSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  const jpeg = new Uint8Array([255, 216, 255, 217]);
  class NativeFile {
    constructor(uri) { this.uri = uri; }
    exists = true; size = jpeg.length; type = 'image/jpeg'; name = 'native.jpg';
    bytes() { return Promise.resolve(jpeg); }
    slice() { throw Error('ArrayBuffer-to-Blob conversion is unsupported on this native runtime'); }
  }
  class NativeForm {
    parts = [];
    append(key, value) { this.parts.push([key, value]); }
    entries() { return this.parts.values(); }
  }
  const api = { exports: {} };
  new Function('require', 'exports', 'FormData', apiCode)(id => id === 'expo-file-system' ? { File: NativeFile } : {}, api.exports, NativeForm);
  const form = await api.exports.photoBody({ uri: 'file:///cache/native.jpg' }, 'files');
  assert.ok([...form.entries()][0][1] instanceof NativeFile);
  const { body } = await module.exports.convertFormDataAsync(form, 'native-boundary');
  assert.ok(Buffer.from(body).includes(Buffer.from(jpeg)));
});
