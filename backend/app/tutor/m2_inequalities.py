"""Bounded M2 inequality tasks with exact rational bounds and integer domains."""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from math import floor,ceil
from pathlib import Path
from string import Formatter
import json,re
from .core_m1 import CoreM1Problem
from .linear_inequality import LinearInequality,read_linear_inequality,read_inequality_step,check_inequality_step,check_stored_inequality_answer
from .graph_drawing import RayDrawing,matches_graph_drawing_answer
from .step_verifier import expression_value,normalize_math_text

DATA=Path(__file__).with_name('m2_inequalities_templates.json')
CORE=frozenset({'8103011','8103014','8103015','8103016','8103017'})
LEGACY=CORE|{'8103002','8103004','8103005','8103006','8103013','8103018','8103020','8103022','8103034'}
@lru_cache(maxsize=1)
def definitions():return json.loads(DATA.read_text(encoding='utf-8'))
SUPPORTED=frozenset(r['code'] for r in definitions())
EXTENSION_TYPES={r['code']:((2,1,'03'),r['name'],'부등호 방향과 경계 포함 여부, 문제의 정수 조건을 확인해 주세요.') for r in definitions() if r['code'] not in LEGACY}
def clean(s):
 return ''.join(normalize_math_text(s).split()).replace('≤','<=').replace('≥','>=').replace('!=','≠').rstrip('.。?？')
@lru_cache(maxsize=1)
def grammars():
 out=[]
 for row in definitions():
  for template in row['texts']:
   regex='';seen=set()
   for literal,field,_,_ in Formatter().parse(clean(template)):
    regex+=re.escape(literal)
    if field:
     regex+=(rf'(?P={field})' if field in seen else rf'(?P<{field}>[+-]?[0-9]{{1,4}}(?:\.[0-9]{{1,2}})?(?:/[1-9][0-9]{{0,3}})?)')
     seen.add(field)
   out.append((row['code'],template,re.compile(regex)))
 return out

def parameters(text,code=None):
 if not isinstance(text,str) or len(text)>6000:return None
 for c,t,p in grammars():
  if code and c!=code:continue
  if m:=p.fullmatch(clean(text)):
   raw=m.groupdict();v={k:F(n) for k,n in raw.items()}
   if any(abs(n)>9999 for n in v.values()):return None
   return c,t,v,raw
 return None

def integer(n,minimum=None,maximum=10000):
 if n.denominator!=1 or minimum is not None and n<minimum or n>maximum:raise ValueError('Integral domain violated')
 return int(n)

def bound(model,variable='x'):
 p=read_linear_inequality(model)
 if not p or p.variable!=variable:raise ValueError('Unsupported or degenerate bound')
 return p.original.solution

def range_text(solution,variable='x'):
 value,relation=solution;return f'{variable}{relation}{value}'

