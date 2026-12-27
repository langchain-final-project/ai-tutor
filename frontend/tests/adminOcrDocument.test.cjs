const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const file = path.join(__dirname, '../src/utils/adminOcrDocument.ts');
const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const loaded = { exports: {} };
new Function('exports', 'require', 'module', code)(loaded.exports, require, loaded);
const { cloneOcrDocument, replaceFormula, readEditableRows, tableText, modelTranscriptions } = loaded.exports;
const block = { id:'f', kind:'formula', label:'수식', text:'x+1', rows:[], conditions:[], formulas:[], body_match:'\\(x+1\\)' };

test('formula changes update a uniquely linked body expression without interpreting dollar replacement tokens', () => {
  const doc = { schema_version:'ocr-document-v1', body:'식 \\(x+1\\)을 보세요', blocks:[block] };
  const changed = replaceFormula(doc, 0, '2x+$&');
  assert.equal(changed.body, '식 \\(2x+$&\\)을 보세요');
  assert.equal(changed.blocks[0].text, '2x+$&');
  assert.equal(doc.blocks[0].text, 'x+1');
  const again = replaceFormula(changed, 0, '3x');
  assert.equal(again.body, '식 \\(3x\\)을 보세요');
});
test('ambiguous or detached formula links do not replace other body occurrences', () => {
  const doc = { schema_version:'ocr-document-v1', body:'\\(x+1\\)과 \\(x+1\\)', blocks:[block] };
  assert.equal(replaceFormula(doc, 0, '2x').body, doc.body);
  assert.equal(replaceFormula({...doc,body:'직접 수정한 본문'}, 0, '2x').body, '직접 수정한 본문');
});
test('table conversion preserves empty cells, fractions, Korean text and row order', () => {
  assert.deepEqual(readEditableRows('| 점 | x | y |\n| --- | --- | --- |\n| A | 1/2 | |\n| B | | 3 |'), [['점','x','y'],['A','1/2',''],['B','','3']]);
  const rows = [['a','','c'],['','2','']];
  assert.deepEqual(readEditableRows(tableText(rows)), rows);
  for (const complex of [[['',''],['','']], [['one'],['two']], [['수식 |x|','첫 줄\n둘째 줄'], ['a\tb','']]]) assert.deepEqual(readEditableRows(tableText(complex)), complex);
});
test('uneven, HTML and merged-cell transcriptions are left untouched', () => {
  for (const text of ['|a|b|\n|c|','<table><tr><td rowspan="2">1</td></tr></table>','<fcel>A<lcel><nl>', '줄글 설명']) assert.equal(readEditableRows(text), null);
});
test('cloning preserves raw description and drawing conditions', () => {
  const doc = {schema_version:'ocr-document-v1',body:'본문',blocks:[{...block,kind:'graph',text:'아마 곡선일 수 있음',conditions:['A(1,3)'],formulas:['y=2x+1']}]};
  const next = cloneOcrDocument(doc); next.blocks[0].conditions.push('B(2,5)');
  assert.equal(doc.blocks[0].conditions.length, 1);
  assert.equal(next.blocks[0].text, '아마 곡선일 수 있음');
  assert.deepEqual(next.blocks[0].formulas, ['y=2x+1']);
});
test('model transcripts retain every nested raw string including failed and future providers', () => {
  const first = 'Qwen 전체\n표 | 도형', second = 'OmniEdu 전체\n판독 불가', extra = '새 모델 원문'.repeat(10000);
  const raw = JSON.stringify({ hybrid_transcription:{ qwen:{transcription:{raw_text:first}}, omniedu:{transcription:{raw_text:second}} }, future:[{raw_text:extra}] });
  const values = modelTranscriptions(raw).map((item) => item.text);
  assert.equal(values.length, 3);
  assert.ok(values.includes(first) && values.includes(second) && values.includes(extra));
  assert.deepEqual(modelTranscriptions('{broken'), []);
});
