const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const file = path.resolve(__dirname, '../src/visualization/diagramModel.ts');
const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const loaded = { exports: {} };
new Function('exports', 'require', 'module', code)(loaded.exports, require, loaded);
const { buildDiagram, readScalar, readFunction, functionValue, diagramBounds } = loaded.exports;
const diagram = (text) => buildDiagram({ text });
const approximately = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-10, `${actual} != ${expected}`);

test('scalars reject zero division, code, unknowns, and non-finite values', () => {
  assert.equal(readScalar('(-3/2)'), -1.5);
  for (const input of ['1/0', 'x', 'Infinity', '1+2', 'alert(1)', '9'.repeat(400)]) assert.equal(readScalar(input), null);
});
test('polynomial coefficients and LaTeX fractions preserve signs', () => {
  const fn = readFunction(String.raw`y=\frac{1}{2}x^{2}-3x+2`);
  assert.deepEqual(fn.coefficients, [2, -3, .5]);
  assert.equal(functionValue(fn, 2), -2);
  assert.equal(functionValue(readFunction('y=-x'), 4), -4);
});
test('unsupported expressions are not partly interpreted or executed', () => {
  for (const input of ['y=x^3', 'y=sin(x)', 'y=(x-1)^2', 'y=x/2', 'y=x+x.alert(1)', 'y=1/0', 'y=x^2^2', 'y=2**x']) assert.equal(readFunction(input), null, input);
  assert.equal(diagram('y=sin(x)').status, 'unsupported');
});
test('reciprocal functions preserve their singularity', () => {
  const fn = readFunction(String.raw`y=\frac{2}{x}`);
  assert.equal(fn.kind, 'reciprocal');
  assert.equal(functionValue(fn, -2), -1);
  assert.ok(Number.isNaN(functionValue(fn, 0)));
});
test('only explicit coordinates are placed; no automatic edges', () => {
  const d = diagram('A(-1/2, 2), B(3,4)');
  assert.equal(d.points.length, 2);
  assert.equal(d.points[0].x, -.5);
  assert.equal(d.segments.length, 0);
  assert.ok(d.points.every((p) => p.given));
});
test('conflicting repeated coordinates suppress the drawing', () => assert.equal(diagram('A(1,2) A(2,3)').status, 'conflict'));
test('three sides construct a congruent triangle without revealing missing lengths', () => {
  const d = diagram('삼각형 ABC\nAB=3\nAC=4\nBC=5');
  assert.equal(d.status, 'ready');
  assert.equal(d.constructed, true);
  assert.equal(d.points.length, 3);
  assert.ok(d.points.every((p) => !p.given));
  const a = d.points.find((p) => p.name === 'A'), c = d.points.find((p) => p.name === 'C');
  approximately(Math.hypot(c.x-a.x, c.y-a.y), 4);
});
test('a right triangle with two legs does not disclose the calculated hypotenuse', () => {
  const d = diagram('AB=3\nAC=4\n∠BAC=90°');
  assert.equal(d.status, 'ready');
  assert.equal(d.rightAngles.length, 1);
  assert.equal(d.segments.find((s) => [s.from,s.to].sort().join('') === 'BC').label, undefined);
});
test('hypotenuse and a leg construct a right triangle', () => {
  const d = diagram('AB=3\nBC=5\n∠BAC=90');
  assert.equal(d.status, 'ready');
  const a = d.points.find((p) => p.name === 'A'), c = d.points.find((p) => p.name === 'C');
  approximately(Math.hypot(c.x-a.x, c.y-a.y), 4);
});
test('impossible or conflicting triangles are blocked', () => {
  for (const input of ['AB=1 AC=2 BC=4','AB=1 AC=2 BC=3','AB=3 AC=4 BC=6 ∠BAC=90','AB=3 AB=4 AC=4 BC=5','AB=3 BC=2 ∠BAC=90','AB=0 AC=4 BC=5','AB=-3 AC=4 BC=5','AB=3 AC=4 ∠BAC=60 ∠CAB=90']) assert.equal(diagram(input).status, 'conflict', input);
});
test('non-right angle cannot be silently discarded when it contradicts three sides', () => {
  assert.equal(diagram('AB=3 AC=4 BC=5 ∠BAC=60').status, 'conflict');
});
test('insufficient conditions do not invent positions', () => {
  for (const input of ['삼각형 ABC', 'AB=3 AC=4', 'AB=3 AC=4 ∠BAC=60', 'AB=x AC=4', '평행한 두 직선']) assert.equal(diagram(input).status, 'unsupported', input);
});
test('known positions must agree with lengths and angles', () => {
  assert.equal(diagram('A(0,0) B(3,0) C(1,4) ∠BAC=90').status, 'conflict');
  assert.equal(diagram('A(0,0) B(3,0) AB=4').status, 'conflict');
});
test('explicit centers and radii draw circles, unknown centers remain unknown', () => {
  assert.equal(diagram('O(2,3)\n원 O의 반지름=4').circles.length, 1);
  assert.equal(diagram('원 O의 반지름=4').status, 'unsupported');
  assert.equal(diagram('O(2,3)\n원 O의 반지름=0').status, 'conflict');
});
test('extraction is opt-in and must be completed; input is never mutated', () => {
  const extraction = { status: 'completed', conditions: [
    { kind:'point', label:'점 O의 좌표', value:'(2,3)' },
    { kind:'radius', label:'원 O의 반지름', value:'4' },
  ] };
  const before = JSON.stringify(extraction);
  const d = buildDiagram({text:'', extraction});
  assert.equal(d.circles.length, 1);
  assert.equal(JSON.stringify(extraction), before);
  assert.equal(buildDiagram({text:'', extraction:{...extraction,status:'failed'}}).status, 'unsupported');
});
test('function text retains the whole supported expression, not just its prefix', () => {
  const d = diagram('일차함수 y=2x+1의 그래프와 y=-x+3의 그래프');
  assert.equal(d.functions.length, 2);
  assert.deepEqual(d.functions[0].coefficients, [1,2,0]);
  assert.equal(diagram('y=2x+sqrt(x)').functions.length, 0);
});
test('display bounds include circles and negative coordinates', () => {
  const d = diagram('O(-10,-20)\n원 O의 반지름=3');
  const b = diagramBounds(d);
  assert.ok(b[0] < -13 && b[1] > -17 && b[2] > -7 && b[3] < -23);
});
test('expressions after a scalar cannot be mistaken for a shorter given length', () => {
  for (const input of ['AB=3+2 AC=4 ∠BAC=90','AB=3 + 2 AC=4 ∠BAC=90','AB=3/2+1 AC=4 ∠BAC=90']) assert.equal(diagram(input).constructed, false, input);
});
test('a function domain is not silently discarded', () => {
  for (const input of ['y=2x+1, x>0','y=x^2\n정의역은 0 이상','y=2x+1, 0<x<3']) assert.equal(diagram(input).functions.length, 0, input);
});
test('collinear points cannot form a triangle', () => assert.equal(diagram('삼각형 ABC A(0,0) B(1,1) C(2,2)').status, 'conflict'));
