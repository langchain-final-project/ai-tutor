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
    const base = path.resolve(path.dirname(file), name);
    return load(fs.existsSync(base) ? base : fs.existsSync(base + '.ts') ? base + '.ts' : base + '.tsx');
  });
  return module.exports;
}
const { parseOcrTables } = load(path.join(__dirname, '../src/utils/ocrTables.ts'));
const { replaceOcrTableCell, completeTablePreview } = load(path.join(__dirname, '../src/utils/ocrTables.ts'));
const { OcrTableContent, OcrCellText } = load(path.join(__dirname, '../src/components/OcrTableContent.tsx'));
const { ProblemConditions } = load(path.join(__dirname, '../src/components/ProblemConditions.tsx'));
const { reviewDisplayBlocks } = load(path.join(__dirname, '../src/utils/reviewDisplay.ts'));
const TABLE = '| x(개) | 1 | 2 | 3 | 4 | ... |\n| :---: | :---: | :---: | :---: | :---: | :---: |\n| y(원) | 300 | 600 | 900 | 1200 | ... |';
const WARNING = '미확정(모델 간 판독 차이 또는 보조 판독 실패): ';
const tables = (text, bare = true) => parseOcrTables(text, bare).filter((block) => block.kind === 'table').map((block) => block.table);
const values = (table) => table.rows.map((row) => row.map((entry) => entry.text));
const render = (Component, props) => renderToStaticMarkup(React.createElement(Component, props));

test('duplicate inline and table-section transcriptions display once without changing the saved draft', () => {
  const markdown = '| 줄기 | 12 | 13 |\n|---|---|---|\n| 잎 | 1 | 0 |';
  const html = '<table><tr><th>줄기</th><td>12</td><td>13</td></tr><tr><th>잎</th><td>1</td><td>0</td></tr></table>';
  const draft = [{ id: 'p', kind: 'paragraph', parts: [
    { id: 'first', kind: 'table', text: markdown },
    { id: 'question', kind: 'text', text: '전체 학생은 몇 명인가?' },
    { id: 'heading', kind: 'text', text: '\n[표]\n' },
    { id: 'duplicate', kind: 'table', text: html },
    { id: 'different', kind: 'table', text: markdown.replace('| 1 | 0 |', '| 2 | 0 |') },
  ] }];
  const source = JSON.stringify(draft);
  const display = reviewDisplayBlocks(draft);
  assert.deepEqual(display[0].parts.map(part => part.id), ['first', 'question', 'different']);
  assert.equal(JSON.stringify(draft), source);
  assert.equal(reviewDisplayBlocks(draft)[0].parts.length, 3);
});

const RUNNING_TABLE = String.raw`\begin{tabular}{|c|c|}
\hline
기록(초) & 도수(명) \\
\hline
12 이상 ~ 14 & 4 \\
\hline
14 ~ 16 & [빈칸] \\
\hline
16 ~ 18 & 12 \\
\hline
18 ~ 20 & 5 \\
\hline
20 ~ 22 & [빈칸] \\
\hline
합계 & [빈칸] \\
\hline
\end{tabular}`;

test('running record LaTeX table is a real seven-row table, never math error badges', () => {
  const table = tables(RUNNING_TABLE)[0];
  assert.equal(table.columns,2); assert.equal(table.rows.length,7);
  assert.deepEqual(values(table)[3],['16 ~ 18','12']);
  const html = render(OcrTableContent,{value:RUNNING_TABLE});
  assert.equal((html.match(/<table /g)||[]).length,1);
  assert.ok(!html.includes('수식 확인 필요'));
  assert.ok(!html.includes('\\hline'));
});

test('editing one table cell preserves missing values, math, other tables and surrounding prose', () => {
  const source = '공통 조건\r\n'+RUNNING_TABLE+'\r\n다음 표\r\n'+RUNNING_TABLE;
  const edited=replaceOcrTableCell(source,0,2,0,'14 ~ 16');
  assert.ok(edited.endsWith('다음 표\r\n'+RUNNING_TABLE));
  const parsed=tables(edited);
  assert.equal(parsed.length,2);
  assert.deepEqual(values(parsed[0]).map(row=>row[1]),['도수(명)','4','[빈칸]','12','5','[빈칸]','[빈칸]']);
  const html = render(OcrTableContent,{value:RUNNING_TABLE});
  assert.ok(!html.includes('<textarea'));
  assert.ok(!html.includes('<details'));
});

test('math in LaTeX table cells stays grouped and escaped ampersands are not boundaries',()=>{
  const source=String.raw`\begin{tabular}{cc} A & B \\ \frac{2}{k(k+1)} & a\&b \\ \end{tabular}`;
  assert.deepEqual(values(tables(source)[0]),[['A','B'],[String.raw`\frac{2}{k(k+1)}`,String.raw`a\&b`]]);
});

