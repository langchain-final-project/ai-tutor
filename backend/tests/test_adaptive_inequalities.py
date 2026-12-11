"""Exact bounds, integer-domain oracles and real three-review lifecycle contracts."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction as F
import json
import pytest
from app.tutor import adaptive_inequalities as gen
from app.tutor.m2_inequalities import definitions,DATA,CORE,InequalityTask
from app.tutor.adaptive_m1_proofs import checked_solution
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.learning_catalog import _authored_items
from app.db import learning_paths
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read
from test_adaptive_linear import internal
ROWS={r['code']:r for r in definitions()}
def source(code):
 r=ROWS[code];return r['texts'][0].format(**r['seeds'])
# Computed independently from the original numerical statements, not generator output.
ANSWERS={1:'2',2:'3x+2<=11',3:'x+1<6',4:'해이다',5:'-3a>-3b',6:'2a<2b',7:'y<7',8:'y<8',10:'a≠3',11:'x<5',12:'1,2,3,4',14:'x<2',15:'x<6',16:'x<6',17:'x<3',18:'8',19:'x<5/(a-3)',20:'4',21:'13',22:'5',23:'3',24:'2',26:'x>3',27:'4',28:'5',29:'4',30:'90',31:'5',32:'6',33:'7',34:'17',35:'20',36:'7',37:'6',39:'4',40:'3',41:'100',42:'100',43:'7'}
@pytest.mark.parametrize('number,answer',ANSWERS.items())
def test_independent_numeric_and_boundary_oracles(number,answer):
 code=f'8103{number:03}';target=source(code);p=prepare_target(target)
 assert p.learning_type_code==code
 if isinstance(p.problem,InequalityTask):assert p.problem.matches(answer.replace(' ','')),(code,p.problem.answer)
 else:
  from app.tutor.linear_inequality import read_inequality_step
  assert read_inequality_step(answer,'x').solution==p.problem.original.solution
 assert checked_solution(target,code)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_all_approved_wordings_and_fresh_generation(code):
 for template in ROWS[code]['texts']:
  assert checked_solution(template.format(**ROWS[code]['seeds']),code)
 origin=gen.profile(source(code),code);assert origin
 seen=[source(code)]
 for seed in range(2):
  item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=seen,seed=f'oracle-{code}-{seed}')
  assert item,code
  current=gen.profile(item['target_text'],code)
  assert current['formats']==origin['formats']
  assert current['output_shape']==origin['output_shape']
  assert item['adaptive']['decision']=='maintain'
  assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
  assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
  seen.append(item['target_text'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_six_verified_reserves_per_type(code):
 rows=json.loads(DATA.with_name('learning_authored_m2_inequalities.json').read_text(encoding='utf-8'))
 entries=[('inequality',i,r) for i,r in enumerate(rows) if r['type_code']==code]
 accepted=list(_authored_items(entries,[]));assert len(accepted)==6
 assert len({gen.signature(r['target_text']) for r in accepted})==6
 assert all(r['source_kind']=='authored' for r in accepted)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_performance_and_review_baseline_do_not_mutate_origin(code):
 origin=gen.profile(source(code),code);saved=deepcopy(origin)
 for result in ('self_corrected','assisted','answer_seen','unknown','repeated_error'):
  assert gen.policy(origin,None,result,'practice',1)==(origin,'maintain')
 chosen,decision=gen.policy(origin,None,'independent','independent',1)
 assert origin==saved
 assert gen.policy(origin,chosen,'independent','review',1)==(origin,'review_baseline')
 item=gen.generate(code=code,origin=origin,previous=None,result='independent',mode='independent',review_round=1,seen=[source(code)],seed='increase'+code)
 # Bounded rejection is allowed only when the verified same-type DB fallback takes over.
 if item:assert checked_solution(item['target_text'],code)

def test_real_graph_ids_and_unit_scope():
 graph=gen.load_graph();assert len(graph['concepts'])==14 and len(graph['types'])==40
 assert set(graph['types'])==set(ROWS)
 assert all(c.startswith('8103') for c in graph['types'])

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_line_without_automatic_hint(mode):
 class NoModel:
  def generate(self,*args,**kwargs):raise AssertionError('Automatic model/hint call')
 target=source('8103011');session=dict(id='ineq-error',subject='mathematics',input_version_number=1,target_text=target,source_text=target,attempt_mode=mode)
 result=run_turn(session,{},[],dict(intent='submit',student_text='',steps=[dict(id='bad',text='x>5',state='active')]),model_client=NoModel())
 assert result['response']['action']=='retry'
 assert result['response']['verification']['first_error_step_id']=='bad'
 assert not result['state']['assisted'] and result['state']['hint_count']==0

@pytest.mark.parametrize('code',['8103005','8103013','8103028','8103033','8103042'])
def test_generation_rejection_keeps_reviewed_same_type_fallback(study,monkeypatch,code):
 client,_,_,database=study;target=source(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code
 assert not session['learning_context'].get('adaptive')
 steps=checked_solution(session['target_text'],code)
 if steps is None:
  from app.tutor.core_m2 import InequalityProperty
  problem=prepare_target(session['target_text']).problem
  assert isinstance(problem,InequalityProperty) and problem.multiplier<0
  steps=('음수를 곱하면 부등호 방향이 바뀐다',problem.left+problem.relation+problem.right)
 solved,_=turn(client,session['id'],lines=steps)
 assert solved['state']['solved']

def test_m1_second_semester_never_calls_any_generator(monkeypatch):
 from app.tutor import adaptive_linear,adaptive_number_theory,adaptive_m1_foundations,adaptive_coordinates,adaptive_proportions
 def forbidden(**kwargs):raise AssertionError('M1-S2 must use DB')
 for module in (gen,adaptive_linear,adaptive_number_theory,adaptive_m1_foundations,adaptive_coordinates,adaptive_proportions):monkeypatch.setattr(module,'generate',forbidden)
 for code in ['7205037','7206001','7207001','7208001']:
  assert learning_paths._adaptive_candidate(None,{'type_code':code},{},'practice','owner',None) is None

@pytest.mark.parametrize('code',sorted(ROWS))
def test_complete_cycle_and_three_helped_reviews_finish(study,code):
 client,_,clock,database=study;target=source(code)
 original=new_tutor(client,target)
 solved,_=turn(client,original['id'],lines=checked_solution(target,code));assert solved['state']['solved']
 response=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={});assert response.status_code==200,response.text
 path=next_activity(client,response.json());seen={gen.signature(target)}
 for phase in ('practice','independent','review','review','review'):
  if phase=='review':
   clock['now']=learning_paths._time(path['review_due_at'])+timedelta(days=1)
   path=next_activity(client,read(client,path))
  session=internal(client,path,database)
  assert session['attempt_mode']==phase and session['learning_context']['type_code']==code
  key=gen.signature(session['target_text'])
  if key in seen:assert phase=='review' and not path['history'][-1]['is_new_question']
  seen.add(key)
  if phase=='review':
   hinted,_=turn(client,session['id'],intent='hint');assert hinted['state']['assisted']
  steps=checked_solution(session['target_text'],code);assert steps,session['target_text']
  solved,_=turn(client,session['id'],lines=steps);assert solved['state']['solved']
  assert 'adaptive' not in client.get(f"/tutor-sessions/{session['id']}").json()['learning_context']
  path=read(client,path)
  if phase=='practice':path=next_activity(client,path)
 assert path['status']=='completed' and path['review_count']==3 and path['review_due_at'] is None


@pytest.mark.parametrize('code,values,answer',[
 ('8103028',dict(A=1000,B=200,C=5700),'5'),
 ('8103030',dict(A=3,B=210,C='75.1'),'91'),
 ('8103031',dict(A=3000,B=2,C=1000,D=6999),'5'),
 ('8103032',dict(A=3000,B=1000,C=8501),'6'),
 ('8103033',dict(A=3000,B=500,C=1000),'7'),
 ('8103033',dict(A=3001,B=500,C=1000),'7'),
 ('8103034',dict(A=20,B=20,C=1000),'17'),
 ('8103035',dict(A=1000,B=50,C=20),'20'),
 ('8103036',dict(A=50,B=10,C=80,D=1001),'7')])
def test_strict_and_inclusive_integer_rounding(code,values,answer):
 target=ROWS[code]['texts'][0].format(**values)
 p=prepare_target(target).problem;assert p.matches(answer)
 assert not p.matches(str(int(answer)+1)) and not p.matches(str(int(answer)-1))
 assert checked_solution(target,code)

@pytest.mark.parametrize('code,values',[
 ('8103028',dict(A=0)),('8103029',dict(A=200,B=300)),
 ('8103030',dict(C=101)),('8103033',dict(B=1000,C=500)),
 ('8103034',dict(B=100)),('8103035',dict(B=10,C=20)),
 ('8103037',dict(A=0)),('8103040',dict(B=5,C=3)),
 ('8103041',dict(A=20,B=10)),('8103042',dict(C=20)),
 ('8103043',dict(A=12,B=20)),('8103024',dict(C=0))])
def test_impossible_conditions_are_not_generated(code,values):
 from app.tutor.m2_inequalities import read_inequality_extension
 target=ROWS[code]['texts'][0].format(**(ROWS[code]['seeds']|values))
 assert read_inequality_extension(target) is None
 assert gen.profile(target,code) is None

@pytest.mark.parametrize('relation,expected',[('<','>'),('<=','>='),('>','<'),('>=','<=')])
def test_dividing_negative_coefficient_reverses_direction_and_preserves_endpoint(relation,expected):
 from app.tutor.linear_inequality import read_inequality_step,check_inequality_step
 p=prepare_target(f'-3x+2{relation}11').problem
 assert read_inequality_step(f'x{expected}-3','x').solution==p.original.solution
 assert check_inequality_step(p,f'x{expected}-3')[0]
 assert not check_inequality_step(p,f'x{relation}-3')[0]
 wrong={'<':'<=','>':'>=','<=':'<','>=':'>'}[expected]
 assert not check_inequality_step(p,f'x{wrong}-3')[0]

@pytest.mark.parametrize('relation,closed,direction',[('<',False,'left'),('<=',True,'left'),('>',False,'right'),('>=',True,'right')])
def test_ray_uses_real_endpoint_and_inclusion(relation,closed,direction):
 template=next(t for t in ROWS['8103013']['texts'] if f'{{B}}{relation}{{C}}' in t)
 target=template.format(**ROWS['8103013']['seeds']);p=prepare_target(target).problem
 good={'endpoint':'5','closed':closed,'direction':direction}
 assert p.check_step('@drawing '+json.dumps(good),{'inequality_evidence'},require_reasoning=False)[0]
 assert not p.check_step('@drawing '+json.dumps(good|{'closed':not closed}),set())[0]
 assert not p.check_step('@drawing '+json.dumps(good|{'endpoint':'4'}),set())[0]

def test_graph_cycle_rejected(tmp_path,monkeypatch):
 graph=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
 graph['edges'].append({'from':'m2.s1.u03.c005','to':'m2.s1.u03.c001','kind':'prerequisite'})
 path=tmp_path/'cycle.json';path.write_text(json.dumps(graph),encoding='utf-8')
 monkeypatch.setattr(gen,'GRAPH',path)
 assert gen.profile(source('8103011'),'8103011') is None

def test_actual_m1_second_semester_path_uses_existing_bank(study):
 client,_,_,database=study
 target='평행한 두 직선 l, m을 한 직선이 가로지른다. 동위각의 크기가 각각 (x+10)°, 73°이다. ∠x의 크기를 구하여라.'
 original=new_tutor(client,target)
 solved,_=turn(client,original['id'],lines=('동위각이므로 x+10=73','x=63'))
 assert solved['state']['solved']
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']=='7205037'
 assert not session['learning_context'].get('adaptive')
 assert not session['learning_context']['catalog_item_id'].startswith('generated-')

@pytest.mark.parametrize('code',sorted(ROWS))
def test_clean_third_review_uses_verified_transfer_or_falls_back(code):
 origin=gen.profile(source(code),code)
 item=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[source(code)],seed='transfer'+code)
 if code=='8103013':
  assert item is None  # no approved alternate drawing presentation; DB fallback
 else:
  assert item,code
  assert item['adaptive']['transfer']
  assert checked_solution(item['target_text'],code)
  assert item['adaptive']['review_round']==3
