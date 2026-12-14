import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { build } from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const bundle = await build({
  stdin: { contents: 'export {mathDisplayParts} from "../src/math-display";export {TutorText} from "../src/components/TutorText";export {LearningMath} from "../src/LearningMath";export {MathText} from "../src/MathText";export {MathFormula} from "../src/components/MathFormula";export {WebStudyList} from "../src/WebStudyList";export {LearningHistory} from "../src/LearningHistory";export {TutorMathField} from "../src/components/TutorMathField";export {readableContent,plainMathText,readablePlainText,readableTextPreview} from "../src/content-display";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";', resolveDir: import.meta.dirname },
  bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', loader: { '.css': 'empty' },
});
const compiled = { exports: {} }, require = createRequire(import.meta.url);
new Function('require', 'module', 'exports', bundle.outputFiles[0].text)(id => id === 'mathlive/ssr' ? mathlive : id.endsWith('.css') ? {} : require(id), compiled, compiled.exports);
const { mathDisplayParts, TutorText, LearningMath, MathText, MathFormula, WebStudyList, LearningHistory,
  TutorMathField, readableContent, plainMathText, readablePlainText, readableTextPreview, createElement, renderToStaticMarkup } = compiled.exports;
const render = (component, text) => renderToStaticMarkup(createElement(component, { text }));
const math = text => mathDisplayParts(text).filter(part => part.kind === 'math');

const FREQUENCY = String.raw`[표]
\begin{tabular}{|c|c|}
\hline
기록(초) & 도수(명) \\
\hline
12 이상 ~ 14 & 4 \\
\hline
11 ~ 16 & [빈칸] \\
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
const CHOICES = String.raw`8
오른쪽 그림과 같은 입체도형의 넓이는?
\begin{enumerate}
\item 27\pi cm^2
\item 36\pi cm^2
\item 44\pi cm^2
\item 52\pi cm^2
\item 63\pi cm^2
\end{enumerate}`;

for (const [name,renderer] of [['튜터',TutorText],['학습 기록·복습',LearningMath],['문제·개념 설명',MathText]]) {
  test(`${name}: a frequency table is a real compact table, not math commands`,()=>{
    const html=render(renderer,FREQUENCY);
    assert.equal((html.match(/<table /g)??[]).length,1);
    assert.equal((html.match(/<tr>/g)??[]).length,7);
    assert.equal((html.match(/\[빈칸\]/g)??[]).length,3);
    for (const raw of ['\\begin','\\end','\\hline','[표]','katex-error']) assert.ok(!html.includes(raw),raw);
    assert.ok(html.includes('11 ~ 16')); // Display must not silently correct OCR values.
  });
  test(`${name}: enumerate choices become five readable choices with typeset units`,()=>{
    const html=render(renderer,CHOICES);
    assert.equal((html.match(/<ol /g)??[]).length,1);
    assert.equal((html.match(/<li>/g)??[]).length,5);
    assert.ok(html.includes('class="katex"'));
    for (const raw of ['\\begin','\\end','\\item','katex-error']) assert.ok(!html.includes(raw),raw);
  });
}

test('the actual Continue cards and question-history cards share the structured renderer',()=>{
  const text=FREQUENCY+'\n'+CHOICES;
  const cards=renderToStaticMarkup(createElement(WebStudyList,{kind:'continue',items:[{
    key:'session-8',sessionId:8,title:'질문한 문제',text,stage:'문제 풀이 중'}],loading:false,error:'',opening:null,openError:'',onRefresh(){},onOpen(){}}));
  const history=renderToStaticMarkup(createElement(LearningHistory,{data:{paths:[],sessions:[{
    id:8,submission_id:8,input_version_number:1,target_text:text,source_text:text,subject:'mathematics',
    state:{solved:false},events:[],is_current:true,created_at:'2026-12-13T00:00:00Z'}]}}));
  for (const html of [cards,history]) {
    assert.equal((html.match(/<table /g)??[]).length,1);
    assert.equal((html.match(/<ol /g)??[]).length,1);
    for(const command of ['\\begin','\\end','\\item','\\hline']) assert.ok(!html.includes(command));
  }
});

test('nested lists, custom labels and numbering offsets preserve the original hierarchy',()=>{
  const text=String.raw`\begin{enumerate}[start=3]\item[①] 첫째 \frac{1}{2}
