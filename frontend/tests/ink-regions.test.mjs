import test from 'node:test';
import assert from 'node:assert/strict';
import { readInkPage } from '../src/notebook-regions.ts';
import { editLine } from '../src/work-document.ts';

function raster(rows) {
  const width = 100, height = 420;
  const data = new Uint8ClampedArray(width * height * 4).fill(255);
  for (const [y, color] of rows) {
    for (let dy = 0; dy < 4; dy++) data[(y + dy) * width * 4] = color;
  }
  return {
    width, height, getContext: () => ({getImageData: () => ({ data })}),
    ownerDocument: {createElement: () => ({
      getContext() {
        return {fillRect() {}, drawImage: (_source, _x, top, _width, size) => { this.crop = [top, size]; }};
      },
    })},
  };
}
function page(rows, texts, previous, seen = [], pageId = 'a') {
  return readInkPage({
    pageId, hasDiagram: false, hash: JSON.stringify(rows), canvas: raster(rows),
    previousSteps: previous?.steps ?? [], cache: previous?.cache,
    recognize: async image => {
      seen.push(image.crop ?? 'full');
      return texts.map(text => ({text, state: 'active'}));
    },
  });
}

test('only the appended ink is read, and an identical recheck costs zero OCR calls', async () => {
  const seen = [];
  const initial = await page([[15,1]], ['17개'], null, seen);
  initial.steps[0] = editLine(initial.steps[0], {text:'12개'});
  const next = await page([[15,1],[95,3]], ['12 × 2'], initial, seen);
  const recheck = await page([[15,1],[95,3]], [], JSON.parse(JSON.stringify(next)), seen);
  assert.deepEqual(seen, ['full',[95,4]]);
  assert.deepEqual(recheck.steps.map(s=>s.text), ['12개','12 × 2']);
  assert.equal(recheck.steps[0].source, 'corrected');
  assert.equal(recheck.steps[0].id, initial.steps[0].id);
});
test('inserting and erasing a middle row preserves both surrounding corrections', async () => {
  const rows = [[12,11],[140,12]];
  const first = await page(rows, ['a','b']);
  first.steps = first.steps.map(s=>editLine(s, {text:s.text + '1'}));
  const seen = [];
  const more = await page([rows[0],[80,27],rows[1]], ['middle'], first, seen);
  assert.deepEqual(more.steps.map(s=>s.text), ['a1','middle','b1']);
  const less = await page(rows, [], more, seen);
  assert.deepEqual(less.steps, first.steps);
  assert.deepEqual(seen, [[80,4]]);
});
test('editing an uncorrected stroke replaces its value, editing a correction asks to resolve', async () => {
  const first = await page([[20,8]], ['6']);
  const next = await page([[20,9]], ['7'], first);
  assert.equal(next.steps[0].text,'7');
  next.steps[0] = editLine(next.steps[0], {text:'8'});
  const conflict = await page([[20,10]], ['9'], next);
  assert.equal(conflict.steps[0].text,'8');
  assert.equal(conflict.steps[0].state,'uncertain');
  assert.deepEqual(conflict.conflicts,[next.steps[0].id]);
  assert.equal(conflict.suggestions[next.steps[0].id], '9');
});
test('rewriting in the same position revives changed ink without restoring untouched deleted rows', async () => {
  const initial = await page([[20,9],[80,1]], ['x=1','y=2']);
  for (const steps of [[], initial.steps.map(s=>editLine(s,{state:'deleted'}))]) {
    const deleted = {...initial, steps};
    const seen = [];
    const untouched = await page([[20,9],[80,1]], [], deleted, seen);
    assert.deepEqual(untouched.steps, steps);
    const rewritten = await page([[20,10],[80,1]], ['x=3'], untouched, seen);
    const visible = rewritten.steps.filter(s=>s.state!=='deleted');
    assert.deepEqual(visible.map(s=>s.text), ['x=3']);
    assert.equal(visible[0].source,'handwriting');
    assert.deepEqual(rewritten.conflicts,[]);
    assert.deepEqual(seen,[[20,4]]);
    const again = await page([[20,10],[80,1]], [], rewritten, seen);
    assert.deepEqual(again.steps,rewritten.steps);
  }
});
test('four unchanged notebook pages avoid OCR when one of five changes', async () => {
  const seen = [];
  for (let i = 0; i < 5; i++) {
    const first = await page([[40,0]], ['a'], null, [], String(i));
    await page([[40, i === 3 ? 1 : 0]], ['b'], first, seen, String(i));
  }
  assert.deepEqual(seen, [[40,4]]);
});
test('an unreadable crop leaves the previous work and raw baseline intact', async () => {
  const first = await page([[80,0]], ['a']);
  first.steps[0] = editLine(first.steps[0], {text:'b'});
  const before = structuredClone(first);
  await assert.rejects(page([[80,1]], [], first), /이전 풀이/);
  assert.deepEqual(first, before);
});
test('v1.0.0 text without original OCR metadata is retained on a conflicting new reading', async () => {
  const saved = {steps:[{id:'ink-a-original', state:'active', text:'12개'}]};
  const result = await page([[80,1]], ['17개'], saved);
  assert.equal(result.steps[0].text, '12개');
  assert.deepEqual(result.conflicts, ['ink-a-original']);
});
