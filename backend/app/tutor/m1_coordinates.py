"""Bounded coordinate grammars and exact tasks; legacy readers remain intact."""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
import json,re
from pathlib import Path
from string import Formatter
from .core_m1 import CoreM1Problem
from .graph_drawing import PointDrawing
from .coordinate_problem import CoordinateProblem,check_coordinate_step
from .step_verifier import normalize_math_text

DATA=Path(__file__).with_name('m1_coordinates_templates.json')
@lru_cache(maxsize=1)
def definitions():return json.loads(DATA.read_text(encoding='utf-8'))
EXTENSION_TYPES={r['code']:((1,1,'04'),r['name'],'가로와 세로의 좌표를 순서대로 확인해 주세요.') for r in definitions() if r['code'] in {'7104001','7104002','7104005','7104006','7104012'}}
SUPPORTED=frozenset(r['code'] for r in definitions())
def clean(text):return ''.join(normalize_math_text(text).split()).rstrip('.。?？')
@lru_cache(maxsize=1)
def grammars():
 out=[]
 for row in definitions():
  for text in row['texts']:
   regex='';seen=set()
   for literal,field,_,_ in Formatter().parse(clean(text)):
    regex+=re.escape(literal)
    if field:
     regex+=(rf'(?P={field})' if field in seen else rf'(?P<{field}>[+-]?(?:[0-9]{{1,2}}(?:\.[0-9]{{1,2}})?)(?:/[1-9][0-9]?)?)')
     seen.add(field)
   out.append((row['code'],text,re.compile(regex)))
 return out

def parameters(text,code=None):
 if not isinstance(text,str) or len(text)>5000:return None
 for c,t,p in grammars():
  if code and c!=code:continue
  if m:=p.fullmatch(clean(text)):
   values={k:F(v) for k,v in m.groupdict().items()}
   if any(abs(v)>30 for v in values.values()):return None
   return c,t,values
 return None

_SIGNED_TERM = r'(?:[+-]?\d+(?:/\d+|\.\d+)?|\([+-]?\d+(?:/\d+|\.\d+)?\))'
_MOVE = re.compile(rf'({_SIGNED_TERM})([+-])({_SIGNED_TERM})=({_SIGNED_TERM})')


def _matches_displacement(work, origin, destination):
    """Allow signed offsets with or without parentheses, preserving the givens."""
    match = _MOVE.fullmatch(work)
    if not match:
        return False
    try:
        first, second, result = (F(match[i].strip('()')) for i in (1, 3, 4))
    except (ValueError, ZeroDivisionError):
        return False
    if match[2] == '-':
        second = -second
    return result == destination and sorted((first, second)) == sorted((origin, destination - origin))


@dataclass(frozen=True)
class CoordinateTask(CoreM1Problem):
 source_text:str
 type_code:str
 values:tuple
 answer:tuple
 proof:tuple
 @property
 def key(self):return self.type_code,self.values,('left' if '왼쪽' in self.source_text else 'right')
 @property
 def instruction(self):return '주어진 조건을 확인하고, 좌표는 (x, y) 순서로 적어 주세요.'
 @property
 def example_solution(self):return [*self.proof,self.answer_text]
 @property
 def answer_text(self):return '('+', '.join(map(str,self.answer))+')' if len(self.answer)==2 else str(self.answer[0])
 @property
 def explanation(self):return ' → '.join(self.example_solution)
 def help(self,verification,action):return self.explanation if action=='answer' else '먼저 다음 조건을 확인해 보세요: '+self.proof[0]
 def check_step(self,text,resolved,*,require_reasoning=False):
  work=clean(text)
  try:
   body=re.sub(r'^(?:답|정답)[:=]','',work)
   if len(self.answer)==2:
    m=re.fullmatch(r'\(([^,]+),([^,]+)\)',body)
    answer=tuple(F(v) for v in m.groups()) if m else None
   else:answer=(F(body),)
  except (ValueError,ZeroDivisionError):answer=None
  if self.type_code=='7104012' and answer==(dict(self.values)['A'],-dict(self.values)['B']) and answer!=self.answer:
   resolved.add('coordinate_evidence');return True,False,'coordinate_first_reflection','첫 대칭을 확인했어요. 다음 대칭을 적용해 주세요.'
  if answer==self.answer:
   if require_reasoning and 'coordinate_evidence' not in resolved:return True,False,'coordinate_evidence_needed',self.instruction
   return True,True,'coordinate_complete','좌표와 답을 확인했어요.'
  if len(self.answer)==2:
   component=re.fullmatch(r'([xy])=([+-]?[0-9]+(?:/[1-9][0-9]*)?)',work)
   if component:
    if F(component[2])!=self.answer['xy'.index(component[1])]:return False,False,'coordinate_component_changed','해당 축의 좌표를 다시 확인해 주세요.'
    resolved.add('coordinate_evidence');return True,False,'coordinate_component','한 좌표를 확인했어요. 순서쌍으로 마무리해 주세요.'
  if work in {clean(p) for p in self.proof} or (self.type_code == '7104001' and
      _matches_displacement(work, dict(self.values)['A'], self.answer[0])):
   resolved.add('coordinate_evidence');return True,False,'coordinate_evidence','조건을 확인했어요. 답까지 적어 주세요.'
  return False,False,'coordinate_condition_changed','좌표의 순서와 계산을 다시 확인해 주세요.'

class CoordinatePointDrawing(PointDrawing):
 @property
 def instruction(self):return '좌표평면에 각 점을 직접 표시해 주세요. 가로가 x좌표, 세로가 y좌표예요.'

def read_coordinate_extension(text):
 try:matched=parameters(text)
 except (ValueError,ZeroDivisionError):return None
 if not matched:return None
 code,template,v=matched
 if code not in EXTENSION_TYPES and code!='7104003':return None
 a,b,c,d=(v.get(k,F(1)) for k in 'ABCD')
 if code=='7104005':return CoordinatePointDrawing(text,code,(('A',(a,b)),))
 if code=='7104001':
  if b<=0 or c<0 or c.denominator!=1:return None
  sign=-1 if '왼쪽' in text else 1
  answer=(a+sign*b*c,);proof=(f'변화량={sign}*{b}*{c}',f'{a}+({sign*b*c})={answer[0]}')
 elif code=='7104002':answer=(a,b);proof=(f'x={a}',f'y={b}')
 elif code=='7104003':
  if min(a,b)<=0 or min(c,d)<0 or c.denominator!=1 or d.denominator!=1:return None
  answer=(a*c,b*d);proof=(f'x={a}*{c}',f'y={b}*{d}')
 elif code=='7104006':
  if a==c or b==d:return None
  width,height=abs(c-a),abs(d-b)
  answer=(width*height,);proof=(f'{c}-({a})={c-a}',f'{d}-({b})={d-b}',f'가로={width}',f'세로={height}',f'넓이={width}*{height}')
 elif code=='7104012':answer=(-a,-b);proof=(f'x축대칭=({a},{-b})',f'y축대칭=({-a},{-b})')
 else:return None
 return CoordinateTask(text,code,tuple(sorted(v.items())),answer,proof)

def matches_coordinate_authored(problem,answer):
 if not isinstance(answer,(tuple,list)):answer=[answer]
 resolved=set();done=False
 try:
  for step in answer:
   if isinstance(problem,CoordinateProblem):good,done,*_=check_coordinate_step(problem,step)
   else:good,done,*_=problem.check_step(step,resolved)
   if not good:return False
  return done
 except (ValueError,ArithmeticError):return False
