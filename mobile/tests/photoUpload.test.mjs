import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import { photoBody } from '../src/question/api.ts';
import {base64Bytes,bytesBase64} from '../src/tutor-web/protocol.ts';

// Exercise the installed SDK's real encoder: a network mock alone missed this failure.
const code = ts.transpileModule(readFileSync(new URL('../node_modules/expo/src/winter/fetch/convertFormData.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const encoder = {};
new Function('require', 'exports', code)(name => {
  assert.equal(name, '../../utils/blobUtils');
  return { blobToArrayBufferAsync: blob => blob.arrayBuffer() };
}, encoder);
const asset = { uri: 'file:///cache/selected-crop.jpg', width: 1200, height: 1600, mimeType: 'image/jpeg' };

test('SDK 58 rejects the previous URI-only part before sending any network request', async () => {
  const oldForm = { entries: () => [['files', { uri: asset.uri, name: 'crop.jpg', type: 'image/jpeg' }]] };
  await assert.rejects(encoder.convertFormDataAsync(oldForm), /Unsupported FormDataPart/);
});

test('both problem and work photos serialize the selected file bytes with the real SDK encoder', async t => {
  class NativeForm {
    parts = [];
    append(name, value) { this.parts.push([name, value]); }
    entries() { return this.parts.values(); }
  }
  t.mock.property(globalThis, 'FormData', NativeForm);
  const bytes = new Uint8Array([0xff, 0xd8, 1, 2, 3, 0xff, 0xd9]);
  for (const field of ['files', 'file']) {
    const file = { name: 'selected-crop.jpg', type: 'image/jpeg', exists: true, size: bytes.length, bytes: async () => bytes };
    const form = await photoBody(asset, field, selected => { assert.equal(selected.uri, asset.uri); return file; });
    const encoded = await encoder.convertFormDataAsync(form, 'TestPhotoBoundary');
    const header = new TextDecoder().decode(encoded.body);
    assert.ok(header.includes(`name="${field}"; filename="selected-crop.jpg"`));
    assert.ok(header.includes('content-type: image/jpeg'));
    assert.ok(Buffer.from(encoded.body).includes(Buffer.from(bytes)));
    assert.equal(form.parts[0][1], file);
  }
});

test('missing files and actual oversized files fail locally instead of reporting a connection failure', async () => {
  await assert.rejects(photoBody(asset, 'files', () => ({ exists: false, size: 0 })), /사진 파일을 찾지 못했어요/);
  await assert.rejects(photoBody(asset, 'files', () => ({ exists: true, size: 31 * 1024 * 1024 })), /30MB/);
});

function uploadBuilder(write) {
  const directories=[];
  class Directory {
    deleted=false;
    constructor(){directories.push(this);}
    create(){}
    delete(){this.deleted=true;}
  }
  class File {
    exists=false;
    size=0;
    data=new Uint8Array();
    constructor(directory,name){this.name=name;this.type='image/png';this.directory=directory;}
    create(){this.exists=true;}
    async write(data){await write();this.data=data;this.size=data.length;}
    async bytes(){assert.equal(this.directory.deleted,false);return this.data;}
  }
  const compiled=ts.transpileModule(readFileSync(new URL('../src/tutor-web/files.ts',import.meta.url),'utf8'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
  }).outputText;
  const exports={};
  new Function('require','exports',compiled)(name=>{
    if(name==='expo-file-system')return {Directory,File,Paths:{cache:'cache'}};
    if(name==='./protocol')return {base64Bytes};
    throw Error('Unexpected dependency: '+name);
  },exports);
  return {...exports,directories};
}

test('native handwriting uploads wait for SDK 58 asynchronous disk writes on first attempt and retry',async t=>{
  class NativeForm {
    parts=[];
    append(name,value){this.parts.push([name,value]);}
    entries(){return this.parts.values();}
  }
  t.mock.property(globalThis,'FormData',NativeForm);
  const bytes=new Uint8Array([0x89,0x50,0x4e,0x47,13,10,26,10,5,4,3,2,1]);
  for(let attempt=0;attempt<2;attempt++){
    let finishWrite,completed=false;
    const waiting=new Promise(resolve=>finishWrite=resolve);
    const builder=uploadBuilder(()=>waiting);
    const operation=builder.nativeMultipart([{field:'file',name:'handwriting.png',mime:'image/png',data:bytesBase64(bytes)}]);
    operation.then(()=>completed=true);
    await Promise.resolve();await Promise.resolve();
    assert.equal(completed,false,'the form must not escape while its file is still empty');
    finishWrite();
    const upload=await operation;
    const encoded=await encoder.convertFormDataAsync(upload.body,'HandwritingBoundary');
    assert.ok(Buffer.from(encoded.body).includes(Buffer.from(bytes)),'the SDK must send all handwriting bytes');
    assert.equal(builder.directories[0].deleted,false);
    upload.dispose();
    assert.equal(builder.directories[0].deleted,true);
  }
});

test('failed handwriting cache writes stop before upload and clean up the temporary directory',async()=>{
  const builder=uploadBuilder(async()=>{throw Error('disk full');});
  await assert.rejects(builder.nativeMultipart([{field:'file',name:'handwriting.png',data:'AQID'}]),/disk full/);
  assert.equal(builder.directories[0].deleted,true);
});
