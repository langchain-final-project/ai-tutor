const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
function load(file) {
  const module = { exports: {} };
  const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  new Function('exports', 'require', code)(module.exports, (name) =>
    load(path.resolve(path.dirname(file), name + '.ts')));
  return module.exports;
}
const { listOcrReviews, initialOcrSearch, addOcrTrainingSample, saveOcrReviewedSections } = load(path.join(__dirname, '../src/adminOcrApi.ts'));

test('sends combined name, date, modification, sort and cursor with session credentials', async () => {
  const previous = global.fetch;
  let request;
  global.fetch = async (url, options) => {
    request = { url: new URL(url, 'http://localhost'), options };
    return new Response(JSON.stringify({ items: [], next_cursor: null }));
  };
  try {
    const signal = new AbortController().signal;
    await listOcrReviews('modified', '9223372036854775807', signal, {
      name: ' 김&민수 ', dateFrom: '2026-12-01', dateTo: '2026-12-02', sort: 'oldest',
    });
    assert.equal(request.url.pathname, '/api/admin/ocr-reviews');
    assert.deepEqual(Object.fromEntries(request.url.searchParams), {
      modified: 'true', cursor: '9223372036854775807', q: '김&민수',
      date_from: '2026-12-01', date_to: '2026-12-02', sort: 'oldest',
    });
    assert.equal(request.options.signal, signal);
    assert.equal(request.options.credentials, 'same-origin');
    await listOcrReviews('all', null, signal, initialOcrSearch);
    assert.deepEqual(Object.fromEntries(request.url.searchParams), { sort: 'newest' });
  } finally { global.fetch = previous; }
});

test('sends all reviewed sections and both version guards to distinct save/approval endpoints', async () => {
  const previous = global.fetch;
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return new Response(JSON.stringify({ sample_id: '12', created: true, status: 'draft',
      target_scope: 'hybrid_full_transcription', training_started: false }));
  };
  const sections = { body: '본문 $x^2$\n① 26°', table: '| 1 | 2 |',
    visual: '각 x: 꼭짓점 C, 두 변 CD·CE', unreadable: '좌표 판독 불가' };
  try {
    const signal = new AbortController().signal;
    await saveOcrReviewedSections('9', 2, sections, signal, '11');
    await addOcrTrainingSample('9', 2, sections, signal, '12');
    assert.equal(requests[0].url, '/api/admin/ocr-reviews/9/reviewed-sections');
    assert.equal(requests[1].url, '/api/admin/ocr-reviews/9/training-samples');
    for (const [index, request] of requests.entries()) {
      assert.deepEqual(JSON.parse(request.options.body), { expected_version_number: 2,
        reviewed_sections: sections, expected_review_sample_id: index === 0 ? '11' : '12' });
      assert.equal(request.options.credentials, 'same-origin');
      assert.equal(request.options.method, 'POST');
      assert.equal(request.options.signal, signal);
    }
  } finally { global.fetch = previous; }
});

test('reports stale saved review and never treats a failure as successful approval', async () => {
  const previous = global.fetch;
  global.fetch = async () => new Response(JSON.stringify({ detail: '최신 검수본을 확인해 주세요.' }), { status: 409 });
  try {
    await assert.rejects(saveOcrReviewedSections('9', 2, { body: '본문', table: '없음', visual: '없음', unreadable: '없음' }),
      (error) => error.status === 409 && error.message === '최신 검수본을 확인해 주세요.');
  } finally { global.fetch = previous; }
});
