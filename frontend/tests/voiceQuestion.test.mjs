import test from 'node:test';
import assert from 'node:assert/strict';
import { VoiceQuestionRecorder, MAX_VOICE_BYTES } from '../src/voice-question.ts';
import { prepareWebTurn } from '../src/web-question-state.ts';

const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve; const promise = new Promise(done => { resolve=done; }); return {promise,resolve}; };
function fixture(overrides={}) {
  const states=[], sent=[], transcribed=[];
  let trackStops=0, acquisitions=0;
  const stream={getTracks:()=>[{stop:()=>trackStops++}]};
  const capture={state:'inactive',mimeType:'audio/webm;codecs=opus',
    start(){this.state='recording';},
    stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['audio'],{type:this.mimeType})});this.onstop?.();},
  };
  const recorder=new VoiceQuestionRecorder({
    acquire:async()=>{acquisitions++;return stream;}, recorder:()=>capture,
    transcribe:async(audio,signal)=>{transcribed.push({audio,signal});return '여기서 왜 양변에 2를 곱하지?';},
    deliver:async text=>{sent.push(text);return true;}, onState:state=>states.push(state),...overrides,
  });
  return {recorder,capture,stream,states,sent,transcribed,get trackStops(){return trackStops;},get acquisitions(){return acquisitions;}};
}

test('recording stop transcribes once and automatically sends the new question once',async()=>{
  const f=fixture();
  await f.recorder.start(); await f.recorder.start();
  assert.equal(f.acquisitions,1);
  f.recorder.stop();f.recorder.stop();f.capture.onstop();
  await tick();
  assert.deepEqual(f.sent,['여기서 왜 양변에 2를 곱하지?']);
  assert.equal(f.transcribed.length,1);assert.equal(f.trackStops,1);
  assert.deepEqual(f.states.map(s=>s.phase),['permission','recording','transcribing','transcribing','sending','idle']);
});

test('cancel before permission resolves stops late tracks without capturing or sending',async()=>{
  const permission=deferred();const f=fixture({acquire:()=>permission.promise});
  const starting=f.recorder.start(); f.recorder.cancel();permission.resolve(f.stream);await starting;
  assert.equal(f.trackStops,1);assert.equal(f.capture.state,'inactive');assert.deepEqual(f.sent,[]);
});

test('cancel and unmount during transcription ignore even a provider that resolves after abort',async()=>{
  for(const dispose of [false,true]) {
    const answer=deferred();let signal;
    const f=fixture({transcribe:(_blob,abort)=>{signal=abort;return answer.promise;}});
    await f.recorder.start();f.recorder.stop();
    if(dispose)f.recorder.dispose();else f.recorder.cancel();
    const stateCount=f.states.length;assert.equal(signal.aborted,true);
    answer.resolve('late question');await tick();
    assert.deepEqual(f.sent,[]);assert.equal(f.states.length,stateCount);
  }
});

test('cancel while recording does not transcribe and repeated starts can record a fresh question',async()=>{
  const f=fixture();await f.recorder.start();f.recorder.cancel();await tick();
  assert.equal(f.transcribed.length,0);assert.equal(f.sent.length,0);
  await f.recorder.start();f.recorder.stop();await tick();assert.equal(f.sent.length,1);
});

test('recording limit automatically stops and sends once',async()=>{
  const f=fixture({maxMs:5});await f.recorder.start();
  await new Promise(resolve=>setTimeout(resolve,25));
  assert.equal(f.sent.length,1);assert.equal(f.trackStops,1);
});

test('empty transcript, failed permission, empty audio and oversized chunks never send',async()=>{
  const denied=fixture({acquire:async()=>{throw new DOMException('denied','NotAllowedError');}});
  await denied.recorder.start();assert.match(denied.recorder.state.message,/마이크 사용을 허용/);
  for(const text of ['', ' ', 'x'.repeat(2001)]) {
    const f=fixture({transcribe:async()=>text});await f.recorder.start();f.recorder.stop();await tick();assert.equal(f.sent.length,0);
  }
  const empty=fixture();empty.capture.stop=function(){this.state='inactive';this.onstop();};
  await empty.recorder.start();empty.recorder.stop();await tick();assert.equal(empty.transcribed.length,0);
  const big=fixture();await big.recorder.start();
  big.capture.ondataavailable({data:new Blob([new Uint8Array(MAX_VOICE_BYTES+1)])});await tick();
  assert.equal(big.transcribed.length,0);assert.equal(big.trackStops,1);assert.match(big.recorder.state.message,/너무 커요/);
});

test('tutor failure keeps text for manual retry and never retries automatically',async()=>{
  let calls=0;const f=fixture({deliver:async()=>{calls++;return false;}});
  await f.recorder.start();f.recorder.stop();await tick();
  assert.equal(calls,1);assert.match(f.recorder.state.message,/입력 칸에 남겼어요/);
});

test('new spoken question follows the normal current-work payload instead of stale typed text',()=>{
  const steps=[{id:'s1',text:'2x=8',state:'active'}];
  const snapshot={revision:4,state:{}};
  const question='여기서 왜 양변에 2를 곱하지?';
  const payload=prepareWebTurn(snapshot,steps,'',question,'more_help','voice-request-001','voice-step-001');
  assert.equal(payload.student_text,question);assert.deepEqual(payload.steps,steps);
  assert.equal(payload.intent,'more_help');assert.equal(payload.expected_revision,4);
});
