import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
import * as mathlive from 'mathlive/ssr';
import {practiceSemesters,isPracticeSemester,practiceHref,readPracticeLocation,savedPracticeSemester,savePracticeSemester} from './src/practice-navigation.ts';

const bundle=await build({stdin:{contents:`
  export {PracticeMenu} from './src/PracticeMenu';
  export {PracticeSemesterSelect} from './src/PracticeSemesterSelect';
  export {ConceptBrowser} from './src/ConceptBrowser';
  export {ExamPractice} from './src/ExamPractice';
  export {createElement} from 'react';
  export {renderToStaticMarkup} from 'react-dom/server';
`,resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'}});
const compiled={exports:{}};
const require=createRequire(import.meta.url);
new Function('require','module','exports',bundle.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),compiled,compiled.exports);
const {PracticeMenu,PracticeSemesterSelect,ConceptBrowser,ExamPractice,createElement,renderToStaticMarkup}=compiled.exports;
const render=(Component,props={})=>renderToStaticMarkup(createElement(Component,props));
const semesters=['m1-s1','m1-s2','m2-s1','m2-s2','m3-s1','m3-s2'];
const exams=semesters.flatMap(id=>JSON.parse(readFileSync(new URL(`./src/data/${id.replace('-','_')}_exams.json`,import.meta.url),'utf8')));
const store=new Map();
globalThis.sessionStorage={getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value)};
globalThis.location={hash:'#practice'};

test('six semesters are available in both practice modes',()=>{
  assert.deepEqual(practiceSemesters.map(s=>s.id),semesters);
  for(const id of semesters){
    assert.ok(isPracticeSemester(id));
    for(const mode of ['grades','concepts'])assert.equal(practiceHref(mode,id),`#practice/${mode}/${id}`);
  }
  for(const value of [null,'m1-s3','m4-s1','__proto__'])assert.equal(isPracticeSemester(value),false);
});

test('legacy menu links select the remembered semester while explicit deep links keep theirs',()=>{
  for(const mode of ['grades','concepts']){
    assert.deepEqual(readPracticeLocation(`#practice/${mode}`,'m3-s2'),{mode,semester:'m3-s2',missingSemester:true,invalidSemester:false});
  }
  for(const hash of ['#practice/concepts/m1-s1/u03/m1.s1.u03.c008/42','#practice/grades/m1-s1/final/answers/25']){
    const route=readPracticeLocation(hash,'m2-s2');
    assert.equal(route.semester,'m1-s1');assert.equal(route.missingSemester,false);assert.equal(route.invalidSemester,false);
  }
  assert.equal(readPracticeLocation('#practice').mode,null);
  assert.equal(readPracticeLocation('#home/today').mode,null);
});

test('invalid explicit semesters are recoverable instead of silently showing the wrong term',()=>{
  assert.deepEqual(readPracticeLocation('#practice/concepts/m7-s1/u03','m2-s1'),{mode:'concepts',semester:'m2-s1',missingSemester:false,invalidSemester:true});
});

test('remembered semester is separate per account and never overwrites exam answers',()=>{
  const original=new Map([['didgo-exam-v1-example','{"q1":"0"}'],['didgo-exam-graded-v1-example','true']]);
  const storage={getItem:key=>original.get(key)??null,setItem:(key,value)=>original.set(key,value)};
  savePracticeSemester(storage,'alice','m2-s2');savePracticeSemester(storage,'bob','m3-s1');
  assert.equal(savedPracticeSemester(storage,'alice'),'m2-s2');assert.equal(savedPracticeSemester(storage,'bob'),'m3-s1');
  assert.equal(savedPracticeSemester(storage,'new-user'),'m1-s1');
  assert.equal(original.get('didgo-exam-v1-example'),'{"q1":"0"}');assert.equal(original.get('didgo-exam-graded-v1-example'),'true');
});

test('navigation still works when remembered storage is blocked or invalid',()=>{
  const blocked={getItem(){throw new Error('blocked');},setItem(){throw new Error('blocked');}};
  assert.equal(savedPracticeSemester(blocked,'alice'),'m1-s1');
  assert.doesNotThrow(()=>savePracticeSemester(blocked,'alice','m1-s2'));
  assert.equal(savedPracticeSemester({getItem:()=>'{bad value}'},'alice'),'m1-s1');
});

test('the two entry cards use the current semester and the shared design labels',()=>{
  const html=render(PracticeMenu,{semester:'m3-s2'});
  for(const text of ['무엇을 연습할까요?','중간·기말고사 대비하기','개념과 예제 익히기'])assert.ok(html.includes(text));
  assert.ok(html.includes('href="#practice/grades/m3-s2"'));assert.ok(html.includes('href="#practice/concepts/m3-s2"'));
  assert.equal((html.match(/<a class="practice-menu-card/g)||[]).length,2);
});

test('semester dropdown has an accessible label, all six options and the selected semester',()=>{
  const html=render(PracticeSemesterSelect,{value:'m3-s2',onChange(){}});
  assert.ok(html.includes('aria-label="학기 선택"'));assert.equal((html.match(/<option /g)||[]).length,6);
  assert.ok(html.includes('value="m3-s2" selected=""'));
  for(const {label} of practiceSemesters)assert.ok(html.includes(label));
});

test('all six concept tables of contents remain reachable under the semester routes',()=>{
  const unitCounts=[3,4,3,3,3,3];
  semesters.forEach((semester,index)=>{
    location.hash=`#practice/concepts/${semester}`;
    const html=render(ConceptBrowser);
    assert.equal((html.match(/class="concept-unit-option /g)||[]).length,unitCounts[index],semester);
    assert.ok(!html.includes('class="concept-term-grid"'));
  });
});

test('all twelve exam choices and 300 question inputs remain reachable',()=>{
  store.clear();
  for(const semester of semesters){
    location.hash=`#practice/grades/${semester}`;
    const choices=render(ExamPractice);
    for(const kind of ['midterm','final'])assert.ok(choices.includes(`href="#practice/grades/${semester}/${kind}"`));
  }
  let total=0;
  for(const exam of exams){
    location.hash=`#practice/grades/${exam.semester}/${exam.kind}`;
    const html=render(ExamPractice);
    const count=(html.match(/<article class="exam-question"/g)||[]).length;
    assert.equal(count,25,exam.id);total+=count;
    assert.ok(html.includes('정답과 풀이 보기'));
  }
  assert.equal(total,300);
});

test('saved answers and grading survive switching exams and opening their solutions',()=>{
  store.clear();
  for(const exam of exams){
    const id=exam.id+(exam.version?`-revision${exam.version}`:'');
    store.set(`didgo-exam-v1-${id}`,JSON.stringify(Object.fromEntries(exam.questions.map(q=>[q.id,String(q.answer)]))));
    store.set(`didgo-exam-graded-v1-${id}`,'true');
  }
  for(const exam of [...exams].reverse()){
    location.hash=`#practice/grades/${exam.semester}/${exam.kind}/answers/25`;
    const html=render(ExamPractice);
    assert.equal((html.match(/data-result="correct"/g)||[]).length,25,exam.id);
    assert.equal((html.match(/class="exam-correct-answer"/g)||[]).length,25,exam.id);
    assert.ok(html.includes('100 / 100점'),exam.id);
  }
});

test('wrong and unanswered question number statuses remain distinct after grading',()=>{
  store.clear();const exam=exams[0],first=exam.questions[0];
  const id=exam.id+(exam.version?`-revision${exam.version}`:'');
  store.set(`didgo-exam-v1-${id}`,JSON.stringify({[first.id]:String((Number(first.answer)+1)%5)}));
  store.set(`didgo-exam-graded-v1-${id}`,'true');
  location.hash=`#practice/grades/${exam.semester}/${exam.kind}`;
  const html=render(ExamPractice);
  assert.equal((html.match(/data-result="incorrect"/g)||[]).length,1);
  assert.equal((html.match(/data-result="unanswered"/g)||[]).length,24);
});
