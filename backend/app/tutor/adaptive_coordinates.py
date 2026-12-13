"""Typed coordinate generation with exact proof checks and reviewed fallback."""
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
import hashlib,json,os,random
from math import gcd
from pathlib import Path
from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution
from .m1_coordinates import SUPPORTED,definitions,parameters,CoordinateTask
from .problem_target import prepare_target

ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/coordinates_graph.json'
VERSION='coordinates-adaptive-v1'
MAX_TRIES=64
REASONS={
 'maintain':'현재 좌표 개념과 조건을 유지한 새 문제를 연습해요.',
 'review_baseline':'처음 문제의 눈금과 좌표 조건으로 기억을 확인해요.',
 'add_half_coordinate':'혼자 해결한 결과에 따라 좌표 조건 한 가지에 반 단위 수를 적용해요.',
 'maintain_ceiling':'현재 좌표 조건을 유지하며 개념을 확인해요.',
 'change_presentation':'같은 좌표 개념을 조건표 등 다른 제시 형식에서 적용해요.',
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
 expected={f'm1.s1.u04.c{i:03}' for i in range(1,6)}
 if {c['concept_id'] for c in g['concepts']}!=expected or not expected<=ids:raise ValueError('Coordinate concept inventory mismatch')
 topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig')) if r['source_topic_code'] in SUPPORTED}
 if set(g['types'])!=SUPPORTED or set(topics)!=SUPPORTED:raise ValueError('Coordinate type inventory mismatch')
 from collections import defaultdict,deque
 children=defaultdict(list);degree=dict.fromkeys(expected,0)
 for e in g['edges']:
  if e['from'] not in expected or e['to'] not in expected:raise ValueError('Unknown coordinate prerequisite')
  degree[e['to']]+=1;children[e['from']].append(e['to'])
 queue=deque(c for c,d in degree.items() if not d);count=0
 while queue:
  c=queue.popleft();count+=1
  for child in children[c]:
   degree[child]-=1
   if degree[child]==0:queue.append(child)
 if count!=len(expected):raise ValueError('Coordinate graph contains a cycle')
 for code,node in g['types'].items():
  if node['concept_ids']!=topics[code]['concept_ids']:raise ValueError('Coordinate mapping differs from actual map')
  node['name']=topics[code]['source_topic_name'];reachable=set(node['concept_ids'])
  while True:
   expanded=reachable|{e['from'] for e in g['edges'] if e['to'] in reachable}
   if expanded==reachable:break
   reachable=expanded
  node['reachable_concepts']=sorted(reachable)
  for tid in node['template_ids']:
   t=g['templates'][tid]
   if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:raise ValueError('Coordinate template mismatch')
 return g

def load_graph():
 bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
 paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u04_concepts.json']
 return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))

def signature(text):
 from .learning_catalog import problem_key
 return problem_key(text)

def _goal(text,code):
 if code=='7104001':return 'left' if '왼쪽' in text else 'right'
 if code=='7104004':return 'xaxis' if 'x축' in text else 'yaxis'
 return code

def profile(text,code):
 try:
  if code not in SUPPORTED:return None
  g=load_graph();matched=parameters(text,code)
  if not matched or not checked_solution(text,code):return None
  _,template,values=matched
  return {'family':code,'template':template,'values':{k:str(v) for k,v in values.items()},
          'half':{k:v.denominator!=1 for k,v in values.items()},
          'denominators':{k:v.denominator for k,v in values.items()},
          'bounds':{k:min(30,max(6,int(abs(v))+1)) for k,v in values.items()},
          'goal':_goal(text,code)}
 except (ValueError,ArithmeticError,KeyError,OSError):return None

def policy(origin,previous,result,mode,review_round):
 chosen=deepcopy(previous or origin)
 if mode=='review' and review_round==1:return deepcopy(origin),'review_baseline'
 if result!='independent':return chosen,'maintain'
 code=origin['family']
 # A bigger number is not a harder quadrant/ordering/axis concept.
 if code in {'7104002','7104004','7104007','7104008'}:return chosen,'maintain_ceiling'
 if mode=='review' and review_round==3:return chosen,'change_presentation'
 counts={'C'} if code=='7104001' else {'C','D'} if code=='7104003' else set()
 for field in chosen['half']:
  if field in counts or Fraction(chosen['values'][field])==0:continue
  if not chosen['half'][field]:
   chosen['half'][field]=True
   chosen['denominators'][field]=2
   return chosen,'add_half_coordinate'
 return chosen,'maintain_ceiling'

def draft(spec,rng,template=None):
 values={}
 for key,literal in spec['values'].items():
  original=Fraction(literal)
  if key=='Q':values[key]=rng.randint(1,4);continue
  if not original:values[key]='0';continue
  sign=-1 if original<0 else 1
  limit=spec['bounds'][key]
  denominator=spec['denominators'][key]
  options=[n for n in range(1,min(99,limit*denominator)+1) if gcd(n,denominator)==1]
  magnitude=Fraction(rng.choice(options),denominator)
  values[key]=str(sign*magnitude)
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
  key=signature(target)
  if key is None or key in used:continue
  steps=checked_solution(target,code)
  if not steps:continue
  tid=next(i for i in node['template_ids'] if g['templates'][i]['source_template']==template)
  ident='generated-coordinates:'+hashlib.sha256((VERSION+code+repr(key)).encode()).hexdigest()[:24]
  saved=deepcopy(chosen);saved['template']=template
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
