"""Course-wide coverage audit, exact template constraints, API and fallback checks."""
from copy import deepcopy
from collections import Counter,defaultdict,deque
from datetime import timedelta
import json

import pytest
from app.tutor import adaptive_m1_foundations as gen
from app.tutor import adaptive_linear,adaptive_number_theory
from app.tutor.adaptive_m1_proofs import checked_solution
from app.db import learning_paths
from test_mobile_reviews import study
from test_adaptive_linear import internal
from test_learning_paths import new_tutor,turn,next_activity,read


def source(code):
    graph=gen.load_graph()
    return graph['templates'][graph['types'][code]['template_ids'][0]]['source_text']


def test_entire_scope_and_every_reference_is_valid_and_gaps_are_explicit():
    graph=gen.load_graph()
    assert len(graph['concepts'])==73 and len(graph['types'])==157
    assert {c for c,n in graph['types'].items() if n['delivery']=='foundations_templates'}==gen.SUPPORTED
    assert {c for c,n in graph['types'].items() if n['delivery']=='linear_templates'}==adaptive_linear.SUPPORTED
    assert {c for c,n in graph['types'].items() if n['delivery']=='number_theory_templates'}==adaptive_number_theory.SUPPORTED
    for c,n in graph['types'].items():
        if n['delivery']=='verifier_extension_required':
            from app.tutor.learning_catalog import TYPES
            assert c not in TYPES
            assert not n['existing_catalog'] and not n['template_ids']
        elif n['delivery']=='existing_db':
            assert n['existing_catalog'] and not n['template_ids']
    indegree={c['concept_id']:0 for c in graph['concepts']};children=defaultdict(list)
    for e in graph['edges']:
        indegree[e['to']]+=1;children[e['from']].append(e['to'])
    queue=deque(c for c,d in indegree.items() if d==0);visited=[]
    while queue:
        node=queue.popleft();visited.append(node)
        for child in children[node]:
            indegree[child]-=1
            if indegree[child]==0:queue.append(child)
    assert len(visited)==73


@pytest.mark.parametrize('code',sorted(gen.SUPPORTED))
def test_every_enabled_family_produces_exact_new_proof_without_changing_goal(code):
    text=source(code);origin=gen.profile(text,code)
    assert origin is not None
    created=[];seen=[text]
    for seed in range(3):
        item=gen.generate(code=code,origin=origin,previous=None,result='self_corrected',
            mode='practice',review_round=1,seen=seen,seed=str(seed))
        if item is None:continue
        assert item['adaptive']['performance']=='self_corrected'
        assert item['adaptive']['decision']=='maintain'
        assert item['adaptive']['profile']['widths']==origin['widths']
        assert gen.describe(item['target_text'],code)['semantic']==origin['semantic']
        assert gen.signature(item['target_text']) not in {gen.signature(t) for t in seen}
        assert checked_solution(item['target_text'],code)==item['adaptive']['example_solution']
        assert item['adaptive']['concept_ids']==gen.load_graph()['types'][code]['concept_ids']
        seen.append(item['target_text']);created.append(item)
    assert created,code


def test_policy_only_increases_one_parameter_after_clean_success():
    origin=gen.profile(source('7102018'),'7102018');before=deepcopy(origin)
    for result in ('unknown','self_corrected','assisted','answer_seen','repeated_error'):
        assert gen.policy(origin,None,result,'practice',1)==(origin,'maintain')
    harder,decision=gen.policy(origin,None,'independent','independent',1)
    assert decision=='increase_one_parameter'
    assert sum(a!=b for a,b in zip(harder['widths'],origin['widths']))==1
    assert harder['semantic']==origin['semantic'] and harder['template']==origin['template']
    assert gen.policy(origin,harder,'independent','review',1)==(origin,'review_baseline')
    assert origin==before


def test_bounded_generation_and_invalid_graph_cannot_bypass_verification(tmp_path,monkeypatch):
    text=source('7102018');origin=gen.profile(text,'7102018')
    monkeypatch.setattr(gen,'MAX_TRIES',3)
    monkeypatch.setattr(gen,'checked_solution',lambda *args:None)
    assert gen.generate(code='7102018',origin=origin,previous=None,result='independent',
        mode='practice',review_round=1,seen=[text],seed='invalid') is None
    broken=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
    broken['types']['7102018']['concept_ids']=['m1.s1.u02.c999']
    file=tmp_path/'broken.json';file.write_text(json.dumps(broken),encoding='utf-8')
    monkeypatch.setattr(gen,'GRAPH',file)
    assert gen.profile(text,'7102018') is None


def test_exponents_identities_and_goals_are_structural_constants():
    text='식 2x^3+1의 차수를 구하여라.'
    spec=gen.describe(text,'7103023')
    assert '3' not in spec['parameters'] and '1' not in spec['parameters']
    candidate=gen._instantiate(spec,__import__('random').Random(1))
    assert '^3' in candidate and '+1' in candidate
    assert gen.describe(candidate,'7103023')['semantic']==spec['semantic']


def test_transfer_uses_approved_peer_or_db_rather_than_claiming_a_format_change():
    code='7103016';origin=gen.profile(source(code),code)
    item=gen.generate(code=code,origin=origin,previous=origin,result='independent',
        mode='review',review_round=3,seen=[origin['template']],seed='transfer')
    if item is not None:
        assert item['adaptive']['transfer']
        assert gen.skeleton(item['adaptive']['profile']['template'])!=gen.skeleton(origin['template'])
        assert item['adaptive']['profile']['semantic']==origin['semantic']
    else:
        assert gen.policy(origin,origin,'independent','review',3)[1]=='change_presentation'


