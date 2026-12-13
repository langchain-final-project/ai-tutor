"""Independent function oracles, real drawing payloads and shared review cycles."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction as F
import json
import pytest
from app.tutor import adaptive_functions as gen
from app.tutor.m2_functions import definitions,DATA,DRAWING_CODES,FunctionTask,read_function_extension
from app.tutor.graph_drawing import StraightLineDrawing,AxisParallelDrawing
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
 row=ROWS[code];return row['texts'][0].format(**row['seeds'])
EXPECTED={1:'1',3:'11',4:'4',5:'4',6:'2',8:'1',9:'a≠2',10:'11',11:'4',14:'참',15:'11',18:'y=2x-1',19:'12',20:'-3,6',22:'2',24:'2',25:'2',26:'7',27:'2<=m<=4',28:'2/3<=m<=6',29:'1',30:'5',31:'a=2,b=3',35:'9',36:'15',37:'10',38:'양수,음수',39:'1',40:'1,2,3',41:'a<2',43:'y=2x+3',44:'y=2x+3',45:'y=2x+3',46:'y=2x+3',47:'y=2x+1',48:'y=2x+1',49:'3',50:'y=-2x+6',51:'y=-2x+6',53:'8',54:'16',55:'14',56:'14',57:'16',58:'6',59:'1600',61:'y=-2x+3',62:'-2,3,6',63:'참',65:'3',66:'1',67:'양수,양수,음수',68:'1',69:'감소',73:'x=3',74:'12',76:'참',77:'(2,5)',78:'2',79:'y=3x-1',80:'(2,5)',81:'4',82:'y=3x/2',83:'-1',84:'a≠2',85:'1',86:'해가 없다',87:'2',88:'해가 무수히 많다',89:'a=2,b=3',90:'2'}
@pytest.mark.parametrize('number,answer',EXPECTED.items())
def test_independent_seed_oracles(number,answer):
 code=f'8105{number:03}';prepared=prepare_target(source(code));p=prepared.problem
 assert prepared.learning_type_code==code and isinstance(p,FunctionTask)
 assert p.matches(answer),(code,p.answer)
 assert checked_solution(source(code),code)

@pytest.mark.parametrize('number,expected',[(13,(2,0)),(17,(2,4)),(32,(2,3)),(33,(-2,6)),(34,(2,1)),(64,(-2,3))])
def test_independent_drawing_slope_and_intercept(number,expected):
 code=f'8105{number:03}';p=prepare_target(source(code)).problem
 assert isinstance(p,StraightLineDrawing) and (p.slope,p.intercept)==expected
 assert p.drawing['kind']=='straight_line' and checked_solution(source(code),code)
@pytest.mark.parametrize('number,variable',[(70,'x'),(71,'x'),(72,'y')])
def test_independent_axis_drawing(number,variable):
 code=f'8105{number:03}';p=prepare_target(source(code)).problem
 assert isinstance(p,AxisParallelDrawing) and p.variable==variable and p.constant==3
 assert checked_solution(source(code),code)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_all_presentations_generate_fresh_checked_work_and_preserve_contract(code):
 for template in ROWS[code]['texts']:assert checked_solution(template.format(**ROWS[code]['seeds']),code)
 origin=gen.profile(source(code),code);assert origin and json.loads(json.dumps(origin))==origin
 seen=[source(code)]
 for seed in range(2):
  item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=seen,seed=f'test-{code}-{seed}')
  assert item,code
  current=gen.profile(item['target_text'],code)
  assert current['shape']==origin['shape'] and current['formats']==origin['formats']
  assert item['adaptive']['decision']=='maintain'
  assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
  assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
  seen.append(item['target_text'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_six_verified_reserves_and_collision_safe_source_ids(code):
 rows=json.loads(DATA.with_name('learning_authored_m2_functions.json').read_text(encoding='utf-8'))
 entries=[('functions',i,row) for i,row in enumerate(rows) if row['type_code']==code]
 accepted=list(_authored_items(entries,[]));assert len(accepted)==6
 assert len({gen.signature(r['target_text']) for r in accepted})==6
 assert all(r['source_kind']=='authored' for r in accepted)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_help_holds_baseline_review_resets_and_transfer_changes_presentation(code):
 origin=gen.profile(source(code),code);saved=deepcopy(origin)
 for result in ('self_corrected','assisted','answer_seen','unknown','repeated_error'):assert gen.policy(origin,None,result,'practice',1)==(origin,'maintain')
 chosen,decision=gen.policy(origin,None,'independent','independent',1);assert origin==saved
 assert gen.policy(origin,chosen,'independent','review',1)==(origin,'review_baseline')
 if decision=='increase_one_range':assert sum(chosen['bounds'][k]!=origin['bounds'][k] for k in origin['bounds'])==1
 item=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[source(code)],seed='transfer'+code)
 assert item and item['adaptive']['transfer']
 assert gen.load_graph()['templates'][item['adaptive']['template_id']]['presentation']=='condition_table'

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_line_without_automatic_hint(mode):
 class NoModel:
  def generate(self,*args,**kwargs):raise AssertionError('Automatic model/hint call')
 target=source('8105045');session=dict(id='fn-error',subject='mathematics',input_version_number=1,target_text=target,source_text=target,attempt_mode=mode)
 result=run_turn(session,{},[],dict(intent='submit',student_text='',steps=[dict(id='bad',text='y=2x+4',state='active')]),model_client=NoModel())
 assert result['response']['action']=='retry'
 assert result['response']['verification']['first_error_step_id']=='bad'
 assert not result['state']['assisted'] and result['state']['hint_count']==0

@pytest.mark.parametrize('code',['8105013','8105027','8105049','8105072','8105082'])
def test_generation_failure_uses_reviewed_same_type_fallback(study,monkeypatch,code):
 client,_,_,database=study;target=source(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code and not session['learning_context'].get('adaptive')
 assert not session['learning_context']['catalog_item_id'].startswith('generated-')

def test_real_graph_inventory_and_mapping():
 graph=gen.load_graph();assert len(graph['concepts'])==19 and len(graph['types'])==80
 assert set(graph['types'])==set(ROWS)
 assert {c['concept_id'] for c in graph['concepts'] if c['role']=='function_concept'}=={f'm2.s1.u05.c{i:03}' for i in range(1,15)}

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




NATIVE_INPUTS=[
 '일차함수 y=2x+3에서 x=4일 때 y의 값을 구하여라.',
 '일차함수 y=2x+6의 그래프에서 x절편과 y절편을 각각 구하여라.',
 '일차함수 y=2x+3의 그래프의 기울기를 구하여라.',
 '두 점 (1,3), (3,7)을 지나는 직선의 기울기를 구하여라.',
 '기울기가 2이고 y절편이 3인 일차함수의 식을 구하여라.',
 '기울기가 2이고 점 (1,5)를 지나는 일차함수의 식을 구하여라.',
 '일차방정식 2x+y-3=0을 y=ax+b의 꼴로 고쳐라.',
 '일차방정식 2x+y-6=0의 그래프의 기울기, x절편, y절편을 차례로 구하여라.',
 '기울기가 2이고 y절편이 3인 직선을 그려라.',
 '일차방정식 2x=6의 그래프를 그려라.']
@pytest.mark.parametrize('target',NATIVE_INPUTS)
def test_native_text_keeps_existing_verifier_and_can_generate(target):
 code=prepare_target(target).learning_type_code;assert checked_solution(target,code)
 origin=gen.profile(target,code);assert origin and json.loads(json.dumps(origin))==origin
 canonical=origin['canonical_source']
 item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[target],seed='native'+code)
 assert item and checked_solution(item['target_text'],code)
 assert gen.signature(item['target_text'])!=gen.signature(canonical)

@pytest.mark.parametrize('code,values',[
 ('8105004',{'A':0}),('8105005',{'B':0}),('8105006',{'C':2}),
 ('8105013',{'A':0}),('8105022',{'B':0}),('8105025',{'C':1}),
 ('8105026',{'B':0}),('8105027',{'B':0}),('8105027',{'C':10}),
 ('8105028',{'A':0}),('8105028',{'D':1}),('8105029',{'C':1}),
 ('8105030',{'D':1}),('8105033',{'A':0}),('8105034',{'D':3}),
 ('8105035',{'B':0}),('8105036',{'C':2}),('8105037',{'C':4}),
 ('8105038',{'B':-3}),('8105039',{'B':-3}),('8105044',{'C':1}),
 ('8105046',{'D':7}),('8105049',{'A':0}),('8105054',{'C':'1/2'}),
 ('8105055',{'C':11}),('8105057',{'A':0}),('8105058',{'D':5}),
 ('8105059',{'A':'1/2'}),('8105061',{'B':0}),('8105062',{'C':0}),
 ('8105066',{'D':0}),('8105067',{'C':0}),('8105068',{'C':-3}),
 ('8105070',{'A':0}),('8105074',{'D':1}),('8105077',{'C':2}),
 ('8105078',{'E':6}),('8105079',{'E':2}),('8105080',{'F':0}),
 ('8105080',{'E':2,'F':1}),('8105081',{'D':-2}),('8105082',{'A':0}),
 ('8105083',{'E':2}),('8105086',{'C':1}),('8105087',{'C':1}),
 ('8105090',{'D':-2})])
def test_invalid_or_degenerate_conditions_fail_closed(code,values):
 text=ROWS[code]['texts'][0].format(**(ROWS[code]['seeds']|values))
 assert read_function_extension(text) is None
 assert gen.profile(text,code) is None

@pytest.mark.parametrize('code',sorted(DRAWING_CODES))
def test_drawing_requires_two_distinct_correct_points_and_reasoning(code):
 p=prepare_target(source(code)).problem
 if isinstance(p,StraightLineDrawing):points=[['0',str(p.intercept)],['1',str(p.slope+p.intercept)]]
 elif p.variable=='x':points=[[str(p.constant),'0'],[str(p.constant),'1']]
 else:points=[['0',str(p.constant)],['1',str(p.constant)]]
 assert p.check_drawing({'points':points})[:2]==(True,True)
 assert not p.check_drawing({'points':[points[0],points[0]]})[0]
 wrong=[row[:] for row in points]
 if isinstance(p,AxisParallelDrawing) and p.variable=='x':wrong[1][0]=str(F(wrong[1][0])+1)
 else:wrong[1][1]=str(F(wrong[1][1])+1)
 assert not p.check_drawing({'points':wrong})[0]
 assert not p.check_step('@drawing '+json.dumps({'points':points}),set(),require_reasoning=True)[1]

@pytest.mark.parametrize('a,b,expected',[(2,3,(1,2,3)),(2,-3,(1,3,4)),(-2,3,(1,2,4)),(-2,-3,(2,3,4)),(2,0,(1,3)),(-2,0,(2,4))])
def test_all_four_slope_and_intercept_signs_have_correct_quadrants(a,b,expected):
 t=ROWS['8105040']['texts'][0].format(A=a,B=b);p=read_function_extension(t)
 assert p.answer==expected and p.matches(','.join(map(str,expected)))
 assert not p.matches('1,2,3,4')

@pytest.mark.parametrize('code,answer,wrong',[
 ('8105020','y절편=6,x절편=-3','y절편=-3,x절편=6'),
 ('8105062','y절편=6,x절편=3,기울기=-2','y절편=3,x절편=6,기울기=-2'),
 ('8105038','b<0,a>0','b>0,a<0'),
 ('8105067','c<0,b>0,a>0','c>0,b>0,a<0')])
def test_labels_are_bound_to_their_values_not_only_position(code,answer,wrong):
 p=read_function_extension(source(code));assert p.matches(answer) and not p.matches(wrong)

@pytest.mark.parametrize('a,b,c,d,quadrant',[(1,-1,-1,-3,3),(1,-3,-1,-1,4)])
def test_quadrant_three_and_four_cannot_accept_choice_two(a,b,c,d,quadrant):
 t=ROWS['8105085']['texts'][0].format(A=a,B=b,C=c,D=d);p=read_function_extension(t)
 assert p.matches(str(quadrant)) and p.matches(chr(ord('①')+quadrant-1))
 assert not p.matches('②')

def test_function_notation_must_use_the_requested_argument():
 p=read_function_extension(source('8105003'))
 assert p.matches('f(4)=11') and p.matches('f(2+2)=11')
 assert not p.matches('f(2)=11')

@pytest.mark.parametrize('code,values,expected',[
 ('8105035',dict(A=2,B=-6),9),('8105036',dict(A=2,B=6,C=3),3),
 ('8105049',dict(A='5/2',B=3),3),('8105074',dict(A=-4,B=-1,C=-3,D=2),15),
 ('8105081',dict(A=1,B=2,C=-1,D=2),4)])
def test_signed_coordinates_and_area_have_independent_positive_oracles(code,values,expected):
 target=ROWS[code]['texts'][0].format(**values);p=read_function_extension(target)
 assert p.answer==expected and checked_solution(target,code)

@pytest.mark.parametrize('code,steps',[
 ('8105004',['2x=8','x=4']),('8105006',['3t=6','t=2']),
 ('8105011',['2a=8','a=4']),('8105026',['2k=14','k=7']),
 ('8105045',['m=4/2','b=6/2','y=2x+3'])])
def test_equivalent_calculation_spelling_is_accepted(code,steps):
 p=read_function_extension(source(code));resolved=set()
 for step in steps:
  good,done,*_=p.check_step(step,resolved,require_reasoning=True);assert good,(code,step)
 assert done

@pytest.mark.parametrize('code',['8105010','8105045','8105077'])
def test_answer_only_does_not_claim_independent_work(code):
 p=read_function_extension(source(code))
 assert p.check_step(p.answer_text,set(),require_reasoning=True)[:2]==(True,False)


def test_catalog_keeps_all_eighty_function_types_with_unique_sources():
 from app.tutor.learning_catalog import load_catalog
 rows,error=load_catalog();assert not error
 for code in ROWS:
  entries=[r for r in rows if r['type_code']==code]
  assert len(entries)>=6 and len({r['id'] for r in entries})==len(entries)
  authored=[r for r in entries if r.get('source_kind')=='authored']
  assert len({r['source_question_id'] for r in authored})==len(authored)

def test_same_drawn_line_remains_a_duplicate_across_curriculum_types():
 # Separate source categories do not make the same mathematical drawing a fresh question.
 direct=source('8105013')
 other=ROWS['8105032']['texts'][0].format(A=2,B=0)
 assert gen.signature(direct)==gen.signature(other)

def test_missing_graph_reference_or_cycle_disables_generation(tmp_path,monkeypatch):
 original=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
 for edge in [{'from':'m2.s1.u05.c009','to':'m2.s1.u05.c003','kind':'prerequisite'},{'from':'missing','to':'m2.s1.u05.c003','kind':'prerequisite'}]:
  g=deepcopy(original);g['edges'].append(edge);p=tmp_path/(str(len(edge['from']))+'.json');p.write_text(json.dumps(g),encoding='utf-8')
  monkeypatch.setattr(gen,'GRAPH',p);assert gen.profile(source('8105045'),'8105045') is None

@pytest.mark.parametrize('code,steps',[
 ('8105020',['2x=-6','x절편=-3','y절편=6']),
 ('8105062',['y=-2x+6','기울기=-2','x절편=3','y절편=6']),
 ('8105038',['기울기=4','a>0','b<0']),
 ('8105067',['a=2/3','a>0','b>0','c<0'])])
def test_features_and_signs_can_be_submitted_one_line_at_a_time(code,steps):
 p=read_function_extension(source(code));resolved=set()
 for step in steps:
  good,done,*_=p.check_step(step,resolved,require_reasoning=True);assert good,(code,step)
 assert done

@pytest.mark.parametrize('code,work',[('8105003','2*4+3'),('8105010','2*4+3'),('8105057','2*(3+5)')])
def test_numeric_calculation_then_value_counts_as_work(code,work):
 p=read_function_extension(source(code));resolved=set()
 assert p.check_step(work,resolved,require_reasoning=True)[:2]==(True,False)
 assert p.check_step(p.answer_text,resolved,require_reasoning=True)[:2]==(True,True)

@pytest.mark.parametrize('target,code',[
 ('두 일차방정식 $2x‒y+3=0,x+y+3=0$의 그래프의 교점과 점 $(1, 2)$를 지나는 직선의 방정식은?','8105079'),
 ('두 직선 y=2x-1, y=-x+5의 교점이 직선 y=ax-3 위에 있을 때, 상수 a의 값을 구하여라.','8105080')])
def test_existing_bank_intersection_followup_has_checked_work(target,code):
 assert prepare_target(target).learning_type_code==code
 assert checked_solution(target,code)
