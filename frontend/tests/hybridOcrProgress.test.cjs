const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/utils/ocrProgress.ts'), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const target = { exports: {} };
new Function('exports', 'require', 'module', code)(target.exports, require, target);
const { initialOcrProgress, updateOcrProgress, ocrProgressMessage } = target.exports;

test('OmniEdu stage preserves Qwen body and describes the secondary reader', () => {
  const primary = updateOcrProgress(initialOcrProgress(), 'delta', { text: '학생이 확인할 본문' });
  const secondary = updateOcrProgress(primary, 'stage', { stage: 'omniedu' });
  assert.equal(secondary.text, primary.text);
  assert.equal(secondary.stage, 'omniedu');
  assert.match(ocrProgressMessage(secondary), /그림·그래프·표/);
});
