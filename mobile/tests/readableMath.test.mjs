import test from 'node:test';
import assert from 'node:assert/strict';
import { accessibleMathText, mathContent, mathHtml, readablePlainText } from '../src/question/math-html.ts';
import { reviewEditParts, replaceReviewText, replaceOcrTableCell } from '../src/question/review-edit.ts';
import { parseOcrTables } from '../../frontend/src/utils/ocrTables.ts';

export const choices = String.raw`02 다음 그림과 같이 $\angle C=90^\circ$인 직각삼각형 $ABC$에서 $\overline{AB}=\overline{BD}$이다.
\begin{enumerate}
\item $2+\sqrt{3}$
\item $2+\sqrt{2}$
\item $\sqrt{2}+1$
\item $\sqrt{3}+\sqrt{2}$
\item $\sqrt{3}+1$
\end{enumerate}`;
export const table = String.raw`[표]
\begin{tabular}{|c|c|c|}
\hline 구간 & 도수 & 값 \\
\hline -2.5 이상 & 0 & $\frac{\sqrt{3}}{2}$ \\
\hline 3 미만 & [빈칸] & [판독 불가] \\
\hline 합계 & [빈칸] & \\
\hline
\end{tabular}`;
const tables = source => parseOcrTables(source,true).filter(block => block.kind === 'table').map(block => block.table);

test('the actual tablet OCR choices render five numbered items without document commands or red errors', () => {
  const html = mathContent(choices);
  assert.equal((html.match(/<ol /g) ?? []).length,1);
  assert.equal((html.match(/<li>/g) ?? []).length,5);
  for (const raw of ['\\begin','\\end','\\item','katex-error']) assert.ok(!html.includes(raw),raw);
  assert.match(html,/<msqrt>/); assert.ok(html.includes('overline'));
  assert.equal(choices.includes('\\begin{enumerate}'),true);
});

test('saved steps with unwrapped inline LaTeX render as math in record details', () => {
  const source = '원기둥의 부피 = \\pi \\cdot r^2 \\cdot h\n구의 부피 = \\frac{4}{3} \\cdot (12)^3 \\cdot \\pi';
  const html = mathContent(source);
  assert.match(html, /원기둥의 부피/);
  assert.match(html, /구의 부피/);
  assert.match(html, /<mfrac>/);
  assert.match(html, /<msup>/);
  assert.match(html, /π/);
  assert.doesNotMatch(html, /katex-error/);
});

test('saved review and level-test steps share one document with numbering outside each formula', () => {
  const steps = Object.freeze(['구의 부피 = \\frac{4}{3} \\pi r^3', '= \\frac{4}{3} \\cdot (12)^3 \\cdot \\pi', '<img src=x onerror=alert(1)>']);
  const html = mathHtml(steps, '');
  assert.equal((html.match(/<li>/g) ?? []).length, steps.length);
  assert.equal((html.match(/<mfrac>/g) ?? []).length, 2);
  assert.doesNotMatch(html, /2\.=|<img |katex-error/);
  const preview = accessibleMathText(steps);
  assert.match(preview, /1단계 .*π r³\n2단계 .*π/);
  assert.doesNotMatch(preview, /[\\{}]/);
  assert.equal(accessibleMathText('반지름 \\sqrt{9}'), readablePlainText('반지름 \\sqrt{9}'));
});

test('Markdown, HTML and LaTeX tables keep rows, blanks and formulas in native WebViews', () => {
  for (const source of [table, '| 구간 | 도수 |\n|---|---|\n| -2.5 이상 | 0 |\n| 3 미만 | [빈칸] |',
    '<table><tr><th>구간</th><th>도수</th></tr><tr><td>-2.5 이상</td><td>0</td></tr><tr><td>3 미만</td><td>[빈칸]</td></tr></table>']) {
    const html = mathContent(source);
    assert.equal((html.match(/<table /g) ?? []).length,1);
    for (const raw of ['\\begin','\\end','\\hline','katex-error','[표]']) assert.ok(!html.includes(raw),raw);
    assert.ok(html.includes('-2.5 이상')); assert.ok(html.includes('[빈칸]'));
    assert.match(mathHtml(source,''),/overflow-x:auto/);
  }
  assert.equal(tables(table)[0].rows.length,4);
  assert.equal(tables(table)[0].rows[1][1].text,'0');
  assert.equal(tables(table)[0].rows[3][2].text,'');
  assert.ok(mathContent(table).includes('class="mfrac"'));
});

test('HTML and LaTeX merged headers keep their row and column spans', () => {
  for (const source of [
    '<table><tr><th colspan="2">자료</th></tr><tr><td rowspan="2">A</td><td>1</td></tr><tr><td>2</td></tr></table>',
    String.raw`\begin{tabular}{cc}\multicolumn{2}{c}{자료}\\\multirow{2}{*}{A}&1\\&2\\\end{tabular}`,
  ]) {
    const html=mathContent(source);
    assert.match(html,/colspan="2"/); assert.match(html,/rowspan="2"/);
    for(const raw of ['\\multicolumn','\\multirow','katex-error']) assert.ok(!html.includes(raw));
    assert.equal(tables(source)[0].columns,2);
  }
});

