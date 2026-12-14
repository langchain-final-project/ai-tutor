import test from 'node:test';
import assert from 'node:assert/strict';
import { editTranscript, editLine, forServer, inkOrder, mergeInk, mergePhoto, withEntry, inputMode, unchangedPrefix } from '../src/work-document.ts';
import { saveDraft, loadDraft, needsDraftChoice, discardDraft, dirtyNotebook, validPending, readPending } from '../src/work-draft.ts';
import { previousQuestion } from '../src/web-question-state.ts';
import { previousVerifiedPrefix } from '../src/tutor-step-feedback.ts';

const line = (id,text,source='handwriting',state='active') => ({id,text,state,source});
const first = line('ink-a-1','이등변 삼각형 17개가 만들어짐');
const fixed = editLine(first,{text:'이등변 삼각형 12개가 만들어짐'});
const unknown = line('ink-a-2','x=2','handwriting','uncertain');
const photo = line('photo-h-0','삼각형의 넓이','photo');
const manual = line('key','12×2=24','keyboard');
test('reading earlier pages again never drops interleaved work or reorders anchors',()=>{
  const next=line('ink-b-3','x=3');
  const previous=[manual,fixed,photo,unknown];
  assert.deepEqual(mergeInk(previous,[unknown,fixed,next]),[...previous,next]);
  const links=new Map([[next.id,photo.id]]);
  assert.deepEqual(mergeInk(previous,[next,fixed,unknown],links),[manual,fixed,photo,next,unknown]);
  const strokes=[{points:[{y:10}],afterStepId:null},{points:[{y:15}],afterStepId:manual.id}];
  const order=inkOrder([{top:5,bottom:20,lines:[first,unknown]}],strokes);
  assert.deepEqual(mergeInk([manual,photo],[first,unknown],order),[first,manual,unknown,photo]);
});
test('a fresh question keeps an explicit recovery copy, and damaged metadata preserves valid work',t=>{
  const map=new Map(),storage={getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value),removeItem:key=>map.delete(key)};
  globalThis.localStorage=globalThis.sessionStorage=storage;
  t.after(()=>{delete globalThis.localStorage;delete globalThis.sessionStorage;});
  const old={mode:'text',question:'x-7=1'};
  storage.setItem('a:entry',JSON.stringify(old));
  assert.deepEqual(previousQuestion('a',true),old);
  storage.setItem('a:entry','{}');
  assert.deepEqual(previousQuestion('a',true),old);
  assert.equal(previousQuestion('b',false).question,'');
  const raw=JSON.stringify({steps:[fixed,manual],entry:'x=8',studentText:'',photoSteps:[null],ink:{cache:[null]}});
  storage.setItem('a:draft',raw);
  let warned=false;
  const doc=loadDraft('a',()=>{warned=true;});
  assert.equal(warned,true);assert.equal(map.get('a:draft:damaged'),raw);
  assert.deepEqual(doc.steps,[fixed,manual]);assert.equal(doc.entry,'x=8');assert.deepEqual(doc.ink.cache,[]);
  const body={request_id:'retry-1',intent:'hint',expected_revision:0,steps:[fixed],student_text:''};
  assert.equal(validPending({body,startedAt:100}),true);
  assert.equal(validPending({body:{...body,steps:[null]},startedAt:100}),false);
  assert.equal(validPending({body:{...body,notebook:[null]},startedAt:100}),false);
});
test('truncated pending JSON cannot block a fresh question or destroy another retry',t=>{
  const valid={body:{request_id:'retry-1',intent:'hint',expected_revision:3,steps:[fixed],student_text:''},startedAt:100};
  const map=new Map([['a:pending','{bad'],['b:pending',JSON.stringify(valid)]]);
  globalThis.sessionStorage={getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value),removeItem:key=>map.delete(key)};
  t.after(()=>{delete globalThis.sessionStorage;});
  let warnings=0;
  assert.equal(readPending('a',()=>warnings++),null);
  assert.equal(map.get('a:pending:damaged'),'{bad');
  assert.equal(map.has('a:pending'),false);
  assert.equal(readPending('a',()=>warnings++),null);
  assert.deepEqual(readPending('b',()=>warnings++),valid);
  assert.equal(warnings,1);
  map.set('a:pending','{damaged-again');
  globalThis.sessionStorage.setItem=()=>{throw Error('quota');};
  assert.equal(readPending('a'),null);
  assert.equal(map.get('a:pending'),'{damaged-again');
});
test('transcript editing preserves unchanged uncertain evidence and IDs on insertion and deletion',()=>{
  const after = editTranscript([first,unknown],fixed.text+'\n'+unknown.text);
  assert.deepEqual(after,[fixed,unknown]);
  const more = editTranscript(after, fixed.text+'\n'+manual.text+'\n'+unknown.text, ()=>'key');
  assert.deepEqual(more,[fixed,manual,unknown]);
  assert.deepEqual(editTranscript(more,manual.text+'\n'+unknown.text),[manual,unknown]);
  assert.deepEqual(editTranscript(more,fixed.text+'\n'+unknown.text),after);
});
test('preserves mixed work on append, insertion and clearing handwriting',()=>{
  const next=line('ink-b-3','24+6=30');
  const previous=[fixed,photo,unknown,manual];
  assert.deepEqual(mergeInk(previous,[fixed,unknown,next]),[...previous,next]);
  assert.deepEqual(mergeInk(previous,[]),[photo,manual]);
  assert.deepEqual(mergeInk([photo,manual],[fixed]),[photo,manual,fixed]);
  assert.deepEqual(mergeInk(previous,[fixed,next,unknown]),[fixed,next,photo,unknown,manual]);
});
test('typed pending line, photo, and interleaved strokes keep their order before first OCR',()=>{
  const rows = withEntry([], manual.text, ()=>'key');
  assert.deepEqual(rows,[manual]);
  const regions = [{top:10,bottom:60,lines:[first]},{top:100,bottom:140,lines:[unknown]}];
  const strokes = [{points:[{y:30}],afterStepId:null},{points:[{y:130}],afterStepId:manual.id}];
  const order = inkOrder(regions, JSON.parse(JSON.stringify(strokes)));
  const result = mergeInk([...rows,photo],[first,unknown],order);
  assert.deepEqual(result,[first,manual,unknown,photo]);
  assert.deepEqual(mergeInk(result,[first,unknown],order),result);
  const replacement = line('ink-c-1','다시 작성');
  assert.deepEqual(mergeInk([manual,first,photo],[replacement]),[manual,replacement,photo]);
  assert.deepEqual(mergeInk([first,manual,unknown,photo],[first,replacement]),[first,manual,replacement,photo]);
});
test('a newer server revision requires a choice before replaying local work',()=>{
  const server = {revision:4,steps:[first],studentText:''};
  const local = {revision:3,steps:[fixed],studentText:''};
  assert.equal(needsDraftChoice(local,server,false),true);
  assert.equal(needsDraftChoice({...local,revision:4},server,true),false);
  assert.equal(needsDraftChoice({...local,revision:undefined},server,false),true);
  assert.equal(needsDraftChoice({...server,revision:3},server,false),false);
  assert.equal(needsDraftChoice({...server,revision:3},server,true),true);
  assert.equal(needsDraftChoice(null,server,true),true);
  for (const changes of [{entry:'추가'}, {photoSteps:[photo]}, {studentText:'왜?'}, {notebookRequest:'old'}]) {
    assert.equal(needsDraftChoice({...server,revision:3,...changes},server,false),true);
  }
});
test('photo append includes pending typed work and explicit replacement preserves only matching corrections',()=>{
  const rows = withEntry([first], manual.text, ()=>'key');
  assert.deepEqual(mergePhoto(rows,[photo],false),[first,manual,photo]);
  const correction = editLine(photo, {text:'원의 넓이'});
  assert.equal(mergePhoto([...rows,correction],[photo],false),null);
  assert.deepEqual(mergePhoto([...rows,correction],[photo],true),[correction]);
  assert.deepEqual(mergePhoto([...rows,{...correction,state:'deleted'}],[photo],true),[photo]);
  assert.deepEqual(mergePhoto([...rows,photo],[correction],true),[correction]);
});
test('only manually confirmed rows count as confirmed transcription',()=>{
  assert.equal(inputMode([fixed,manual],'handwriting'),'keyboard');
  assert.equal(inputMode([fixed,unknown,manual],'keyboard'),'handwriting');
  assert.equal(inputMode([fixed,photo],'keyboard'),'handwriting');
  assert.equal(editLine(photo,{text:'널이'}).source,'corrected');
});
test('unchanged prefix alone keeps deterministic earlier checks as a preview',()=>{
  const before = [first,unknown];
  const after = [first,manual];
  const evidence = { verification:{steps:before.map(step=>({step_id:step.id,judgement:'correct'}))} };
  const history = previousVerifiedPrefix(before,after,evidence,unchangedPrefix(before,after));
  assert.deepEqual([...history.keys()],[first.id]);
  assert.equal(unchangedPrefix(before,[fixed,unknown]),0);
  assert.equal(unchangedPrefix(before,[{...first,source:'corrected'},unknown]),0);
  assert.equal(previousVerifiedPrefix(before,after,{step_feedback:[{step_id:first.id,status:'ai_correct'}]},1).size,0);
});
test('legacy API strips sources only at boundary without changing retry payload',()=>{
  const body={request_id:'same',steps:[fixed,manual]};
  const wire=forServer(body,false);
  assert.equal(wire.request_id,'same');
  assert.equal(wire.steps[0].text,fixed.text);
  assert.equal(wire.steps[0].source,undefined);
  assert.equal(forServer(body,true).steps[0].source,'corrected');
});
test('reload preserves conflicts, edits and baseline together per user and session',()=>{
  const saved=new Map();
  const storage={getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,value),removeItem:key=>saved.delete(key)};
  globalThis.localStorage=storage;
  globalThis.sessionStorage=storage;
  const doc={ink:{cache:[{pageId:'a'}],conflicts:{'ink-a-1':'17개'}},steps:[fixed,unknown],studentText:'힌트',photoSteps:[photo]};
  assert.equal(saveDraft('a',doc),true);
  assert.deepEqual(loadDraft('a'),doc);
  assert.equal(loadDraft('b'),null);
  saveDraft('a',null);
  assert.equal(loadDraft('a'),null);
  assert.equal(saveDraft('a',{...doc,revision:10}),true);
  assert.equal(saveDraft('a',{...doc,revision:9}),false);
  assert.equal(loadDraft('a').revision,10);
  storage.setItem('a:notebook',JSON.stringify({dirty:true}));
  assert.equal(dirtyNotebook('a'),true);
  assert.equal(discardDraft('a'),true);
  assert.equal(dirtyNotebook('a'),false);
  assert.equal(loadDraft('a'),null);
  delete globalThis.localStorage;delete globalThis.sessionStorage;
});