test('streamed table previews show complete rows and never invent the next incomplete row',()=>{
  const source=RUNNING_TABLE.slice(0,RUNNING_TABLE.indexOf('18 ~ 20')+5);
  const preview=completeTablePreview(source);
  assert.equal(tables(preview)[0].rows.length,4);
  assert.ok(!preview.includes('18 ~'));
  assert.ok(source.includes('18 ~'));
  assert.equal(completeTablePreview(RUNNING_TABLE),RUNNING_TABLE);
});

test('ordinary numeric arrays remain mathematical matrices',()=>{
  assert.equal(tables(String.raw`\[\begin{array}{cc}1&2\\3&4\end{array}\]`).length,0);
});

test('actual stored chocolate table renders all original values in six columns', () => {
  const table = tables(TABLE)[0];
  assert.equal(table.columns, 6);
  assert.deepEqual(values(table), [['x(개)', '1', '2', '3', '4', '...'], ['y(원)', '300', '600', '900', '1200', '...']]);
  const html = render(OcrTableContent, { value: WARNING + TABLE });
  assert.equal((html.match(/<table /g) || []).length, 1);
  assert.ok(html.indexOf('review-ocr-table-warning') < html.indexOf('<table '));
  assert.ok(!html.includes('인식 원문 보기'));
  assert.ok(!html.slice(html.indexOf('<table '), html.indexOf('</table>')).includes('미확정'));
});

test('different headings, blank cells, decimals and negative numbers are preserved without repair', () => {
  const text = '| 구간 | 도수 | 비고 |\n|---|---|---|\n| -2.5 이상 | 0 | |\n| 3 미만 | 판독 불가 | ? |';
  assert.deepEqual(values(tables(text)[0]), [['구간', '도수', '비고'], ['-2.5 이상', '0', ''], ['3 미만', '판독 불가', '?']]);
  const wrong = TABLE.replace('| 300 |', '| 30 |');
  assert.equal(values(tables(wrong)[0])[1][1], '30');
});

test('Markdown pipes within formulas, escaped text and inline code do not create columns', () => {
  const text = String.raw`| 값 | 설명 |
|---|---|
| $|x|$ | a\|b |
| \(\frac{1}{2}\) | \text{a|b} |
| 3 | ` + '`a|b` |';
  // The undelimited command containing a raw pipe is ambiguous and must remain raw.
  assert.equal(tables(text).length, 0);
  const valid = text.replace(String.raw`\text{a|b}`, String.raw`\(\text{a|b}\)`);
  assert.equal(tables(valid)[0].columns, 2);
  assert.equal(values(tables(valid)[0])[1][0], '$|x|$');
  assert.equal(values(tables(valid)[0])[1][1], 'a|b');
});

test('two tables and intervening descriptions are retained as separate blocks', () => {
  const text = '첫 번째 자료\n' + TABLE + '\n\n두 번째 자료\n| 이름 | 수 |\n|---|---|\n| A | 7 |\n끝 설명';
  const blocks = parseOcrTables(text, true);
  assert.equal(blocks.filter((block) => block.kind === 'table').length, 2);
  assert.ok(blocks.some((block) => block.kind === 'text' && block.text.includes('두 번째 자료')));
  assert.ok(blocks.some((block) => block.kind === 'text' && block.text.includes('끝 설명')));
});

test('plain pipe rows are accepted only in explicit table context', () => {
  const text = '| 항목 | A | B |\n| 수 | 5 | 8 |';
  assert.equal(tables(text, false).length, 0);
  assert.equal(tables(text, true)[0].columns, 3);
  assert.equal(tables('a | b', true).length, 0);
});

test('a one-column table is rendered without inventing an additional column', () => {
  const table = tables('| 보기 |\n|---|\n| 조건 A |\n| 조건 B |')[0];
  assert.equal(table.columns, 1);
  assert.deepEqual(values(table), [['보기'], ['조건 A'], ['조건 B']]);
});

for (const wrapper of ['markdown', 'html']) test(`fenced ${wrapper} model output is displayed as a table`, () => {
  const text = wrapper === 'html' ? '<table><tr><td>A</td><td>B</td></tr></table>' : TABLE;
  assert.equal(tables('```' + wrapper + '\n' + text + '\n```').length, 1);
});

test('HTML row/column spans, captions and header scopes are preserved', () => {
  const text = '<table><caption>도수 &amp; 비율</caption><thead><tr><th rowspan="2">항목</th><th colspan="2">값</th></tr>'
    + '<tr><th>A</th><th>B</th></tr></thead><tbody><tr><th scope="row">개수</th><td>3</td><td>4</td></tr></tbody></table>';
  const table = tables(text)[0];
  assert.equal(table.caption, '도수 & 비율');
  assert.equal(table.columns, 3);
  assert.equal(table.rows[0][0].rowSpan, 2);
  assert.equal(table.rows[0][1].colSpan, 2);
  assert.equal(table.rows[1][0].scope, 'col');
  assert.equal(table.rows[2][0].scope, 'row');
  const html = render(OcrTableContent, { value: text });
  assert.ok(html.includes('rowSpan="2"') || html.includes('rowspan="2"'));
  assert.ok(html.includes('colSpan="2"') || html.includes('colspan="2"'));
});

