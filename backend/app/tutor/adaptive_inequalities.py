"""Typed inequality generation with exact proof checks and reviewed fallback."""
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
import hashlib,json,os,random
from math import gcd
from pathlib import Path
from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution
from .m2_inequalities import SUPPORTED,CORE,INTEGER_FIELDS,definitions,parameters,InequalityTask
from .graph_drawing import RayDrawing
from .linear_inequality import LinearInequality,read_linear_inequality
from .problem_target import prepare_target

ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/inequalities_graph.json'
VERSION='inequalities-adaptive-v1'
MAX_TRIES=128
REASONS={
 'maintain':'현재 부등식 개념과 조건을 유지한 새 문제를 연습해요.',
 'review_baseline':'처음 부등식의 수치·경계 조건으로 기억을 확인해요.',
 'add_negative_coefficient':'독립 성공에 따라 음수 계수를 도입하고 부등호 방향을 확인해요.',
 'add_one_fraction':'가능한 수치 조건 한 가지에 분수를 적용해요.',
 'increase_one_magnitude':'가능한 수치 조건 한 가지의 범위를 넓혀 연습해요.',
 'maintain_ceiling':'현재 조건으로 부등식 개념을 확인해요.',
 'change_presentation':'같은 부등식을 양변을 바꾸거나 조건표로 제시해요.',
}

@lru_cache(maxsize=8)
def _load(graph_path,bank_path,stamps):
 g=json.loads(Path(graph_path).read_text(encoding='utf-8'))
 bank=Path(bank_path)
 actual=json.loads((bank/'m1/m1_s1_u03_concepts.json').read_text(encoding='utf-8-sig'))
 ids=set()
 def walk(x):
  if isinstance(x,dict):
   if 'concept_id' in x:ids.add(x['concept_id'])
   for v in x.values():walk(v)
  elif isinstance(x,list):
   for v in x:walk(v)
 walk(actual)
 walk(json.loads((bank/'m2/m2_s1_u03_concepts.json').read_text(encoding='utf-8-sig')))
 expected={f'm2.s1.u03.c{i:03}' for i in range(1,13)}|{'m1.s1.u03.c016','m1.s1.u03.c019'}
 if {c['concept_id'] for c in g['concepts']}!=expected or not expected<=ids:raise ValueError('Inequality concept inventory mismatch')
 topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig')) if r['source_topic_code'] in SUPPORTED}
 if set(g['types'])!=SUPPORTED or set(topics)!=SUPPORTED:raise ValueError('Inequality type inventory mismatch')
 from collections import defaultdict,deque
 children=defaultdict(list);degree=dict.fromkeys(expected,0)
 for e in g['edges']:
  if e['from'] not in expected or e['to'] not in expected:raise ValueError('Unknown inequality prerequisite')
  degree[e['to']]+=1;children[e['from']].append(e['to'])
 queue=deque(c for c,d in degree.items() if not d);count=0
 while queue:
  c=queue.popleft();count+=1
  for child in children[c]:
   degree[child]-=1
   if degree[child]==0:queue.append(child)
 if count!=len(expected):raise ValueError('Inequality graph contains a cycle')
 for code,node in g['types'].items():
  if node['concept_ids']!=topics[code]['concept_ids']:raise ValueError('Inequality mapping differs from actual map')
  node['name']=topics[code]['source_topic_name'];reachable=set(node['concept_ids'])
  while True:
   expanded=reachable|{e['from'] for e in g['edges'] if e['to'] in reachable}
   if expanded==reachable:break
   reachable=expanded
  node['reachable_concepts']=sorted(reachable)
  for tid in node['template_ids']:
   t=g['templates'][tid]
   if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:raise ValueError('Inequality template mismatch')
 return g

def load_graph():
 bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
 paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u03_concepts.json',bank/'m2/m2_s1_u03_concepts.json']
 return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))

def signature(text):
 from .learning_catalog import problem_key
 return problem_key(text)

def _goal(text,code):
 return code