@dataclass(frozen=True)
class InequalityTask(CoreM1Problem):
 source_text:str
 type_code:str
 values:tuple
 kind:str
 answer:object
 proof:tuple
 model:str=''
 variable:str='x'
 @property
 def key(self):return self.type_code,self.values
 @property
 def instruction(self):return '부등호의 방향과 경계 포함 여부를 유지하고, 개수·횟수·점수는 문제의 정수 조건까지 확인해 주세요.'
 @property
 def answer_text(self):
  if self.kind=='model':return self.model
  if self.kind=='range':return range_text(self.answer,self.variable)
  if self.kind=='boolean':return '해이다' if self.answer else '해가 아니다'
  if self.kind=='list':return ', '.join(map(str,self.answer)) if self.answer else '없음'
  return str(self.answer)
 @property
 def example_solution(self):return list(self.proof) if clean(self.proof[-1])==clean(self.answer_text) else [*self.proof,self.answer_text]
 @property
 def explanation(self):return ' → '.join(self.example_solution)
 def help(self,verification,action):return self.explanation if action=='answer' else '먼저 다음 조건을 식으로 확인해 보세요: '+self.proof[0]
 def is_work(self,text):return clean(text) in {clean(p) for p in self.proof}|{clean(self.answer_text)} or super().is_work(text)
 def matches(self,work):
  try:
   if self.kind in {'range','model'}:return read_inequality_step(work,self.variable).solution==self.answer
   if self.kind=='selection':return work in {'2','②','(2)'}
   if self.kind=='boolean':return work in ({'해이다','예','참'} if self.answer else {'해가아니다','아니요','거짓'})
   if self.kind=='condition':return work==clean(self.answer)
   if self.kind=='symbolic':
    parts=re.split('(<=|>=|<|>)',work)
    if len(parts)!=3:return False
    left,relation,right=parts;v=dict(self.values)
    coefficient=-v['A'] if self.type_code=='8103005' else v['B']
    expected='>' if self.type_code=='8103005' else '<'
    for lv,rv,op in [('a','b',expected),('b','a',{'<':'>','>':'<'}[expected])]:
     try:
      if relation==op and expression_value(left,lv)==(coefficient,0) and expression_value(right,rv)==(coefficient,0):return True
     except (ValueError,ArithmeticError):pass
    return False
   if self.kind=='parametric':
    pieces=re.split('(<=|>=|<|>)',work)
    if len(pieces)!=3:return False
    left,relation,right=pieces
    if right=='x':left,right,relation=right,left,{'<':'>','>':'<','<=':'>=','>=':'<='}[relation]
    if left!='x' or relation!='<':return False
    expr=right.strip()
    if expr.startswith('(') and expr.endswith(')'):
     from .formula_text import unwrap_parentheses
     expr=unwrap_parentheses(expr)
    from .formula_text import split_top_level,unwrap_parentheses
    parts=split_top_level(expr,'/')
    if len(parts)!=2:return False
    numerator=expression_value(unwrap_parentheses(parts[0]),'')[1]
    coefficient,constant=expression_value(unwrap_parentheses(parts[1]),'a')
    v=dict(self.values)
    return coefficient!=0 and numerator/coefficient==v['B'] and constant/coefficient==-v['A']
   if self.kind=='list':
    if not self.answer:return work=='없음'
    submitted=tuple(F(x) for x in work.split(','))
    return len(set(submitted))==len(submitted) and set(submitted)==set(self.answer)
   units={'8103028':'개','8103029':'개','8103030':'점','8103031':'시간','8103032':'주','8103033':'회','8103034':'명','8103035':'%','8103036':'분','8103037':'km','8103039':'시간','8103040':'분','8103041':'g','8103042':'g','8103043':'cm'}
   unit=units.get(self.type_code,'')
   if unit:work=work.removesuffix('('+unit+')').removesuffix(unit)
   return expression_value(work.removeprefix(self.variable+'='),'')[1]==self.answer
  except (ValueError,ArithmeticError):return False
 def check_step(self,text,resolved,*,require_reasoning=False):
  work=re.sub(r'^(?:답|정답)[:=]','',clean(text));allowed={clean(p) for p in self.proof}
  if self.matches(work):
   if require_reasoning and 'inequality_evidence' not in resolved:
    if work in allowed:resolved.add('inequality_evidence')
    return True,False,'inequality_evidence_needed',self.instruction
   return True,True,'inequality_task_complete','부등식과 문제의 답을 확인했어요.'
  valid=work in allowed
  if not valid and self.model:
   try:valid=read_inequality_step(work,'x').solution==bound(self.model)
   except (ValueError,ArithmeticError):pass
  if valid:
   resolved.add('inequality_evidence');return True,False,'inequality_evidence','조건을 확인했어요. 정수 조건과 답까지 정리해 주세요.'
  return False,False,'inequality_condition_changed','부등호 방향, 경계 포함 여부 또는 계산을 다시 확인해 주세요.'

# Currency/count givens stay integral. Fractional percents/speeds are permitted.
INTEGER_FIELDS={
 '8103012':set(), '8103021':{'B'},'8103024':{'C'},
 '8103028':set('ABC'),'8103029':set('ABCD'),'8103030':set('AB'),
 '8103031':set('ABCD'),'8103032':set('ABC'),'8103033':set('ABC'),
 '8103034':set('AC'),'8103035':{'A'},
}

