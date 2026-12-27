import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {equivalentShortAnswer,answerStatus,gradeExam} from './src/exam-grading.ts';
const exams=['m1_s1','m1_s2','m2_s1','m2_s2','m3_s1','m3_s2'].flatMap(name=>JSON.parse(readFileSync(new URL(`./src/data/${name}_exams.json`,import.meta.url),'utf8')));

test('all 12 exams grade 25 correct answers as 100 points and blanks as unanswered',()=>{
 for(const e of exams){
  const answers=Object.fromEntries(e.questions.map(q=>[q.id,String(q.answer)]));
  const complete=gradeExam(e.questions,answers);assert.equal(complete.score,100,e.id);assert.equal(complete.correct,25);assert.equal(complete.incorrect,0);assert.equal(complete.unanswered,0);
  const blank=gradeExam(e.questions,{});assert.equal(blank.score,0);assert.equal(blank.unanswered,25);assert.equal(blank.incorrect,0);assert.ok(Object.values(blank.statuses).every(v=>v==='unanswered'));
 }
});
test('choice index zero, wrong choices and unanswered inputs are distinguished',()=>{
 const qs=exams[0].questions,q=qs.find(v=>v.answer===0),incorrect=String((q.answer+1)%5);
 assert.equal(answerStatus(q,'0'),'correct');assert.equal(answerStatus(q,incorrect),'incorrect');assert.equal(answerStatus(q,''),'unanswered');assert.equal(answerStatus(q,'   '),'unanswered');
 const short=qs[20],answers={[q.id]:'0',[short.id]:String(short.answer),[qs[1].id]:String((qs[1].answer+1)%5)};
 const mixed=gradeExam(qs,answers);assert.equal(mixed.score,8);assert.equal(mixed.correct,2);assert.equal(mixed.incorrect,1);assert.equal(mixed.unanswered,22);
});
test('short answers compare exact values, signs and fractions without rounding false positives',()=>{
 for(const input of ['20','２０','20.00','40/2','(10+10)','2×10','100÷5','+20'])assert.ok(equivalentShortAnswer(input,'20'),input);
 assert.ok(equivalentShortAnswer('−3','-3'));assert.ok(equivalentShortAnswer('60,000',60000));assert.ok(equivalentShortAnswer('1/2','.5'));assert.ok(equivalentShortAnswer('½','.5'));
 for(const input of ['2','20.0000001','20/0','0/0','4.0.5','1,5','20abc','x=20','20;alert(1)','NaN','Infinity','2^999999','9'.repeat(200)])assert.equal(equivalentShortAnswer(input,'20'),false,input);
 assert.equal(equivalentShortAnswer('1.0000000001','1'),false);assert.equal(equivalentShortAnswer('2/3','0.6666666667'),false);
});
test('polynomial answers accept reordered and equivalent expressions but reject wrong coefficients',()=>{
 const expected='7x²−5x+1';
 for(const input of ['7x^2-5x+1','1-5x+7x²','7*x*x-5*x+1','(14x^2-10x+2)/2','7x(x-1)+2x+1'])assert.ok(equivalentShortAnswer(input,expected),input);
 for(const input of ['7x^2+5x+1','7x^2-5x','7x2-5x+1','(7x^3-5x^2+x)/x','7y^2-5y+1','7x^2-5x+1=0'])assert.equal(equivalentShortAnswer(input,expected),false,input);
});
test('optional units must agree with the unit requested in the question',()=>{
 assert.ok(equivalentShortAnswer('50cm²','50','넓이를 구하여라. (단위: cm²)'));
 assert.ok(equivalentShortAnswer('50 cm2','50','넓이를 구하여라. (단위: cm²)'));
 assert.ok(equivalentShortAnswer('110도','110','(단위: °)'));
 assert.ok(equivalentShortAnswer('60000원','60000','답의 단위: 원'));
 assert.ok(equivalentShortAnswer('38명','38','전체 학생 수를 구하여라.'));
 assert.equal(equivalentShortAnswer('50cm','50','(단위: cm²)'),false);
 assert.equal(equivalentShortAnswer('50m²','50','(단위: cm²)'),false);
 assert.equal(equivalentShortAnswer('50개','50','합을 구하여라.'),false);
});