def _numeric(value):
 if isinstance(value,(list,tuple)):return [_numeric(x) for x in value]
 value=Fraction(value)
 return [value.denominator!=1,(value>0)-(value<0)]

def _shape(problem):
 if isinstance(problem,RayDrawing):
  v,r=problem.inequality.original.solution;return ['ray',_numeric(v),r]
 if isinstance(problem,LinearInequality):
  v,r=problem.original.solution;return ['native',_numeric(v),r]
 if problem.kind in {'model','range'}:return [problem.kind,_numeric(problem.answer[0]),problem.answer[1]]
 if problem.kind in {'selection','symbolic','boolean','condition','parametric'}:return [problem.kind]
 rounding=None
 if problem.model:
  rounding=read_linear_inequality(problem.model).original.boundary.denominator!=1
 return [problem.kind,_numeric(problem.answer),rounding]

def _sign_shape(problem):
 def signs(v):
  if isinstance(v,(tuple,list)):return [signs(x) for x in v]
  v=Fraction(v);return (v>0)-(v<0)
 if isinstance(problem,RayDrawing):return signs(problem.inequality.original.boundary)
 if isinstance(problem,LinearInequality):return signs(problem.original.boundary)
 if problem.kind in {'model','range'}:return signs(problem.answer[0])
 if problem.kind in {'selection','symbolic','boolean','condition','parametric'}:return []
 return signs(problem.answer)

def profile(text,code):
 try:
  if code not in SUPPORTED:return None
  load_graph();matched=parameters(text,code)
  if not matched and code in CORE:
   p=read_linear_inequality(text)
   if p and p.type_code==code:
    import re
    canonical=re.sub(r'(?<![A-Za-z])'+p.variable+r'(?![A-Za-z])','x',p.expression)
    matched=parameters(canonical,code)
  if not matched or not checked_solution(text,code):return None
  _,template,values,raw=matched
  p=prepare_target(text).problem
  formats={k:'fraction' if '/' in value else 'decimal' if '.' in value else 'integer' for k,value in raw.items()}
  places={k:len(value.split('.')[1]) if formats[k]=='decimal' else 0 for k,value in raw.items()}
  limits={};minimums={}
  for k,value in values.items():
   literal=raw[k].lstrip('+-')
   if formats[k]=='decimal' and abs(value)<1:
    limits[k]=str(Fraction(10**places[k]-1,10**places[k]));minimums[k]=str(Fraction(1,10**places[k]))
   elif formats[k]=='fraction':limits[k]=str(max(6,abs(value)+1));minimums[k]=str(Fraction(1,value.denominator))
   else:
    digits=len(literal.split('.')[0]);minimums[k]=str(10**(digits-1))
    ceiling=Fraction(10**digits)-Fraction(1,10**places[k]) if formats[k]=='decimal' else Fraction(10**digits-1)
    limits[k]=str(min(9999,ceiling,max(6,abs(value)*2,int(abs(value))+1)))
  native=p.inequality if isinstance(p,RayDrawing) else p if isinstance(p,LinearInequality) else None
  return {'family':code,'template':template,'values':{k:str(v) for k,v in values.items()},
          'signs':{k:(v>0)-(v<0) for k,v in values.items()},'formats':formats,'places':places,
          'denominators':{k:v.denominator for k,v in values.items()},'bounds':limits,'minimums':minimums,
          'native_negative':native.original.coefficient<0 if native else None,
          'output_shape':_shape(p),'output_sign':_sign_shape(p),'goal':code}
 except (ValueError,ArithmeticError,KeyError,OSError,TypeError,AttributeError,IndexError):return None

