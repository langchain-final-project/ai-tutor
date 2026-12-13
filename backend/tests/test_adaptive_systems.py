"""Independent mathematical oracles and actual shared learning API lifecycle."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction as F
import json
import pytest
from app.tutor import adaptive_systems as gen
from app.tutor.m2_systems import definitions,DATA,SystemTask
from app.tutor.adaptive_m1_proofs import checked_solution
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.learning_catalog import _authored_items
from app.db import learning_paths
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read
from test_adaptive_linear import internal
from test_system_setup_problem import ANIMALS, BASKETBALL, NOTEBOOKS, NUMBERS, WATER
from test_weighted_count_problem import ADMISSION, ADMISSION_VARIANT, BICYCLES, PURCHASE
ROWS={r['code']:r for r in definitions()}
def source(code):
 r=ROWS[code];return r['texts'][0].format(**r['seeds'])
EXPECTED={1:'2',2:'200x+300y=1800',3:'해이다',4:'(1,4),(2,3),(3,2),(4,1)',5:'3',8:'해이다',9:'(3,4)',10:'2',11:'(4,9)',12:'(3,4)',13:'2x=6',15:'(3,4)',16:'(3,4)',17:'(3,4)',18:'(3,4)',19:'(6,8)',20:'(3,4)',21:'(3,4)',23:'a=2,b=3',24:'2',25:'(3,6)',26:'a=2,b=3',27:'(3,4)',28:'해가 없다',29:'해가 무수히 많다',30:'(7,4)',31:'(7,4)',32:'(3,4)',33:'(3,4)',34:'(35,15)',35:'(80,70)',36:'(4,3)',37:'(300,200)',38:'(3,4)',39:'(4,3)',40:'(7,5)',41:'(6,4)',42:'(40,20)',43:'(5,1)',44:'(100,20)',45:'(100,200)',46:'(12,9)',47:'(7,4)',48:'(1000,2000)',49:'(6,8)',50:'(6,8)',51:'(150,150)',53:'(3,4)'}
@pytest.mark.parametrize('number,answer',EXPECTED.items())
def test_independent_seed_answers(number,answer):
 code=f'8104{number:03}';p=prepare_target(source(code))
 assert p.learning_type_code==code and isinstance(p.problem,SystemTask)
 assert p.problem.matches(answer),(code,p.problem.answer)
 assert checked_solution(source(code),code)

def test_model_setup_checks_both_original_conditions():
 p=prepare_target(source('8104007')).problem;resolved=set()
 assert p.check_step('x+y=7',resolved,require_reasoning=True)[:2]==(True,False)
 assert p.check_step('200x+300y=1800',resolved,require_reasoning=True)[:2]==(True,True)
 assert not p.check_step('x-y=7',set())[0]


@pytest.mark.parametrize(('target','expected'), [
    (NOTEBOOKS, ['x+y=8','500x+600y=4200']),
    (NOTEBOOKS.replace('$',''), ['x+y=8','500x+600y=4200']),
    (ANIMALS, ['x+y=9','4x+2y=30']),
    (BASKETBALL, ['x+y=8','2x+3y=20']),
    (WATER, ['x+y=45','x-y=5']),
    (NUMBERS, ['x+y=7','3x+2y=18']),
])
def test_native_setup_fallback_verifies_only_the_two_requested_equations(target,expected):
    assert checked_solution(target,'8104007') == expected
    assert checked_solution(target,'8104032') is None


@pytest.mark.parametrize(('target','code','expected'), [
    (ADMISSION,'8104032',['x+y=15','1000x+500y=8500','어린이 13명']),
    (ADMISSION_VARIANT,'8104032',['x+y=10','5000x+3000y=38000','어린이 6명']),
    (PURCHASE,'8104032',['x+y=10','700x+100y=4000','사과 5개, 귤 5개']),
    (BICYCLES,'8104033',['x+y=15','2x+4y=38','두발자전거 11대']),
])
def test_native_weighted_fallback_verifies_the_named_quantity_with_its_unit(target,code,expected):
    assert checked_solution(target,code) == expected

@pytest.mark.parametrize('code',sorted(ROWS))
def test_approved_presentations_and_distinct_verified_generation(code):
 for template in ROWS[code]['texts']:
  assert checked_solution(template.format(**ROWS[code]['seeds']),code)
 origin=gen.profile(source(code),code);assert origin
 seen=[source(code)]
 for seed in range(2):
  item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=seen,seed=f'test-{code}-{seed}')
  assert item,code
  current=gen.profile(item['target_text'],code)
  assert current['shape']==origin['shape'] and current['formats']==origin['formats']
  assert all(current['denominators'][k]<=origin['denominators'][k] for k in origin['formats'] if origin['formats'][k]=='fraction')
  assert all(F(current['values'][k])<=F(limit) for k,limit in origin['denominator_limits'].items())
  assert item['adaptive']['decision']=='maintain'
  assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
  assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
  seen.append(item['target_text'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_six_verified_authored_reserves_per_type(code):
 rows=json.loads(DATA.with_name('learning_authored_m2_systems.json').read_text(encoding='utf-8'))
 entries=[('systems',i,row) for i,row in enumerate(rows) if row['type_code']==code]
 accepted=list(_authored_items(entries,[]));assert len(accepted)==6
 assert len({gen.signature(r['target_text']) for r in accepted})==6
 assert all(r['source_kind']=='authored' for r in accepted)

@pytest.mark.parametrize('code',sorted(ROWS))
def test_hold_after_help_and_reset_first_review_then_change_one_bound(code):
 origin=gen.profile(source(code),code);saved=deepcopy(origin)
 for result in ('self_corrected','assisted','answer_seen','unknown','repeated_error'):
  assert gen.policy(origin,None,result,'practice',1)==(origin,'maintain')
 chosen,decision=gen.policy(origin,None,'independent','independent',1)
 assert origin==saved
 assert gen.policy(origin,chosen,'independent','review',1)==(origin,'review_baseline')
 if decision=='increase_one_range':assert [k for k in origin if chosen[k]!=origin[k]]==['x_bound']
 item=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[source(code)],seed='transfer'+code)
 assert item and item['adaptive']['transfer']
 assert gen.load_graph()['templates'][item['adaptive']['template_id']]['presentation']=='condition_table'

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_line_is_marked_without_automatic_help(mode):
 class NoModel:
  def generate(self,*args,**kwargs):raise AssertionError('Automatic hint call')
 target=source('8104012');session=dict(id='system-error',subject='mathematics',input_version_number=1,target_text=target,source_text=target,attempt_mode=mode)
 result=run_turn(session,{},[],dict(intent='submit',student_text='',steps=[dict(id='bad',text='x=999',state='active')]),model_client=NoModel())
 assert result['response']['action']=='retry'
 assert result['response']['verification']['first_error_step_id']=='bad'
 assert not result['state']['assisted'] and result['state']['hint_count']==0

@pytest.mark.parametrize('code',['8104012','8104021','8104029','8104044','8104051'])
def test_generation_failure_uses_reviewed_same_type_source(study,monkeypatch,code):
 client,_,_,database=study;target=source(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code
 assert not session['learning_context'].get('adaptive')
 assert not session['learning_context']['catalog_item_id'].startswith('generated-')


def test_graph_uses_all_actual_ids_and_mapping_without_cycles():
 graph=gen.load_graph();assert len(graph['concepts'])==22 and len(graph['types'])==49
 assert {c['concept_id'] for c in graph['concepts'] if c['role']=='system_concept'}=={f'm2.s1.u04.c{i:03}' for i in range(1,21)}
 assert set(graph['types'])==set(ROWS)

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



@pytest.mark.parametrize('target',[
 '연립방정식 y=2x+1;x+y=13을 풀어라.',
 '연립방정식 2x+y=6;3x-2y=-5를 대입법으로 풀어라.',
 '연립방정식 2(x+y)=14;x-y=-1을 풀어라.',
 '연립방정식 x/2+y/3=17/6;x-y=-1을 풀어라.',
 '연립방정식 0.2x+0.3y=1.8;x-y=-1을 풀어라.',
 '연립방정식 x/2+0.3y=2.7;x-y=-1을 풀어라.',
 '연립방정식 x:3=y:4;x+y=14을 풀어라.',
 '연립방정식 x+y=7=2x+1의 해를 구하여라.',
 '연립방정식 2x+3y=18;x-3y=-9를 가감법으로 풀어라.'])
def test_existing_native_equation_wording_is_still_verified_and_generates(target):
 code=prepare_target(target).learning_type_code
 assert checked_solution(target,code)
 origin=gen.profile(target,code);assert origin
 assert json.dumps(origin)  # No Fraction leaks into persisted metadata.
 item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[target],seed='native'+code)
 assert item and checked_solution(item['target_text'],code)

@pytest.mark.parametrize('code,fields',[
 ('8104004',{'A':1}),('8104005',{'C':0}),('8104007',{'B':300}),
 ('8104009',{'A':100}),('8104013',{'A':1}),('8104015',{'A':0}),
 ('8104016',{'A':0}),('8104018',{'B':0}),('8104019',{'B':0}),
 ('8104021',{'A':'1/12','B':'1/12'}),('8104023',{'C':0}),
 ('8104027',{'C':3,'D':4}),('8104028',{'D':5}),
 ('8104031',{'A':25}),('8104032',{'A':300}),('8104033',{'B':99}),
 ('8104034',{'C':1}),('8104035',{'C':9999}),('8104037',{'B':100}),
 ('8104038',{'A':5}),('8104039',{'B':0}),('8104040',{'C':20}),
 ('8104042',{'B':0}),('8104043',{'A':4}),('8104044',{'D':10}),
 ('8104045',{'A':20}),('8104046',{'C':101}),('8104047',{'A':1}),
 ('8104048',{'B':20}),('8104049',{'A':0}),('8104050',{'B':0}),
 ('8104051',{'C':70})])
def test_degenerate_or_impossible_domain_is_rejected(code,fields):
 from app.tutor.m2_systems import read_system_extension
 target=ROWS[code]['texts'][0].format(**(ROWS[code]['seeds']|fields))
 assert read_system_extension(target) is None
 assert gen.profile(target,code) is None

@pytest.mark.parametrize('code',['8104012','8104021','8104023','8104044'])
def test_final_answer_alone_cannot_claim_independent_reasoning(code):
 p=prepare_target(source(code)).problem
 assert p.check_step(p.answer_text,set(),require_reasoning=True)[:2]==(True,False)
 assert not p.check_step('x=999,y=999',set(),require_reasoning=True)[1]

def test_all_natural_pairs_and_only_them_are_required():
 p=prepare_target(source('8104004')).problem
 assert not p.matches('(1,4),(2,3),(3,2)')
 assert not p.matches('(1,4),(2,3),(3,2),(4,1),(0,5)')
 assert not p.matches('(1,4),(2,3),(3,2),(4,1),(1,4)')
 assert p.matches('(4,1),(3,2),(2,3),(1,4)')

def test_special_rank_classification_is_derived_from_actual_rows():
 a=prepare_target(source('8104028')).problem;b=prepare_target(source('8104029')).problem
 assert a.type_code=='8104028' and not a.matches('해가 무수히 많다')
 assert b.type_code=='8104029' and not b.matches('해가 없다')
 assert b.check_step('0=1',set())[:2]==(False,False)

def test_graph_unknown_reference_and_cycle_fail_closed(tmp_path,monkeypatch):
 original=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
 for edge in [{'from':'m2.s1.u04.c005','to':'m2.s1.u04.c001','kind':'prerequisite'}, {'from':'missing','to':'m2.s1.u04.c001','kind':'prerequisite'}]:
  graph=deepcopy(original);graph['edges'].append(edge)
  path=tmp_path/('invalid'+str(len(edge['from']))+'.json');path.write_text(json.dumps(graph),encoding='utf-8')
  monkeypatch.setattr(gen,'GRAPH',path)
  assert gen.profile(source('8104012'),'8104012') is None

def test_new_reserves_preserve_every_previous_authored_id():
 rows=json.loads(DATA.with_name('learning_authored_m2_systems.json').read_text(encoding='utf-8'))
 ids={r['id'] for r in rows};assert len(ids)==294
 old=set()
 for path in DATA.parent.glob('learning_authored*.json'):
  if path.name!='learning_authored_m2_systems.json':old.update(r['id'] for r in json.loads(path.read_text(encoding='utf-8')))
 assert not ids&old

@pytest.mark.parametrize('code',['8104012','8104021','8104023','8104049'])
def test_each_answer_variable_on_its_own_line_completes_verified_work(code):
 p=prepare_target(source(code)).problem;steps=list(p.proof)+[f'{variable}={value}' for variable,value in zip(p.variables,p.answer)]
 target=source(code)
 result=run_turn(dict(id='one-var-lines',subject='mathematics',input_version_number=1,target_text=target,source_text=target,attempt_mode='independent'),{},[],dict(intent='submit',student_text='',steps=[dict(id=str(i),text=t,state='active') for i,t in enumerate(steps)]))
 assert result['state']['solved'] and not result['state']['assisted']

@pytest.mark.parametrize('code,steps',[
 ('8104005',['3a=9','a=3']),('8104010',['3a=6','a=2']),
 ('8104023',['3a=6','4b=12','a=2','b=3']),
 ('8104024',['x+y=7','x-y=-1','3a+4=10','a=2']),
 ('8104026',['x+y=7','x-y=-1','3a=6','4b=12','a=2','b=3'])])
def test_equivalent_parameter_calculations_not_only_example_spelling(code,steps):
 p=prepare_target(source(code)).problem;resolved=set()
 for step in steps:
  good,done,*_=p.check_step(step,resolved,require_reasoning=True)
  assert good,(code,step)
 assert done
