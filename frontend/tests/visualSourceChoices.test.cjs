const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
let mathlive;
test.before(async () => { mathlive = await import('mathlive/ssr'); });

function load(file) {
  const module = { exports: {} };
  const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
    fileName: file,
  }).outputText;
  new Function('exports', 'require', code)(module.exports, (name) => {
    if (name.endsWith('.css')) return {};
    if (name === 'mathlive/ssr') return { convertAsciiMathToLatex: (...args) => mathlive.convertAsciiMathToLatex(...args) };
    if (!name.startsWith('.')) return require(name);
    const relative = path.resolve(path.dirname(file), name);
    return load(fs.existsSync(relative) ? relative : fs.existsSync(relative + '.ts') ? relative + '.ts' : relative + '.tsx');
  });
  return module.exports;
}

const choices = load(path.join(__dirname, '../src/utils/visualSourceChoices.ts'));
const { VisualSourceComparison } = load(path.join(__dirname, '../src/components/VisualSourceComparison.tsx'));
const { VisualConditionConfirmation } = load(path.join(__dirname, '../src/components/VisualConditionConfirmation.tsx'));
const { saveReview } = load(path.join(__dirname, '../src/api/problemOcr.ts'));
const TABLE = '| x | 1 |\n| y | 300 |';
const heads = (visual, table = TABLE) => ({ '[그림에 표시된 정보]': visual, '[표]': table });
function submission() {
  return { id: 1, latest_input: { content_text: '본문', version_number: 1, confirmed_at: null },
    hybrid_transcription: { merged_sections: heads('OmniEdu 그림'), visual_sources: { '[표]': 'omniedu', '[그림에 표시된 정보]': 'omniedu' },
      qwen: { transcription: { sections: heads('Qwen 그림'), format_valid: true } },
      omniedu: { status: 'needs_review', transcription: { sections: heads('OmniEdu 그림', TABLE.replace('300', '30')), format_valid: true } } },
    condition_extraction: { schema_version: 'conditions-v1', status: 'completed', conditions: [
      { id: 'table', kind: 'note', label: '표 · OmniEdu 판독 후보', value: '기존 표', source_text: '기존 표', value_format: 'text' },
      { id: 'visual', kind: 'note', label: '그림 · OmniEdu 판독 후보', value: 'OmniEdu 그림', source_text: 'OmniEdu 그림', value_format: 'text' },
      { id: 'unreadable', kind: 'note', label: '판독 불가 · 미확정', value: '좌표 흐림', source_text: '좌표 흐림', value_format: 'text' },
    ] } };
}
const warning = { code: 'hybrid_visual_difference', section: 'visual', message: '두 모델의 그림 판독이 다릅니다.', first_text: 'Qwen 그림', second_text: 'OmniEdu 그림' };

function buttons(node) {
  if (!React.isValidElement(node)) return [];
  return node.type === 'button' ? [node] : React.Children.toArray(node.props.children).flatMap(buttons);
}

test('comparison section supports old warnings and never selects the body', () => {
  assert.equal(choices.comparisonSection(warning), 'visual');
  assert.equal(choices.comparisonSection({ code: warning.code, message: '두 모델의 표 판독이 다릅니다.' }), 'table');
  assert.equal(choices.comparisonSection({ code: 'hybrid_body_difference', message: warning.message }), null);
});

test('body candidates require a completed model and do not change stored text', () => {
  const saved = submission();
  const model = saved.hybrid_transcription.omniedu;
  model.transcription.sections['[본문과 선택지]'] = '넓이가 3인 부분';
  const original = JSON.stringify(saved);
  assert.equal(choices.bodyCandidateText(saved, 'omniedu'), '넓이가 3인 부분');
  assert.equal(JSON.stringify(saved), original);
  model.status = 'failed';
  assert.equal(choices.bodyCandidateText(saved, 'omniedu'), null);
  model.status = 'needs_review';
  model.transcription.format_valid = false;
  assert.equal(choices.bodyCandidateText(saved, 'omniedu'), null);
});

test('agreeing model conditions can be explicitly confirmed without a disagreement warning', () => {
  const calls = [];
  const saved = submission();
  const element = VisualConditionConfirmation({ submission: saved, choices: {}, disabled: false,
    onConfirm: (...args) => calls.push(args) });
  assert.ok(element);
  const buttons = element.props.children[1].props.children;
  assert.equal(buttons.length, 2);
  buttons[0].props.onClick();
  buttons[1].props.onClick();
  assert.deepEqual(calls, [['table', 'omniedu'], ['visual', 'omniedu']]);
  assert.ok(renderToStaticMarkup(element).includes('유형 분류'));
  saved.hybrid_transcription.omniedu.status = 'failed';
  assert.equal(VisualConditionConfirmation({ submission: saved, choices: {}, disabled: false, onConfirm() {} }), null);
});