def solve(code,v):
 a,b,c,d=(v.get(k,F(1)) for k in 'ABCD');k=int(code[-3:]);kind='number';model='';variable='x'
 for field in INTEGER_FIELDS.get(code,()):integer(v[field],0)
 proof=[]
 if k==1:answer=2;kind='selection';proof=['②에는부등호가있다']
 elif k==2:kind='model';model=f'({a})x+({b})<={c}';answer=bound(model);proof=[f'왼쪽수량=({a})x+({b})']
 elif k==3:kind='model';model=f'x+1<{a+1}';answer=bound(model);proof=[f'x<{a}']
 elif k==4:
  model=f'({a})x+({b})<{c}';boundary,relation=bound(model)
  answer=(d<boundary) if relation=='<' else (d>boundary);kind='boolean';proof=[f'x={d}',f'({a})*({d})+({b})={a*d+b}',f'{a*d+b}{"<" if answer else ">="}{c}']
 elif k==5:
  if a<=0:raise ValueError('Negative multiplier must be stated')
  kind='symbolic';answer=f'-{a}a>-{a}b';proof=['a<b',f'-{a}<0']
 elif k==6:
  if b<=0:raise ValueError('Positive multiplier required')
  kind='symbolic';answer=f'{b}a<{b}b';proof=['a<b',f'곱하는수={b}>0']
 elif k==7:
  if not b:raise ValueError('Nonzero multiplier required')
  kind='range';variable='y';answer=(b*a+c,'<' if b>0 else '>');proof=[f'a<{a}',f'y=({b})a+({c})']
 elif k==8:kind='range';variable='y';answer=(a+b,'<');proof=[f'a<{a}',f'b<{b}','y=a+b']
 elif k==10:kind='condition';variable='a';answer=f'a≠{a}';proof=[f'x의계수=a-({a})',f'a-({a})≠0']
 elif k==12:
  if a>b or b-a>100:raise ValueError('Invalid bounded search')
  kind='list';answer=tuple(x for x in range(ceil(a),floor(b)+1) if x<c);proof=[f'{a}<=x<={b}',f'x<{c}']
 elif k==18:variable='a';answer=a-b;proof=[f'{a}-a={b}']
 elif k==19:kind='parametric';answer=f'x<({b})/(a-({a}))';proof=[f'a>{a}',f'a-({a})>0']
 elif k==20:
  if not b or a/b<=0:raise ValueError('Coefficient sign contradicts given solution')
  variable='a';answer=a/b;proof=[f'a*({b})={a}']
 elif k==21:
  if a<=0:raise ValueError('Positive divisor required')
  integer(b,0);answer=F(floor(a*b)+1);variable='a'
  if answer>a*(b+1):raise ValueError('No natural parameter in range')
  proof=[f'{a*b}<a',f'a<={a*(b+1)}']
 elif k==22:variable='a';answer=c-b+a;proof=[f'{c}-a={b-a}']
 elif k==23:
  if a<=0:raise ValueError('Positive parameter multiplier required')
  variable='a';answer=F(floor((b+1)/a));proof=[f'({a})a-({b})<=1',f'a<={(b+1)/a}']
 elif k==24:
  if a<=0:raise ValueError('Positive parameter multiplier required')
  integer(c,1);variable='a';answer=F(floor((c+b)/a)+1)
  if answer>(c+b+1)/a:raise ValueError('No integral parameter yields the requested count')
  proof=[f'{c}<({a})a-({b})',f'({a})a-({b})<={c+1}']
 elif k==26:kind='range';model=f'({a})x+({b})>{c}';answer=bound(model)
 elif k==27:model=f'x+(x+1)+(x+2)>{a}';answer=F(floor(bound(model)[0])+1)
 elif k==28:
  if a<=0 or b<0 or c<b:raise ValueError('Unfeasible purchase')
  model=f'({a})x+({b})<={c}';answer=F(floor(bound(model)[0]))
 elif k==29:
  if not a>b>0 or c<0 or d<b*c:raise ValueError('Unfeasible mixed purchase')
  model=f'({a})x+({b})*({c}-x)<={d}';answer=F(min(int(c),floor(bound(model)[0])))
 elif k==30:
  if a<1 or not 0<=b<=100*a or not 0<=c<=100:raise ValueError('Invalid score givens')
  model=f'({b}+x)/({a+1})>={c}';answer=F(max(0,ceil(bound(model)[0])))
  if answer>100:raise ValueError('Impossible next score')
 elif k==31:
  if min(a,b)<0 or c<=0 or d<a:raise ValueError('Unfeasible usage fee')
  model=f'{a}+({c})*(x-({b}))<={d}';answer=F(floor(bound(model)[0]))
 elif k==32:
  if min(a,c)<0 or b<=0:raise ValueError('Invalid savings')
  model=f'{a}+({b})x>={c}';answer=F(max(0,ceil(bound(model)[0])))
 elif k==33:
  if a<0 or not c>b>=0:raise ValueError('No cheaper crossover')
  model=f'{a}+({b})x<({c})x';answer=F(max(0,floor(bound(model)[0])+1))
 elif k==34:
  if a<2 or not 0<b<100 or c<=0:raise ValueError('Invalid group discount')
  model=f'{a*c*(1-b/100)}<({c})x';answer=F(floor(bound(model)[0])+1)
  if not 1<=answer<a:raise ValueError('No cheaper party below the threshold')
 elif k==35:
  if a<=0 or not b>c>=0:raise ValueError('Invalid profit/discount')
  model=f'({a*(1+b/100)})*(1-x/100)>={a*(1+c/100)}';answer=F(floor(bound(model)[0]))
  if not 0<=answer<100:raise ValueError('Discount outside physical range')
 elif k==36:
  if min(a,c)<=0 or min(b,d)<0:raise ValueError('Invalid journey')
  model=f'{a*b}+({c})x>={d}';answer=F(max(0,ceil(bound(model)[0])))
 elif k==37:
  if min(a,b,c)<=0:raise ValueError('Invalid round trip')
  model=f'x/({a})+x/({b})<={c}';answer=bound(model)[0]
 elif k==39:
  if min(a,b)<=0 or c<0:raise ValueError('Invalid opposite journey')
  model=f'({a+b})x>={c}';answer=bound(model)[0]
 elif k==40:
  if a<0 or not c>b>0:raise ValueError('Follower must be faster')
  model=f'({c-b})x>={a}';answer=bound(model)[0]
 elif k==41:
  if not 0<a<b<100 or c<=0:raise ValueError('Invalid dilution')
  model=f'{b*c}<=({a})*({c}+x)';answer=bound(model)[0]
 elif k==42:
  if not 0<a<c<b<100 or d<=0:raise ValueError('Mixture target must be intermediate')
  model=f'{a*d}+({b})x>=({c})*({d}+x)';answer=bound(model)[0]
 elif k==43:
  if a<=0 or b<=2*a:raise ValueError('Degenerate rectangle')
  model=f'2*(x+({a}))<={b}';answer=bound(model)[0]
 else:raise ValueError('Not a contextual inequality task')
 if model and kind not in {'model','boolean'}:
  proof=[model,range_text(bound(model)),*proof]
 if not proof:raise ValueError('Missing proof')
 return InequalityTask('',code,tuple(sorted(v.items())),kind,answer,tuple(proof),model,variable)

