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
const { listOcrReviews, initialOcrSearch } = load(path.join(__dirname, '../src/adminOcrApi.ts'));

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
