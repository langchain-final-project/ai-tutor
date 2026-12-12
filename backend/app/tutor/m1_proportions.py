"""Exact proportional tasks and drawing grammars, limited to explicit conditions."""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from math import isqrt
import json,re
from pathlib import Path
from string import Formatter
from .core_m1 import CoreM1Problem
from .graph_drawing import StraightLineDrawing
from .graph_curves import CurveDrawing
from .proportion_context import ProportionContext
from .step_verifier import normalize_math_text,expression_value

DATA=Path(__file__).with_name('m1_proportions_templates.json')
@lru_cache(maxsize=1)
def definitions():return json.loads(DATA.read_text(encoding='utf-8'))
SUPPORTED=frozenset(r['code'] for r in definitions())
LEGACY={'7104015','7104020','7104024','7104026','7104035','7104038'}
EXTENSION_TYPES={r['code']:((1,1,'04'),r['name'],'비례상수와 주어진 좌표를 연결하여 식을 세우고 답을 구해 주세요.') for r in definitions() if r['code'] not in LEGACY}
def clean(s):return ''.join(normalize_math_text(s).split()).rstrip('.。?？')
@lru_cache(maxsize=1)
def grammars():
 out=[]
 for row in definitions():
  for template in row['texts']:
   regex='';seen=set()
   for literal,field,_,_ in Formatter().parse(clean(template)):
    regex+=re.escape(literal)
    if field:
     regex+=(rf'(?P={field})' if field in seen else rf'(?P<{field}>[+-]?[0-9]{{1,2}}(?:\.[0-9]{{1,2}})?(?:/[1-9][0-9]?)?)')
     seen.add(field)
   out.append((row['code'],template,re.compile(regex)))
 return out

def parameters(text,code=None):
 if not isinstance(text,str) or len(text)>5000:return None
 for c,t,p in grammars():
  if code and code!=c:continue
  if m:=p.fullmatch(clean(text)):
   v={k:F(n) for k,n in m.groupdict().items()}
   if any(abs(n)>30 for n in v.values()):return None
   return c,t,v
 return None

def point_text(p):return '('+', '.join(map(str,p))+')'

def solve(code,v):
 a,b=v.get('A',F(1)),v.get('B',F(1));k=int(code[-2:]);kind='number';variable='y';constant=None;direct=k<25 or k==40
 if k in {14,21,22} and (not a or not b):raise ValueError('Degenerate direct relationship')
 if k in {14,23,24,38,40} and (a<=0 or b<0):raise ValueError('Nonpositive physical quantity')
 if k in {15,16,18,20,23,24,26,27,30,31,32,33,34,38,40} and not a:raise ValueError('Proportional constant must be nonzero')
 if k in {30,31,32,33,34,35,37} and not b:raise ValueError('Inverse point must avoid zero')
 if k in {35,37} and not a:raise ValueError('Inverse point must avoid zero')
 if k==14:answer=b/a;proof=[f'{b}/({a})={answer}'];variable='배율'
 elif k in {16,27}:answer=(1,3) if a>0 else (2,4);kind='quadrants';constant=a;proof=[f'a={a}',f'a{">" if a>0 else "<"}0']
 elif k==18:answer=(b,a*b);kind='point';constant=a;proof=[f'y=({a})*({b})',f'y={a*b}']
 elif k in {20,40}:answer=a*b;constant=a;proof=[f'y=({a})*({b})',f'({a})*({b})={answer}']
 elif k in {21,22}:constant=b/a;answer=constant;proof=[f'{b}/({a})={constant}',f'a={constant}'];variable='a';kind='formula' if k==22 else 'number'
 elif k==23:
  if b<=0:raise ValueError('Positive ordinate required for this triangle')
  constant=a;answer=b*b/(2*a);proof=[f'x={b}/({a})',f'밑변={b/a}',f'높이={b}',f'넓이=({b/a})*({b})/2']
 elif k==24:constant=a;answer=a;kind='formula';proof=['거리=속력*시간',f'비례상수={a}']
 elif k==30:
  if a*b<0:answer=();kind='intersections';proof=['두그래프의사분면이겹치지않음']
  else:
   ratio=b/a;n,d=isqrt(ratio.numerator),isqrt(ratio.denominator)
   if n*n!=ratio.numerator or d*d!=ratio.denominator:raise ValueError('Intersection is outside rational-root template')
   root=F(n,d);answer=((-root,-a*root),(root,a*root));kind='intersections';proof=[f'x^2={ratio}',f'x={root}',f'x={-root}']
 elif k==31:constant=a;answer=abs(a);proof=[f'y={a}/({b})',f'넓이=|({b})*({a/b})|']
 elif k==32:constant=a;answer=(b,a/b);kind='point';proof=[f'x={b}',f'y={a}/({b})']
 elif k==33:constant=a;answer=abs(a)/2;proof=[f'y={a}/({b})',f'넓이=|({b})*({a/b})|/2']
 elif k==34:constant=a;answer=a/b;proof=[f'y={a}/({b})',f'({a})/({b})={answer}']
 elif k in {35,37}:constant=a*b;answer=constant;proof=[f'({a})*({b})={constant}',f'a={constant}'];variable='a';kind='formula' if k==37 else 'number'
 elif k==38:constant=a;answer=a;kind='formula';proof=['넓이=가로*세로',f'xy={a}']
 else:raise ValueError('Not a proportional computation task')
 return kind,answer,tuple(proof),constant,direct,variable

