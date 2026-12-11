"""Approved linear-function tasks and exact existing drawing contracts."""
from dataclasses import dataclass,replace
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
from string import Formatter
import json,re
from math import floor
from .m2_systems import SystemTask,integral,pair_text,clean
from .linear_system import LinearSystem,_row,solve_system_rows,system_row_key
from .step_verifier import expression_value
from .graph_drawing import StraightLineDrawing,AxisParallelDrawing
DATA=Path(__file__).with_name('m2_functions_templates.json')
@lru_cache(maxsize=1)
def definitions():return json.loads(DATA.read_text(encoding='utf-8'))
SUPPORTED=frozenset(r['code'] for r in definitions())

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


DRAWING_CODES=frozenset({'8105013','8105017','8105032','8105033','8105034','8105064','8105070','8105071','8105072'})
def line(m,b):return f'y=({m})x+({b})'
def sign(n):return (n>0)-(n<0)
def quadrant(x,y):return 1 if x>0 and y>0 else 2 if x<0<y else 3 if x<0 and y<0 else 4 if x>0>y else 0

def tuple_numbers(text):
 return tuple(expression_value(p,'')[1] for p in text.strip('()').split(','))

class FunctionLineDrawing(StraightLineDrawing):
 @property
 def instruction(self):return '기울기와 절편을 확인하고 서로 다른 두 점으로 직선을 그려 주세요.'
class FunctionAxisDrawing(AxisParallelDrawing):
 @property
 def instruction(self):return '일정한 좌표값을 식으로 적고, 서로 다른 두 점으로 직선을 그려 주세요.'

