import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
import * as mathlive from 'mathlive/ssr';

const result=await build({stdin:{contents:'export {todayStudy} from "../src/student-home-model";export {WebStudyList} from "../src/WebStudyList";export {createElement} from "react";export {renderToStaticMarkup} from "react-dom/server";',resolveDir:import.meta.dirname},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',loader:{'.css':'empty'}});
const compiled={exports:{}},require=createRequire(import.meta.url);
new Function('require','module','exports',result.outputFiles[0].text)(id=>id==='mathlive/ssr'?mathlive:id.endsWith('.css')?{}:require(id),compiled,compiled.exports);
const {todayStudy,WebStudyList,createElement,renderToStaticMarkup}=compiled.exports;
const due='2026-12-13T10:00:00Z';
const plan=(extra={})=>({id:1,source_session_id:2,type:{code:'7103048',name:'일차방정식'},phase:'review_due',status:'review_scheduled',review_count:0,review_due_at:due,history:[],next_action:{available:true,reason:'같은 유형의 새 문제'},review_goal:{round:1,title:'공식 떠올려 적용하기',description:'필요한 공식을 스스로 떠올려 적용해 보세요.'},mobile_review:{status:'review_due',due_at:due,review_count:0},...extra});

test('review cards appear on or after the due time with the stored personalized goal',()=>{
 assert.equal(todayStudy([plan()],Date.parse(due)-1).length,0);
 const [today]=todayStudy([plan()],Date.parse(due));
 assert.equal(today.reviewGoal,'필요한 공식을 스스로 떠올려 적용해 보세요.');
 assert.equal(today.reviewRound,1);
 assert.equal(todayStudy([plan()],Date.parse(due)+7*86400000).length,1);
});

test('review rounds use the persisted completion count and finished cycles disappear',()=>{
 const second=plan({review_count:1,review_goal:{round:2,title:'계산',description:'계산 정확하게 하기'},mobile_review:{status:'review_due',review_count:1,due_at:due}});
 assert.equal(todayStudy([second],Date.parse(due))[0].reviewRound,2);
 assert.equal(todayStudy([second],Date.parse(due))[0].reviewGoal,'계산 정확하게 하기');
 assert.equal(todayStudy([plan({status:'completed',review_count:3})],Date.parse(due)).length,0);
});

test('today list displays a goal and typesets a resumed question without exposing raw fraction syntax',()=>{
 const props={kind:'today',items:[{...todayStudy([plan()],Date.parse(due))[0],text:'(2/3)*x+3/4=(2/4)x-4'}],loading:false,error:'',opening:null,openError:'',onRefresh(){},onOpen(){}};
 const html=renderToStaticMarkup(createElement(WebStudyList,props));
 assert.ok(html.includes('이번 복습 목표'));
 assert.ok(html.includes('필요한 공식을 스스로 떠올려 적용해 보세요.'));
 assert.equal((html.match(/class="mfrac"/g)??[]).length,3);
 assert.ok(!html.includes('(2/3)*x'));
});
