"""Explicit two-variable problem contracts; no unconstrained text or diagram inference."""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
from string import Formatter
import json,re
from .core_m1 import CoreM1Problem
from .linear_system import LinearSystem,_row,solve_system_rows,system_row_key,check_system_step,system_has_reasoning
from .step_verifier import expression_value,normalize_math_text
DATA=Path(__file__).with_name('m2_systems_templates.json')
@lru_cache(maxsize=1)
def definitions():return json.loads(DATA.read_text(encoding='utf-8'))
SUPPORTED=frozenset(r['code'] for r in definitions())
def clean(text):return ''.join(normalize_math_text(text).split()).rstrip('.。')
@lru_cache(maxsize=1)
def grammars():
 out=[]
 for row in definitions():
  for template in row['texts']:
   regex='';seen=set()
   for literal,field,_,_ in Formatter().parse(clean(template)):
    regex+=re.escape(literal)
    if field:
     regex+=(rf'(?P={field})' if field in seen else rf'(?P<{field}>[+-]?[0-9]{{1,5}}(?:\.[0-9]{{1,3}})?(?:/[1-9][0-9]{{0,4}})?)');seen.add(field)
   out.append((row['code'],template,re.compile(regex)))
 return out

def parameters(text,code=None):
 if not isinstance(text,str) or len(text)>6000:return None
 for c,t,regex in grammars():
  if code and code!=c:continue
  if m:=regex.fullmatch(clean(text)):
   raw=m.groupdict();values={k:F(v) for k,v in raw.items()}
   if any(abs(v)>99999 for v in values.values()):return None
   return c,t,values,raw
 return None

def integral(n,low=0,high=99999):
 if n.denominator!=1 or not low<=n<=high:raise ValueError('Integer domain')
 return int(n)

def pair_text(pair,variables='xy'):return f'{variables[0]}={pair[0]}, {variables[1]}={pair[1]}'
def pair_answer(text,variables):
 text=clean(text)
 if text.startswith('(') and text.endswith(')'):
  parts=text[1:-1].split(',')
  if len(parts)==2:return tuple(expression_value(p,'')[1] for p in parts)
 parts=re.split('[,;]',text)
 if len(parts)!=2:return None
 values={}
 for p in parts:
  m=re.fullmatch('(['+variables+'])=(.+)',p)
  if not m:return None
  values[m[1]]=expression_value(m[2],'')[1]
 return tuple(values[v] for v in variables) if set(values)==set(variables) else None