test('HTML line breaks, encoded comparison signs and superscripts stay readable', () => {
  const table = tables('<table><tr><td>x&lt;3<br>조건</td><td>cm<sup>2</sup></td></tr></table>')[0];
  assert.deepEqual(values(table), [['x<3\n조건', 'cm^{2}']]);
});

for (const invalid of [
  '| A | B |\n|---|---|\n| 1 |',
  '<table><tr><td colspan="3">A</td></tr><tr><td>B</td><td>C</td></tr></table>',
  '<table><tr><td rowspan="3">A</td><td>B</td></tr></table>',
  '<table><tr><td colspan="0">A</td></tr></table>',
  '<table><tr><td><table><tr><td>A</td></tr></table></td></tr></table>',
]) test('malformed structure falls back to text instead of inventing cells: ' + invalid.slice(0, 42), () => {
  assert.equal(tables(invalid).length, 0);
  assert.equal(parseOcrTables(invalid, true).filter((block) => block.kind === 'text').map((block) => block.text).join(''), invalid);
});

test('hostile HTML is never inserted as active markup', () => {
  const attack = '<table><tr><td><img src=x onerror="alert(1)"></td></tr></table>';
  const html = render(OcrTableContent, { value: attack });
  assert.equal(tables(attack).length, 0);
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
  const attributes = render(OcrTableContent, { value: '<table onclick="alert(1)"><tr><td onmouseover="alert(2)">값</td></tr></table>' });
  assert.ok(!attributes.slice(0, attributes.indexOf('<details')).includes('onclick='));
});

test('math cells use KaTeX while incomplete delimiters remain visible text', () => {
  assert.ok(render(OcrCellText, { text: String.raw`\(\frac{1}{2}\)` }).includes('class="katex"'));
  const unfinished = render(OcrCellText, { text: '$$x' });
  assert.ok(unfinished.includes('$$x'), unfinished);
  assert.ok(render(OcrCellText, { text: '$300' }).includes('$300'));
});

test('full saved table replaces split display conditions without touching original input', () => {
  const extraction = { schema_version: 'conditions-v1', status: 'completed', conditions: [
    { id: 'table-1', kind: 'note', label: '표 · OmniEdu 판독 후보', value: WARNING + TABLE.slice(0, 65), value_format: 'text', source_text: TABLE.slice(0, 65) },
    { id: 'table-2', kind: 'note', label: '표 · OmniEdu 판독 후보', value: TABLE.slice(65), value_format: 'text', source_text: TABLE.slice(65) },
    { id: 'figure', kind: 'note', label: '그림 · 판독 후보', value: '선분 AB', value_format: 'text', source_text: '선분 AB' },
  ] };
  const original = JSON.stringify(extraction);
  const html = render(ProblemConditions, { extraction, tableText: TABLE });
  assert.equal((html.match(/<table /g) || []).length, 1);
  assert.ok(html.includes('선분 AB'));
  assert.ok(html.includes('1200'));
  assert.ok(!html.includes(WARNING));
  const body = render(OcrTableContent, { value: TABLE });
  const conditions = render(ProblemConditions, { extraction, tableText: TABLE, hideTables: true });
  assert.equal(((body + conditions).match(/<table /g) || []).length, 1);
  assert.ok(conditions.includes('선분 AB'));
  assert.ok(!conditions.includes('OmniEdu 판독 후보'));
  assert.equal(render(ProblemConditions, { extraction: { ...extraction, conditions: extraction.conditions.slice(0, 2) }, tableText: TABLE, hideTables: true }), '');
  assert.equal(JSON.stringify(extraction), original);
});

test('legacy OmniEdu warning is hidden while fallback and unreadable information remain visible', () => {
  const extraction = { schema_version: 'conditions-v1', status: 'completed', conditions: [
    { id: 'omni', kind: 'note', label: '그림 · OmniEdu 판독 후보', value: WARNING + '선분 AB', value_format: 'text', source_text: '선분 AB' },
    { id: 'fallback', kind: 'note', label: '그림 · Qwen 대체 판독 후보', value: WARNING + '선분 CD', value_format: 'text', source_text: '선분 CD' },
    { id: 'unreadable', kind: 'note', label: '그림 · OmniEdu 판독 후보', value: '미확정(좌표 판독 불가): 점 P', value_format: 'text', source_text: '점 P' },
  ] };
  const original = JSON.stringify(extraction);
  const html = render(ProblemConditions, { extraction });
  assert.ok(html.includes('선분 AB'));
  assert.ok(!html.includes(WARNING + '선분 AB'));
  assert.ok(html.includes(WARNING + '선분 CD'));
  assert.ok(html.includes('미확정(좌표 판독 불가): 점 P'));
  assert.equal(JSON.stringify(extraction), original);
});

test('huge column counts fall back without allocating a made-up grid', () => {
  const row = Array.from({ length: 41 }, (_, i) => i).join('|');
  assert.equal(tables(`|${row}|\n|${row}|`).length, 0);
});
