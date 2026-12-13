import test from 'node:test';
import assert from 'node:assert/strict';
import { currentAiReview, tutorStepFeedback } from '../src/tutor-step-feedback.ts';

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

const frequencySteps = ['전체 도수는 40', '해당 계급의 도수는 8', '상대도수는 도수/전체 도수',
  '8/40', '=1/5', '=0.2', '답: 20%']
  .map((text,index)=>({id:`r${index+1}`,text,state:'active'}));

function reviewed(work=frequencySteps) {
  return {
    action:'tutor_complete',
    verification:{action:'unsupported',judgement:'undetermined',completion:'unknown',steps:[]},
    visual_tutoring:{status:'completed',source:'ai_review',verified:false},
    visual_review:{
      schema_version:'visual-work-review-v1',verified:false,judgement:'correct',completion:'complete',
      first_error_step_id:null,current_first_error_step_id:null,
      steps:work.map(({id},index)=>({step_id:id,judgement:'correct',
        role:index===work.length-1?'final_answer':'work',reason:'검토 내용',image_ids:[]})),
    },
  };
}

test('all seven AI-reviewed frequency rows have their own positive label without becoming verified',()=>{
  const response=reviewed();
  const before=structuredClone(response);
  assert.equal(currentAiReview(response.verification,response),response.visual_review);
  const feedback=tutorStepFeedback(frequencySteps,response.verification,response);
  assert.equal(feedback.size,7);
  for (const {id} of frequencySteps) {
    assert.deepEqual(feedback.get(id),{tone:'ai-positive',label:'AI 검토 · 맞음'});
  }
  assert.deepEqual(response,before);
});

test('deterministic evidence always takes precedence even when AI says all correct',()=>{
  const response=reviewed(steps);
  for (const verification of [
    result(['correct','incorrect','correct','correct','correct']),
    result(['correct','incorrect'],{action:'unsupported'}),
    result([],{action:'ask_confirmation',first_error_step_id:null,earliest_unresolved_step_id:'s1'}),
  ]) {
    assert.equal(currentAiReview(verification,response),undefined);
    assert.deepEqual(tutorStepFeedback(steps,verification,response),tutorStepFeedback(steps,verification));
  }
});

test('edits and empty, malformed or unconfirmed reviews cannot show AI positives',()=>{
  const response=reviewed();
  assert.equal(currentAiReview(null,response),undefined);
  assert.ok([...tutorStepFeedback(frequencySteps,null,response).values()].every(f=>f.tone==='unreviewed'));
  for (const stale of [
    {...response,action:'ask_confirmation',reason:'visual_input_uncertain'},
    {...response,visual_review:{...response.visual_review,steps:[]}},
    {...response,visual_review:{...response.visual_review,steps:null}},
    {...response,visual_review:{...response.visual_review,steps:'invalid'}},
    {...response,visual_review:{...response.visual_review,verified:true}},
  ]) {
    assert.equal(currentAiReview(response.verification,stale),undefined);
    assert.ok([...tutorStepFeedback(frequencySteps,response.verification,stale).values()].every(f=>f.tone==='unreviewed'));
  }
});

test('a failed numeric check overrides a positive AI opinion and blocks dependent rows',()=>{
  const response=reviewed();
  response.numeric_checks=[{step_id:'r4',judgement:'incorrect',scope:'numeric_equality_only',verified:true}];
  const feedback=tutorStepFeedback(frequencySteps,response.verification,response);
  assert.equal(feedback.get('r3').tone,'ai-positive');
  assert.deepEqual(feedback.get('r4'),{tone:'review',label:'계산 결과 확인 필요'});
  assert.equal(feedback.get('r7').tone,'review');
});

test('review order follows student IDs and a current error keeps later positive opinions provisional',()=>{
  const response=reviewed();
  Object.assign(response.visual_review,{judgement:'incorrect',completion:'incomplete',
    first_error_step_id:'r1',current_first_error_step_id:'r4'});
  response.visual_review.steps[3].judgement='incorrect';
  response.visual_review.steps.reverse();
  const feedback=tutorStepFeedback(frequencySteps,response.verification,response);
  assert.equal(feedback.get('r1').tone,'ai-positive');
  assert.deepEqual(feedback.get('r4'),{tone:'review',label:'AI 검토 · 다시 확인'});
  assert.equal(feedback.get('r7').tone,'review');
});