@dataclass(frozen=True)
class FunctionTask(SystemTask):
 @property
 def instruction(self):return '주어진 식과 좌표를 확인하고, 계산 근거와 답을 줄을 나누어 적어 주세요.'
 @property
 def answer_text(self):
  if self.kind=='vector':return ', '.join(map(str,self.answer))
  if self.kind=='signs':return ', '.join('양수' if n>0 else '음수' if n<0 else '0' for n in self.answer)
  if self.kind=='quadrants':return ', '.join(map(str,self.answer))
  if self.kind=='interval':return f'{self.answer[0]}<=m<={self.answer[1]}'
  if self.kind=='boolean':return '참' if self.answer else '거짓'
  return super().answer_text
 def matches(self,text):
  try:
   work=clean(text).replace('!=','≠')
   if self.kind in {'condition','shape'}:return work==clean(self.answer).replace('!=','≠')
   if self.kind=='choice':return work in {str(self.answer),chr(ord('①')+int(self.answer)-1)}
   if self.kind=='vector':
    if '=' in work or ':' in work:
     labels=('x절편','y절편') if self.type_code=='8105020' else ('기울기','x절편','y절편')
     parts=work.split(',');values={}
     for part in parts:
      match=re.fullmatch('(기울기|x절편|y절편)[:=](.+)',part)
      if not match or match[1] in values:return False
      values[match[1]]=expression_value(match[2],'')[1]
     return set(values)==set(labels) and tuple(values[label] for label in labels)==self.answer
    return tuple_numbers(work)==self.answer
   if self.kind=='signs':
    work=work.replace('양수','+').replace('음수','-')
    parts=work.split(',')
    if all(p in {'+','-','0'} for p in parts):return tuple({'+':1,'-':-1,'0':0}[p] for p in parts)==self.answer
    parts=work.split(',');relations={}
    for part in parts:
     match=re.fullmatch('([abc])(>|<|=)0',part)
     if not match or match[1] in relations:return False
     relations[match[1]]={'>':1,'<':-1,'=':0}[match[2]]
    labels='ab' if len(self.answer)==2 else 'abc'
    return set(relations)==set(labels) and tuple(relations[k] for k in labels)==self.answer
   if self.kind=='quadrants':
    work=work.replace('제','').replace('사분면','');parts=tuple_numbers(work)
    return len(set(parts))==len(parts) and set(parts)==set(self.answer)
   if self.kind=='interval':
    m=re.fullmatch('(.+?)(<=|>=)m(<=|>=)(.+)',work)
    if not m:return False
    lower,upper=expression_value(m[1],'')[1],expression_value(m[4],'')[1]
    if m[2]==m[3]=='<=':return (lower,upper)==self.answer
    return m[2]==m[3]=='>=' and (upper,lower)==self.answer
   if self.kind=='number':
    units={'8105053':'도','8105054':'cm','8105055':'L','8105056':'km','8105057':'cm','8105059':'원','8105074':'cm²'}
    if match:=re.match(r'^f\(([^()]+)\)=',work):
     if self.type_code not in {'8105003','8105010'} or expression_value(match[1],'')[1]!=dict(self.values)['C']:return False
     work='y='+work[match.end():]
    work=work.removesuffix(units.get(self.type_code,'___'))
    return super().matches(work)
   return super().matches(work)
  except (ValueError,ArithmeticError,KeyError):return False
 def check_step(self,text,resolved,*,require_reasoning=False):
  work=clean(text)
  if work in {clean(p) for p in self.proof} and work!=clean(self.answer_text):
   resolved.add('system_evidence');done=False
   if self.kind=='vector':
    labels=('x절편','y절편') if self.type_code=='8105020' else ('기울기','x절편','y절편')
    match=re.fullmatch('(기울기|x절편|y절편|m|x|y)=(.+)',work)
    if match:
     label={'m':'기울기','x':'x절편','y':'y절편'}.get(match[1],match[1])
     try:
      if label in labels and expression_value(match[2],'')[1]==self.answer[labels.index(label)]:resolved.add(('function_component',label))
     except (ValueError,ArithmeticError):pass
    done=all(('function_component',label) in resolved for label in labels)
   return True,done,'function_evidence','조건과 계산을 확인했어요. 답까지 정리해 주세요.'
  if self.kind=='vector':
   labels=('x절편','y절편') if self.type_code=='8105020' else ('기울기','x절편','y절편')
   match=re.fullmatch('(기울기|x절편|y절편|m|x|y)=(.+)',work)
   if match:
    label={'m':'기울기','x':'x절편','y':'y절편'}.get(match[1],match[1])
    try:
     value=expression_value(match[2],'')[1]
     if label in labels and value==self.answer[labels.index(label)]:
      resolved.add(('function_component',label))
      if re.search('[+*/-]',match[2].lstrip('+-')):resolved.add('system_evidence')
      done=all(('function_component',k) in resolved for k in labels) and (not require_reasoning or 'system_evidence' in resolved)
      return True,done,'function_component','해당 값을 확인했어요. 나머지 값도 구해 주세요.'
    except (ValueError,ArithmeticError):pass
   if work.count('=')==1 and not re.search('[가-힣]',work):
    try:
     v=dict(self.values);reference=line(v['A'],v['B']) if self.type_code=='8105020' else f'({v["A"]})x+({v["B"]})y+({v["C"]})=0'
     if system_row_key(_row(work))==system_row_key(_row(reference)):
      resolved.add('system_evidence');return True,False,'function_rewrite','동치인 함수식으로 정리했어요. 각 값을 구해 주세요.'
    except (ValueError,ArithmeticError):pass
   if work.count('=')==1 and re.search('[xy]',work) and not re.search('[가-힣]',work):
    variable='x' if 'x' in work else 'y';label=variable+'절편'
    try:
     left,right=work.split('=');aa,bb=expression_value(left,variable);cc,dd=expression_value(right,variable)
     if aa!=cc and (dd-bb)/(aa-cc)==self.answer[labels.index(label)]:
      resolved.add('system_evidence');return True,False,'function_intercept_work','절편을 구하는 계산이 맞아요. 값을 정리해 주세요.'
    except (ValueError,ArithmeticError):pass
  if self.kind=='signs':
   match=re.fullmatch('([abc])([<>=])0',work);labels='ab' if len(self.answer)==2 else 'abc'
   if match and match[1] in labels and {'>':1,'<':-1,'=':0}[match[2]]==self.answer[labels.index(match[1])]:
    resolved.add(('function_component',match[1]));done=all(('function_component',k) in resolved for k in labels) and (not require_reasoning or 'system_evidence' in resolved)
    return True,done,'function_sign','부호가 맞아요. 나머지 계수의 부호도 확인해 주세요.'
  if self.kind=='number' and '=' not in work and not re.fullmatch('[+-]?[0-9]+(?:/[0-9]+|[.][0-9]+)?',work) and self.matches(work):
   resolved.add('system_evidence');return True,False,'function_numeric_work','계산이 맞아요. 값을 정리해 주세요.'
  if self.kind=='number' and work.count('=')==1:
   try:
    left,right=work.split('=');aa,bb=expression_value(left,self.variables);cc,dd=expression_value(right,self.variables)
    if aa!=cc and (dd-bb)/(aa-cc)==self.answer and not re.fullmatch(self.variables+'=[+-]?[0-9]+(?:/[0-9]+)?',work):
     resolved.add('system_evidence');return True,False,'function_calculation','동치인 계산을 확인했어요. 값을 정리해 주세요.'
   except (ValueError,ArithmeticError):pass
  if self.kind=='equation' and not self.matches(work):
   try:
    a,b,c=_row(self.answer)
    m=re.fullmatch('(m|a|b|기울기|y절편)=(.+)',work)
    if m and b:
     value=expression_value(m[2],'')[1];expected=-a/b if m[1] in {'m','a','기울기'} else c/b
     if value==expected:
      resolved.add('system_evidence');return True,False,'function_parameter','직선의 계수를 확인했어요. 식까지 적어 주세요.'
   except (ValueError,ArithmeticError):pass
  return super().check_step(text,resolved,require_reasoning=require_reasoning)

