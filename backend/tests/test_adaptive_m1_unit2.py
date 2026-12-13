"""Independent answer oracles, condition guards and complete learning cycles."""
from datetime import timedelta
import json
import pytest
from app.tutor import adaptive_m1_foundations as gen, adaptive_linear
from app.tutor.m1_unit2 import definitions,read_unit2,UNIT2_TYPES,DATA
from app.tutor.adaptive_m1_proofs import checked_solution
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.learning_catalog import TYPES,_authored_items
from app.db import learning_paths
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read
from test_adaptive_linear import internal
ROWS={r['code']:r for r in definitions()}
EXPECTED={2:'3x^2',3:'x/3',4:'3x/5',5:'3*x*x/5',6:'10a+5',7:'x-3',8:'3x',9:'3x',10:'x/3',11:'n+3',12:'3x+5y',13:'60x+3',19:'26',20:'26',26:'3x+15',31:'8x',34:'3',35:'4x+16',37:'7',39:'a=3, b=5',41:'2',45:'2/3',46:'a≠3',53:'2/3',54:'7',55:'-2, 8',56:'-1',59:'-11',60:'3',61:'a≠5',65:'74',66:'11',67:'7',68:'3',69:'37',70:'6',71:'21/5',72:'6',74:'1000',75:'15/7',76:'6',77:'15',78:'6',80:'1',81:'2',82:'3',83:'2',84:'60',85:'2',86:'40',87:'180/11',88:'6'}
def text(code):
 r=ROWS[code];return r['texts'][0].format(**r['seeds'])

@pytest.mark.parametrize('code',sorted(ROWS))
def test_independent_answers_and_actual_verifier(code):
 p=read_unit2(text(code));assert p is not None
 assert p.answer==EXPECTED[int(code[-3:])]
 assert prepare_target(text(code)).learning_type_code==code
 assert checked_solution(text(code),code)==p.example_solution
 resolved=set()
 assert not p.check_step('999999',resolved)[0]
 assert not p.check_step('0=0',resolved)[0]
 assert p.check_step(p.answer,resolved,require_reasoning=True)[:2]==(True,False)
 for step in p.example_solution:
  good,done,*_=p.check_step(step,resolved,require_reasoning=True)
  assert good,(code,step)
 assert done

@pytest.mark.parametrize('code',sorted(ROWS))
def test_generation_and_review_transfer(code):
 origin=gen.profile(text(code),code);assert origin
 item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',mode='practice',review_round=1,seen=[text(code)],seed='unit2-'+code)
 assert item is not None,code
 assert item['adaptive']['decision']=='maintain'
 assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
 assert gen.signature(item['target_text'])!=gen.signature(text(code))
 assert gen.describe(item['target_text'],code)['semantic']==origin['semantic']
 transfer=gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='review',review_round=3,seen=[text(code),item['target_text']],seed='transfer-'+code)
 assert transfer is not None,code
 assert transfer['adaptive']['decision']=='change_presentation'
 assert gen.skeleton(transfer['adaptive']['profile']['template'])!=gen.skeleton(origin['template'])
 assert checked_solution(transfer['target_text'],code)

def test_all_81_types_and_28_concepts_are_connected():
 nodes={c:n for c,n in gen.load_graph()['types'].items() if n['unit_code']=='03'}
 assert len(nodes)==81 and len(ROWS)==52
 assert set(nodes)<=gen.SUPPORTED|adaptive_linear.SUPPORTED
 assert set(nodes)<=TYPES.keys()
 assert all(n['template_ids'] and n['existing_catalog'] for c,n in nodes.items() if c not in adaptive_linear.SUPPORTED)
 assert len({c for n in nodes.values() for c in n['concept_ids']})==28

@pytest.mark.parametrize('code',sorted(ROWS))
def test_distinct_reserves_are_honestly_authored_and_verified(code):
 rows=json.loads(DATA.with_name('learning_authored_m1_unit2.json').read_text(encoding='utf-8'))
 entries=[('unit2',i,r) for i,r in enumerate(rows) if r['type_code']==code]
 accepted=list(_authored_items(entries,[]))
 assert len(accepted)==6,code
 assert len({gen.signature(x['target_text']) for x in accepted})==6
 assert all(x['source_kind']=='authored' and not x.get('question_filename') for x in accepted)

@pytest.mark.parametrize('code,values',[
 ('7103006',{'B':10}),('7103054',{'A':3,'B':5,'C':6}),('7103056',{'A':3,'B':5,'C':3,'D':7}),('7103065',{'A':8,'C':18}),('7103066',{'A':3,'B':5,'C':9}),('7103067',{'A':3,'B':5,'C':6}),('7103070',{'A':9,'B':3}),('7103074',{'A':800,'B':100}),('7103077',{'A':5,'B':3,'C':9}),('7103078',{'A':3,'B':9}),('7103080',{'A':3,'B':9,'C':2}),('7103083',{'A':3,'B':9,'C':12}),('7103084',{'A':5,'B':3,'C':90}),('7103085',{'A':9,'B':5,'C':90}),('7103086',{'A':3,'B':5,'C':9,'D':80}),('7103087',{'A':11})])
