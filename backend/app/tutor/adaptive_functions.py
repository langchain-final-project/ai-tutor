"""Typed linear-function generation with checked graph input and reviewed fallback."""
from copy import deepcopy
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
from math import ceil,floor,gcd
import hashlib,json,os,random
from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution
from .m2_functions import SUPPORTED,definitions,parameters,FunctionTask,read_function_extension
from .graph_drawing import StraightLineDrawing,AxisParallelDrawing
from .linear_system import _row
from .step_verifier import expression_value
from .problem_target import prepare_target
ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/functions_graph.json'
VERSION='functions-adaptive-v1'
MAX_TRIES=256
REASONS={'maintain':'현재 개념과 수 조건으로 새 문제를 연습해요.','maintain_ceiling':'수치 증가보다 현재 개념을 확인해요.','review_baseline':'처음 문제와 비슷한 조건으로 기억을 확인해요.','increase_one_range':'독립 성공에 따라 수치 한 가지의 범위를 넓혀요.','change_presentation':'같은 개념을 조건표로 바꾸어 적용해요.'}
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
 walk(json.loads((bank/'m2/m2_s1_u04_concepts.json').read_text(encoding='utf-8-sig')))
 walk(json.loads((bank/'m2/m2_s1_u05_concepts.json').read_text(encoding='utf-8-sig')))
 expected={f'm2.s1.u05.c{i:03}' for i in range(1,15)}|{'m2.s1.u04.c003', 'm1.s1.u04.c001', 'm1.s1.u04.c006', 'm2.s1.u04.c004', 'm2.s1.u04.c002'}
 if {c['concept_id'] for c in g['concepts']}!=expected or not expected<=ids:raise ValueError('Function concept inventory mismatch')
 topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig')) if r['source_topic_code'] in SUPPORTED}
 if set(g['types'])!=SUPPORTED or set(topics)!=SUPPORTED:raise ValueError('Function type inventory mismatch')
 from collections import defaultdict,deque
 children=defaultdict(list);degree=dict.fromkeys(expected,0)
 for e in g['edges']:
  if e['from'] not in expected or e['to'] not in expected:raise ValueError('Unknown function prerequisite')
  degree[e['to']]+=1;children[e['from']].append(e['to'])
 queue=deque(c for c,d in degree.items() if not d);count=0
 while queue:
  c=queue.popleft();count+=1
  for child in children[c]:
   degree[child]-=1
   if degree[child]==0:queue.append(child)
 if count!=len(expected):raise ValueError('Function graph contains a cycle')
 for code,node in g['types'].items():
  if node['concept_ids']!=topics[code]['concept_ids']:raise ValueError('Function mapping differs from actual map')
  node['name']=topics[code]['source_topic_name'];reachable=set(node['concept_ids'])
  while True:
   expanded=reachable|{e['from'] for e in g['edges'] if e['to'] in reachable}
   if expanded==reachable:break
   reachable=expanded
  node['reachable_concepts']=sorted(reachable)
  for tid in node['template_ids']:
   t=g['templates'][tid]
   if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:raise ValueError('Function template mismatch')
 return g

def load_graph():
 bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
 paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u04_concepts.json',bank/'m2/m2_s1_u04_concepts.json',bank/'m2/m2_s1_u05_concepts.json']
 return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))


def signature(text):
 from .learning_catalog import problem_key
 return problem_key(text)
def number(n):
 n=F(n);return [n.denominator!=1,(n>0)-(n<0)]
def shape(p):
 if isinstance(p,StraightLineDrawing):return ['line',number(p.slope),number(p.intercept),p.identify_parameters]
 if isinstance(p,AxisParallelDrawing):return ['axis',p.variable,number(p.constant)]
 if p.kind=='number':return ['number',number(p.answer),p.variables]
 if p.kind in {'pair','vector'}:return [p.kind,[number(n) for n in p.answer],p.variables]
 if p.kind=='equation':
  a,b,c=_row(p.answer)
  return ['equation',number(-a/b),number(c/b)] if b else ['vertical',number(c/a)]
 if p.kind=='interval':return ['interval',*[number(n) for n in p.answer]]
 if p.kind=='condition':return ['condition','≠' if '≠' in p.answer else '<']
 return [p.kind,list(p.answer) if isinstance(p.answer,tuple) else p.answer]

