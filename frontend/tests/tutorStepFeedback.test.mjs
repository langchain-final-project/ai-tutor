import test from 'node:test';
import assert from 'node:assert/strict';
import { tutorStepFeedback } from '../src/tutor-step-feedback.ts';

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