\begin{itemize}\item 안쪽 \sqrt{2}\item 두번째\end{itemize}
\item 바깥 둘째\end{enumerate}`;
  const html=readableContent(text);
  assert.ok(html.includes('start="3"'));
  assert.equal((html.match(/<ul /g)??[]).length,1);
  assert.equal((html.match(/<li(?: |>)/g)??[]).length,4);
  assert.ok(html.includes('①'));
  assert.ok(html.includes('class="mfrac"'));
  assert.ok(!html.includes('\\item'));
});

test('all displays render HTML and Markdown tables and deduplicate repeated copies',()=>{
  for (const text of ['<table><tr><td>키</td><td>1/2</td></tr></table>',
    '| 키 | 값 |\n|---|---|\n| A | 1/2 |']) {
    for (const component of [TutorText,LearningMath,MathText]) {
      const html=render(component,text+'\n[표]\n'+text);
      assert.equal((html.match(/<table /g)??[]).length,1);
      assert.ok(html.includes('class="mfrac"'));
    }
  }
});

test('unfinished list output stays readable and unsafe HTML never becomes executable',()=>{
  const html=readableContent(String.raw`\begin{enumerate}\item 1/2\item <img src=x onerror=alert(1)>`);
  assert.ok(!html.includes('\\item'));
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
  assert.ok(html.includes('class="mfrac"'));
});

test('unsupported math has a neutral readable fallback without red source commands',()=>{
  const html=renderToStaticMarkup(createElement(MathFormula,{latex:String.raw`\unknown{x^{20}+\frac{2}{4}}`}));
  assert.ok(!html.includes('katex-error'));
  assert.ok(!html.includes('\\unknown'));
  assert.ok(!html.includes('review-unreadable'));
  assert.ok(html.includes('x^20'));
  assert.equal(plainMathText(String.raw`\frac{2}{4}`),'(2)/(4)');
});

test('multiline equations, cases and numerical matrices are rendered as whole formulas',()=>{
  for (const source of [
    String.raw`\begin{aligned}2x+1&=5\\2x&=4\end{aligned}`,
    String.raw`\begin{align*}2x+1&=5\\2x&=4\end{align*}`,
    String.raw`\begin{cases}x+1 & x>0\\-x & x\leq0\end{cases}`,
    String.raw`\begin{pmatrix}1&2\\3&4\end{pmatrix}`,
    String.raw`\begin{array}{cc}1&2\\3&4\end{array}`,
  ]) {
    assert.equal(math(source).length,1,source);
    for(const component of [TutorText,LearningMath,MathText]) {
      const html=render(component,source);
      assert.ok(html.includes('class="katex"'),source);
      assert.ok(!html.includes('readable-math-fallback'),source);
      const visible=html.replace(/<annotation[^>]*>[\s\S]*?<\/annotation>/g,'').replace(/<[^>]+>/g,'');
      assert.ok(!visible.includes('\\begin'),source);
      assert.ok(!visible.includes('\\end'),source);
    }
  }
});

test('tutor problem renders duplicated OCR LaTeX tables once, preserving the question and math', () => {
  const table = String.raw`\begin{tabular}{|c|c|c|}
\hline
줄기 & 12 & 13 \\
\hline
잎 & 1 & 0 \\
 & 6 & 2 \\
