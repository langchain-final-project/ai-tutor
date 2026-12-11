import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { build } from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const bundle = await build({
  stdin: { contents: 'export {mathDisplayParts} from "../src/math-display";export {TutorText} from "../src/components/TutorText";export {LearningMath} from "../src/LearningMath";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";', resolveDir: import.meta.dirname },
  bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', loader: { '.css': 'empty' },
});
const compiled = { exports: {} }, require = createRequire(import.meta.url);
new Function('require', 'module', 'exports', bundle.outputFiles[0].text)(id => id === 'mathlive/ssr' ? mathlive : id.endsWith('.css') ? {} : require(id), compiled, compiled.exports);
const { mathDisplayParts, TutorText, LearningMath, createElement, renderToStaticMarkup } = compiled.exports;
const render = (component, text) => renderToStaticMarkup(createElement(component, { text }));
const math = text => mathDisplayParts(text).filter(part => part.kind === 'math');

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
