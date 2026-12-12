"""Coordinate graph, exact oracles, real drawing payloads and shared API cycles."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction as F
import json
import pytest
from app.tutor import adaptive_coordinates as gen
from app.tutor.m1_coordinates import definitions,DATA,CoordinateTask,CoordinatePointDrawing,read_coordinate_extension
from app.tutor.coordinate_problem import CoordinateProblem
from app.tutor.adaptive_m1_proofs import checked_solution
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.learning_catalog import _authored_items
from app.db import learning_paths
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read
from test_adaptive_linear import internal
ROWS={r['code']:r for r in definitions()}
EXPECTED={'7104001':(14,), '7104002':(-3,4), '7104003':(8,6), '7104004':(-3,0),
 '7104005':(-3,4),'7104006':(35,), '7104007':(2,), '7104008':(-1,1),
 '7104009':(-3,-4),'7104010':(3,4),'7104011':(3,-4),'7104012':(3,-4)}
def source(code):
 r=ROWS[code];return r['texts'][0].format(**r['seeds'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_independent_oracle_and_real_verifier(code):
 target=source(code);p=prepare_target(target)
 assert p.learning_type_code==code
 if isinstance(p.problem,CoordinateTask):answer=p.problem.answer
 elif isinstance(p.problem,CoordinatePointDrawing):answer=p.problem.points[0][1]
 else:answer=p.problem.answers
 assert answer==EXPECTED[code]
 assert checked_solution(target,code)
 origin=gen.profile(target,code);assert origin
 for r in ('self_corrected','assisted','answer_seen','repeated_error'):
  chosen,decision=gen.policy(origin,None,r,'practice',1)
  assert chosen==origin and decision=='maintain'

@pytest.mark.parametrize('code',sorted(ROWS))
def test_new_generation_preserves_goal_signs_denominators_and_no_duplicates(code):
 text=source(code);origin=gen.profile(text,code);seen=[text]
 for seed in range(2):
  item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=seen,seed=f'{code}-{seed}')
  assert item is not None,code
  current=gen.profile(item['target_text'],code)
  assert current['goal']==origin['goal'] and current['denominators']==origin['denominators']
  assert item['adaptive']['decision']=='maintain'
  assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
  assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
  assert item['adaptive']['concept_ids']==gen.load_graph()['types'][code]['concept_ids']
  seen.append(item['target_text'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_every_template_presentation_has_a_checked_solution(code):
 row=ROWS[code]
 for template in row['texts']:
  target=template.format(**row['seeds'])
  assert prepare_target(target).learning_type_code==code
  assert checked_solution(target,code)

@pytest.mark.parametrize('code',['7104001','7104003','7104005','7104006','7104009','7104010','7104011','7104012'])
def test_clean_success_changes_at_most_one_coordinate_condition(code):
 origin=gen.profile(source(code),code);saved=deepcopy(origin)
 chosen,decision=gen.policy(origin,None,'independent','independent',1)
 assert decision=='add_half_coordinate'
 assert sum(chosen['denominators'][k]!=origin['denominators'][k] for k in origin['denominators'])==1
 assert origin==saved
 assert gen.policy(origin,chosen,'independent','review',1)==(origin,'review_baseline')
 item=gen.generate(code=code,origin=origin,previous=None,result='independent',mode='independent',review_round=1,seen=[source(code)],seed=code+'harder')
 assert item is not None and checked_solution(item['target_text'],code)

@pytest.mark.parametrize('code',['7104002','7104004','7104007','7104008'])
def test_concept_identification_does_not_claim_harder_numbers(code):
 origin=gen.profile(source(code),code)
 assert gen.policy(origin,None,'independent','practice',1)==(origin,'maintain_ceiling')


def test_graph_scope_and_actual_mapping_and_concept_only_nodes():
 g=gen.load_graph();assert set(g['types'])==gen.SUPPORTED
 assert len(g['types'])==12 and len(g['concepts'])==5
 assert {c['concept_id'] for c in g['concepts'] if c['role']=='foundation_explanation'}=={'m1.s1.u04.c004','m1.s1.u04.c005'}
 assert all(not c.startswith('7104014') for c in g['types'])
 assert gen.profile('y=2x','7104015') is None


def test_bad_graph_cycle_and_reference_fail_closed(tmp_path,monkeypatch):
 g=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
 g['edges'].append({'from':'m1.s1.u04.c003','to':'m1.s1.u04.c001','kind':'prerequisite'})
 p=tmp_path/'cycle.json';p.write_text(json.dumps(g),encoding='utf-8');monkeypatch.setattr(gen,'GRAPH',p)
 assert gen.profile(source('7104003'),'7104003') is None


def test_exact_thirds_and_axis_zero_are_not_silently_changed():
 target=ROWS['7104005']['texts'][0].format(A='0',B='4/3')
 origin=gen.profile(target,'7104005');assert origin
 item=gen.generate(code='7104005',origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[target],seed='thirds')
 assert item
 p=prepare_target(item['target_text']).problem
 assert p.points[0][1][0]==0 and p.points[0][1][1].denominator==3


def test_zero_axis_never_belongs_to_a_quadrant_and_unknown_scale_is_rejected():
 text=ROWS['7104007']['texts'][0].format(A=0,B=4)
 assert prepare_target(text).problem.answers==(0,)
 assert checked_solution(text,'7104007')==['사분면에 속하지 않음']
 for values in [dict(A=0,B=3,C=4,D=2),dict(A=2,B=-3,C=4,D=2),dict(A=2,B=3,C='1/2',D=2)]:
  target=ROWS['7104003']['texts'][0].format(**values)
  assert read_coordinate_extension(target) is None and gen.profile(target,'7104003') is None
 assert gen.profile('그림에서 눈금이 보이지 않는 점의 좌표를 구하여라.','7104003') is None


def test_drawing_requires_actual_mark_and_rejects_wrong_position():
 target=source('7104005');p=prepare_target(target)
 assert p.analysis['drawing']['kind']=='coordinate_plane'
 problem=p.problem
 assert not problem.check_step('A(-3,4)',set())[1]
 assert problem.check_step('@drawing '+json.dumps({'points':{'A':['-3','4']}}),set())[:2]==(True,True)
 assert not problem.check_step('@drawing '+json.dumps({'points':{'A':['3','4']}}),set())[0]

@pytest.mark.parametrize('code',['7104001','7104003','7104005','7104006','7104012'])
def test_review_three_uses_real_condition_table(code):
 origin=gen.profile(source(code),code)
 item=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[source(code)],seed='table'+code)
 assert item and item['adaptive']['transfer']
 assert gen.load_graph()['templates'][item['adaptive']['template_id']]['presentation']=='condition_table'

@pytest.mark.parametrize('code',sorted(ROWS))
def test_complete_api_cycle_and_three_helped_reviews_end(study,code):
 client,_,clock,database=study;target=source(code)
 original=new_tutor(client,target)
 done,_=turn(client,original['id'],lines=checked_solution(target,code));assert done['state']['solved']
 response=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={});assert response.status_code==200,response.text
 path=next_activity(client,response.json())
 seen={gen.signature(target)}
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
 assert path['review_count']==3 and path['status']=='completed' and path['review_due_at'] is None


def test_failure_falls_back_to_verified_same_type(study,monkeypatch):
 client,_,_,database=study;code='7104006';t=source(code)
 initial=new_tutor(client,t);turn(client,initial['id'],lines=checked_solution(t,code))
 path=client.post(f"/tutor-sessions/{initial['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kw:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code
 assert not session['learning_context'].get('adaptive')
 assert checked_solution(session['target_text'],code)

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_coordinate_does_not_generate_hint_or_assistance(mode):
 class NoModel:
  def generate(self,*args,**kwargs):raise AssertionError('Implicit hint/model call')
 target=source('7104002');session={'id':'coordinate-error','subject':'mathematics','input_version_number':1,'source_text':target,'target_text':target,'attempt_mode':mode}
 result=run_turn(session,{},[],{'intent':'submit','student_text':'','steps':[{'id':'bad','text':'(4,-3)','state':'active'}]},model_client=NoModel())
 assert result['response']['action']=='retry'
 assert result['response']['verification']['first_error_step_id']=='bad'
 assert not result['state']['assisted'] and result['state']['hint_count']==0
