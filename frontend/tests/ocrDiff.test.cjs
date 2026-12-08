const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/utils/ocrDiff.ts'), 'utf8');
const moduleValue = { exports: {} };
new Function('exports', ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText)(moduleValue.exports);
const { diffOcrText } = moduleValue.exports;

test('highlights only changed signs and retains intervening unchanged text', () => {
  const parts = diffOcrText('2x - 3 = 11\nx < 7', '2x + 3 = 11\nx > 7');
  assert.deepEqual(parts.filter(p => p.kind === 'removed').map(p => p.text), ['-', '<']);
  assert.deepEqual(parts.filter(p => p.kind === 'added').map(p => p.text), ['+', '>']);
});

test('both exact original texts survive whitespace, LaTeX, Korean, emoji and large changes', () => {
  const pairs = [
    ['', '추가'], ['삭제', ''], ['변경 없음', '변경 없음'],
    ['\\frac{1}{2} 값\n  😀 <img>', '\\frac{3}{2} 값\n 😀 <script>'],
    ['x '.repeat(1800), 'y '.repeat(1800)],
  ];
  for (const [original, student] of pairs) {
    const parts = diffOcrText(original, student);
    assert.equal(parts.filter(p => p.kind !== 'added').map(p => p.text).join(''), original);
    assert.equal(parts.filter(p => p.kind !== 'removed').map(p => p.text).join(''), student);
  }
});