def policy(origin,previous,result,mode,review_round):
 chosen=deepcopy(previous or origin);code=origin['family']
 if mode=='review' and review_round==1:return deepcopy(origin),'review_baseline'
 if result!='independent':return chosen,'maintain'
 if mode=='review' and review_round==3:return chosen,'change_presentation'
 if code in {'8103001','8103002','8103003','8103004','8103005','8103006','8103010','8103019'}:return chosen,'maintain_ceiling'
 native=code in CORE or code=='8103013'
 if native and not chosen['native_negative']:
  chosen['signs']['A']*=-1;chosen['native_negative']=True
  return chosen,'add_negative_coefficient'
 if not native:
  for field,fmt in chosen['formats'].items():
   if field in INTEGER_FIELDS.get(code,set()) or not chosen['signs'][field]:continue
   if fmt=='integer':
    chosen['formats'][field]='fraction';chosen['denominators'][field]=2
    chosen['minimums'][field]='1/2'
    return chosen,'add_one_fraction'
 for field,limit in chosen['bounds'].items():
  if chosen['signs'][field] and Fraction(limit)<9999:
   chosen['bounds'][field]=str(min(Fraction(9999),Fraction(limit)*2))
   return chosen,'increase_one_magnitude'
 return chosen,'maintain_ceiling'