def profile(text,code):
 try:
  if code not in SUPPORTED:return None
  load_graph();matched=parameters(text,code)
  if not matched:return native_profile(text,code)
  p=prepare_target(text).problem
  if p is None or p.type_code!=code or not checked_solution(text,code):return None
  _,template,values,raw=matched
  formats={k:'fraction' if '/' in v else 'decimal' if '.' in v else 'integer' for k,v in raw.items()}
  places={k:len(v.split('.')[1]) if formats[k]=='decimal' else 0 for k,v in raw.items()}
  bounds={};minimums={}
  for k,v in values.items():
   literal=raw[k].lstrip('+-');digits=len(literal.split('.')[0].split('/')[0])
   if formats[k]=='fraction':minimums[k]=str(F(1,v.denominator));bounds[k]=str(min(99999,max(6,abs(v)*2)))
   elif formats[k]=='decimal' and abs(v)<1:minimums[k]=str(F(1,10**places[k]));bounds[k]=str(F(10**places[k]-1,10**places[k]))
   else:minimums[k]=str(10**(digits-1));bounds[k]=str(min(F(10**digits)-F(1,10**places[k]),max(6,2*abs(v))))
  return {'family':code,'template':template,'values':{k:str(v) for k,v in values.items()},'formats':formats,'places':places,
          'denominators':{k:v.denominator for k,v in values.items()},'bounds':bounds,'minimums':minimums,
          'signs':{k:(v>0)-(v<0) for k,v in values.items()},'shape':shape(p)}
 except (ValueError,ArithmeticError,OSError,KeyError,TypeError,AttributeError):return None

def native_profile(text,code):
 try:
  p=prepare_target(text).problem;name=type(p).__name__;v=None
  if name=='Substitution' and code=='8105010':
   a,b=expression_value(p.expression,'x');v={'A':a,'B':b,'C':p.values['x']}
  elif name=='GraphProblem':
   if code in {'8105043','8105044','8105045','8105046','8105047','8105050'}:
    m,b=p.answers
    if code=='8105043':v={'A':m,'B':b}
    elif code=='8105044':v={'A':m,'B':b-1,'C':b}
    elif code=='8105045':
     x,y=p.point;v={'A':m,'B':x,'C':y}
    elif code=='8105046':
     x,y=p.point;v={'A':m,'B':b-1,'C':x,'D':y}
    elif code=='8105047':
     (x,y),(xx,yy)=p.points;v=dict(zip('ABCD',(x,y,xx,yy)))
    else:v={'A':-b/m,'B':b}
   elif code=='8105020':
    m,b=expression_value(p.expression,'x');v={'A':m,'B':b}
   elif code=='8105024':v={'A':p.answers[0],'B':p.intercept}
   elif code=='8105025':
    (x,y),(xx,yy)=p.points;v=dict(zip('ABCD',(x,y,xx,yy)))
  elif name=='ExtendedLineProblem' and code in {'8105061','8105062'}:
   if code=='8105062' and p.fields!=('기울기','x절편','y절편'):return None
   a,b,c=_row(p.equation);v={'A':a,'B':b,'C':-c}
  elif isinstance(p,StraightLineDrawing) and code=='8105032':v={'A':p.slope,'B':p.intercept}
  elif isinstance(p,AxisParallelDrawing) and code=='8105070' and p.variable=='x':v={'A':F(1),'B':p.constant}
  elif name=='LinearSystem' and code=='8105077':
   (aa,bb,cc),(dd,ee,ff)=p.rows
   if not bb or not ee:return None
   v=dict(zip('ABCD',(-aa/bb,cc/bb,-dd/ee,ff/ee)))
  if v is None or any(n is None for n in v.values()) or not checked_solution(text,code):return None
  row=next(r for r in definitions() if r['code']==code)
  canonical=row['texts'][0].format(**{k:str(n) for k,n in v.items()});spec=profile(canonical,code)
  if spec is None:return None
  spec['canonical_source']=canonical;spec['native_source']=True
  return spec
 except (ValueError,ArithmeticError,OSError,KeyError,TypeError,AttributeError):return None

def policy(origin,previous,result,mode,review_round):
 chosen=deepcopy(previous or origin)
 if mode=='review' and review_round==1:return deepcopy(origin),'review_baseline'
 if result!='independent':return chosen,'maintain'
 if mode=='review' and review_round==3:return chosen,'change_presentation'
 if code:=origin.get('family'):
  if code in {'8105001','8105008','8105009','8105024','8105038','8105039','8105040','8105041','8105067','8105068','8105069','8105071','8105072','8105084','8105085','8105086','8105087','8105088'}:return chosen,'maintain_ceiling'
 for k,limit in chosen['bounds'].items():
  if chosen['signs'][k] and F(limit)<99999:
   chosen['bounds'][k]=str(min(F(99999),F(limit)*2));return chosen,'increase_one_range'
 return chosen,'maintain_ceiling'