@dataclass(frozen=True)
class SystemTask(CoreM1Problem):
 source_text:str
 type_code:str
 values:tuple
 kind:str
 answer:object
 proof:tuple
 model:object=None
 variables:str='xy'
 @property
 def key(self):return (self.type_code,self.values)
 @property
 def instruction(self):return '문제에서 정한 문자를 사용해 조건을 식으로 적고, 풀이 근거와 답을 줄을 나누어 적어 주세요.'
 @property
 def answer_text(self):
  if self.kind=='pair':return pair_text(self.answer,self.variables)
  if self.kind=='pairs':return ', '.join(f'({x},{y})' for x,y in self.answer) or '없음'
  if self.kind=='boolean':return '해이다' if self.answer else '해가 아니다'
  return str(self.answer)
 @property
 def example_solution(self):return [*self.proof,self.answer_text] if self.kind!='setup' else list(self.proof)
 @property
 def explanation(self):return ' → '.join(self.example_solution)
 def help(self,verification,action):return self.explanation if action=='answer' else '다음 조건부터 식으로 옮겨 보세요: '+self.proof[0]
 def matches(self,text):
  try:
   work=clean(re.sub(r'^(?:답|정답)[:：]','',text))
   if self.kind=='pair':return pair_answer(work,self.variables)==self.answer
   if self.kind=='pairs':
    parts=re.findall(r'\(([^,()]+),([^,()]+)\)',work)
    if re.sub(r'\([^()]+\)','',work).strip(',;{} '):return False
    pairs=[(F(x),F(y)) for x,y in parts]
    return len(pairs)==len(set(pairs)) and set(pairs)==set(self.answer)
   if self.kind=='boolean':return work in ({'해이다','참','예'} if self.answer else {'해가아니다','거짓','아니요'})
   if self.kind=='number':return expression_value(work.removeprefix(self.variables[0]+'='),'')[1]==self.answer
   if self.kind=='equation':return system_row_key(_row(work))==system_row_key(_row(self.answer))
   if self.kind=='selection':return work in {'2','②','(2)'}
   if self.kind=='special':return work in ({'해가없다','해없음','해가없음'} if self.answer=='해가 없다' else {'해가무수히많다','무수히많다','해가무수히많음'})
  except (ValueError,ArithmeticError):return False
  return False
 def check_step(self,text,resolved,*,require_reasoning=False):
  work=clean(text)
  if self.kind=='setup':
   try:
    key=system_row_key(_row(work));keys=set(map(lambda p:system_row_key(_row(p)),self.proof))
    if key in keys:
     resolved.add(('setup_row',key));return True,all(('setup_row',k) in resolved for k in keys),'system_setup','조건에 맞는 식이에요.'
   except (ValueError,ArithmeticError):pass
   return False,False,'system_setup_changed','각 조건에 맞는 식인지 확인해 주세요.'
  if self.matches(text):
   done=not require_reasoning or 'system_evidence' in resolved
   return True,done,'system_answer' if done else 'system_reason_needed','답이 맞아요.' if done else '조건을 식으로 나타내거나 계산 근거를 함께 적어 주세요.'
  if self.kind=='pair':
   match=re.fullmatch('(['+self.variables+'])=(.+)',work)
   if match:
    try:
     value=expression_value(match[2],'')[1];index=self.variables.index(match[1])
     if value==self.answer[index]:
      resolved.add(('answer_value',match[1]))
      done=all(('answer_value',v) in resolved for v in self.variables) and (not require_reasoning or 'system_evidence' in resolved)
      return True,done,'system_answer_value','문자 값을 확인했어요. 남은 값과 풀이 근거도 확인해 주세요.'
    except (ValueError,ArithmeticError):pass
  if self.variables in {'a','ab'} and re.search('[ab]',work):
   try:
    translated=work.replace('a','x').replace('b','y')
    if self.kind=='number':rows=((F(1),F(0),F(self.answer)),(F(0),F(1),F(0)));answers=(F(self.answer),F(0))
    else:rows=((F(1),F(0),self.answer[0]),(F(0),F(1),self.answer[1]));answers=self.answer
    auxiliary=LinearSystem('',self.type_code,('x='+str(answers[0]),'y='+str(answers[1])),rows,answers)
    good,_,reason,message=check_system_step(auxiliary,translated,resolved)
    row=_row(translated)
    if good and any(row[:2]) and not re.fullmatch('[xy]=[+-]?[0-9]+(?:/[0-9]+)?',translated):resolved.add('system_evidence')
    if good:return True,False,reason,message
   except (ValueError,ArithmeticError):pass
  if work in {clean(s) for s in self.proof}:
   resolved.add('system_evidence');return True,False,'system_evidence','원래 조건과 계산이 맞아요.'
  if self.model is not None:
   try:
    good,done,reason,message=check_system_step(self.model,text,resolved)
    row=_row(work) if work.count('=')==1 else None
    calculated=row is not None and any(row[:2]) and not re.fullmatch('[xy]=[+-]?[0-9]+(?:/[0-9]+)?',work)
    if good and (system_has_reasoning(self.model,resolved) or calculated):resolved.add('system_evidence')
    # Original x,y values are intermediate when the question asks for a or a,b.
    return good,False,reason,message
   except (ValueError,ArithmeticError):pass
  return False,False,'system_condition_changed','표시된 줄의 계수, 부호와 원래 조건을 다시 확인해 주세요.'