\hline
\end{tabular}`;
  const source = `학생들의 키\n${table}\n3\n전체 학생은 몇 명인가?\n① 22명 ② 25명\n[표]\n${table}\n\\(\\frac{1}{2}\\)`;
  const html = render(TutorText, source);
  assert.equal((html.match(/<table /g) ?? []).length, 1);
  assert.ok(html.includes('전체 학생은 몇 명인가?'));
  assert.ok(html.includes('① 22명 ② 25명'));
  assert.ok(html.includes('class="mfrac"'));
  assert.ok(!html.includes('tabular'));
  assert.ok(!html.includes('\\hline'));
  assert.ok(!html.includes('[표]'));
  assert.ok(!html.includes('review-unreadable'));
  const distinct = render(TutorText, source.replace(/\[표\][\s\S]*/, '[표]\n' + table.replace('잎 & 1', '잎 & 2')));
  assert.equal((distinct.match(/<table /g) ?? []).length, 2);
});

test('bank equation renders all three fractions without simplifying the original coefficients', () => {
  const expression = '(2/3)*x+3/4 = (2/4)x - 4';
  for (const component of [TutorText, LearningMath]) {
    const html = render(component, expression);
    assert.equal((html.match(/class="mfrac"/g) ?? []).length, 3);
    assert.ok(!html.includes('수식 확인 필요'));
    assert.ok(!html.includes('(2/3)*x'));
  }
  assert.ok(math(expression)[0].latex.includes('\\frac{2}{4}'));
});

test('Korean instructions, choice labels and separate expressions stay in their original order', () => {
  const text = '방정식 (2/3)*x+3/4 = (2/4)x - 4를 풀어라.\n① 1/2 ② -3/4';
  const parts = mathDisplayParts(text);
  assert.equal(math(text).length, 3);
  assert.ok(parts.some(part => part.kind === 'text' && part.text.includes('방정식 ')));
  assert.ok(parts.some(part => part.kind === 'text' && part.text.includes('를 풀어라.\n① ')));
  const html = render(TutorText, text);
  assert.ok(html.indexOf('①') < html.indexOf('②'));
  assert.ok(!html.includes('수식 확인 필요'));
});

test('fractions around grouped numerators and powers retain their complete expression', () => {
  for (const expression of ['(x+1)/(x-2)', '(2/3)*x^2+3/4', 'sqrt(2)/3', '2*x**2+1']) {
    assert.equal(math(expression).length, 1, expression);
    const html = render(TutorText, expression);
    assert.ok(html.includes('class="katex"'), expression);
    assert.ok(!html.includes('수식 확인 필요'), expression);
  }
  assert.ok(math('(x+1)/(x-2)')[0].latex.includes('\\frac'));
});

test('delimited ASCII fractions render, while existing LaTeX stays unchanged', () => {
  assert.ok(math('$x/2+1$')[0].latex.includes('\\frac'));
  const latex = String.raw`\frac{x+1}{2}=\sqrt{3}`;
  assert.equal(math('\\(' + latex + '\\)')[0].latex, latex);
  assert.equal(math(latex)[0].latex, latex);
  assert.ok(!render(TutorText, '\\(' + latex + '\\)').includes('수식 확인 필요'));
});

test('division retains grouped denominators, powers and left associativity', () => {
  assert.equal(math('x/2')[0].latex, String.raw`\frac{x}{2}`);
  assert.equal(math('x/y/z')[0].latex, String.raw`\frac{\frac{x}{y}}{z}`);
  assert.equal(math('x/(y/z)')[0].latex, String.raw`\frac{x}{\frac{y}{z}}`);
  assert.equal(math('x^2/3')[0].latex, String.raw`\frac{x^{2}}{3}`);
  assert.equal(math('x/2^3')[0].latex, String.raw`\frac{x}{2^{3}}`);
  assert.equal(math('sqrt(2)/3')[0].latex, String.raw`\frac{\sqrt{2}}{3}`);
  assert.equal(math('x²/3')[0].latex, String.raw`\frac{x^{2}}{3}`);
});

test('ordinary prose, dates, URLs and HTML remain literal safe text', () => {
  const text = '문제 7번, 50 kg, 2026-12-11\nhttps://example.com/x/2\n<script>alert(1)</script>';
  assert.deepEqual(math(text), []);
  for (const component of [TutorText, LearningMath]) {
    const html = render(component, text);
    assert.ok(html.includes('https://example.com/x/2'));
    assert.ok(html.includes('2026-12-11'));
    assert.ok(html.includes('&lt;script&gt;'));
    assert.ok(!html.includes('<script>'));
  }
});

test('keyboard, OCR correction and question fields keep the source and typeset only math', () => {
  const source = String.raw`구의 부피 = \pi \cdot \frac{4}{3} \cdot r^3`;
  const field = (value, rows) => renderToStaticMarkup(createElement(TutorMathField, {
    label: '풀이 수정', value, rows, disabled: true, onValueChange: () => {},
  }));
  for (const rows of [undefined, 5]) {
    const html = field(source, rows);
    assert.match(html, /q-math-preview/);
    assert.match(html, /<mfrac>/);
    assert.match(html, /<msup>/);
    assert.match(html, /π/);
    assert.ok(html.includes(rows ? '>'+source+'</textarea>' : 'value="'+source+'"'));
    assert.doesNotMatch(field('이 두 값으로 답을 어떻게 구하지?', rows), /q-math-preview/);
    assert.doesNotMatch(field(source + ' <img src=x onerror=alert(1)>', rows), /<img |katex-error/);
  }
});

test('sentence separators, decimal points and inequality chains survive display and compact previews', () => {
  const parts=mathDisplayParts('r=12. h=24.5');
  assert.deepEqual(parts.map(p => p.latex ?? p.text), ['r=12', '. ', 'h=24.5']);
  for (const plain of [readablePlainText, readableTextPreview]) {
    for (const text of ['2 < x < y > 4','2<x<y>4','x < 3 또는 x > 5']) assert.equal(plain(text), text);
    assert.equal(plain('<strong>넓이</strong> = 2'), '넓이 = 2');
  }
});

test('old escaped steps show one fraction without damaging native LaTeX row breaks', () => {
  const escaped=String.raw`원기둥의 부피 = \\pi \\cdot \\frac{4}{3} \\cdot r^3`;
  assert.equal(readablePlainText(escaped), '원기둥의 부피 = π · (4)/(3) · r³');
  const original=String.raw`원기둥의 부피 = \pi \cdot \frac{4}{3} \cdot r^3`;
  for (const component of [TutorText,LearningMath,MathText]) assert.equal(render(component,escaped),render(component,original));
  assert.match(readableContent(String.raw`\begin{aligned}x&=1\\pi&=2\end{aligned}`),/<mtable/);
});

test('geometry symbols and degrees stay readable in history, tutor lines and plain-text summaries', () => {
  const geometry = String.raw`\triangle ABC에서 \angle\mathrm{BAC}=90^\circ이고, \overline{AD} \perp \overline{BC}, \overline{BC} \parallel \overline{EF}이다.`;
  const visible = html => html.replace(/<annotation[^>]*>[\s\S]*?<\/annotation>/g,'').replace(/<[^>]+>/g,'');
  for (const text of [readablePlainText(geometry),readableTextPreview(geometry,200),
    ...[TutorText, LearningMath, MathText].map(component=>visible(render(component,geometry)))]) {
    for (const symbol of ['△','∠','90°','⊥','∥']) assert.ok(text.includes(symbol),text);
    assert.doesNotMatch(text, /[\\?^{}]/);
  }
  for (const expr of ['45^\\circ','45^{\\circ}','45\\degree','45\\circ','45°','45^\\\\circ']) {
    const text='각의 크기는 '+expr+'입니다.';
    assert.equal(readablePlainText(text),'각의 크기는 45°입니다.');
    assert.equal(visible(readableContent(text)),'각의 크기는 45°입니다.');
    if(expr.includes('\\')) assert.match(renderToStaticMarkup(createElement(TutorMathField, {
      label:'각도', value:text, onValueChange:()=>{},
    })),/q-math-preview/);
  }
  assert.equal(readablePlainText('f \\circ g'),'f ∘ g');
  assert.equal(readablePlainText(String.raw`\therefore \angle{ABC}=60^{\circ}`),'∴ ∠ABC=60°');
  assert.equal(readablePlainText(String.raw`\frac12\notin\mathbb Z`),'(1)/(2)∉ℤ');
  assert.equal(readablePlainText(String.raw`\overline x=\frac{1}{2}`),'x̅=(1)/(2)');
  assert.equal(visible(readableContent('전체의 40\\%')),'전체의 40%');
});