@dataclass(frozen=True)
class ProportionTask(CoreM1Problem):
 source_text:str
 type_code:str
 values:tuple
 kind:str
 answer:object
 proof:tuple
 constant:object
 direct:bool
 variable:str
 @property
 def key(self):return self.type_code,self.values
 @property
 def instruction(self):
  if self.kind=='quadrants':return '비례상수의 부호를 확인하고 사분면 번호를 쉼표로 나누어 적어 주세요.'
  if self.kind=='intersections':return '모든 교점을 (x, y), (x, y)로 적고, 교점이 없으면 없음이라고 적어 주세요.'
  return '비례상수와 좌표를 연결한 풀이를 적고, 관계식·좌표 또는 값을 구해 주세요.'
 @property
 def answer_text(self):
  if self.kind=='formula':return f'y=({self.constant})*x' if self.direct else f'y=({self.constant})/x'
  if self.kind=='point':return point_text(self.answer)
  if self.kind=='intersections':return ', '.join(point_text(p) for p in self.answer) if self.answer else '없음'
  if self.kind=='quadrants':return ', '.join(map(str,self.answer))
  return str(self.answer)
 @property
 def example_solution(self):return [*self.proof,self.answer_text]
 @property
 def explanation(self):return ' → '.join(self.example_solution)
 def is_work(self,text):return text.strip() in {'없음','교점없음'} or clean(text) in {clean(p) for p in self.proof} or super().is_work(text)
 def help(self,verification,action):return self.explanation if action=='answer' else '먼저 다음 관계를 확인해 보세요: '+self.proof[0]
 def formula_matches(self,work):
  if not work.startswith('y=') or self.constant is None:return False
  try:return ProportionContext('',self.constant,self.direct)._formula_matches(work[2:])
  except (ValueError,ArithmeticError):return False
 def matches(self,work):
  if self.kind=='formula':return self.formula_matches(work)
  if self.kind=='quadrants':
   m=re.fullmatch(r'(?:제)?([1-4])(?:사분면)?,(?:제)?([1-4])(?:사분면)?',work)
   return bool(m and {int(x) for x in m.groups()}==set(self.answer))
  if self.kind in {'point','intersections'}:
   if not self.answer:return work in {'없음','교점없음'}
   pat=r'\(([+-]?[0-9]+(?:/[1-9][0-9]*)?),([+-]?[0-9]+(?:/[1-9][0-9]*)?)\)'
   if self.kind=='point':
    m=re.fullmatch(pat,work);return bool(m and tuple(F(v) for v in m.groups())==self.answer)
   m=re.fullmatch(pat+','+pat,work)
   return bool(m and {(F(m[1]),F(m[2])),(F(m[3]),F(m[4]))}==set(self.answer))
  value=work.removeprefix(self.variable+'=')
  try:return expression_value(value,'')[1]==self.answer
  except (ValueError,ArithmeticError):return False
 def check_step(self,text,resolved,*,require_reasoning=False):
  work=re.sub(r'^(?:답|정답)[:=]','',clean(text))
  if self.matches(work):
   if require_reasoning and 'proportion_evidence' not in resolved:
    if work in {clean(p) for p in self.proof}:resolved.add('proportion_evidence')
    return True,False,'proportion_evidence_needed',self.instruction
   return True,True,'proportion_verified','비례 관계와 답을 확인했어요.'
  if work in {clean(p) for p in self.proof} or self.formula_matches(work):
   resolved.add('proportion_evidence');return True,False,'proportion_evidence','관계를 확인했어요. 답까지 구해 주세요.'
  if self.constant is not None and '=' in work:
   from .m1_unit2 import equation_key
   model=f'y=({self.constant})*x' if self.direct else f'x*y={self.constant}'
   try:
    if equation_key(work)==equation_key(model):
     resolved.add('proportion_evidence');return True,False,'proportion_relation','비례 관계를 확인했어요. 답까지 정리해 주세요.'
   except (ValueError,ArithmeticError):pass
  if self.kind=='point' and (m:=re.fullmatch(r'([xy])=([+-]?[0-9]+(?:/[1-9][0-9]*)?)',work)):
   if F(m[2])==self.answer['xy'.index(m[1])]:
    resolved.add('proportion_evidence');return True,False,'proportion_component','좌표를 확인했어요. 순서쌍으로 적어 주세요.'
  return False,False,'proportion_condition_changed','비례상수와 대입한 값, 계산을 다시 확인해 주세요.'

def read_proportion_extension(text):
 try:
  matched=parameters(text)
  if not matched:return None
  code,t,v=matched;a=v['A']
  if code in {'7104015','7104026'}:
   if not a:return None
   p=StraightLineDrawing(text,code,a,F(0)) if code=='7104015' else CurveDrawing(text,code,a,None)
   if isinstance(p,CurveDrawing):p.model_points()
   return p
  kind,answer,proof,constant,direct,variable=solve(code,v)
  return ProportionTask(text,code,tuple(sorted(v.items())),kind,answer,proof,constant,direct,variable)
 except (ValueError,ArithmeticError):return None

def matches_proportion_authored(problem,answer):
 if isinstance(problem,ProportionContext):
  from .proportion_context import matches_proportion_context_answer
  return matches_proportion_context_answer(problem,answer)
 if isinstance(answer,str) and isinstance(problem,(StraightLineDrawing,CurveDrawing)):
  from .graph_drawing import matches_graph_drawing_answer
  return matches_graph_drawing_answer(problem,answer)
 if not isinstance(answer,(list,tuple)):answer=[answer]
 resolved=set();done=False
 try:
  for step in answer:
   good,done,*_=problem.check_step(step,resolved)
   if not good:return False
  return done
 except (ValueError,ArithmeticError,AttributeError):return False
