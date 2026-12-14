import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { practiceFingerprint } from '../scripts/practice-fingerprint.mjs';
import { Script } from 'node:vm';
import { normalizeStorage, storageKey, validRoute, permittedNavigation } from '../src/practice/model.ts';
import { createPracticeStorage } from '../src/practice/storage.ts';
import { practiceHtml } from '../src/practice/html.ts';
import { readerJs, readerCss } from '../src/practice/generated/reader.ts';
const generated = new URL('../src/practice/generated/', import.meta.url);
const read = name => JSON.parse(readFileSync(new URL(name, generated), 'utf8'));
const manifest = read('manifest.json');
const terms = ['m1-s1','m1-s2','m2-s1','m2-s2','m3-s1','m3-s2'];
test('offline content is identical to all 54 web data files, with 12 exams and 300 questions', () => {
  let files = 0, exams = 0, questions = 0, concepts = 0, examples = 0;
  for (const term of terms) {
    const { data, assets } = read(`${term}.json`); const ids = new Set();
    for (const [name, value] of Object.entries(data)) {
      files++; const raw = JSON.parse(readFileSync(new URL('../../frontend/src/data/' + name, import.meta.url), 'utf8'));
      assert.equal(JSON.stringify(value), JSON.stringify(raw)); // JSON numbers normalize negative zero during bundling.
      if (name.endsWith('_concepts.json')) for (const section of value.sections) for (const sub of section.subsections) for (const c of sub.concepts) { assert(!ids.has(c.concept_id)); ids.add(c.concept_id); concepts++; }
      if (name.endsWith('_exams.json')) for (const e of value) { exams++; questions += e.questions.length; assert.equal(e.questions.length, 25); assert.equal(e.questions.reduce((n,q) => n+q.points, 0), 100); assert.equal(e.questions.filter(q => q.choices.length).length, 20); }
    }
    for (const [name, value] of Object.entries(data)) if (name.endsWith('_exercises.json')) for (const [id, items] of Object.entries(value.by_concept_id)) { assert(ids.has(id), id); assert(items.length <= 2); examples += items.length; }
    function walk(value) { if (Array.isArray(value)) value.forEach(walk); else if (value && typeof value === 'object') Object.values(value).forEach(walk); else if (typeof value === 'string' && value.startsWith('/')) assert(assets[value]?.startsWith('data:image/'), value); }
    walk(data);
  }
  assert.equal(files,54); assert.equal(exams,12); assert.equal(questions,300);
  assert.equal(concepts,manifest.totals.concepts); assert.equal(examples,manifest.totals.examples);
});
test('the offline manifest is ordered by path regardless of module load order', () => {
  const paths = Object.keys(manifest.sources);
  assert.deepEqual(paths, [...paths].sort());
});
test('every renderer, grader and image matches the web snapshot used by the build', () => {
  for (const [name, digest] of Object.entries(manifest.sources)) {
    const bytes = readFileSync(new URL('../../frontend/' + name, import.meta.url));
    assert.equal(practiceFingerprint(name, bytes), digest, name);
  }
  assert(Object.keys(manifest.sources).includes('src/exam-grading.ts'));
  assert(Object.keys(manifest.sources).includes('src/SolidDiagram.tsx'));
});
test('text fingerprints are portable while image fingerprints preserve the exact bytes', () => {
  const unix = Buffer.from('a\nb\n');
  const windows = Buffer.from('a\r\nb\r\n');
  assert.equal(practiceFingerprint('data/exams.json', unix), practiceFingerprint('data/exams.json', windows));
  assert.notEqual(practiceFingerprint('figure.png', unix), practiceFingerprint('figure.png', windows));
});
const exam = { id: 'test', version: 2, questions: [{ id: 'a', choices: ['1','2','3'] }, { id: 'b', choices: [] }] };
const answerKey = 'didgo-exam-v1-test-revision2';
test('saved attempts validate question IDs, choices, length and revision', () => {
  const value = normalizeStorage({ [answerKey]: JSON.stringify({a:'2',b:'x=3',foreign:'secret'}), 'didgo-exam-graded-v1-test-revision2':'true', 'didgo-exam-v1-test':'old' }, [exam]);
  assert.deepEqual(JSON.parse(value[answerKey]), { a:'2',b:'x=3' });
  assert.equal(value['didgo-exam-graded-v1-test-revision2'],'true');
  assert.equal(value['didgo-exam-v1-test'],undefined);
  assert.deepEqual(JSON.parse(normalizeStorage({[answerKey]:JSON.stringify({a:'5',b:'x'.repeat(501)})}, [exam])[answerKey]), {});
  assert.deepEqual(normalizeStorage({[answerKey]:'bad json'}, [exam]), {});
});
test('attempt storage is separate by account and server and waits for outstanding writes', async () => {
  const a=storageKey('https://one.example','student-a');
  const b=storageKey('https://one.example','student-b');
  const c=storageKey('https://two.example','student-a');
  assert.equal(new Set([a,b,c]).size,3);
  const disk=new Map(); let release; let first=true;
  const storage=createPracticeStorage({getItem:async k=>disk.get(k)??null,setItem:async (k,v)=>{if(first){first=false;await new Promise(r=>release=r);}disk.set(k,v);}});
  const one=storage.write(a,{answer:'old'}); await new Promise(r=>setImmediate(r));
  const two=storage.write(a,{answer:'new'}); const loading=storage.read(a); release();
  await Promise.all([one,two]); assert.deepEqual(await loading,{answer:'new'}); assert.deepEqual(await storage.read(b),{});
});
test('failed saves can be retried and corrupt storage cannot crash the screen', async () => {
  let fail=true;
  const storage=createPracticeStorage({getItem:async()=>'{broken',setItem:async()=>{if(fail)throw Error('full');}});
  await assert.rejects(storage.write('a',{})); fail=false; await storage.write('a',{}); assert.deepEqual(await storage.read('a'),{});
});
test('reader restricts routes and navigation and safely embeds content offline', () => {
  assert(validRoute('#practice/grades/m3-s2/final/answers/25','grades','m3-s2'));
  assert(validRoute('#practice/concepts/m1-s1/u03/m1.s1.u03.c001','concepts','m1-s1'));
  assert(!validRoute('#practice/grades/m2-s1/final','grades','m1-s1'));
  assert(!permittedNavigation('https://evil.example/')); assert(!permittedNavigation('file:///secret'));
  assert(permittedNavigation('https://didgo.practice.local/#practice/grades/m1-s1/midterm'));
  const html=practiceHtml('grades','m1-s1',{data:{example:'</script><script>alert(1)</script>'},assets:{}},{}, readerJs,readerCss);
  assert(!html.includes('<script>alert(1)'));
  assert(html.includes("connect-src 'none'")); assert(html.includes('data:font/woff2;base64,'));
  for (const match of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) new Script(match[1]);
  assert.equal([...html.matchAll(/<\/script>/g)].length,2);
  assert(!/url\((?:https?:|fonts\/)/.test(readerCss));
});

test('partial updates retain other answers and reject invalid snapshots without erasing a saved sheet', async () => {
  const { mergePracticeUpdate } = await import('../src/practice/model.ts');
  const graded = 'didgo-exam-graded-v1-test-revision2';
  const previous = { [answerKey]: JSON.stringify({a:'0',b:'x=2'}), [graded]:'true' };
  const merged = mergePracticeUpdate(previous, { [answerKey]: JSON.stringify({b:''}) }, [exam]);
  assert.deepEqual(merged, { ...previous, [answerKey]: JSON.stringify({a:'0',b:''}) });
  for (const raw of ['bad json', JSON.stringify({a:'8'}), JSON.stringify({b:'9'.repeat(501)})]) {
    assert.equal(mergePracticeUpdate(previous, {[answerKey]:raw}, [exam]), null);
  }
});

test('before leaving an account, the final queued semester answer is written', async () => {
  const { flushPracticeWrites } = await import('../src/practice/storage.ts');
  const disk = new Map(), first = Promise.withResolvers();
  const store = createPracticeStorage({ getItem:async () => null, setItem: async (key, raw) => { await first.promise; disk.set(key,raw); } });
  const id = storageKey('https://student.test','a'), semester = id + ':m1-s1';
  const write = store.write(semester,{answer:'1'});
  const flush = flushPracticeWrites(id);
  const newer = store.write(semester,{answer:'2'});
  first.resolve();
  await flush;
  assert.deepEqual(JSON.parse(disk.get(semester)), { answer:'2' });
  await Promise.all([write,newer]);
});

test('a settled write failure blocks only the matching account until that semester saves', async () => {
  const { flushPracticeWrites } = await import('../src/practice/storage.ts');
  const id = storageKey('https://server.test','a'), semester = id + ':m1-s2';
  let fail = true;
  const store = createPracticeStorage({ getItem:async()=>null, setItem:async()=>{ if (fail) throw Error('full'); } });
  await assert.rejects(store.write(semester,{answer:'4'}));
  await assert.rejects(flushPracticeWrites(id),/시험 답안/);
  assert.deepEqual(await store.read(semester), {answer:'4'});
  assert.equal(store.hasUnsaved(semester),true);
  await flushPracticeWrites(id + '2');
  fail = false;
  await store.write(id + ':m1-s1', {answer:'4'});
  await assert.rejects(flushPracticeWrites(id),/시험 답안/);
  await store.write(semester, {answer:'4'});
  assert.equal(store.hasUnsaved(semester),false);
  await flushPracticeWrites(id);
});

test('a corrupt attempt must be backed up under the account before it can be overwritten', async () => {
  const attempt = 'owner:m1-s2', raw = '{"x":', db = new Map([[attempt,raw]]);
  let fail = true;
  const store = createPracticeStorage({getItem:async k=>db.get(k)??null, setItem:async(k,v)=>{if(fail) throw Error('full');db.set(k,v);}});
  await assert.rejects(store.read(attempt), /full/);
  assert.equal(db.get(attempt),raw);
  fail = false;
  assert.deepEqual(await store.read(attempt),{});
  await store.write(attempt,{answer:'5'});
  assert.equal(db.get(attempt+':recovery'),raw);
  const nested = JSON.stringify({[answerKey]:'{broken'});
  db.set(attempt,nested);
  await store.read(attempt, () => false);
  assert.equal(db.get(attempt+':recovery'),nested);
});

test('withdrawal drops failed answer buffers for the selected account only', async () => {
  const { flushPracticeWrites, forgetPracticeWrites } = await import('../src/practice/storage.ts');
  const a = storageKey('https://server.test','withdraw'), b = a + '2';
  const storage = createPracticeStorage({ getItem:async()=>null, setItem:async()=>{ throw Error('full'); } });
  for (const id of [a,b]) await assert.rejects(storage.write(id+':m1-s1',{answer:'1'}));
  forgetPracticeWrites(a);
  await flushPracticeWrites(a);
  assert.deepEqual(await storage.read(a+':m1-s1'),{});
  await assert.rejects(flushPracticeWrites(b));
  assert.deepEqual(await storage.read(b+':m1-s1'),{answer:'1'});
  forgetPracticeWrites(b);
});
