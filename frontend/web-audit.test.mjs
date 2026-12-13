import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync,readdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
import * as mathlive from 'mathlive/ssr';
const bundle=await build({stdin:{contents:'export {savedWebAnswer} from "./src/web-question-state";export {webExamStorageId} from "./src/web-exam-storage";export {tutorConceptHref} from "./src/conceptLinks";export {studyOrigin,studyTutorHref} from "./src/web-study-navigation";export {currentAccountStorageKeys} from "./src/web-account-api";export {ExamPractice} from "./src/ExamPractice";export {ConceptBrowser,lessons} from "./src/ConceptBrowser";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'},plugins:[{name:'audit-lesson-coverage',setup(builder){builder.onLoad({filter:/ConceptBrowser\.tsx$/},args=>({contents:readFileSync(args.path,'utf8')+'\nexport {lessons};',loader:'tsx'}));}}]});
const compiled={exports:{}},require=createRequire(import.meta.url);
new Function('require','module','exports',bundle.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),compiled,compiled.exports);
const {savedWebAnswer,webExamStorageId,tutorConceptHref,studyOrigin,studyTutorHref,currentAccountStorageKeys,ExamPractice,ConceptBrowser,lessons,createElement,renderToStaticMarkup}=compiled.exports;
const render=(view,props={})=>renderToStaticMarkup(createElement(view,props));
const store=new Map();globalThis.sessionStorage={getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value)};globalThis.location={hash:'#practice'};
const exam=JSON.parse(readFileSync(new URL('./src/data/m1_s1_exams.json',import.meta.url),'utf8'))[0];
const revision=exam.id+(exam.version?`-revision${exam.version}`:'');
const answers=JSON.stringify(Object.fromEntries(exam.questions.map(q=>[q.id,String(q.answer)])));

test('rejected or empty answer requests never become displayed answers',()=>{
  const e=(action,message='안내문')=>({intent:'answer',response:{action,message}});
  assert.equal(savedWebAnswer(null),undefined);assert.equal(savedWebAnswer({events:[e('ask_confirmation'),e('unsupported'),e('answer','  ')]}),undefined);
  const valid=e('answer','정답은 x=4예요.');assert.equal(savedWebAnswer({events:[valid,e('ask_confirmation')]}),valid);
});
test('concept detours preserve the review, continue and learning return destination',()=>{
  for(const origin of ['today','continue','learning']){
    const href=tutorConceptHref('m1.s1.u03.c008',42,origin);
    assert.ok(href.endsWith(`/m1.s1.u03.c008/42?origin=${origin}`));
    const restored=studyOrigin(new URLSearchParams(href.split('?')[1]).get('origin'));
    assert.equal(studyTutorHref(42,restored),`#tutor/42?origin=${origin}`);
  }
  assert.ok(!tutorConceptHref('m1.s1.u03.c008',42,'https://other.example').includes('?'));
  assert.equal(tutorConceptHref('m1.s1.u03.c008',0),null);
});
test('all source concepts resolve to the lesson that actually displays their concept IDs',()=>{
  const expected=new Set();const collect=v=>{if(Array.isArray(v))v.forEach(collect);else if(v&&typeof v==='object'){if(typeof v.concept_id==='string')expected.add(v.concept_id);Object.values(v).forEach(collect);}};
  for(const name of readdirSync(new URL('./src/data',import.meta.url)).filter(n=>n.endsWith('_concepts.json')))collect(JSON.parse(readFileSync(new URL('./src/data/'+name,import.meta.url),'utf8')));
  const seen=new Set();
  for(const [key,lesson] of Object.entries(lessons)){
    location.hash=`#practice/concepts/${lesson.semester}/${key}`;
    const html=render(ConceptBrowser);
    for(const c of lesson.allConcepts){
      const href=tutorConceptHref(c.concept_id,42);assert.ok(href,c.concept_id);assert.equal(href.split('/')[3],key,c.concept_id);
      assert.ok(html.includes(`id="${c.concept_id}"`),c.concept_id);seen.add(c.concept_id);
    }
  }
  assert.equal(expected.size,448);assert.deepEqual([...seen].sort(),[...expected].sort());
});
test('account-specific exam answers and grading never appear under another account',()=>{
  store.clear();const alice=webExamStorageId(revision,'alice'),bob=webExamStorageId(revision,'bob');
  store.set('didgo-exam-v1-'+alice,answers);store.set('didgo-exam-graded-v1-'+alice,'true');
  location.hash=`#practice/grades/${exam.semester}/${exam.kind}/answers`;
  assert.equal((render(ExamPractice,{userId:'alice'}).match(/data-result="correct"/g)||[]).length,25);
  assert.equal((render(ExamPractice,{userId:'bob'}).match(/data-result="unanswered"/g)||[]).length,25);
  assert.notEqual(alice,bob);assert.equal(store.get('didgo-exam-v1-'+alice),answers);
  assert.equal((render(ExamPractice,{userId:'alice'}).match(/data-result="correct"/g)||[]).length,25);
});
test('legacy unowned answers are preserved but are never silently assigned to a signed-in student',()=>{
  store.clear();store.set('didgo-exam-v1-'+revision,answers);store.set('didgo-exam-graded-v1-'+revision,'true');
  location.hash=`#practice/grades/${exam.semester}/${exam.kind}/answers`;
  const html=render(ExamPractice,{userId:'alice'});assert.equal((html.match(/data-result="unanswered"/g)||[]).length,25);
  assert.equal(store.get('didgo-exam-v1-'+revision),answers);assert.equal(webExamStorageId(revision),revision);
});
test('withdrawal selects only that account exam drafts and leaves other accounts and old unowned data intact',()=>{
  const alice='didgo-exam-v1-'+webExamStorageId(revision,'alice'),grade='didgo-exam-graded-v1-'+webExamStorageId(revision,'alice');
  const bob='didgo-exam-v1-'+webExamStorageId(revision,'bob'),old='didgo-exam-v1-'+revision;
  assert.deepEqual(currentAccountStorageKeys([alice,bob,grade,old],'alice'),[alice,grade]);
});
