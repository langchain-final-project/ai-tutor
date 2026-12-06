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
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX }, fileName: file,
  }).outputText;
  new Function('exports', 'require', code)(module.exports, (name) => {
    // This rendering test does not exercise the browser-only math keyboard.
    if (name.endsWith('/MathPad')) return { MathPad: () => null };
    if (name.endsWith('.css')) return {};
    if (!name.startsWith('.')) return require(name);
    const relative = path.resolve(path.dirname(file), name);
    return load(fs.existsSync(relative + '.ts') ? relative + '.ts' : relative + '.tsx');
  });
  return module.exports;
}

const { AdminOcrReviewDetail } = load(path.join(__dirname, '../src/AdminOcrReviewDetail.tsx'));
const { AdminOcrReviewList } = load(path.join(__dirname, '../src/AdminOcrReviewList.tsx'));
const { initialOcrSearch } = load(path.join(__dirname, '../src/adminOcrApi.ts'));
const { updateOcrProgress, initialOcrProgress, ocrProgressMessage } = load(path.join(__dirname, '../src/utils/ocrProgress.ts'));

const review = { review_id: '25', created_at: '2026-12-06T00:00:00Z', original_filename: 'problem.jpg', student_name: null,
  recognized_equation: null, confirmed_equation: null, version_number: null, confirmed_at: null, is_modified: null, has_student_edit: false,
  status: 'failed', failure_code: 'both_models_failed', ocr_attempts: [
    { ocr_result_id: 1, provider: 'qwen', model: 'qwen', status: 'failed', finish_reasons: ['repetition'], issues: ['반복 출력'], text: '직선으로 '.repeat(5) },
    { ocr_result_id: 1, provider: 'omniedu', model: 'omniedu', status: 'failed', finish_reasons: ['length'], issues: ['출력 길이 제한'], text: '<img src=x onerror=alert(1)>' },
  ] };

test('admin list identifies failed OCR even without a student input version', () => {
  const html = renderToStaticMarkup(React.createElement(AdminOcrReviewList, { page: { items: [review], next_cursor: null }, filter: 'all',
    search: initialOcrSearch, loading: false, previous: false, onFilter() {}, onSearch() {}, onOpen() {}, onNext() {}, onPrevious() {} }));
  assert.ok(html.includes('인식 실패'));
  assert.ok(html.includes('원본 사진과 중간 출력을 확인'));
});

test('admin detail shows both failed outputs as inert text and does not approve incomplete data', () => {
  const html = renderToStaticMarkup(React.createElement(AdminOcrReviewDetail, { review, imageUrl: null, photoError: '', onRetryPhoto() {}, onBack() {} }));
  assert.ok(html.includes('반복 출력 감지'));
  assert.ok(html.includes('출력 길이 제한'));
  assert.ok(html.includes('직선으로'));
  assert.ok(html.includes('&lt;img'));
  assert.ok(!html.includes('<img src="x"'));
  assert.ok(html.includes('학생 입력이 아직 준비되지 않았습니다.'));
});

test('fallback progress clears failed Qwen text before streaming the OmniEdu body', () => {
  let progress = { ...initialOcrProgress(), text: '직선으로 '.repeat(5) };
  progress = updateOcrProgress(progress, 'stage', { stage: 'omniedu_fallback' });
  assert.ok(ocrProgressMessage(progress).includes('OmniEdu로 전체 문제'));
  progress = updateOcrProgress(progress, 'region_start', { region_id: 'problem', model: 'omniedu' });
  progress = updateOcrProgress(progress, 'delta', { region_id: 'problem', text: '[본문과 선택지]\n올바른 본문' });
  assert.equal(progress.text, '[본문과 선택지]\n올바른 본문');
});
