"""Bounded two-variable templates with real concept references and DB fallback."""
from copy import deepcopy
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
import hashlib,json,os,random
from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution
from .m2_systems import SUPPORTED,definitions,parameters,SystemTask
from .m2_systems_factory import givens
from .linear_system import LinearSystem
from .problem_target import prepare_target
ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/systems_graph.json'
VERSION='systems-adaptive-v1'
MAX_TRIES=256
NATIVE=frozenset({'8104011','8104012','8104015','8104016','8104017','8104018','8104019','8104020','8104053'})
REASONS={'maintain':'현재 개념과 수 조건을 유지한 새 문제예요.','maintain_ceiling':'수치 증가보다 현재 개념의 이해를 확인해요.','review_baseline':'처음 문제와 비슷한 조건으로 기억을 확인해요.','increase_one_range':'독립 성공에 따라 첫 수의 생성 범위 한 가지만 넓혀요.','change_presentation':'같은 두 조건을 표로 바꾸어 적용해요.'}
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
 walk(json.loads((bank/'m2/m2_s1_u04_concepts.json').read_text(encoding='utf-8-sig')))
 expected={f'm2.s1.u04.c{i:03}' for i in range(1,21)}|{'m1.s1.u03.c016','m1.s1.u03.c019'}
 if {c['concept_id'] for c in g['concepts']}!=expected or not expected<=ids:raise ValueError('System concept inventory mismatch')
 topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig')) if r['source_topic_code'] in SUPPORTED}
 if set(g['types'])!=SUPPORTED or set(topics)!=SUPPORTED:raise ValueError('System type inventory mismatch')
 from collections import defaultdict,deque
 children=defaultdict(list);degree=dict.fromkeys(expected,0)
 for e in g['edges']:
  if e['from'] not in expected or e['to'] not in expected:raise ValueError('Unknown system prerequisite')
  degree[e['to']]+=1;children[e['from']].append(e['to'])
 queue=deque(c for c,d in degree.items() if not d);count=0
 while queue:
  c=queue.popleft();count+=1
  for child in children[c]:
   degree[child]-=1
   if degree[child]==0:queue.append(child)
 if count!=len(expected):raise ValueError('System graph contains a cycle')
 for code,node in g['types'].items():
  if node['concept_ids']!=topics[code]['concept_ids']:raise ValueError('System mapping differs from actual map')
  node['name']=topics[code]['source_topic_name'];reachable=set(node['concept_ids'])
  while True:
   expanded=reachable|{e['from'] for e in g['edges'] if e['to'] in reachable}
   if expanded==reachable:break
   reachable=expanded
  node['reachable_concepts']=sorted(reachable)
  for tid in node['template_ids']:
   t=g['templates'][tid]
   if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:raise ValueError('System template mismatch')
 return g

def load_graph():
 bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
 paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u03_concepts.json',bank/'m2/m2_s1_u04_concepts.json']
 return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))


def signature(text):
 from .learning_catalog import problem_key
 return problem_key(text)

def shape(p):
 def number(n):
  n=F(n);return [n.denominator!=1,(n>0)-(n<0)]
 if p.kind=='pair':return ['pair',*[number(n) for n in p.answer],p.variables]
 if p.kind=='number':return ['number',number(p.answer),p.variables]
 if p.kind=='boolean':return ['boolean',p.answer]
 if p.kind in {'selection','special','equation','setup'}:return [p.kind,p.answer if p.kind=='special' else '']
 return ['pairs','positive_naturals']

def profile(text,code):
 try:
  if code not in SUPPORTED:return None
  load_graph();matched=parameters(text,code);p=prepare_target(text).problem
  if not matched:
   if code not in NATIVE or not isinstance(p,LinearSystem) or p.type_code!=code or not checked_solution(text,code):return None
   row=next(r for r in definitions() if r['code']==code)
   spec=profile(row['texts'][0].format(**row['seeds']),code)
   spec['shape']=['pair',*[[n.denominator!=1,(n>0)-(n<0)] for n in p.answers],'xy']
   spec['x_bound']=float(max(6,min(5000,abs(p.answers[0]))))
   spec['y_bound']=float(max(6,min(5000,abs(p.answers[1]))))
   spec['native_source']=True
   return spec
  if not isinstance(p,SystemTask) or p.type_code!=code or not checked_solution(text,code):return None
  _,template,values,raw=matched
  formats={k:'fraction' if '/' in v else 'decimal' if '.' in v else 'integer' for k,v in raw.items()}
  digits={k:len(v.lstrip('+-').split('.')[0].split('/')[0]) for k,v in raw.items()}
  places={k:len(v.split('.')[1]) if formats[k]=='decimal' else 0 for k,v in raw.items()}
  bounds=[abs(n) for n in p.answer] if p.kind=='pair' else list(values.values())
  xbound=max(6,min(5000,abs(bounds[0])));ybound=max(6,min(5000,abs(bounds[1] if len(bounds)>1 else bounds[0])))
  return {'family':code,'template':template,'values':{k:str(v) for k,v in values.items()},'formats':formats,'digits':digits,'places':places,
          'denominators':{k:v.denominator for k,v in values.items()},
          'denominator_limits':{k:str(values[k]) for k in ('AB' if code=='8104016' else 'B' if code=='8104018' else '')},
          'signs':{k:(v>0)-(v<0) for k,v in values.items()},'shape':shape(p),'x_bound':float(xbound),'y_bound':float(ybound)}
 except (ValueError,ArithmeticError,OSError,KeyError,TypeError,AttributeError):return None