@pytest.mark.parametrize('code',['7101008','7101022','7102018','7102020','7103016','7103028','7103032','7103064','7103079'])
def test_shared_api_keeps_steps_help_policy_and_finishes_three_reviews(study,code):
    client,_,clock,database=study
    text=source(code);original=new_tutor(client,text)
    done,_=turn(client,original['id'],lines=checked_solution(text,code))
    assert done['state']['solved']
    response=client.post(f"/tutor-sessions/{original['id']}/learning-path",json={})
    assert response.status_code==200,response.text
    path=response.json();assert path['type']['code']==code
    path=next_activity(client,path)
    seen={gen.signature(text)}
    for phase in ('practice','independent','review','review','review'):
        if phase=='review':
            clock['now']=learning_paths._time(path['review_due_at'])+timedelta(days=1)
            path=next_activity(client,read(client,path))
        session=internal(client,path,database)
        assert session['attempt_mode']==phase
        metadata=session['learning_context'].get('adaptive')
        if metadata:
            assert metadata['version']==gen.VERSION
        else:
            # Bounded generation may legitimately exhaust a narrow numeric family.
            assert path['type']['code']==code
            assert not session['learning_context'].get('adaptive')
        key=gen.signature(session['target_text'])
        if key in seen:
            assert phase=='review' and not path['history'][-1]['is_new_question'] and metadata is None
        else:
            seen.add(key)
        if phase=='review':turn(client,session['id'],intent='hint')
        actual_code=session['learning_context']['type_code']
        assert actual_code==code or {actual_code,code}=={'7103032','7103033'}
        steps=checked_solution(session['target_text'],actual_code);assert steps
        solved,_=turn(client,session['id'],lines=steps)
        assert solved['state']['solved']
        public=client.get(f"/tutor-sessions/{session['id']}").json()
        assert 'adaptive' not in public['learning_context']
        path=read(client,path)
        if phase=='practice':path=next_activity(client,path)
        if phase=='review':assert path['history'][-1]['outcome']['code']=='review_assisted_complete'
    assert path['review_count']==3 and path['status']=='completed' and path['review_due_at'] is None


@pytest.mark.parametrize('code',['7102018','7103016','7103032'])
def test_real_db_fallback_when_new_template_is_unavailable(study,monkeypatch,code):
    client,_,clock,database=study;text=source(code)
    initial=new_tutor(client,text);turn(client,initial['id'],lines=checked_solution(text,code))
    path=client.post(f"/tutor-sessions/{initial['id']}/learning-path",json={}).json()
    monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
    path=next_activity(client,path)
    session=internal(client,path,database)
    assert not session['learning_context'].get('adaptive')
    assert path['type']['code']==code



def test_new_valid_source_syntax_does_not_claim_unrelated_catalog_provenance():
    code='7102018';origin=gen.profile('2+3',code)
    assert origin is not None
    item=gen.generate(code=code,origin=origin,previous=origin,result='self_corrected',
        mode='practice',review_round=1,seen=['2+3'],seed='source')
    assert item is not None
    meta=item['adaptive']
    if meta['template_origin']=='verified_student_source':
        assert meta['template_id'].startswith('M1-TYPED-7102018-')
    else:
        seed=gen.load_graph()['templates'][meta['template_id']]['source_text']
        assert gen.skeleton(seed)==gen.skeleton(origin['template'])


def test_cycle_in_prerequisites_fails_closed(tmp_path,monkeypatch):
    graph=json.loads(gen.GRAPH.read_text(encoding='utf-8'))
    edge=graph['edges'][0]
    graph['edges'].append({'from':edge['to'],'to':edge['from'],'kind':'prerequisite'})
    path=tmp_path/'cycle.json';path.write_text(json.dumps(graph),encoding='utf-8')
    monkeypatch.setattr(gen,'GRAPH',path)
    with pytest.raises(ValueError,match='cycle'):
        gen.load_graph()



def test_parameter_increase_does_not_change_multiple_repeated_conditions():
    origin=gen.profile('2+2','7102018')
    assert origin is not None
    chosen,decision=gen.policy(origin,None,'independent','independent',1)
    assert chosen['widths']==origin['widths'] and decision=='maintain_ceiling'


def test_numeric_answer_sign_and_fraction_shape_are_preserved():
    assert gen.describe('2+3','7102018')['semantic'] != gen.describe('2-3','7102018')['semantic']
    a=gen.describe('x=2일 때, 3*x-2의 값을 구하여라.','7103016')
    b=gen.describe('x=2일 때, 3*x-9의 값을 구하여라.','7103016')
    assert a['semantic']!=b['semantic']



@pytest.mark.parametrize('code',['7102001','7103001','7103022','7103023','7103027'])
def test_larger_coefficients_are_not_claimed_as_harder_concept_classification(code):
    origin=gen.profile(source(code),code)
    assert origin['difficulty_rule']=='conceptual_hold'
    chosen,decision=gen.policy(origin,None,'independent','independent',1)
    assert chosen['widths']==origin['widths'] and decision=='maintain_ceiling'