def draft(spec,rng,template=None):
 out={};code=spec['family']
 for k,value in spec['values'].items():
  sign=spec['signs'][k];fmt=spec['formats'][k]
  if not sign:
   out[k]='0.'+'0'*spec['places'][k] if fmt=='decimal' else '0/1' if fmt=='fraction' else '0'
   continue
  low,high=Fraction(spec['minimums'][k]),Fraction(spec['bounds'][k])
  if fmt=='integer' or k in INTEGER_FIELDS.get(code,set()):
   from math import ceil,floor
   val=Fraction(sign*rng.randint(max(1,ceil(low)),floor(high)))
  elif fmt=='decimal':
   scale=10**spec['places'][k]
   from math import ceil,floor
   val=Fraction(sign*rng.randint(max(1,ceil(low*scale)),floor(high*scale)),scale)
  else:
   denominator=spec['denominators'][k]
   from math import ceil,floor
   nums=[n for n in range(max(1,ceil(low*denominator)),floor(high*denominator)+1) if gcd(n,denominator)==1]
   if not nums:return None
   val=Fraction(sign*rng.choice(nums),denominator)
  if fmt=='decimal':
   scale=10**spec['places'][k];n=int(abs(val)*scale)
   out[k]=('-' if val<0 else '')+str(n//scale)+'.'+str(n%scale).zfill(spec['places'][k])
  elif fmt=='fraction':out[k]=f'{val.numerator}/{val.denominator}'
  else:out[k]=str(val)
 out=_repair_integer_context(spec,out,rng)
 return (template or spec['template']).format(**out)

@lru_cache(maxsize=64)
def _percent_pairs(code,lo1,hi1,lo2,hi2):
 from math import floor,ceil
 if hi1-lo1>200 or hi2-lo2>200:return ()
 out=[]
 for first in range(max(1,ceil(lo1)),floor(hi1)+1):
  for second in range(max(1,ceil(lo2)),floor(hi2)+1):
   if code=='8103035' and first>second:
    boundary=Fraction(100*(first-second),100+first)
    if boundary.denominator==1:out.append((first,second))
   elif code=='8103034' and 0<second<100:
    boundary=first*(1-Fraction(second,100))
    if boundary.denominator==1 and 1<=boundary+1<first:out.append((first,second))
 return tuple(out)

def _repair_integer_context(spec,out,rng):
 code=spec['family']
 if spec['output_shape'][-1] is not False:return out
 values={k:Fraction(v) for k,v in out.items()}
 targets={}
 if code=='8103028' and spec['signs']['C'] and all(spec['formats'][k]=='integer' for k in 'ABC'):
  targets['C']=values['A']*rng.randint(1,8)+values['B']
 elif code=='8103029' and all(spec['formats'][k]=='integer' for k in 'ABCD'):
  targets['D']=values['B']*values['C']+(values['A']-values['B'])*rng.randint(1,max(1,int(values['C'])))
 elif code=='8103031' and all(spec['formats'][k]=='integer' for k in 'ACD'):
  targets['D']=values['A']+values['C']*rng.randint(1,8)
 elif code=='8103032' and spec['signs']['C'] and all(spec['formats'][k]=='integer' for k in 'ABC'):
  targets['C']=values['A']+values['B']*rng.randint(1,8)
 elif code=='8103033' and spec['signs']['A'] and all(spec['formats'][k]=='integer' for k in 'ABC'):
  targets['A']=(values['C']-values['B'])*rng.randint(1,8)
 elif code in {'8103034','8103035'}:
  first,second=('B','C') if code=='8103035' else ('A','B')
  if spec['formats'][first]==spec['formats'][second]=='integer':
   pairs=_percent_pairs(code,Fraction(spec['minimums'][first]),Fraction(spec['bounds'][first]),Fraction(spec['minimums'][second]),Fraction(spec['bounds'][second]))
   if pairs:targets.update(zip((first,second),rng.choice(pairs)))
 for k,value in targets.items():
  value=Fraction(value)
  if value.denominator==1:out[k]=str(value)
 return out

def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
 g=load_graph()
 if code not in SUPPORTED or origin.get('family')!=code:return None
 node=g['types'][code];chosen,decision=policy(origin,previous,result,mode,review_round)
 if chosen.get('family')!=code or chosen['goal']!=origin['goal']:return None
 rng=random.Random(seed);template=chosen['template']
 if decision=='change_presentation':
  import re
  if code in CORE:
   original_left,original_relation,original_right=re.split('(<=|>=|<|>)',template)
   left_has_x='x' in original_left
   opposite={'<':'>','>':'<','<=':'>=','>=':'<='}
   peers=[]
   for ident in node['template_ids']:
    candidate=g['templates'][ident]['source_template']
    l,r,right=re.split('(<=|>=|<|>)',candidate)
    if ('x' in l)!=left_has_x and r==opposite[original_relation]:peers.append(candidate)
  else:
   peers=[g['templates'][i]['source_template'] for i in node['template_ids'] if g['templates'][i]['source_template']!=template and g['templates'][i]['presentation']=='condition_table']
  if not peers:return None
  template=rng.choice(peers)
 used={signature(t) for t in seen}
 for _ in range(MAX_TRIES):
  target=draft(chosen,rng,template)
  if target is None:continue
  current=profile(target,code)
  if not current or current['formats']!=chosen['formats'] or current['places']!=chosen['places']:continue
  if current['signs']!=chosen['signs']:continue
  if decision!='change_presentation' and current['native_negative']!=chosen['native_negative']:continue
  if any(current['denominators'][k]!=chosen['denominators'][k] for k in chosen['formats'] if chosen['formats'][k]=='fraction'):continue
  if any(abs(Fraction(current['values'][k]))>Fraction(chosen['bounds'][k]) or Fraction(current['values'][k])!=0 and abs(Fraction(current['values'][k]))<Fraction(chosen['minimums'][k]) for k in chosen['values']):continue
  if decision not in {'add_one_fraction','add_negative_coefficient'} and current['output_shape']!=chosen['output_shape']:continue
  if decision!='add_negative_coefficient' and current['output_sign']!=chosen['output_sign']:continue
  key=signature(target)
  if key is None or key in used:continue
  steps=checked_solution(target,code)
  if not steps:continue
  tid=next(i for i in node['template_ids'] if g['templates'][i]['source_template']==template)
  ident='generated-inequalities:'+hashlib.sha256((VERSION+code+repr(key)).encode()).hexdigest()[:24]
  saved=deepcopy(chosen);saved['template']=template;saved['output_shape']=current['output_shape'];saved['output_sign']=current['output_sign'];saved['native_negative']=current['native_negative']
  meta={'version':VERSION,'template_id':tid,'origin_profile':origin,'profile':saved,
        'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
        'required_concept_ids':g['templates'][tid]['required_concept_ids'],
        'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']],
        'template_origin':'authored_seed','source_template_sha256':hashlib.sha256(template.encode()).hexdigest(),
        'performance':result,'decision':decision,'reason':REASONS[decision],
        'review_round':review_round if mode=='review' else None,'transfer':decision=='change_presentation',
        'expected_answer':steps[-1],'example_solution':steps}
  return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],
          'question_text':target,'target_text':target,'unit':(2,1,'03'),'adaptive':meta}
 return None