def solve(code,v):
 a,b,c,d,e,f=(v.get(k,F(1)) for k in 'ABCDEF');k=int(code[-3:]);kind='number';variables='xy';proof=[];model=None
 def nonzero(*values):
  if any(not n for n in values):raise ValueError('Nonzero coefficient required')
 def slope(x1,y1,x2,y2):
  nonzero(x2-x1);m=(y2-y1)/(x2-x1);nonzero(m);return m
 def intersect(a,b,c,d):
  nonzero(a-c);x=(d-b)/(a-c);y=a*x+b
  return x,y
 def formula(m,b):
  nonzero(m);return line(m,b)
 if k in {1,8}:nonzero(a);kind='choice';answer=1;proof=['각x에대응하는y는하나이다'] if k==1 else [f'x의계수={a}','x의차수=1']
 elif k in {3,10,15,53,54,56}:nonzero(a);answer=a*c+b;proof=[f'y=({a})*({c})+({b})']
 elif k==4:nonzero(a);variables='x';answer=(c-b)/a;proof=[f'({a})x+({b})={c}']
 elif k in {5,11}:nonzero(b);variables='a';answer=(c-a)/b;proof=[f'a*({b})+({a})={c}']
 elif k==6:nonzero(a-c);variables='t';answer=(d-b)/(a-c);proof=[f'({a})t+({b})=({c})t+({d})']
 elif k in {9,84}:kind='condition';answer=f'a≠{a}';proof=[f'a-({a})≠0']
 elif k==13:nonzero(a);return FunctionLineDrawing('',code,a,F(0))
 elif k==14:nonzero(a);kind='boolean';answer=a*c+b==d;proof=[f'({a})*({c})+({b})={a*c+b}']
 elif k==17:nonzero(a);return FunctionLineDrawing('',code,a,b+c)
 elif k==18:kind='equation';answer=formula(a,b+d-a*c);proof=[f'새y절편={b+d-a*c}']
 elif k==19:nonzero(a);answer=a*d+b+c;proof=[f'새y절편={b+c}',f'y=({a})*({d})+({b+c})']
 elif k==20:nonzero(a);kind='vector';answer=(-b/a,b);proof=[f'0=({a})x+({b})',f'y={b}']
 elif k==22:nonzero(a,b);variables='a';answer=-a/b;proof=[f'0=a*({b})+({a})']
 elif k==24:nonzero(a);answer=a;proof=[f'x가1증가할때y의증가량={a}']
 elif k in {25,34,47,48}:
  m=slope(a,b,c,d);intercept=b-m*a
  if k==34:return FunctionLineDrawing('',code,m,intercept)
  if k==25:answer=m;proof=[f'm=({d}-({b}))/({c}-({a}))']
  else:kind='equation';answer=formula(m,intercept);proof=[f'm=({d}-({b}))/({c}-({a}))',f'b={intercept}']
 elif k==26:nonzero(b,c-a);variables='k';answer=a+(c-a)/b*d;proof=[f'm=({c}-({a}))/({b})',f'k=({(c-a)/b})*({d})+({a})']
 elif k==27:
  if b<=0 or not a<c<d:raise ValueError('Positive bounded slope')
  kind='interval';answer=((c-a)/b,(d-a)/b);proof=[f'{c}<=m*({b})+({a})<={d}']
 elif k==28:
  if not 0<a<b or not 0<c<d:raise ValueError('Positive rectangle')
  kind='interval';answer=(c/b,d/a);proof=[f'최소기울기={c}/{b}',f'최대기울기={d}/{a}']
 elif k==29:
  nonzero(a)
  if c==b:raise ValueError('Coincident not distinct')
  kind='choice';answer=1;proof=[f'평행한직선의기울기={a}']
 elif k==30:
  nonzero(a)
  if b==d:raise ValueError('Coincident not distinct')
  variables='a';answer=a+c;proof=[f'a-({c})={a}']
 elif k in {31,89}:nonzero(a);kind='pair';variables='ab';answer=(a,b);proof=[f'기울기={a}',f'y절편={b}']
 elif k==32:nonzero(a);return FunctionLineDrawing('',code,a,b,True)
 elif k in {33,50,51}:
  nonzero(a,b);m=-b/a
  if k==33:return FunctionLineDrawing('',code,m,b)
  kind='equation';answer=formula(m,b);proof=[f'm=({b})/(-({a}))',f'b={b}']
 elif k==35:nonzero(a,b);answer=abs(b*b/(2*a));proof=[f'x절편={-b/a}',f'y절편={b}',f'넓이=abs(({b})*({-b/a}))/2']
 elif k==36:nonzero(a,b,c,a-c);answer=abs(b*(-b/a+b/c)/2);proof=[f'첫x절편={-b/a}',f'둘째x절편={-b/c}',f'높이=abs({b})']
 elif k==37:
  if not 0<=c<d or min(a*c+b,a*d+b)<=0 or not a:raise ValueError('Positive trapezoid')
  answer=(d-c)*(a*(c+d)+2*b)/2;proof=[f'왼쪽길이={a*c+b}',f'오른쪽길이={a*d+b}',f'두세로변사이거리={d-c}']
 elif k==38:nonzero(b-a,a);kind='signs';answer=(sign(b-a),sign(a));proof=[f'기울기={b-a}',f'y절편={a}']
 elif k in {39,68}:
  if k==39:m,intercept=a,b
  else:nonzero(a,b);m,intercept=-a/b,-c/b
  if m>0 and intercept>0:answer=1 if k==39 else 2
  elif m<0 and intercept<0:answer=2 if k==39 else 1
  else:raise ValueError('No correct offered choice')
  kind='choice';proof=[f'기울기={m}',f'y절편={intercept}']
 elif k==40:
  nonzero(a);kind='quadrants'
  answer=tuple(sorted(({1,3}|({2} if b>0 else {4} if b<0 else set())) if a>0 else ({2,4}|({1} if b>0 else {3} if b<0 else set()))))
  proof=[f'기울기={a}',f'y절편={b}']
 elif k==41:kind='condition';answer=f'a<{a}';proof=[f'a-({a})<0']
 elif k==43:kind='equation';answer=formula(a,b);proof=[f'm={a}',f'b={b}']
 elif k==44:
  if b==c:raise ValueError('Not distinct')
  kind='equation';answer=formula(a,c);proof=[f'm={a}',f'b={c}']
 elif k==45:kind='equation';answer=formula(a,c-a*b);proof=[f'm={a}',f'({c})=({a})*({b})+b',f'b={c-a*b}']
 elif k==46:
  if b==d-a*c:raise ValueError('Not distinct')
  kind='equation';answer=formula(a,d-a*c);proof=[f'm={a}',f'({d})=({a})*({c})+b',f'b={d-a*c}']
 elif k==49:
  if min(a,b)<=0:raise ValueError('First quadrant')
  answer=F(floor(a)+1);proof=[f'x절편>{a}','x절편은자연수이다',f'가능한y절편={b*answer/(answer-a)}']
 elif k==55:
  if min(a,b)>0 and c>=0 and a-b*c>=0:answer=a-b*c;proof=[f'y={a}-({b})*({c})']
  else:raise ValueError('Negative quantity')
 elif k==57:
  if a<=0 or b<=0:raise ValueError('Positive lengths')
  answer=4*b+2*a;proof=[f'세로={a+b}',f'둘레=2*({b}+({a+b}))']
 elif k==58:
  if b<=0 or not 0<=d<=b:raise ValueError('Interpolation domain')
  nonzero(c-a);answer=a+(c-a)/b*d;proof=[f'기울기=({c}-({a}))/({b})',f'y=({(c-a)/b})*({d})+({a})']
 elif k==59:
  for n in (a,b):integral(n,1)
  integral(c,0);answer=a+b*c;proof=[f'요금={a}+({b})*({c})']
 elif k in {61,62,64,65,69}:
  nonzero(a,b);m,intercept=-a/b,-c/b
  if k==61:kind='equation';answer=formula(m,intercept);proof=[f'({b})y=({-a})x+({-c})']
  elif k==62:nonzero(c);kind='vector';answer=(m,-c/a,intercept);proof=[line(m,intercept),f'x절편={-c/a}']
  elif k==64:return FunctionLineDrawing('',code,m,intercept)
  elif k==65:answer=-(a*d+c)/b;proof=[f'({a})*({d})+({b})y+({c})=0']
  else:kind='shape';answer='증가' if m>0 else '감소';proof=[f'기울기={m}']
 elif k==63:nonzero(a,b);kind='boolean';answer=a*d+b*e+c==0;proof=[f'({a})*({d})+({b})*({e})+({c})={a*d+b*e+c}']
 elif k==66:nonzero(d);variables='a';answer=-(a*c+b)/d;proof=[f'({a})*({c})+a*({d})+({b})=0']
 elif k==67:nonzero(a,b,c);kind='signs';answer=(sign(c/a),sign(c/b),sign(-c));proof=[f'a={c/a}',f'b={c/b}',f'c={-c}']
 elif k==70:nonzero(a);return FunctionAxisDrawing('',code,'x',b/a)
 elif k in {71,72}:return FunctionAxisDrawing('',code,'x' if k==71 else 'y',a)
 elif k==73:kind='equation';answer=f'x={a}';proof=['y축과평행하므로x좌표는일정하다']
 elif k==74:
  if not a<b or not c<d:raise ValueError('Ordered rectangle bounds')
  answer=(b-a)*(d-c);proof=[f'가로={b-a}',f'세로={d-c}']
 elif k==76:nonzero(a-c);kind='boolean';answer=a*e+b==f and c*e+d==f;proof=[f'첫식의y={a*e+b}',f'둘째식의y={c*e+d}']
 elif k in {77,79,80,81,83,85,90}:
  x,y=intersect(a,b,c,d);model=LinearSystem('',code,(line(a,b),line(c,d)),((-a,F(1),b),(-c,F(1),d)),(x,y));proof=[*model.equations,f'({a-c})x={d-b}',f'x={x}',f'y={y}']
  if k in {77,80}:
   if k==80 and (e in {a,c} or e*x+f!=y):raise ValueError('Three distinct concurrent lines required')
   kind='pair';answer=(x,y)
  elif k in {79,83}:
   if e in {a,c}:raise ValueError('Require a distinct third line')
   if k==79:kind='equation';answer=formula(e,y-e*x)
   else:variables='a';answer=y-e*x
   proof.append(f'구할상수={y-e*x}')
  elif k==81:nonzero(a,c,b/a-d/c,y);answer=abs((-b/a+d/c)*y/2);proof+=[f'첫x절편={-b/a}',f'둘째x절편={-d/c}']
  elif k==85:
   nonzero(x,y);kind='choice';answer=quadrant(x,y)
  else:
   if x<0:raise ValueError('Negative meeting time')
   variables='x';answer=x
 elif k==78:
  nonzero(d)
  if b*d+c!=e:raise ValueError('Claimed intersection off line')
  variables='a';answer=(e-a)/d;proof=[f'({e})=a*({d})+({a})']
 elif k==82:
  if min(a,b)<=0:raise ValueError('Positive triangle intercepts')
  kind='equation';answer=formula(b/a,F(0));proof=[f'중점=({a/2},{b/2})',f'm=({b/2})/({a/2})']
 elif k in {86,87}:
  nonzero(a)
  if b==c:raise ValueError('Distinct intercepts for no solution')
  if k==86:kind='special';answer='해가 없다';proof=[f'두기울기={a}',f'{b}≠{c}']
  else:variables='a';answer=a;proof=[f'기울기가같아야하므로a={a}']
 elif k==88:nonzero(a);kind='special';answer='해가 무수히 많다';proof=[f'두기울기={a}',f'두y절편={b}']
 else:raise ValueError('Unsupported function code')
 # Contexts with explicitly physical quantities stay feasible.
 if k in {54,56} and (min(a,b)<0 or c<0 or answer<0):raise ValueError('Negative physical quantity')
 if k==54:integral(c,0)
 if kind=='number' and variables=='xy':variables='a' if k==15 else 'y'
 return FunctionTask('',code,tuple(sorted(v.items())),kind,answer,tuple(proof),model,variables)