def test_impossible_conditions_fail_closed(code,values):
 t=ROWS[code]['texts'][0].format(**values)
 assert read_unit2(t) is None
 assert gen.profile(t,code) is None

def test_unknown_conditions_are_never_invented():
 assert read_unit2('그림과 같은 도형에서 x의 값을 구하여라.') is None
 assert read_unit2(text('7103072')+' 단, 세로는 알 수 없다.') is None
 assert gen.profile('어떤 나이 문제이다.','7103066') is None

@pytest.mark.parametrize('code',['7103004','7103039','7103055','7103066','7103086'])
def test_complete_api_cycle_and_helped_reviews_end_after_three(study,code):
 client,_,clock,database=study;target=text(code)
 original=new_tutor(client,target)
 done,_=turn(client,original['id'],lines=checked_solution(target,code));assert done['state']['solved']
 response=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={});assert response.status_code==200,response.text
 path=next_activity(client,response.json())
 for phase in ('practice','independent','review','review','review'):
  if phase=='review':
   clock['now']=learning_paths._time(path['review_due_at'])+timedelta(days=1)
   path=next_activity(client,read(client,path))
  session=internal(client,path,database);assert session['attempt_mode']==phase
  assert session['learning_context']['type_code']==code
  if phase=='review':
   hinted,_=turn(client,session['id'],intent='hint');assert hinted['state']['assisted']
  solved,_=turn(client,session['id'],lines=checked_solution(session['target_text'],code));assert solved['state']['solved']
  path=read(client,path)
  if phase=='practice':path=next_activity(client,path)
 assert path['status']=='completed' and path['review_count']==3 and path['review_due_at'] is None

def test_generation_failure_uses_verified_same_type_reserve(study,monkeypatch):
 client,_,_,database=study;code='7103086';target=text(code)
 original=new_tutor(client,target);turn(client,original['id'],lines=checked_solution(target,code))
 path=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={}).json()
 monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
 path=next_activity(client,path);session=internal(client,path,database)
 assert session['learning_context']['type_code']==code
 assert not session['learning_context'].get('adaptive')
 assert checked_solution(session['target_text'],code)


@pytest.mark.parametrize('code,expected',[('7103075','35/3'),('7103078','9/4'),('7103083','1'),('7103084','36')])
def test_additional_application_directions(code,expected):
 r=ROWS[code];target=r['texts'][2].format(**r['seeds']);p=read_unit2(target)
 assert p is not None and p.answer==expected
 assert checked_solution(target,code)==p.example_solution
 assert gen.profile(target,code)
 assert gen.describe(target,code)['semantic']!=gen.describe(text(code),code)['semantic']

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_new_family_wrong_line_is_red_feedback_only_until_explicit_hint(mode):
 class NoModel:
  def generate(self,*args,**kwargs):raise AssertionError('Implicit model/hint call')
 target=text('7103067')
 session={'id':'unit2-help','input_version_number':1,'subject':'mathematics','target_text':target,'source_text':target,'attempt_mode':mode}
 request={'intent':'submit','student_text':'','steps':[{'id':'bad','text':'3x+5=27','state':'active'}]}
 output=run_turn(session,{},[],request,model_client=NoModel())
 assert output['response']['action']=='retry'
 assert output['response']['verification']['first_error_step_id']=='bad'
 assert not output['state']['assisted'] and output['state']['hint_count']==0
 from test_tutor_policy import Model
 request['intent']='hint'
 helped=run_turn(session,output['state'],[],request,model_client=Model())
 assert helped['state']['assisted'] and helped['state']['hint_count']==1


def test_constrained_quantity_and_clock_types_do_not_claim_impossible_growth():
 for code in ('7103065','7103087'):
  origin=gen.profile(text(code),code)
  chosen,decision=gen.policy(origin,None,'independent','practice',1)
  assert chosen==origin and decision=='maintain_ceiling'
 for code in ('7103077','7103084','7103085','7103086'):
  origin=gen.profile(text(code),code)
  chosen,decision=gen.policy(origin,None,'independent','practice',1)
  assert sum(a!=b for a,b in zip(origin['widths'],chosen['widths']))==1


def test_coefficient_pair_order_and_separate_lines_are_equivalent():
 p=read_unit2(text('7103039'));resolved=set()
 assert p.check_step('a=3',resolved,require_reasoning=True)[:2]==(True,False)
 assert p.check_step('b=5',resolved,require_reasoning=True)[:2]==(True,True)
 assert p.check_step('b=5, a=3',resolved,require_reasoning=True)[:2]==(True,True)
 assert not p.check_step('b=3, a=5',resolved)[0]


def test_omission_does_not_accept_the_original_division_symbol_as_completion():
 p=read_unit2(text('7103003'));resolved={'unit2_evidence'}
 assert p.check_step('x÷3',resolved,require_reasoning=True)[1] is False
 assert p.check_step('x/3',resolved,require_reasoning=True)[1] is True