test('typed and pasted TeX expressions preserve groups, powers, operators and dimensions',()=>{
 for (const v of [String.raw`\frac{40}{2}`, String.raw`\(\left(2+3\right)\times 4\)`, String.raw`$\dfrac{2}{\frac{1}{10}}$`, '２²⋅５']) assert.ok(equivalentShortAnswer(v,20),v);
 assert.ok(equivalentShortAnswer(String.raw`7x^{2} - 5\cdot x + 1`,'7x²−5x+1'));
 assert.ok(equivalentShortAnswer(String.raw`50\,\mathrm{cm}^{2}`,50,'(단위: cm²)'));
 assert.ok(equivalentShortAnswer(String.raw`110^{\circ}`,110,'단위: °'));
 assert.ok(equivalentShortAnswer('50 cm³',50,'단위: cm^3'));
 assert.equal(equivalentShortAnswer('50 cm²',50,'단위: cm³'),false);
});

test('ambiguous or invalid notation never becomes a different valid value when normalized',()=>{
 for (const [input,answer] of [['2 0','20'],['2\\,0','20'],['2 1/2','10.5'],['1½','5.5'],['(2)3','6'],['x2','2x'],['2³','23'],['0^0','1'],['1.2,000','1.2'],['1,2,000','12000'],['²³','23'],['1\\frac{1}{2}','0.5'],['2.0.0','2']]) {
  assert.equal(equivalentShortAnswer(input,answer),false,input);
 }
});

test('a grade flag is saved only after the latest answer sheet, with an account-specific key', async () => {
  const { saveExamAnswers, webExamStorageId } = await import('./src/web-exam-storage.ts');
  const writes = [];
  const key = webExamStorageId('exam-1', 'student');
  assert.throws(() => saveExamAnswers({ getItem:()=>null, setItem(k){ writes.push(k); throw Error('full'); } },key,{a:'1'},true));
  assert.deepEqual(writes, ['didgo-exam-v1-account:student:exam-1']);
  saveExamAnswers({ getItem:()=>null, setItem(k,v){ writes.push([k,v]); } },key,{a:'2'},true);
  assert.deepEqual(writes.slice(-2), [['didgo-exam-v1-account:student:exam-1','{"a":"2"}'],['didgo-exam-graded-v1-account:student:exam-1','true']]);
});

test('an unreadable saved exam is never replaced if creating a recovery copy failed', async () => {
  const { saveExamAnswers } = await import('./src/web-exam-storage.ts');
  const key = 'didgo-exam-v1-account:me:test';
  const values = new Map([[key, '{broken']]);
  let fail = true;
  const store = {
    getItem:k=>values.get(k)??null,
    setItem(k,v) { if(fail && k.endsWith(':recovery')) throw Error('full'); values.set(k,v); },
  };
  assert.throws(() => saveExamAnswers(store, 'account:me:test', {a:'1'}, true));
  assert.equal(values.get(key), '{broken');
  fail = false;
  saveExamAnswers(store, 'account:me:test', {a:'1'}, true);
  assert.equal(values.get(key+':recovery'), '{broken');
  assert.deepEqual(JSON.parse(values.get(key)), { a:'1' });
});

test('recovering from an initially unreadable exam keeps omitted answers and explicit clears', async () => {
  const {saveExamAnswers} = await import('./src/web-exam-storage.ts');
  const values = new Map([['didgo-exam-v1-paper', JSON.stringify({a:'3', b:'6'})]]);
  const store = {getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value)};
  const sheet = saveExamAnswers(store, 'paper', { b:'', c:'2' }, false);
  assert.deepEqual(sheet,{a:'3', b:'', c:'2'});
  assert.deepEqual(JSON.parse(values.get('didgo-exam-v1-paper')),sheet);
});
