const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

function load(file) {
  const compiled = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const loaded = { exports: {} };
  new Function('exports', 'require', compiled)(loaded.exports, name => {
    if (!name.startsWith('.')) return require(name);
    const relative = path.resolve(path.dirname(file), name);
    return load(fs.existsSync(relative) ? relative : fs.existsSync(relative + '.ts') ? relative + '.ts' : relative + '.tsx');
  });
  return loaded.exports;
}
const { VisualCropGallery } = load(path.join(__dirname, '../src/components/VisualCropGallery.tsx'));
const render = (pack) => renderToStaticMarkup(React.createElement(VisualCropGallery, {
  submission: pack ? { problem_package: pack } : null, imageUrl: 'blob:upright-photo',
}));

test('uses crop coordinates in the corrected photo frame and preserves graph/table labels', () => {
  const html = render({ status: 'ready', coordinate_space: { image_size: [120, 80] }, visuals: [
    { asset_id: 'one', kind: 'graph', bbox: [20, 10, 100, 60] },
    { asset_id: 'two', kind: 'table', bbox: [0, 60, 50, 80] },
  ] });
  assert.match(html, /viewBox="20 10 80 50"/);
  assert.match(html, /href="blob:upright-photo" width="120" height="80"/);
  assert.match(html, /aria-label="그래프 1"/);
  assert.match(html, /aria-label="표 2"/);
});

test('distinguishes failed detection from a successful detection with no visual regions', () => {
  assert.match(render({ status: 'source_only', visuals: [] }), /그림 영역을 확보하지 못했어요/);
  assert.match(render({ status: 'ready', visuals: [] }), /검출된 그림 영역이 없어요/);
});

test('handles old packages without preview metadata and submissions without a package', () => {
  assert.equal(render(null), '');
  const html = render({ status: 'ready', visuals: [{ asset_id: 'one', kind: 'figure' }] });
  assert.match(html, /문제 자료 다운로드에서 확인/);
  assert.doesNotMatch(html, /<svg/);
});

test('shows saved Terra candidates and review issues without the Claude call flow', () => {
  const html = render({ status: 'ready', visuals: [{ asset_id: 'one', kind: 'figure' }],
    visual_review_status: 'needs_review', visual_readings: [{ asset_id: 'one', status: 'completed' }],
    visual_facts: [{ target: 'ABC', value: '30', unit: 'degree', status: 'uncertain' }],
    validation: { issues: [{ code: 'formula_conflict', message: '본문과 그림의 함수식이 다릅니다.' }] },
  });
  assert.match(html, /그림에서 읽은 조건/);
  assert.match(html, /ABC: 30 degree/);
  assert.match(html, /미확정/);
  assert.match(html, /본문과 그림의 함수식이 다릅니다/);
  assert.match(html, /아직 검증되지 않았어요/);
  assert.doesNotMatch(html, /Claude|API 연결|연결 확인/);
});

test('new text-only packages do not show a visual approval warning', () => {
  const html = render({ status: 'ready', visuals: [], visual_facts: [], visual_readings: [],
    visual_review_status: 'not_applicable' });
  assert.doesNotMatch(html, /아직 검증되지 않았어요/);
});