test('deleted, superseded and question rows do not turn a corrected AI review into an error',()=>{
  const work=structuredClone(frequencySteps);
  work[0].state='deleted';
  const response=reviewed(work.slice(1));
  response.visual_review.first_error_step_id='r2';
  Object.assign(response.visual_review.steps[0],{judgement:'incorrect',superseded_by_step_id:'r4'});
  Object.assign(response.visual_review.steps[1],{judgement:'undetermined',role:'question'});
  const feedback=tutorStepFeedback(work,response.verification,response);
  assert.equal(feedback.has('r1'),false);
  assert.deepEqual(feedback.get('r2'),{tone:'unreviewed',label:'수정 전 기록'});
  assert.deepEqual(feedback.get('r3'),{tone:'unreviewed',label:'질문'});
  assert.equal(feedback.get('r7').tone,'ai-positive');
});

test('missing, unresolved or uncertain work blocks subsequent positive row labels',()=>{
  for (const mode of ['missing','undetermined','uncertain']) {
    const work=structuredClone(frequencySteps);
    const response=reviewed(work);
    if (mode==='missing') response.visual_review.steps.splice(1,1);
    if (mode==='undetermined') response.visual_review.steps[1].judgement='undetermined';
    if (mode==='uncertain') work[1].state='uncertain';
    const feedback=tutorStepFeedback(work,response.verification,response);
    assert.equal(feedback.get('r2').tone,'uncertain',mode);
    assert.equal(feedback.get('r7').tone,'review',mode);
  }
});

test('an OCR mismatch is flagged separately without blocking the reviewed handwriting',()=>{
  const response=reviewed();
  Object.assign(response.visual_review.steps[0],{role:'ocr_candidate',judgement:'undetermined'});
  response.numeric_checks=[{step_id:'r1',judgement:'incorrect',scope:'numeric_equality_only',verified:true}];
  const feedback=tutorStepFeedback(frequencySteps,response.verification,response);
  assert.deepEqual(feedback.get('r1'),{tone:'uncertain',label:'인식 내용 확인 필요'});
  assert.equal(feedback.get('r2').tone,'ai-positive');
  assert.equal(feedback.get('r7').tone,'ai-positive');
});

test('a legacy error marker remains provisional even if the AI row claims success',()=>{
  const response=reviewed();
  delete response.visual_review.current_first_error_step_id;
  response.visual_review.first_error_step_id='r4';
  const feedback=tutorStepFeedback(frequencySteps,response.verification,response);
  assert.equal(feedback.get('r3').tone,'ai-positive');
  assert.equal(feedback.get('r4').tone,'review');
  assert.equal(feedback.get('r5').tone,'review');
});

test('a failed first subquestion does not block a separate correct subquestion',()=>{
  const work=steps.slice(0,4);
  const response=reviewed(work);
  response.visual_review.current_first_error_step_id='s1';
  response.visual_review.steps[0].judgement='incorrect';
  response.visual_review.item_reviews=[
    {item_id:'one',label:'(1)',judgement:'incorrect',complete:false,step_ids:['s1','s2']},
    {item_id:'two',label:'(2)',judgement:'correct',complete:true,step_ids:['s3','s4']},
  ];
  const feedback=tutorStepFeedback(work,response.verification,response);
  assert.equal(feedback.get('s1').tone,'review');
  assert.equal(feedback.get('s2').tone,'review');
  assert.equal(feedback.get('s3').tone,'ai-positive');
  assert.equal(feedback.get('s4').tone,'ai-positive');
});

test('numeric evidence still overrides AI inside a separately reviewed subquestion',()=>{
  const work=steps.slice(0,4);
  const response=reviewed(work);
  response.visual_review.item_reviews=[
    {item_id:'one',label:'(1)',judgement:'correct',complete:true,step_ids:['s1','s2']},
    {item_id:'two',label:'(2)',judgement:'correct',complete:true,step_ids:['s3','s4']},
  ];
  response.numeric_checks=[{step_id:'s1',judgement:'incorrect',verified:true}];
  const feedback=tutorStepFeedback(work,response.verification,response);
  assert.equal(feedback.get('s1').tone,'review');
  assert.equal(feedback.get('s2').tone,'review');
  assert.equal(feedback.get('s3').tone,'ai-positive');
});