def read_function_extension(text):
 try:
  match=parameters(text)
  if not match:return None
  code,template,values,raw=match
  return replace(solve(code,values),source_text=text)
 except (ValueError,ArithmeticError,TypeError):return None

def function_solution(problem):
 if isinstance(problem,FunctionTask):return problem.example_solution
 if isinstance(problem,StraightLineDrawing):
  m,b=problem.slope,problem.intercept
  return [f'기울기={m},y절편={b}',f'x=1,y={m+b}','@drawing '+json.dumps({'points':[['0',str(b)],['1',str(m+b)]]})]
 if isinstance(problem,AxisParallelDrawing):
  variable,n=problem.variable,problem.constant
  points=[[str(n),'0'],[str(n),'1']] if variable=='x' else [['0',str(n)],['1',str(n)]]
  return [f'{variable}={n}','@drawing '+json.dumps({'points':points})]
 return None

def matches_function_authored(problem,answer):
 if not isinstance(answer,(list,tuple)):answer=[answer]
 resolved=set();done=False
 try:
  for step in answer:
   good,done,*_=problem.check_step(step,resolved,require_reasoning=True)
   if not good:return False
  return done
 except (ValueError,ArithmeticError,AttributeError):return False

LEGACY=frozenset({'8105001', '8105044', '8105062', '8105080', '8105010', '8105043', '8105046', '8105025', '8105053', '8105045', '8105018', '8105079', '8105032', '8105050', '8105070', '8105019', '8105024', '8105047', '8105088', '8105020', '8105077', '8105061'})
EXTENSION_TYPES={r["code"]:((2,1,"05"),r["name"],"기울기, 절편과 주어진 좌표를 식으로 확인해 주세요.") for r in definitions() if r["code"] not in LEGACY}


