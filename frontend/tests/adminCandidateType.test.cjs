const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

const moduleFile = path.join(__dirname, '../src/AdminCandidateType.tsx');
const code = ts.transpileModule(fs.readFileSync(moduleFile, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  fileName: moduleFile,
}).outputText;
const loaded = { exports: {} };
new Function('exports', 'require', code)(loaded.exports, require);
const { AdminCandidateType } = loaded.exports;

const match = {
  selected_type: { source_topic_code: 'linear-equation', source_topic_name: '일차방정식의 풀이' },
  scope: { grade: 1, semester: 1, unit_code: '03', unit_name: '문자와 식' },
  input_version_number: 2, method: 'retrieval', is_provisional: true, reasons: [],
};
function render(review) {
  return renderToStaticMarkup(React.createElement(AdminCandidateType, {
    review: { candidate_status: 'unclassified', admin_revision: 0, ...review },
  }));
}

test('saved provisional type is visible with its unit and input version; difficulty stays unknown', () => {
  const html = render({ type_match: match });
  assert.ok(html.includes('자동 추정 유형: 일차방정식의 풀이'));
  assert.ok(html.includes('1학년 · 1학기 · 문자와 식'));
  assert.ok(html.includes('입력 버전 2'));
  assert.ok(html.includes('난이도는 미확정'));
});

test('manual choices are not relabeled as automatic classification', () => {
  const html = render({ type_match: { ...match, method: 'manual', is_provisional: false } });
  assert.ok(html.includes('선택 유형: 일차방정식의 풀이'));
  assert.ok(!html.includes('자동 추정 유형:'));
});

test('missing and withheld classifications do not invent a selected topic', () => {
  assert.ok(render({ type_match: null }).includes('유형분류 대기'));
  const html = render({ type_match: { ...match, selected_type: null, reasons: ['비교 가능한 유형이 없습니다.'] } });
  assert.ok(html.includes('유형 자동분류 보류'));
  assert.ok(html.includes('비교 가능한 유형이 없습니다.'));
  assert.ok(!html.includes('일차방정식의 풀이'));
});

test('reviewed corrections keep the classification source visible', () => {
  assert.ok(render({ type_match: match, admin_revision: 1 }).includes('관리자 교정 전 학생 입력'));
});
