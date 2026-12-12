"""Typed proportional generation with exact proof checks and reviewed fallback."""
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
import hashlib,json,os,random
from math import gcd
from pathlib import Path
from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution
from .m1_proportions import SUPPORTED,definitions,parameters,ProportionTask
from .graph_drawing import StraightLineDrawing
from .graph_curves import CurveDrawing
from .problem_target import prepare_target

ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/proportions_graph.json'
VERSION='proportions-adaptive-v1'
MAX_TRIES=64
REASONS={
 'maintain':'비례 개념과 계산 조건을 유지한 새 문제를 연습해요.',
 'review_baseline':'처음 문제의 비례 관계와 수치 조건으로 기억을 확인해요.',
 'add_half_proportional':'혼자 해결한 결과에 따라 수치 조건 한 가지에 분수를 적용해요.',
 'maintain_ceiling':'현재 조건으로 비례 개념을 확인해요.',
 'change_presentation':'같은 비례 개념을 조건표 형식에서도 적용해요.',
}

@lru_cache(maxsize=8)
def _load(graph_path,bank_path,stamps):
 g=json.loads(Path(graph_path).read_text(encoding='utf-8'))
 bank=Path(bank_path)
 actual=json.loads((bank/'m1/m1_s1_u04_concepts.json').read_text(encoding='utf-8-sig'))
 ids=set()
 def walk(x):
  if isinstance(x,dict):
   if 'concept_id' in x:ids.add(x['concept_id'])
   for v in x.values():walk(v)
  elif isinstance(x,list):
   for v in x:walk(v)
 walk(actual)
 expected={f'm1.s1.u04.c{i:03}' for i in range(1,14)}
 if {c['concept_id'] for c in g['concepts']}!=expected or not expected<=ids:raise ValueError('Proportional concept inventory mismatch')
 topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig')) if r['source_topic_code'] in SUPPORTED}
 if set(g['types'])!=SUPPORTED or set(topics)!=SUPPORTED:raise ValueError('Proportional type inventory mismatch')
 from collections import defaultdict,deque
 children=defaultdict(list);degree=dict.fromkeys(expected,0)
 for e in g['edges']:
  if e['from'] not in expected or e['to'] not in expected:raise ValueError('Unknown proportional prerequisite')
  degree[e['to']]+=1;children[e['from']].append(e['to'])
 queue=deque(c for c,d in degree.items() if not d);count=0
 while queue:
  c=queue.popleft();count+=1
  for child in children[c]:
   degree[child]-=1
   if degree[child]==0:queue.append(child)
 if count!=len(expected):raise ValueError('Proportional graph contains a cycle')
 for code,node in g['types'].items():
  if node['concept_ids']!=topics[code]['concept_ids']:raise ValueError('Proportional mapping differs from actual map')
  node['name']=topics[code]['source_topic_name'];reachable=set(node['concept_ids'])
  while True:
   expanded=reachable|{e['from'] for e in g['edges'] if e['to'] in reachable}
   if expanded==reachable:break
   reachable=expanded
  node['reachable_concepts']=sorted(reachable)
  for tid in node['template_ids']:
   t=g['templates'][tid]
   if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:raise ValueError('Proportional template mismatch')
 return g

def load_graph():
 bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
 paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u04_concepts.json']
 return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))

def signature(text):
 from .learning_catalog import problem_key
 return problem_key(text)

def _goal(text,code):
 return code

def _output_shape(problem):
 def numeric(value):
  if isinstance(value,(tuple,list)):return [numeric(v) for v in value]
  value=Fraction(value)
  return [value.denominator!=1,(value>0)-(value<0)]
 if isinstance(problem,CurveDrawing):
  return ['curve',sorted([[x.denominator,y.denominator] for x,y in problem.model_points()])]
 if isinstance(problem,StraightLineDrawing):return ['line',numeric(problem.slope)]
 if problem.kind=='quadrants':return ['quadrants']
 return [problem.kind,numeric(problem.constant if problem.kind=='formula' else problem.answer)]