def draft(spec,rng):
 values={}
 for k,fmt in spec['formats'].items():
  s=spec['signs'][k];lo,hi=F(spec['minimums'][k]),F(spec['bounds'][k]);places=spec['places'][k]
  if not s:n=F(0)
  elif fmt=='integer':n=F(s*rng.randint(ceil(lo),floor(hi)))
  elif fmt=='decimal':n=F(s*rng.randint(ceil(lo*10**places),floor(hi*10**places)),10**places)
  else:
   denominator=spec['denominators'][k];nums=[v for v in range(max(1,ceil(lo*denominator)),floor(hi*denominator)+1) if gcd(v,denominator)==1]
   if not nums:return None
   n=F(s*rng.choice(nums),denominator)
  if fmt=='integer':values[k]=str(n)
  elif fmt=='decimal':
   scaled=int(abs(n)*10**places);values[k]=('-' if n<0 else '')+str(scaled//10**places)+'.'+str(scaled%10**places).zfill(places)
  else:values[k]=f'{n.numerator}/{n.denominator}'
 # Repair only dependent factual claims, then independently re-read and validate all bounds.
 v={k:F(n) for k,n in values.items()};code=spec['family']
 repair={}
 if code=='8105076' and spec['shape']==['boolean',True]:repair={'B':v['F']-v['A']*v['E'],'D':v['F']-v['C']*v['E']}
 elif code=='8105078':repair={'E':v['B']*v['D']+v['C']}
 elif code=='8105080' and v['A']!=v['C']:
  x=(v['D']-v['B'])/(v['A']-v['C']);repair={'F':v['A']*x+v['B']-v['E']*x}
 for k,n in repair.items():
  if spec['formats'][k]!='integer' or n.denominator!=1:return None
  values[k]=str(n)
 return values

def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
 graph=load_graph()
 if code not in SUPPORTED or origin.get('family')!=code:return None
 chosen,decision=policy(origin,previous,result,mode,review_round)
 if chosen.get('family')!=code:return None
 node=graph['types'][code];template=chosen['template']
 if decision=='change_presentation':template=next(graph['templates'][i]['source_template'] for i in node['template_ids'] if graph['templates'][i]['presentation']=='condition_table')
 used={signature(t) for t in [*seen,*([origin['canonical_source']] if origin.get('canonical_source') else [])]};rng=random.Random(seed)
 for _ in range(MAX_TRIES):
  values=draft(chosen,rng)
  if values is None:continue
  target=template.format(**values);current=profile(target,code)
  if not current or current['shape']!=chosen['shape'] or current['formats']!=chosen['formats'] or current['places']!=chosen['places']:continue
  if current['signs']!=chosen['signs']:continue
  if any(current['denominators'][k]!=chosen['denominators'][k] for k in values if chosen['formats'][k]=='fraction'):continue
  if any(abs(F(current['values'][k]))>F(chosen['bounds'][k]) or F(current['values'][k]) and abs(F(current['values'][k]))<F(chosen['minimums'][k]) for k in values):continue
  key=signature(target)
  if key is None or key in used:continue
  steps=checked_solution(target,code)
  if not steps:continue
  tid=next(i for i in node['template_ids'] if graph['templates'][i]['source_template']==template)
  saved=deepcopy(chosen);saved['template']=template
  ident='generated-functions:'+hashlib.sha256((VERSION+code+repr(key)).encode()).hexdigest()[:24]
  meta={'version':VERSION,'template_id':tid,'origin_profile':origin,'profile':saved,'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
        'required_concept_ids':graph['templates'][tid]['required_concept_ids'],'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']],
        'template_origin':'authored_seed','source_template_sha256':hashlib.sha256(template.encode()).hexdigest(),
        'performance':result,'decision':decision,'reason':REASONS[decision],'review_round':review_round if mode=='review' else None,
        'transfer':decision=='change_presentation','expected_answer':steps[-1],'example_solution':steps}
  return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],'unit':(2,1,'05'),'question_text':target,'target_text':target,'adaptive':meta}
 return None