def solve(code,v):
 a,b,c,d,e,f=(v.get(k,F(1)) for k in 'ABCDEF');k=int(code[-3:]);kind='pair';variables='xy';proof=[];model=None;equations=None
 def system(first,second):
  rows=(_row(first),_row(second));answer=solve_system_rows(rows)
  if answer is None:raise ValueError('Expected a unique solution')
  return LinearSystem('',code,(first,second),rows,answer)
 def both(first,second):return system(first,second)
 if k==1:kind='selection';answer=2;proof=['②의문자차수는1이다']
 elif k==2:kind='equation';answer=f'({a})x+({b})y={c}';proof=[f'총금액=({a})x+({b})y'];integral(a,1);integral(b,1);integral(c,1)
 elif k==3:kind='boolean';answer=a*d+b*e==c;proof=[f'({a})*({d})+({b})*({e})={a*d+b*e}']
 elif k==4:
  n=integral(a,2,20);kind='pairs';answer=tuple((F(x),F(n-x)) for x in range(1,n));proof=[f'x+y={a}','x>=1,y>=1']
 elif k==5:
  if not c:raise ValueError('Nonunique parameter')
  kind='number';variables='a';answer=(b-a*d)/c;proof=[f'a*({c})+({a})*({d})={b}']
 elif k==7:
  for value in (a,b,c,d):integral(value,1)
  if b==c:raise ValueError('Equal prices')
  model=both(f'x+y={a}',f'({b})x+({c})y={d}');kind='setup';answer='';proof=list(model.equations)
  for value in model.answers:integral(value,1)
 elif k==8:kind='boolean';answer=c+d==a and c-d==b;proof=[f'{c}+({d})={c+d}',f'{c}-({d})={c-d}']
 elif k in {9,20,24,26,30}:model=both(f'x+y={a}',f'x-y={b}')
 elif k==10:
  if not c:raise ValueError('Nonunique parameter')
  kind='number';variables='a';answer=(a-c+b)/c;proof=[f'y={c-b}',f'a*({c})+({c-b})={a}']
 elif k==11:model=both(f'y=({a})x+({b})',f'x+y={c}')
 elif k in {12,17}:model=both(f'({a})x+({b})y={c}',f'x-y={d}')
 elif k==13:
  if a==d:raise ValueError('No x coefficient')
  kind='equation';answer=f'({a-d})x={c-e}';proof=[f'({a})x+({b})y={c}',f'({d})x+({b})y={e}']
 elif k==15:
  if not a:raise ValueError('Zero coefficient')
  model=both(f'{a}*(x+y)={b}',f'x-y={c}')
 elif k==16:
  if min(a,b)<=0:raise ValueError('Positive denominators')
  model=both(f'x/({a})+y/({b})={c}',f'x-y={d}')
 elif k==18:
  if not b:raise ValueError('Zero denominator')
  model=both(f'({a/b})x+({c})y={d}',f'x-y={e}')
 elif k==19:
  if min(a,b)<=0:raise ValueError('Positive ratio')
  model=both(f'({b})x=({a})y',f'x+y={c}')
 elif k==21:
  u,w=(a+b)/2,(a-b)/2
  if not u or not w:raise ValueError('Reciprocal zero')
  answer=(1/u,1/w);proof=['u=1/x,v=1/y',f'u+v={a}',f'u-v={b}',f'u={u},v={w}']
 elif k==23:
  if not c or not d:raise ValueError('Nonunique parameter')
  variables='ab';answer=((a-d)/c,(b-c)/d);proof=[f'a*({c})+({d})={a}',f'({c})+b*({d})={b}']
 elif k==25:model=both(f'y=({a})x',f'x+y={b}')
 elif k==27:
  if not e or not d or not c or not f:raise ValueError('Nonunique mistaken read')
  alpha,beta=(a-f)/e,(b-c)/d
  if (a-d)/c==alpha or (b-e)/f==beta:raise ValueError('Not actually a misread')
  model=both(f'({alpha})x+y={a}',f'x+({beta})y={b}');proof=[f'a*({e})+({f})={a}',f'({c})+b*({d})={b}',f'a={alpha},b={beta}']
 elif k in {28,29}:
  if not a or not b or d/a!=e/b:raise ValueError('Not dependent rows')
  scale=d/a;delta=f-scale*c
  if k==28 and not delta or k==29 and delta:raise ValueError('Wrong solution classification')
  kind='special';answer='해가 없다' if delta else '해가 무수히 많다';proof=[f'({a})x+({b})y={c}',f'0={delta}']
 elif k==31:model=both(f'x+y={a}',f'9x-9y={b}')
 elif k==32:
  for value in v.values():integral(value,1)
  if a==b:raise ValueError('Nonunique prices')
  model=both(f'x+y={c}',f'({a})x+({b})y={d}')
 elif k==33:model=both(f'x+y={a}',f'2x+4y={b}');integral(a,1);integral(b,1)
 elif k==34:
  integral(b,1)
  if c<=1:raise ValueError('Older ratio')
  model=both(f'x+y={a}',f'x+({b})=({c})*(y+({b}))')
 elif k==35:
  integral(a,1);integral(b,1);model=both(f'({a})x+({b})y={c}',f'x-y={d}')
 elif k==36:
  for value in (a,b,c):integral(value,1)
  model=both(f'x+y={a}',f'({b})x-({c})y={d}')
 elif k==37:
  integral(a,1)
  if not 0<b<100 or not 0<c<100:raise ValueError('Invalid percent')
  model=both(f'x+y={a}',f'({100+b})x+({100-c})y={100*d}')
 elif k==38:
  if min(a,b,c,d)<=0 or a==b:raise ValueError('Invalid journey')
  model=both(f'x+y={c}',f'({a})x+({b})y={d}')
 elif k==39:
  if min(a,b,c)<=0:raise ValueError('Invalid return trip')
  model=both(f'({a})x=({b})y',f'x+y={c}')
 elif k in {40,41,42,43}:
  if min(a,b,c)<=0:raise ValueError('Positive speed/time')
  total,difference=({40:(a/b,c),41:(c,a/b),42:(a/b,a/c),43:(c/a,c/b)}[k])
  model=both(f'x+y={total}',f'x-y={difference}')
 elif k==44:
  if min(a,b,c,d)<=0:raise ValueError('Invalid train')
  model=both(f'x-({b})y={-a}',f'x-({d})y={-c}')
 elif k==45:
  if not 0<a<b<100 or min(c,d)<=0:raise ValueError('Invalid brine')
  model=both(f'x+y={c}',f'({a})x+({b})y={100*d}')
 elif k==46:
  if min(a,b,c,d)<=0 or c>=100:raise ValueError('Invalid concentration')
  model=both(f'({a})x+({b})y={(a+b)*c}',f'x-y={d}')
 elif k==47:
  if min(a,b)<=0:raise ValueError('Invalid rectangle')
  model=both(f'x+y={a/2}',f'x-y={b}')
 elif k==48:
  if min(a,b,c,d)<=0 or b==c:raise ValueError('Invalid markup')
  model=both(f'x+y={a}',f'({100+b})x+({100+c})y={100*d}')
 elif k==49:
  if min(a,b,c,d)<=0:raise ValueError('Positive work times')
  m=both(f'({a})x+({b})y=1',f'({c})x+({d})y=1');u,w=m.answers
  if min(u,w)<=0:raise ValueError('Positive work rates')
  answer=(1/u,1/w);proof=['u=1/x,v=1/y',f'({a})u+({b})v=1',f'({c})u+({d})v=1',f'u={u},v={w}']
 elif k==50:
  if min(a,b,c)<=0:raise ValueError('Positive ratio')
  model=both(f'({b})x=({a})y',f'x+y={c}')
 elif k==51:
  if not 0<a<c<b<100 or d<=0:raise ValueError('Intermediate alloy concentration')
  model=both(f'x+y={d}',f'({a})x+({b})y={c*d}')
 elif k==53:model=both(f'({a})x+({b})y={c}',f'({d})x-({b})y={e}')
 else:raise ValueError('Unknown system type')
 if model and kind!='setup':
  answer=model.answers
  if k==9 and (answer[0] not in {1,2,3,4}):raise ValueError('Answer outside table')
  if k==24:
   x,y=answer
   if not x:raise ValueError('Nonunique parameter')
   kind='number';variables='a';answer=(c-y)/x;proof+=[*model.equations,pair_text(model.answers),f'a*({x})+({y})={c}']
  elif k==26:
   x,y=answer
   if not x or not y:raise ValueError('Nonunique parameters')
   variables='ab';answer=((c-y)/x,(d-x)/y);proof+=[*model.equations,pair_text(model.answers),f'a*({x})+({y})={c}',f'({x})+b*({y})={d}']
  else:
   proof+=list(model.equations)
   (aa,bb,cc),(dd,ee,ff)=model.rows
   proof.append(f'({aa*ee-dd*bb})x={cc*ee-ff*bb}')
  if k in {30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,50,51}:
   if min(model.answers)<=0:raise ValueError('Physical answer not positive')
  if k in {31,32,33,34,36,37,48,50}:
   for value in model.answers:integral(value,1)
  if k==31:
   for value in model.answers:integral(value,1,9)
  if k==35 and max(model.answers)>100:raise ValueError('Score outside range')
  if k==37:
   for value in ((1+b/100)*model.answers[0],(1-c/100)*model.answers[1]):integral(value,1)
  if k==46 and max(model.answers)>=100:raise ValueError('Concentration outside range')
 return SystemTask('',code,tuple(sorted(v.items())),kind,answer,tuple(proof),model,variables)

def read_system_extension(text):
 try:
  match=parameters(text)
  if not match:return None
  code,template,values,raw=match
  if code in {'8104028','8104029'} and values['A'] and values['B'] and values['D']/values['A']==values['E']/values['B']:
   code='8104029' if values['F']==values['D']/values['A']*values['C'] else '8104028'
  from dataclasses import replace
  return replace(solve(code,values),source_text=text)
 except (ValueError,ArithmeticError,TypeError):return None

def matches_system_authored(problem,answer):
 if not isinstance(problem,SystemTask):return False
 if not isinstance(answer,(tuple,list)):answer=[answer]
 resolved=set();done=False
 try:
  for step in answer:
   good,done,*_=problem.check_step(step,resolved,require_reasoning=True)
   if not good:return False
  return done
 except (ValueError,ArithmeticError):return False

LEGACY=frozenset({'8104016', '8104053', '8104017', '8104011', '8104012', '8104019', '8104032', '8104018', '8104007', '8104020', '8104033', '8104029', '8104015'})
EXTENSION_TYPES={r["code"]:((2,1,"04"),r["name"],"두 조건을 식으로 나타내고 공통 해를 확인해 주세요.") for r in definitions() if r["code"] not in LEGACY}
