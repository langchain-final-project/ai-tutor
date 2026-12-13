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

const { TypeCandidateList, typeCandidateLabel } = load(path.join(__dirname, '../src/components/TypeCandidateList.tsx'));
const { refreshTypeMatch } = load(path.join(__dirname, '../src/api/problemOcr.ts'));

test('same named application types show proportional relation and their own school unit', () => {
  const make = (code) => ({ source_topic_code: code, source_topic_name: '실생활에서의 활용',
    scope: { grade: 1, semester: 1, unit_code: '04', unit_name: '좌표평면과 그래프' } });
  assert.equal(typeCandidateLabel(make('7104024')), '실생활에서의 활용 (정비례)');
  assert.equal(typeCandidateLabel(make('7104038')), '실생활에서의 활용 (반비례)');
  const html = renderToStaticMarkup(React.createElement(TypeCandidateList, { candidates: [make('7104024'),
    { source_topic_code: '8206057', source_topic_name: '여러 가지 사각형 사이의 관계',
      scope: { grade: 2, semester: 2, unit_code: '06', unit_name: '삼각형과 사각형의 성질' } }] }));
  assert.ok(html.includes('중1 · 1학기 · 좌표평면과 그래프'));
  assert.ok(html.includes('중2 · 2학기 · 삼각형과 사각형의 성질'));
  assert.equal((html.match(/review-condition-card/g) || []).length, 2);
});

test('legacy missing candidate metadata is not replaced by another candidate unit', () => {
  const html = renderToStaticMarkup(React.createElement(TypeCandidateList, { candidates: [
    { source_topic_code: 'unknown', source_topic_name: '알 수 없는 유형' }] }));
  assert.ok(html.includes('이 후보의 소속 단원 정보가 없습니다.'));
});

test('candidate explains mathematical evidence without presenting a similarity as probability', () => {
  const html = renderToStaticMarkup(React.createElement(TypeCandidateList, { candidates: [
    { source_topic_code: '7208020', source_topic_name: '히스토그램의 이해 종합', score: 0.32,
      semantic_reasons: ['문제에 명시된 통계 자료 형태가 일치합니다.', '<script>임의 지시문</script>'] }
  ] }));
  assert.ok(html.includes('통계 자료 형태가 일치합니다.'));
  assert.ok(!html.includes('<script>'));
  assert.ok(!html.includes('32%'));
});

test('refresh uses saved input version and session without starting OCR', async () => {
  const previous = global.fetch;
  const calls = [];
  const result = { classifier_version: 'problem-bank-retrieval-v6-proportions', candidates: [] };
  global.fetch = async (url, options) => { calls.push({ url, options }); return new Response(JSON.stringify(result)); };
  try {
    const signal = new AbortController().signal;
    assert.deepEqual(await refreshTypeMatch(9, 2, signal), result);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, '/api/submissions/9/type-match');
    assert.equal(calls[0].options.method, 'POST');
    assert.equal(calls[0].options.credentials, 'same-origin');
    assert.equal(calls[0].options.signal, signal);
    assert.deepEqual(JSON.parse(calls[0].options.body), { expected_version_number: 2 });
  } finally { global.fetch = previous; }
});

test('refresh rejects a stale input rather than returning a successful classification', async () => {
  const previous = global.fetch;
  global.fetch = async () => new Response(JSON.stringify({ detail: '문제 내용이 변경되었습니다.' }), { status: 409 });
  try {
    await assert.rejects(refreshTypeMatch(9, 1, new AbortController().signal), (error) => error.status === 409);
  } finally { global.fetch = previous; }
});