test('visual choice previews Qwen while retaining the table and unreadable information', () => {
  const saved = submission();
  const original = JSON.stringify(saved);
  const preview = choices.previewVisualSources(saved, { visual: 'qwen' });
  assert.equal(preview.extraction.conditions.find(c => c.label.startsWith('그림')).value, 'Qwen 그림');
  assert.equal(preview.extraction.conditions.find(c => c.label.startsWith('표')).value, '기존 표');
  assert.ok(preview.extraction.conditions.some(c => c.value === '좌표 흐림'));
  assert.equal(JSON.stringify(saved), original);
});

test('table and visual choices are independent and an explicit absent result removes only its section', () => {
  const saved = submission();
  const preview = choices.previewVisualSources(saved, { table: 'qwen', visual: 'omniedu' });
  assert.equal(preview.tableText, TABLE);
  assert.equal(preview.extraction.conditions.find(c => c.label.startsWith('그림')).value, 'OmniEdu 그림');
  saved.hybrid_transcription.qwen.transcription.sections['[그림에 표시된 정보]'] = '없음';
  const absent = choices.previewVisualSources(saved, { visual: 'qwen' });
  assert.ok(!absent.extraction.conditions.some(c => c.label.startsWith('그림')));
  assert.ok(absent.extraction.conditions.some(c => c.label.startsWith('표')));
});

test('default candidates are not explicit choices and unavailable sources are disabled', () => {
  const saved = submission();
  saved.hybrid_transcription.omniedu.status = 'failed';
  assert.equal(choices.candidateText(saved, 'visual', 'omniedu'), null);
  const calls = [];
  const element = VisualSourceComparison({ warning, section: 'visual', submission: saved, choices: {}, disabled: false,
    onChoose: (...args) => calls.push(args) });
  const [qwen, omni] = buttons(element);
  assert.equal(qwen.props['aria-pressed'], false);
  assert.equal(omni.props['aria-pressed'], false);
  assert.equal(omni.props.disabled, true);
  qwen.props.onClick();
  assert.deepEqual(calls, [['visual', 'qwen']]);
  const html = renderToStaticMarkup(element);
  assert.ok(html.includes('Qwen 설명 사용'));
  assert.ok(html.includes('OmniEdu 설명 사용'));
});

test('clicking an explicit visual choice again clears only that section', () => {
  const calls = [];
  const element = VisualSourceComparison({ warning, section: 'visual', submission: submission(),
    choices: { table: 'omniedu', visual: 'qwen' }, disabled: false, onChoose: (...args) => calls.push(args) });
  const [qwen, omni] = buttons(element);
  assert.equal(qwen.props['aria-pressed'], true);
  assert.equal(omni.props['aria-pressed'], false);
  qwen.props.onClick();
  assert.deepEqual(calls, [['visual', null]]);
});

test('failed Qwen cannot be selected after OmniEdu recovers the body', () => {
  const saved = submission();
  saved.hybrid_transcription.qwen.status = 'failed';
  assert.equal(choices.candidateText(saved, 'visual', 'qwen'), null);
  assert.equal(choices.candidateText(saved, 'visual', 'omniedu'), 'OmniEdu 그림');
});

test('saving or confirming sends chosen provenance alongside the unchanged body', async () => {
  const previous = global.fetch;
  const requests = [];
  global.fetch = async (url, options) => { requests.push({ url, options }); return new Response(JSON.stringify(submission())); };
  try {
    const signal = new AbortController().signal;
    await saveReview(1, '본문', 1, false, signal, { visual: 'qwen' });
    await saveReview(1, '본문', 2, true, signal, { table: 'omniedu', visual: 'qwen' });
    const manual = '본문\n\n[사진에서 확인한 조건]\nOA=4cm.';
    await saveReview(1, manual, 3, true, signal, {});
    assert.equal(requests[0].options.method, 'PATCH');
    assert.deepEqual(JSON.parse(requests[0].options.body), { content_text: '본문', expected_version_number: 1, visual_sources: { visual: 'qwen' } });
    assert.equal(requests[1].options.method, 'POST');
    assert.deepEqual(JSON.parse(requests[1].options.body).visual_sources, { table: 'omniedu', visual: 'qwen' });
    assert.deepEqual(JSON.parse(requests[2].options.body), { content_text: manual, expected_version_number: 3, visual_sources: {} });
  } finally { global.fetch = previous; }
});
