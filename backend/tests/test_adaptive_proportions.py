"""Independent proportion oracles, domain guards, genuine graphs and learning cycles."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction as F
import json
import pytest
from app.tutor import adaptive_proportions as gen
from app.tutor.m1_proportions import definitions,DATA,ProportionTask,read_proportion_extension
from app.tutor.graph_drawing import StraightLineDrawing
from app.tutor.graph_curves import CurveDrawing
from app.tutor.adaptive_m1_proofs import checked_solution
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.learning_catalog import _authored_items
from app.db import learning_paths
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read
from test_adaptive_linear import internal
ROWS={r['code']:r for r in definitions()}
EXPECTED={'7104014':F(3),'7104015':F(3),'7104016':(1,3),'7104018':(4,12),'7104020':F(12),'7104021':F(4),'7104022':'y=(4)*x','7104023':F(6),'7104024':'y=(3)*x','7104026':F(12),'7104027':(1,3),'7104030':((-2,-6),(2,6)),'7104031':F(12),'7104032':(3,4),'7104033':F(6),'7104034':F(4),'7104035':F(12),'7104037':'y=(12)/x','7104038':'y=(12)/x','7104040':F(12)}
def source(code):
 r=ROWS[code];return r['texts'][0].format(**r['seeds'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_independent_seed_oracle_and_shared_verifier(code):
 target=source(code);p=prepare_target(target);assert p.learning_type_code==code
 if isinstance(p.problem,StraightLineDrawing):actual=p.problem.slope
 elif isinstance(p.problem,CurveDrawing):actual=p.problem.coefficient
 elif p.problem.kind=='formula':actual=p.problem.answer_text
 else:actual=p.problem.answer
 assert actual==EXPECTED[code]
 assert checked_solution(target,code)
 assert gen.profile(target,code)
 for t in ROWS[code]['texts']:
  assert checked_solution(t.format(**ROWS[code]['seeds']),code)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_distinct_verified_generation_preserves_rational_conditions(code):
 text=source(code);origin=gen.profile(text,code);seen=[text]
 for seed in range(2):
  item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=seen,seed=f'{code}-{seed}')
  assert item is not None,code
  current=gen.profile(item['target_text'],code)
  assert current['denominators']==origin['denominators']
  assert current['root_denominator']==origin['root_denominator']
  assert current['output_shape']==origin['output_shape']
  assert item['adaptive']['decision']=='maintain'
  assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
  assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
  seen.append(item['target_text'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_six_verified_authored_reserves_are_distinct_and_not_db_impersonations(code):
 rows=json.loads(DATA.with_name('learning_authored_m1_proportions.json').read_text(encoding='utf-8'))
 entries=[('proportion',i,r) for i,r in enumerate(rows) if r['type_code']==code]
 accepted=list(_authored_items(entries,[]))
 assert len(accepted)==6
 assert len({gen.signature(r['target_text']) for r in accepted})==6
 assert all(r['source_kind']=='authored' and not r.get('question_filename') for r in accepted)

@pytest.mark.parametrize('code',['7104014','7104016','7104027'])
def test_large_numbers_are_not_claimed_as_harder_concept_questions(code):
 origin=gen.profile(source(code),code)
 assert gen.policy(origin,None,'independent','independent',1)==(origin,'maintain_ceiling')

@pytest.mark.parametrize('code',['7104015','7104018','7104020','7104021','7104022','7104023','7104024','7104026','7104031','7104032','7104033','7104034','7104035','7104037','7104038','7104040'])
def test_only_one_condition_grows_after_a_clean_new_success(code):
 origin=gen.profile(source(code),code);saved=deepcopy(origin)
 for result in ('self_corrected','assisted','answer_seen','unknown','repeated_error'):
  assert gen.policy(origin,None,result,'practice',1)==(origin,'maintain')
 chosen,decision=gen.policy(origin,None,'independent','independent',1)
 assert decision=='add_half_proportional'
 assert sum(chosen['denominators'][k]!=origin['denominators'][k] for k in origin['denominators'])==1
 assert origin==saved
 assert gen.policy(origin,chosen,'independent','review',1)==(origin,'review_baseline')
 item=gen.generate(code=code,origin=origin,previous=None,result='independent',mode='independent',review_round=1,seen=[source(code)],seed=code+'harder')
 assert item and checked_solution(item['target_text'],code)


def test_graph_uses_real_ids_with_20_types_and_8_target_concepts():
 g=gen.load_graph();assert len(g['concepts'])==13 and len(g['types'])==20
 assert {c['concept_id'] for c in g['concepts'] if c['role']=='proportion_concept'}=={f'm1.s1.u04.c{i:03}' for i in range(6,14)}
 assert not set(g['types'])&{f'71040{i:02}' for i in range(1,13)}

@pytest.mark.parametrize('code',sorted(ROWS))
def test_third_clean_review_uses_an_approved_condition_table(code):
 origin=gen.profile(source(code),code)
 item=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[source(code)],seed='table'+code)
 assert item
 if code in {'7104016','7104027'}:
  assert not item['adaptive']['transfer']
 else:
  assert item['adaptive']['transfer']
  assert gen.load_graph()['templates'][item['adaptive']['template_id']]['presentation']=='condition_table'

@pytest.mark.parametrize('code,values',[
 ('7104015',dict(A=0)),('7104026',dict(A=0)),('7104021',dict(A=0,B=3)),('7104022',dict(A=3,B=0)),
 ('7104034',dict(A=12,B=0)),('7104035',dict(A=0,B=4)),('7104037',dict(A=3,B=0)),
 ('7104038',dict(A=-12)),('7104023',dict(A=3,B=-6)),('7104040',dict(A=-3,B=4))])
def test_zero_denominator_degenerate_or_physical_conditions_are_rejected(code,values):
 target=ROWS[code]['texts'][0].format(**values)
 assert read_proportion_extension(target) is None
 assert gen.profile(target,code) is None


def test_intersections_include_both_points_and_do_not_guess_irrational_roots():
 r=ROWS['7104030'];t=r['texts'][0].format(A=3,B=12);p=prepare_target(t).problem
 assert p.matches('(2,6),(-2,-6)')
 assert not p.matches('(2,6)') and not p.matches('(2,6),(2,6)')
 assert not p.matches('없음')
 none=r['texts'][0].format(A=3,B=-12);p=prepare_target(none).problem
 assert p.matches('없음') and checked_solution(none,'7104030')
 unsupported=r['texts'][0].format(A=3,B=5)
 assert gen.profile(unsupported,'7104030') is None
 assert not read_proportion_extension(unsupported)


def test_positive_and_negative_quadrants_and_inverse_zero_domain():
 for code in ['7104016','7104027']:
  target=ROWS[code]['texts'][0].format(A=-3)
  p=prepare_target(target).problem;assert p.answer==(2,4)
  assert p.matches('제2사분면,제4사분면') and not p.matches('1,3')
 p=prepare_target(source('7104037')).problem
 assert p.formula_matches('y=12/x') and p.formula_matches('y=24/(2x)')
 assert not p.formula_matches('y=12*x') and not p.formula_matches('y=12/(x+1)')


def test_actual_line_and_hyperbola_drawing_contracts():
 line=prepare_target(source('7104015')).problem
 assert line.drawing['kind']=='straight_line'
 assert line.check_step('@drawing '+json.dumps({'points':[['0','0'],['1','3']]}),{'line_point_checked'},require_reasoning=True)[:2]==(True,True)
 inverse=prepare_target(source('7104026')).problem
 points=[[str(x),str(y)] for x,y in inverse.model_points()]
 right=dict(points=points,connection='separated',break_x='0')
 assert inverse.drawing['kind']=='curve'
 assert inverse.check_drawing(right)[:2]==(True,True)
 for bad in [dict(points=points,connection='continuous'),dict(right,break_x='1'),dict(right,points=[['0','0'],*points[1:]])]:
  assert not inverse.check_drawing(bad)[0]
 with pytest.raises(ValueError):inverse.check_drawing(dict(right,connection='continuous'))
 assert not inverse.check_drawing(dict(right,points=points[2:]))[1]
 assert not inverse.check_step('@drawing '+json.dumps(right),set(),require_reasoning=True)[1]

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

@pytest.mark.parametrize('code',['7104023','7104026','7104030'])
def test_generation_failure_uses_existing_reviewed_same_type_route(study,monkeypatch,code):
 client,_,_,database=study;target=source(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kw:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code
 assert not session['learning_context'].get('adaptive')
 assert checked_solution(session['target_text'],code)

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_work_stays_red_feedback_without_automatic_help(mode):
 class NoModel:
  def generate(self,*a,**kw):raise AssertionError('Automatic hint/model call')
 target=source('7104037');session=dict(id='proportion-error',subject='mathematics',input_version_number=1,target_text=target,source_text=target,attempt_mode=mode)
 result=run_turn(session,{},[],dict(intent='submit',student_text='',steps=[dict(id='bad',text='y=12x',state='active')]),model_client=NoModel())
 assert result['response']['action']=='retry'
 assert result['response']['verification']['first_error_step_id']=='bad'
 assert not result['state']['assisted'] and result['state']['hint_count']==0


@pytest.mark.parametrize('target,code',[('정비례 y=2x의 그래프를 그려라.','7104015'),('반비례 y=12/x의 그래프를 그려라.','7104026')])
def test_existing_graph_wording_uses_the_same_exact_coefficient(target,code):
 origin=gen.profile(target,code);assert origin
 item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[target],seed='native'+code)
 assert item and checked_solution(item['target_text'],code)
 assert gen.signature(item['target_text'])!=gen.signature(target)


def test_fractional_intersection_roots_keep_their_exact_denominator():
 target=ROWS['7104030']['texts'][0].format(A=12,B=3)
 origin=gen.profile(target,'7104030');assert origin and origin['root_denominator']==2
 item=gen.generate(code='7104030',origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[target],seed='fractional-roots')
 assert item
 p=prepare_target(item['target_text']).problem
 assert all(x.denominator==2 for x,y in p.answer)


@pytest.mark.parametrize('code,values,expected',[
 ('7104018',dict(A=-3,B=4),(4,-12)),('7104020',dict(A=-3,B=4),F(-12)),
 ('7104031',dict(A=-12,B=3),F(12)),('7104033',dict(A=-12,B=3),F(6)),
 ('7104030',dict(A=-3,B=-12),((-2,6),(2,-6)))])
def test_negative_graphs_keep_coordinates_and_positive_geometric_area(code,values,expected):
 target=ROWS[code]['texts'][0].format(**values)
 p=prepare_target(target).problem;assert p.answer==expected
 assert checked_solution(target,code)


def test_invalid_graph_references_and_cycles_fail_closed(tmp_path,monkeypatch):
 graph=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
 graph['edges'].append({'from':'m1.s1.u04.c009','to':'m1.s1.u04.c006','kind':'prerequisite'})
 p=tmp_path/'cycle.json';p.write_text(json.dumps(graph),encoding='utf-8');monkeypatch.setattr(gen,'GRAPH',p)
 assert gen.profile(source('7104022'),'7104022') is None


def test_a_clean_review_cycle_reaches_the_table_transfer(study):
 client,_,clock,database=study;code='7104022';target=source(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=next_activity(client,client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json())
 for phase in ('practice','independent','review','review','review'):
  if phase=='review':
   clock['now']=learning_paths._time(path['review_due_at'])+timedelta(days=1)
   path=next_activity(client,read(client,path))
  session=internal(client,path,database)
  if phase=='review' and path['review_count']==2:
   assert session['learning_context']['adaptive']['transfer']
  turn(client,session['id'],lines=checked_solution(session['target_text'],code))
  path=read(client,path)
  if phase=='practice':path=next_activity(client,path)
 assert path['review_count']==3 and path['status']=='completed'



def test_new_reserve_ids_cannot_replace_any_previous_authored_source():
 rows=json.loads(DATA.with_name('learning_authored_m1_proportions.json').read_text(encoding='utf-8'))
 ids={r['id'] for r in rows};assert len(ids)==120
 assert all(51<=int(r['id'].rsplit('-',1)[1])<=56 for r in rows)
 for file in DATA.parent.glob('learning_authored*.json'):
  if file.stem=='learning_authored_m1_proportions':continue
  assert not ids & {r['id'] for r in json.loads(file.read_text(encoding='utf-8'))},file.name


def test_quadrant_knowledge_is_a_real_prerequisite_for_both_graph_families():
 g=gen.load_graph()
 for code in ('7104016','7104027'):
  assert 'm1.s1.u04.c003' in g['types'][code]['reachable_concepts']
