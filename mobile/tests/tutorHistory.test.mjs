import test from 'node:test';
import assert from 'node:assert/strict';
import {questionHistory,performance} from '../src/learning/model.ts';
import {continueItems} from '../src/study/model.ts';
const session=(id,state={},extra={})=>({id,submission_id:id,created_at:`2026-12-${String(id).padStart(2,'0')}T12:00:00Z`,is_current:true,can_submit:true,target_text:'2x=4',state,events:[],...extra});
test('history shares web completion rules without inventing correct answers',()=>{
  const closed=session(2,{session_end:{reason:'student'}}),visual=session(3,{visual_tutoring:{status:'completed'}}),flagOnly=session(1,{solved:true});
  assert.deepEqual(questionHistory([closed,flagOnly,visual]).map(item=>[item.session.id,item.status,item.explanation]),[[3,'완료','풀이 확인 완료'],[2,'완료','학생이 직접 종료'],[1,'진행중','튜터링을 이어서 할 수 있어요']]);
  assert.equal(performance(closed),'튜터링 종료 · 제출 풀이 미검토');assert.equal(closed.state.solved,undefined);
});
test('closed sessions leave continue list while solved originals retain next-learning entry',()=>{
  const closed=session(2,{session_end:{reason:'student'}}),solved=session(1,{solved:true});
  assert.deepEqual(continueItems([], [closed,solved]).map(item=>[item.sessionId,item.stage]),[[1,'다음 학습 확인']]);
});