test('nested and incomplete lists, cases and matrices have readable rendering and fallback', () => {
  for (const source of [String.raw`\begin{enumerate}\item[①] $\sqrt{2}$\begin{itemize}\item 안쪽\end{itemize}\item 둘째\end{enumerate}`,
    String.raw`\begin{enumerate}\item 첫째\item $\frac{2}{4}$`,
    String.raw`\begin{cases}x=1\\y=2\end{cases}`,String.raw`\begin{pmatrix}1&2\\3&4\end{pmatrix}`]) {
    const html=mathContent(source);
    assert.ok(!html.includes('katex-error')); assert.ok(!html.includes('\\item'));
  }
  const fallback=readablePlainText(choices+'\n'+table);
  for(const raw of ['\\begin','\\end','\\item','\\frac','\\sqrt','<table']) assert.ok(!fallback.includes(raw),raw);
  assert.ok(fallback.includes('[빈칸]')); assert.ok(fallback.includes('0'));
  const unsupported=mathContent(String.raw`\(\unknown{x^{20}+\frac{2}{4}}\)`);
  assert.ok(!unsupported.includes('katex-error')); assert.ok(!unsupported.includes('\\unknown'));
});

test('editing a sentence or one formula preserves other choices, geometry notation and tables exactly', () => {
  const source=choices+'\n'+table;
  const parts=reviewEditParts(source);
  assert.equal(parts.filter(part=>part.kind==='label').length,5);
  const sentence=parts.find(part=>part.kind==='text' && part.text.includes('다음 그림'));
  assert.equal(replaceReviewText(source,sentence,sentence.text),source);
  const edited=replaceReviewText(source,sentence,'03 다음 그림과 같이');
  assert.equal(edited.slice(edited.indexOf('$\\angle')),source.slice(source.indexOf('$\\angle')));
  const formula=parts.find(part=>part.kind==='formula' && part.text===String.raw`2+\sqrt{3}`);
  const result=replaceReviewText(source,formula,'(sqrt(3))/2');
  assert.ok(result.includes(String.raw`\(\frac{\sqrt{3}}{2}\)`));
  assert.ok(result.endsWith(table));
  assert.equal(result.slice(0,formula.start),source.slice(0,formula.start));
  assert.ok(source.includes(formula.raw));
});

test('editing one cell preserves all blanks, other formulas and repeated tables', () => {
  const source=choices+'\n'+table+'\n같은 표\n'+table;
  const result=replaceOcrTableCell(source,1,1,1,'4');
  const [first,second]=tables(result);
  assert.equal(first.rows[1][1].text,'0'); assert.equal(second.rows[1][1].text,'4');
  assert.equal(second.rows[1][2].text,String.raw`$\frac{\sqrt{3}}{2}$`);
  assert.equal(second.rows[3][2].text,'');
  assert.equal(second.rows[2][1].text,'[빈칸]');
  assert.ok(result.startsWith(choices+'\n'+table));
});

test('editable table HTML reports only cell coordinates and rendered source stays escaped', () => {
  const html=mathHtml(table,'',true);
  assert.ok(html.includes("type:'table-cell'"));
  assert.ok(!mathHtml(table,'').includes("type:'table-cell'"));
  const hostile=mathContent('<img src=x onerror=alert(1)><script>alert(1)</script>');
  assert.ok(!hostile.includes('<img')); assert.ok(!hostile.includes('<script>'));
});

test('six semesters of saved practice math leave no commands in visible content or compact summaries', async () => {
  const { readFileSync } = await import('node:fs');
  const sources = new Set();
  function collect(value) {
    if (typeof value === 'string' && value.includes('\\')) sources.add(value);
    else if (value && typeof value === 'object') Object.values(value).forEach(collect);
  }
  for (const grade of [1,2,3]) for (const semester of [1,2]) {
    const file = new URL(`../src/practice/generated/m${grade}-s${semester}.json`, import.meta.url);
    collect(JSON.parse(readFileSync(file, 'utf8')));
  }
  assert.ok(sources.size > 0);
  for (const source of sources) {
    const html = mathContent(source);
    // KaTeX stores the original LaTeX in a hidden MathML annotation.
    const visible = html.replace(/<annotation[^>]*>[\s\S]*?<\/annotation>/g,'').replace(/<[^>]+>/g,'');
    const preview = readablePlainText(source);
    assert.doesNotMatch(html, /katex-error|readable-math-fallback/,source);
    assert.doesNotMatch(visible, /\\|\^°|\^\{/,source);
    assert.doesNotMatch(preview, /\\|\^°/,source);
    assert.ok(preview.split('?').length <= source.split('?').length,source);
  }
});