def policy(origin,previous,result,mode,review_round):
 chosen=deepcopy(previous or origin)
 if mode=='review' and review_round==1:return deepcopy(origin),'review_baseline'
 if result!='independent':return chosen,'maintain'
 if mode=='review' and review_round==3:return chosen,'change_presentation'
 if origin['family'] in {'8104001','8104002','8104003','8104004','8104007','8104008','8104009','8104013','8104028','8104029'}:return chosen,'maintain_ceiling'
 if chosen['x_bound']>=5000:return chosen,'maintain_ceiling'
 chosen['x_bound']=min(5000,chosen['x_bound']+max(2,int(chosen['x_bound'])//4))
 return chosen,'increase_one_range'

def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
 graph=load_graph()
 if code not in SUPPORTED or origin.get('family')!=code:return None
 chosen,decision=policy(origin,previous,result,mode,review_round)
 if chosen.get('family')!=code:return None
 node=graph['types'][code];template=chosen['template']
 if decision=='change_presentation':
  template=next((graph['templates'][i]['source_template'] for i in node['template_ids'] if graph['templates'][i]['presentation']=='condition_table'),None)
  if not template:return None
 used={signature(t) for t in seen};rng=random.Random(seed)
 for _ in range(MAX_TRIES):
  try:
   x=rng.randint(1,int(chosen['x_bound']));y=rng.randint(1,int(chosen['y_bound']))
   values=givens(code,x,y,rng.randint(1,6),rng.randint(1,6),truth=chosen['shape'][1] if chosen['shape'][0]=='boolean' else True)
   target=template.format(**values);current=profile(target,code)
   if not current or current['shape']!=chosen['shape'] or current['formats']!=chosen['formats'] or current['places']!=chosen['places']:continue
   # Keep signs and zero conditions; new questions do not silently change positive-context domains.
   if current['signs']!=chosen['signs']:continue
   if any(current['denominators'][k]>chosen['denominators'][k] for k in values if chosen['formats'][k]=='fraction'):continue
   if any(F(current['values'][k])>F(limit) for k,limit in chosen['denominator_limits'].items()):continue
   if decision not in {'increase_one_range'} and any(current['digits'][k]>chosen['digits'][k] for k in values):continue
   key=signature(target)
   if key is None or key in used:continue
   steps=checked_solution(target,code)
   if not steps:continue
   tid=next(i for i in node['template_ids'] if graph['templates'][i]['source_template']==template)
   saved=deepcopy(chosen);saved['template']=template
   # After a clean increase, later maintain uses the actual resulting input-width contract.
   if decision=='increase_one_range':saved['digits']=current['digits']
   ident='generated-systems:'+hashlib.sha256((VERSION+code+repr(key)).encode()).hexdigest()[:24]
   meta={'version':VERSION,'template_id':tid,'origin_profile':origin,'profile':saved,'concept_ids':node['concept_ids'],
         'graph_concepts':node['reachable_concepts'],'required_concept_ids':graph['templates'][tid]['required_concept_ids'],
         'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']], 'template_origin':'authored_seed',
         'source_template_sha256':hashlib.sha256(template.encode()).hexdigest(),'performance':result,'decision':decision,
         'reason':REASONS[decision],'review_round':review_round if mode=='review' else None,'transfer':decision=='change_presentation',
         'expected_answer':steps[-1],'example_solution':steps}
   return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],'target_text':target,'question_text':target,'unit':(2,1,'04'),'adaptive':meta}
  except (ValueError,ArithmeticError,TypeError):continue
 return None