def native_function_solution(p):
 name=type(p).__name__;code=p.type_code
 if name=='GraphProblem':
  if code in {'8105043','8105044','8105045','8105046','8105047','8105050'}:
   m,b=p.answers;steps=[f'm={m}']
   point=p.point or (p.points[0] if p.points else None)
   if point:steps.append(f'({point[1]})=({m})*({point[0]})+b')
   steps.extend([f'b={b}',line(m,b)]);return steps
  if code=='8105020':
   m,b=expression_value(p.expression,'x');return [f'0=({m})x+({b})',f'x절편={p.answers[0]},y절편={p.answers[1]}']
  if code=='8105024':return [str(p.answers[0])]
  if code=='8105025':
   dx,dy=p.change;return [f'({dy})/({dx})',str(p.answers[0])]
 if name=='ExtendedLineProblem' and code in {'8105079','8105080'} and p.intersection is not None:
  q=p.intersection;(a,b,c),(d,e,f)=q.rows
  steps=[*q.equations,f'({a*e-d*b})x={c*e-f*b}',f'x={q.answers[0]}',f'y={q.answers[1]}']
  if code=='8105079':
   aa,bb,cc=p.answers
   if bb:steps.extend([f'm={-aa/bb}',line(-aa/bb,cc/bb)])
   else:steps.append(f'x={cc/aa}')
  else:steps.extend([p.equation,f'{p.parameter}={p.answers[0]}'])
  return steps
 if name=='ExtendedLineProblem' and code in {'8105061','8105062'}:
  a,b,c=_row(p.equation);m,intercept=-a/b,c/b;steps=[f'({b})y=({-a})x+({c})',line(m,intercept)]
  if code=='8105062':steps.append(','.join(f'{label}={value}' for label,value in zip(p.fields,p.answers)))
  return steps
 return None
