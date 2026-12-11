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
const { listOcrReviews, initialOcrSearch, addOcrTrainingSample, saveOcrReviewedSections, saveOcrReview } =
  load(path.join(__dirname, '../src/adminOcrApi.ts'));

test('candidate list requests only unclassified uploads with the existing session', async () => {
  const previous = global.fetch;
  global.fetch = async (url, options) => {
    const parsed = new URL(url, 'http://localhost');
    assert.equal(parsed.pathname, '/api/admin/ocr-reviews');
    assert.equal(parsed.searchParams.get('candidate_status'), 'unclassified');
    assert.equal(options.credentials, 'same-origin');
    return new Response(JSON.stringify({ items: [], next_cursor: null }));
  };
  try {
    await listOcrReviews('all', null, new AbortController().signal, initialOcrSearch, true);
  } finally { global.fetch = previous; }
});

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

test('correction save sends text and both expected versions; exposes conflict status', async () => {
  const previous = global.fetch;
  const body = { content_text: '수정 \\frac{1}{2}\n<script>', expected_version_number: 3, expected_admin_revision: 2 };
  global.fetch = async (url, options) => {
    assert.equal(url, '/api/admin/ocr-reviews/42');
    assert.equal(options.method, 'PATCH');
    assert.equal(options.credentials, 'same-origin');
    assert.deepEqual(JSON.parse(options.body), body);
    return new Response(JSON.stringify({ detail: 'latest revision changed' }), { status: 409 });
  };
  try {
    await assert.rejects(saveOcrReview('42', body), error => error.status === 409 && error.detail === 'latest revision changed');
    global.fetch = async () => new Response(JSON.stringify({ review_id: '42', admin_revision: 3 }));
    assert.equal((await saveOcrReview('42', body)).admin_revision, 3);
  } finally { global.fetch = previous; }
});

test('full OCR document saves carry the source OCR id and never replace the student payload', async () => {
  const previous = global.fetch;
  const document = {schema_version:'ocr-document-v1',body:'관리자 AI 교정',blocks:[{id:'g',kind:'graph',label:'그래프',text:'축 눈금',rows:[],conditions:['A(1,3)'],formulas:['y=2x+1']}]};
  global.fetch = async (url, options) => {
    const body = JSON.parse(options.body);
    assert.equal(url, '/api/admin/ocr-reviews/42');
    assert.equal(body.expected_ocr_result_id, '9223372036854775807');
    assert.deepEqual(body.correction_document, document);
    assert.equal(body.content_text, document.body);
    assert.equal(body.confirmed_equation, undefined);
    return Response.json({admin_correction_document:document,confirmed_equation:'학생 수정본 유지'});
  };
  try {
    const saved = await saveOcrReview('42', {content_text:document.body,expected_version_number:2,expected_admin_revision:0,expected_ocr_result_id:'9223372036854775807',correction_document:document});
    assert.equal(saved.confirmed_equation, '학생 수정본 유지');
  } finally { global.fetch = previous; }
});
