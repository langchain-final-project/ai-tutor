import test from 'node:test';
import assert from 'node:assert/strict';
import { tutorStepFeedback } from '../src/tutor-step-feedback.ts';

test('an error in one internal task does not block a correct answer to another task',()=>{
  const work=['(1) 답 A','(2) 답 B','(3) 답 C'].map((text,index)=>({id:`q${index+1}`,text,state:'active'}));
  const review={judgement:'incorrect',completion:'incomplete',first_error_step_id:'q2',
    steps:work.map((step,index)=>({step_id:step.id,judgement:index===1?'incorrect':'correct',role:'final_answer'})),
    item_reviews:work.map((step,index)=>({item_id:`item-${index+1}`,label:`(${index+1})`,
      judgement:index===1?'incorrect':'correct',complete:index!==1,step_ids:[step.id],reason:''}))};
  const colors=tutorStepFeedback(work,null,review);
  assert.equal(colors.get('q1').tone,'correct');
  assert.equal(colors.get('q2').tone,'first-error');
  assert.equal(colors.get('q3').tone,'correct');
});

test('dependent steps inside the same task still wait for its earlier error to be repaired',()=>{
  const work=['식1','식2','답'].map((text,index)=>({id:`r${index+1}`,text,state:'active'}));
  const review={judgement:'incorrect',completion:'incomplete',first_error_step_id:'r1',
    steps:work.map((step,index)=>({step_id:step.id,judgement:index===0?'incorrect':'correct',role:'work'})),
    item_reviews:[{item_id:'item-1',label:'(1)',judgement:'incorrect',complete:false,step_ids:['r1','r2'],reason:''},
      {item_id:'item-2',label:'(2)',judgement:'correct',complete:true,step_ids:['r3'],reason:''}]};
  const colors=tutorStepFeedback(work,null,review);
  assert.equal(colors.get('r2').tone,'review');
  assert.equal(colors.get('r3').tone,'correct');
});

const steps = ['2x+x+x/2=12x-8', '4x+2x+x=24x-8', '7x-24x=-8', '-17x=-8', 'x=8/17']
  .map((text,index) => ({id:`s${index+1}`, text, state:'active'}));
const result = (judgements, extra={}) => ({judgement:'incorrect',action:'continue',completion:'incomplete',
  first_error_step_id:'s2', steps:judgements.map((judgement,index)=>({step_id:`s${index+1}`,judgement})),...extra});

test('the whole notebook shows a green prefix, first red error and orange dependent rows',()=>{
  const before=structuredClone(steps);
  const colors=tutorStepFeedback(steps,result(['correct','incorrect','incorrect','incorrect','incorrect']));
  assert.deepEqual([...colors.values()].map(f=>f.tone),['correct','first-error','review','review','review']);
  assert.deepEqual(steps,before);
});

test('a later right answer stays orange until earlier active errors are repaired',()=>{
  const colors=tutorStepFeedback(steps,result(['correct','incorrect','correct','correct','correct']));
  assert.equal(colors.get('s5').tone,'review');
});

test('corrected complete work is entirely green',()=>{
  const colors=tutorStepFeedback(steps,result(Array(5).fill('correct'),{first_error_step_id:null,judgement:'correct',completion:'complete'}));
  assert.ok([...colors.values()].every(f=>f.tone==='correct'));
});

test('unreadable earlier evidence prevents later lines from becoming a green verified prefix',()=>{
  const colors=tutorStepFeedback(steps,result(['correct','undetermined','correct','incorrect','correct'],
    {first_error_step_id:null,earliest_unresolved_step_id:'s2'}));
  assert.equal(colors.get('s2').tone,'uncertain');
  assert.equal(colors.get('s3').tone,'review');
  assert.equal(colors.get('s4').tone,'review');
});

test('new/edited work without a matching review never keeps old judgement colors',()=>{
  assert.ok([...tutorStepFeedback(steps,null).values()].every(f=>f.tone==='unreviewed'));
});

test('deleted errors and skipped auxiliary lines do not block the current correct prefix',()=>{
  const edited=steps.map((s,i)=>i===1?{...s,state:'deleted'}:s);
  const colors=tutorStepFeedback(edited,result(Array(5).fill('correct'),{first_error_step_id:null}));
  assert.equal(colors.has('s2'),false);
  assert.equal(colors.get('s5').tone,'correct');
});

test('missing row evidence is neutral and prevents later unsupported green claims',()=>{
  const colors=tutorStepFeedback(steps,{...result([]),first_error_step_id:null,steps:[{step_id:'s5',judgement:'correct'}]});
  assert.equal(colors.get('s1').tone,'unreviewed');
  assert.equal(colors.get('s5').tone,'review');
});

test('AI correct reviews are green even without deterministic verification rows',()=>{
  const ai={judgement:'correct',completion:'complete',current_first_error_step_id:null,
    steps:steps.map(s=>({step_id:s.id,judgement:'correct',role:'work'}))};
  const colors=tutorStepFeedback(steps,{judgement:'undetermined',steps:[]},ai);
  assert.ok([...colors.values()].every(v=>v.tone==='correct'));
});

test('historical corrections and OCR candidates do not block currently correct AI work',()=>{
  const ai={current_first_error_step_id:null,steps:[
    {step_id:'s1',judgement:'incorrect',superseded_by_step_id:'s3',role:'work'},
    {step_id:'s2',judgement:'undetermined',role:'ocr_candidate'},
    ...steps.slice(2).map(s=>({step_id:s.id,judgement:'correct',role:'work'}))]};
  const colors=tutorStepFeedback(steps,{judgement:'undetermined',steps:[]},ai);
  assert.equal(colors.get('s1').tone,'correct');
  assert.equal(colors.get('s2').tone,'unreviewed');
  assert.equal(colors.get('s5').tone,'correct');
});

test('an actual AI error is red and later work remains marked for review',()=>{
  const ai={current_first_error_step_id:'s2',steps:steps.map((s,i)=>({step_id:s.id,judgement:i===1?'incorrect':'correct',role:'work'}))};
  const colors=tutorStepFeedback(steps,{steps:[]},ai);
  assert.deepEqual([...colors.values()].map(f=>f.tone),['correct','first-error','review','review','review']);
});
