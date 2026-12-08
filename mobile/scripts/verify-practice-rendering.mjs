// CLI-only rendering checks; does not open the emulator or a browser.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { resolve, dirname, basename } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';
import assert from 'node:assert/strict';
const mobile=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const web=resolve(mobile,'../frontend');
const require=createRequire(resolve(web,'package.json'));
const {build}=require('esbuild');
const result=await build({ stdin:{ contents:`import React from 'react';import {renderToStaticMarkup} from 'react-dom/server';import {ConceptBrowser,lessons,groups} from './ConceptBrowser';import {ExamPractice} from './ExamPractice';export {lessons,groups};export const concepts=()=>renderToStaticMarkup(React.createElement(ConceptBrowser));export const exams=()=>renderToStaticMarkup(React.createElement(ExamPractice));`,resolveDir:resolve(web,'src'),loader:'tsx'},
  bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'},
  alias:{react:resolve(mobile,'node_modules/react'),'react-dom':resolve(mobile,'node_modules/react-dom')},
  plugins:[{name:'offline-test',setup(builder){
    builder.onLoad({filter:/\.css$/},()=>({contents:'',loader:'js'}));
    builder.onLoad({filter:/[\\/]data[\\/].*\.json$/},args=>({contents:`export default window.__DIDGO_PRACTICE_DATA[${JSON.stringify(basename(args.path))}]??${args.path.endsWith('_exams.json')?'[]':'{sections:[],by_concept_id:{},sources:[]}'}`,loader:'js'}));
    builder.onLoad({filter:/(ConceptBrowser|ExamPractice)\.tsx$/},args=>({contents:readFileSync(args.path,'utf8').replaceAll('sessionStorage','window.__DIDGO_STORAGE')+(basename(args.path)==='ConceptBrowser.tsx'?'\nexport {lessons,groups};':''),loader:'tsx'}));
  }}]});
let lessons=0,concepts=0,examples=0,papers=0,solutions=0,images=0,figures=0;
for (const term of ['m1-s1','m1-s2','m2-s1','m2-s2','m3-s1','m3-s2']) {
  const content=JSON.parse(readFileSync(resolve(mobile,`src/practice/generated/${term}.json`),'utf8'));
  const replace=value=>Array.isArray(value)?value.map(replace):value&&typeof value==='object'?Object.fromEntries(Object.entries(value).map(([k,v])=>[k,replace(v)])):content.assets[value]??value;
  const location={hash:''};const values={};
  const window={__DIDGO_PRACTICE_DATA:replace(content.data),__DIDGO_STORAGE:{getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v}};
  const module={exports:{}};
  runInNewContext(result.outputFiles[0].text,{module,exports:module.exports,require,window,location,console,process,Buffer,TextEncoder,TextDecoder,URL,URLSearchParams,setTimeout,clearTimeout,queueMicrotask,AbortController});
  const reader=module.exports;
  for (const [key,lesson] of Object.entries(reader.lessons)) {
    if (lesson.semester!==term) continue;
    location.hash=`#practice/concepts/${term}/${key}`;
    const html=reader.concepts();lessons++;
    assert(!/\b(?:points|d|x|y|cx|cy|r|transform)="[^"]*\bNaN/.test(html),'Invalid geometry: '+key);
    examples+=(html.match(/class="concept-exercise"/g)??[]).length;
    for (const c of lesson.allConcepts) {assert(html.includes(`id="${c.concept_id}"`),c.concept_id);concepts++;}
    for (const m of html.matchAll(/<img [^>]*src="([^"]+)"/g)){assert(m[1].startsWith('data:image/'));images++;}
    figures+=(html.match(/<svg /g)??[]).length;
  }
  for (const group of Object.entries(reader.groups).filter(([,g])=>g.semester===term)) {location.hash=`#practice/concepts/${term}/${group[0]}`;assert(reader.concepts().includes(group[1].title));}
  const exams=Object.entries(content.data).filter(([name])=>name.endsWith('_exams.json')).flatMap(([,value])=>value);
  for (const exam of exams) {
    const id=exam.id+(exam.version?`-revision${exam.version}`:'');
    values['didgo-exam-v1-'+id]=JSON.stringify(Object.fromEntries(exam.questions.map(q=>[q.id,String(q.answer)])));
    location.hash=`#practice/grades/${term}/${exam.kind}`;const paper=reader.exams();papers++;
    assert.equal((paper.match(/class="exam-question"/g)??[]).length,25);
    location.hash+='/answers';const answers=reader.exams();solutions++;
    assert.equal((answers.match(/class="exam-result-label correct"/g)??[]).length,25,exam.id);
    assert(answers.includes('100 / 100'),'Full-credit grading: '+exam.id);
    assert(!/\b(?:points|d|x|y|cx|cy|r|transform)="[^"]*\bNaN/.test(answers),'Invalid graph: '+exam.id);
  }
}
assert.equal(examples,493);assert.equal(concepts,448);assert.equal(papers,12);assert.equal(solutions,12);
console.log({lessons,concepts,examples,papers,solutions,images,figures});
