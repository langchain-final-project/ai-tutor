import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
const require=createRequire(new URL('../../frontend/package.json',import.meta.url));
const {build}=require('esbuild');
const root=fileURLToPath(new URL('..',import.meta.url));
const result=await build({stdin:{contents:'export {default as TabLayout} from "./src/app/(tabs)/_layout";export {default as Home} from "./src/app/(tabs)/index";export {calls} from "expo-router";',resolveDir:root},bundle:true,write:false,format:'cjs',platform:'node',packages:'external',jsx:'automatic',plugins:[{name:'navigation-host',setup(builder){
  builder.onResolve({filter:/^(expo-router|\.\.\/\.\.\/(auth\/SessionProvider|components\/AppHeader|components\/Icon|screens\/HomeScreen|theme))$/},args=>({path:args.path,namespace:'navigation-host'}));
  builder.onLoad({filter:/.*/,namespace:'navigation-host'},args=>({loader:'js',contents:args.path==='expo-router'?`export const calls=[];export const router={navigate:(href)=>calls.push(href),push:(href)=>calls.push(href)};export function Tabs(){};Tabs.Screen=function Screen(){};export function Redirect(){}`:args.path.endsWith('SessionProvider')?`export const useSession=()=>({profile:{user_id:'test'}});`:args.path.endsWith('theme')?`export const colors={},fonts={};`:args.path.endsWith('AppHeader')?`export function AppHeader(){}`:args.path.endsWith('HomeScreen')?`export function HomeScreen(){}`:`export function Icon(){}`}));
}}]});
const module={exports:{}};const mobileRequire=createRequire(new URL('../package.json',import.meta.url));
const insets={bottom:0},platform={OS:'android'};
const navigationRequire=id=>id==='react-native-safe-area-context'?{useSafeAreaInsets:()=>insets}
  :id==='react-native'?{Platform:platform}:mobileRequire(id);
new Function('require','module','exports',result.outputFiles[0].text)(navigationRequire,module,module.exports);
const {TabLayout,Home,calls}=module.exports;
const screens=TabLayout().props.children;
test('Android tab controls keep their height above gesture and navigation bars',()=>{
  const style=()=>TabLayout().props.screenOptions({route:{name:'index'}}).tabBarStyle;
  try {
    for (const bottom of [0,12,24,48]) {
      insets.bottom=bottom;
      const {height,paddingBottom}=style();
      assert.equal(paddingBottom,Math.max(bottom,20));
      assert.equal(height-paddingBottom,60);
    }
    platform.OS='ios';
    assert.equal(style().height,undefined);
    assert.equal(style().paddingBottom,undefined);
  } finally {platform.OS='android';insets.bottom=0;}
});
const auxiliary=['today','continue','settings','account-password','account-inquiry','account-inquiry-detail','learning-record','learning-growth','level-test'];
test('auxiliary pages remain routable while their tab buttons and layout items are hidden',()=>{
  for(const name of auxiliary){const screen=screens.find(s=>s.props.name===name);assert.ok(screen,name);const options=screen.props.options;assert.notEqual(options.href,null,name);assert.notEqual(options.hidden,true,name);assert.equal(options.tabBarButton(),null,name);assert.equal(options.tabBarItemStyle.display,'none',name);assert.ok(existsSync(new URL(`../src/app/(tabs)/${name}.tsx`,import.meta.url)));}
});
test('only the existing main destinations appear as bottom tab buttons',()=>{
  assert.deepEqual(screens.filter(s=>!s.props.options.tabBarButton).map(s=>s.props.name),['index','question','practice','learning']);
});
test('Home study shortcuts target their real pages inside the authenticated tab group',()=>{
  const home=Home();home.props.open('오늘 할 학습');home.props.open('이어서 풀기');home.props.open('단원 연습');
  assert.deepEqual(calls,['/(tabs)/today','/(tabs)/continue','/(tabs)/practice']);
});

test('Home question shortcut requests fresh input and clears resume/session route parameters',()=>{
 calls.length=0;
 Home().props.open('질문하기');
 assert.deepEqual(calls,[{pathname:'/(tabs)/question',params:{fresh:'1',session:'',resume:'',origin:'question'}}]);
});
test('Home level test opens the student entry without retaining an old result route',()=>{
  calls.length=0;
  Home().props.open('레벨테스트');
  assert.deepEqual(calls,[{pathname:'/(tabs)/level-test',params:{round:'',from:'home'}}]);
});
