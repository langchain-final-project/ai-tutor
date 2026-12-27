import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import * as jsx from 'react/jsx-runtime';
import * as edit from '../src/question/review-edit.ts';
import { parseOcrTables } from '../../frontend/src/utils/ocrTables.ts';

const code=ts.transpileModule(readFileSync(new URL('../src/question/ReadableEditor.tsx',import.meta.url),'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX},
}).outputText;
function mount(value) {
  const slots=[],changes=[];let index=0;
  const exports={};
  new Function('require','exports',code)(name=>{
    if(name==='react')return {useState(initial){const i=index++;if(!(i in slots))slots[i]=initial;return [slots[i],next=>{slots[i]=typeof next==='function'?next(slots[i]):next;}];}};
    if(name==='react/jsx-runtime')return jsx;
    if(name==='react-native')return {...Object.fromEntries(['View','Text','TextInput','Pressable'].map(key=>[key,key])),StyleSheet:{create:x=>x}};
    if(name==='../theme')return {colors:{},fonts:{}};
    if(name==='./MathText')return {MathText:'MathText'};
    if(name==='./review-edit')return edit;
    throw new Error(name);
  },exports);
  function render() {
    index=0;const nodes=[];
    function walk(node){if(Array.isArray(node))return node.forEach(walk);if(!node||typeof node!=='object')return;nodes.push(node);walk(node.props?.children);}
    walk(exports.ReadableEditor({value,label:'문제 내용 수정',change:next=>{changes.push(next);value=next;}}));
    function text(node){return Array.isArray(node)?node.map(text).join(''):node&&typeof node==='object'?text(node.props?.children):node??'';}
    return {nodes,button:label=>nodes.find(n=>n.type==='Pressable'&&text(n)===label),input:nodes.find(n=>n.type==='TextInput')};
  }
  return {render,changes};
}
test('OCR review does not expose raw document code in an input, and cancelling formula editing changes nothing',()=>{
  const source=String.raw`값은 $\frac{\sqrt{3}}{2}$이다.\begin{enumerate}\item 첫째\item 둘째\end{enumerate}`;
  const view=mount(source);
  assert.equal(view.render().input,undefined);
  view.render().button('문제 내용 수정').props.onPress();
  assert.equal(view.changes.length,0);
  view.render().button('수식 수정').props.onPress();
  assert.equal(view.render().input.props.value,'');
  view.render().input.props.onChangeText('x^2+1');
  view.render().button('취소').props.onPress();
  assert.equal(view.changes.length,0);
});
test('tapping a rendered table cell edits only that cell and leaves formulas and other values intact',()=>{
  const source=String.raw`\begin{tabular}{cc}이름&값\\A&$\frac{1}{2}$\\B&[빈칸]\\\end{tabular}`;
  const view=mount(source);view.render().button('문제 내용 수정').props.onPress();
  view.render().nodes.find(n=>n.type==='MathText'&&n.props.onCellPress).props.onCellPress(2,1);
  assert.equal(view.render().input.props.value,'[빈칸]');
  view.render().input.props.onChangeText('5');
  assert.equal(view.changes.length,0);
  view.render().button('수정 적용').props.onPress();
  const block=parseOcrTables(view.changes[0],true).find(b=>b.kind==='table');
  assert.equal(block.table.rows[2][1].text,'5');
  assert.equal(block.table.rows[1][1].text,String.raw`$\frac{1}{2}$`);
});
