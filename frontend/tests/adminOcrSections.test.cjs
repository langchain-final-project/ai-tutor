const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

function load(file) {
  const module = { exports: {} };
  const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
    fileName: file,
  }).outputText;
  new Function('exports', 'require', code)(module.exports, (name) => {
    if (!name.startsWith('.')) return require(name);
    const relative = path.resolve(path.dirname(file), name);
    return load(fs.existsSync(relative) ? relative : fs.existsSync(relative + '.ts') ? relative + '.ts' : relative + '.tsx');
  });
  return module.exports;
}

const { initialReviewSections, fullReviewText, completeReview } = load(path.join(__dirname, '../src/utils/ocrReviewSections.ts'));
const { AdminOcrTrainingForm } = load(path.join(__dirname, '../src/AdminOcrTrainingForm.tsx'));
const review = { review_id: '9', version_number: 2, recognized_equation: 'OCR 본문',
  confirmed_equation: '학생 수정 본문', confirmed_at: 'confirmed' };

test('missing old condition records stay blank until the administrator inspects the photo', () => {
  const sections = initialReviewSections(review);
  assert.deepEqual(sections, { body: '학생 수정 본문', table: '', visual: '', unreadable: '' });
  assert.equal(completeReview(sections), false);
  assert.equal(completeReview({ ...sections, table: '없음', visual: '없음', unreadable: '없음' }), true);
});

test('reopening prioritizes all four saved review fields over the original and student text', () => {
  const saved = { body: '최종 본문', table: '1행 2열', visual: '각 x의 꼭짓점 C', unreadable: '좌표 불명' };
  const actual = initialReviewSections({ ...review, reviewed_sections: saved });
  assert.deepEqual(actual, saved);
  actual.visual = '교정한 각 위치';
  assert.equal(saved.visual, '각 x의 꼭짓점 C');
  assert.match(fullReviewText(actual), /\[표\]\n1행 2열\n\n\[그림에 표시된 정보\]\n교정한 각 위치/);
});

test('admin form renders four editable fields and one save-and-queue button', () => {
  const html = renderToStaticMarkup(React.createElement(AdminOcrTrainingForm, { review: {
    ...review, recognized_sections: { body: 'OCR 본문', table: '없음', visual: '각 x의 꼭짓점 C', unreadable: '없음' },
  }, photoReady: true }));
  assert.equal((html.match(/<textarea/g) || []).length, 4);
  for (const key of ['body', 'table', 'visual', 'unreadable']) assert.ok(html.includes(`id="admin-final-${key}"`));
  assert.ok(html.includes('각 x의 꼭짓점 C'));
  assert.ok(html.includes('최종 검수본 저장'));
  assert.equal((html.match(/<button/g) || []).length, 1);
  assert.ok(!html.includes('학습 데이터에 추가'));
});