def read_inequality_extension(text):
 try:
  matched=parameters(text)
  if not matched:return None
  code,template,v,raw=matched
  if code in CORE:return None
  if code=='8103013':
   relation=re.search('(<=|>=|<|>)',clean(text))[0]
   p=read_linear_inequality(f"({v['A']})x+({v['B']}){relation}{v['C']}")
   return RayDrawing(text,code,p) if p else None
  p=solve(code,v)
  from dataclasses import replace
  return replace(p,source_text=text)
 except (ValueError,ArithmeticError):return None

def native_solution(problem):
 p=problem.original;root,relation=p.solution
 return [f'({p.coefficient})*{problem.variable}{p.original_relation}{p.coefficient*root}',f'{problem.variable}{relation}{root}']

def matches_inequality_authored(problem,answer):
 if isinstance(answer,str) and isinstance(problem,RayDrawing):return matches_graph_drawing_answer(problem,answer)
 if not isinstance(answer,(list,tuple)):answer=[answer]
 if isinstance(problem,LinearInequality):
  return all(check_inequality_step(problem,s)[0] for s in answer) and check_stored_inequality_answer(problem,answer[-1])
 resolved=set();done=False
 try:
  for step in answer:
   good,done,*_=problem.check_step(step,resolved)
   if not good:return False
  return done
 except (ValueError,ArithmeticError,AttributeError):return False