def profile(text,code):
 try:
  if code not in SUPPORTED:return None
  load_graph();matched=parameters(text,code)
  if not matched and code in {'7104015','7104026'}:
   prepared=prepare_target(text)
   problem=prepared.problem
   if prepared.learning_type_code==code and (isinstance(problem,StraightLineDrawing) and not problem.intercept or isinstance(problem,CurveDrawing) and problem.reciprocal):
    coefficient=problem.slope if isinstance(problem,StraightLineDrawing) else problem.coefficient
    canonical=next(r for r in definitions() if r['code']==code)['texts'][0].format(A=str(coefficient))
    matched=parameters(canonical,code)
  if not matched or not checked_solution(text,code):return None
  _,template,values=matched
  return {'family':code,'template':template,'values':{k:str(v) for k,v in values.items()},
          'half':{k:v.denominator!=1 for k,v in values.items()},
          'denominators':{k:v.denominator for k,v in values.items()},
          'bounds':{k:min(30,max(6,int(abs(v))+1)) for k,v in values.items()},
          'goal':_goal(text,code),
          'output_shape':_output_shape(prepare_target(text).problem),
          'root_denominator':(prepare_target(text).problem.answer[0][0].denominator if code=='7104030' and prepare_target(text).problem.answer else None)}
 except (ValueError,ArithmeticError,KeyError,OSError,TypeError,AttributeError,IndexError):return None

def policy(origin,previous,result,mode,review_round):
 chosen=deepcopy(previous or origin)
 if mode=='review' and review_round==1:return deepcopy(origin),'review_baseline'
 if result!='independent':return chosen,'maintain'
 code=origin['family']
 # A larger constant is not a harder qualitative sign/scale-factor concept.
 if code in {'7104016','7104027'}:return chosen,'maintain_ceiling'
 if mode=='review' and review_round==3:return chosen,'change_presentation'
 if code=='7104014':return chosen,'maintain_ceiling'
 for field in chosen['half']:
  if Fraction(chosen['values'][field])==0:continue
  if not chosen['half'][field]:
   chosen['half'][field]=True
   chosen['denominators'][field]=2
   return chosen,'add_half_proportional'
 return chosen,'maintain_ceiling'

def draft(spec,rng,template=None):
 values={}
 for key,literal in spec['values'].items():
  original=Fraction(literal)
  if not original:values[key]='0';continue
  sign=-1 if original<0 else 1
  limit=spec['bounds'][key]
  denominator=spec['denominators'][key]
  options=[n for n in range(1,min(99,limit*denominator)+1) if gcd(n,denominator)==1]
  magnitude=Fraction(rng.choice(options),denominator)
  values[key]=str(sign*magnitude)
 if spec['family']=='7104030' and Fraction(spec['values']['A'])*Fraction(spec['values']['B'])>0:
  denominator=spec.get('root_denominator') or 1
  choices=[n for n in range(1,4) if gcd(n,denominator)==1]
  root=Fraction(rng.choice(choices),denominator)
  values['B']=str(Fraction(values['A'])*root*root)
 return (template or spec['template']).format(**values)

def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
 g=load_graph()
 if code not in SUPPORTED or origin.get('family')!=code:return None
 node=g['types'][code];chosen,decision=policy(origin,previous,result,mode,review_round)
 if chosen.get('family')!=code or chosen['goal']!=origin['goal']:return None
 rng=random.Random(seed);template=chosen['template']
 if decision=='change_presentation':
  peers=[g['templates'][i]['source_template'] for i in node['template_ids'] if g['templates'][i]['source_template']!=template and g['templates'][i]['presentation']=='condition_table' and _goal(g['templates'][i]['source_template'],code)==chosen['goal']]
  if not peers:return None
  template=rng.choice(peers)
 used={signature(t) for t in seen}
 for _ in range(MAX_TRIES):
  target=draft(chosen,rng,template)
  current=profile(target,code)
  if not current or current['denominators']!=chosen['denominators'] or current['goal']!=chosen['goal']:continue
  if any(abs(Fraction(current['values'][k]))>chosen['bounds'][k] for k in chosen['values']):continue
  if current.get('root_denominator')!=chosen.get('root_denominator'):continue
  if decision!='add_half_proportional' and current['output_shape']!=chosen['output_shape']:continue
  key=signature(target)
  if key is None or key in used:continue
  steps=checked_solution(target,code)
  if not steps:continue
  tid=next(i for i in node['template_ids'] if g['templates'][i]['source_template']==template)
  ident='generated-proportions:'+hashlib.sha256((VERSION+code+repr(key)).encode()).hexdigest()[:24]
  saved=deepcopy(chosen);saved['template']=template;saved['output_shape']=current['output_shape']
  meta={'version':VERSION,'template_id':tid,'origin_profile':origin,'profile':saved,
        'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
        'required_concept_ids':g['templates'][tid]['required_concept_ids'],
        'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']],
        'template_origin':'authored_seed','source_template_sha256':hashlib.sha256(template.encode()).hexdigest(),
        'performance':result,'decision':decision,'reason':REASONS[decision],
        'review_round':review_round if mode=='review' else None,'transfer':decision=='change_presentation',
        'expected_answer':steps[-1],'example_solution':steps}
  return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],
          'question_text':target,'target_text':target,'unit':(1,1,'04'),'adaptive':meta}
 return None
