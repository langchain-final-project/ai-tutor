"""Exact unit-1 generation plus real shared-session progression and DB fallback."""
from datetime import timedelta
from math import gcd, lcm, prod

import pytest
from app.tutor import adaptive_number_theory as gen
from app.tutor.number_theory import read_number_theory, _prime_powers, _prime_product
from test_mobile_reviews import study
from test_learning_paths import new_tutor, turn, next_activity, read
from test_adaptive_linear import internal


def test_graph_matches_whole_unit_but_only_verified_templates_are_enabled():
    graph=gen.load_graph()
    assert len(graph['concepts'])==21 and len(graph['types'])==34
    enabled={code for code,node in graph['types'].items() if node['template_ids']}
    assert enabled==gen.SUPPORTED
    assert 'm1.s1.u01.c006' in graph['types']['7101015']['reachable_concepts']
    assert all(n['delivery']=='existing_db' for c,n in graph['types'].items() if c not in enabled)


@pytest.mark.parametrize('text,code',[
    ('60을 소인수분해하시오.','7101004'),
    ('18, 24의 최대공약수를 구하시오.','7101015'),
    ('42, 70, 105의 최대공약수를 구하시오.','7101015'),
])
def test_generation_is_exact_distinct_bounded_and_same_profile(text,code):
    origin=gen.profile(text,code)
    seen=[text]
    for index in range(12):
        item=gen.generate(code=code,origin=origin,previous=origin,result='self_corrected',
            mode='practice',review_round=1,seen=seen,seed=str(index))
        if item is None:
            # Exhaustion is an intentional bounded DB fallback, never a bad question.
            break
        parsed=gen.read_problem(item['target_text'])
        assert parsed.key not in {gen.signature(t) for t in seen}
        assert gen.profile(item['target_text'],code)==origin
        assert item['adaptive']['decision']=='maintain'
        if code=='7101004':
            assert prod(p**e for p,e in _prime_powers(parsed.values[0]))==parsed.values[0]
        else:
            assert int(item['adaptive']['expected_answer'])==gcd(*parsed.values)
        seen.append(item['target_text'])
    assert len(seen)>1


def test_only_clean_new_success_raises_one_feature_and_review_returns_to_baseline():
    origin=gen.profile('60을 소인수분해하시오.','7101004')
    for result in ('self_corrected','assisted','answer_seen','repeated_error','unknown'):
        assert gen.policy(origin,origin,result,'independent',1)==(origin,'maintain')
    raised,_=gen.policy(origin,origin,'independent','independent',1)
    assert sum(raised[k]!=origin[k] for k in origin)==1
    assert gen.policy(origin,raised,'independent','review',1)==(origin,'review_baseline')
    assert gen.policy(origin,raised,'independent','review',3)==(raised,'change_presentation')


def test_out_of_scope_or_exhausted_generation_falls_back(monkeypatch):
    assert gen.profile('37을 소인수분해하시오.','7101004') is None
    assert gen.profile('최소공배수가 12인 두 자연수의 공배수 중 100 이하인 것의 개수를 구하여라.','7101022') is None
    origin=gen.profile('60을 소인수분해하시오.','7101004')
    monkeypatch.setattr(gen,'MAX_TRIES',0)
    assert gen.generate(code='7101004',origin=origin,previous=None,result='independent',
        mode='practice',review_round=1,seen=[],seed='bounded') is None


def solved_lines(target):
    parsed=gen.read_problem(target)
    if parsed.type_code in ('7101004','7101015'):
        lines=[f'{n}={_prime_product(n)}' for n in parsed.values]
        return tuple(lines+([f'최대공약수={gcd(*parsed.values)}'] if parsed.type_code=='7101015' else []))
    if parsed.type_code=='7101020':
        return tuple([f'{n}={_prime_product(n) or 1}' for n in parsed.values]+[f'최소공배수={parsed.answer}'])
    basis=parsed.basis
    answer=', '.join(map(str,parsed.answer)) if isinstance(parsed.answer,tuple) else str(parsed.answer)
    return (f'{basis}={_prime_product(basis) or 1}',answer)



@pytest.mark.parametrize('text',['60을 소인수분해하시오.','18, 24의 최대공약수를 구하시오.',
    '36의 약수를 모두 구하여라.','36의 약수의 개수를 구하여라.',
    '두 수 24, 36의 공약수를 모두 구하여라.','두 수 12, 18의 최소공배수를 구하여라.'])
def test_real_shared_flow_generates_and_finishes_three_hinted_reviews(study,text):
    client,_,clock,database=study
    source=new_tutor(client,text)
    source,_=turn(client,source['id'],lines=solved_lines(text))
    response=client.post(f"/tutor-sessions/{source['id']}/learning-path",json={})
    assert response.status_code==200,response.text
    path=response.json()
    path=next_activity(client,path)
    used={gen.signature(text)}
    for mode in ('practice','independent','review','review','review'):
        if mode=='review':
            clock['now']=__import__('app.db.learning_paths',fromlist=['_time'])._time(path['review_due_at'])+timedelta(days=1)
            path=next_activity(client,read(client,path))
        session=internal(client,path,database)
        assert session['attempt_mode']==mode
        assert session['learning_context']['adaptive']['version']==gen.VERSION
        key=gen.signature(session['target_text'])
        assert key not in used
        used.add(key)
        public=client.get(f"/tutor-sessions/{session['id']}").json()
        assert 'adaptive' not in public['learning_context']
        if mode=='review':
            turn(client,session['id'],intent='hint')
        checked,_=turn(client,session['id'],lines=solved_lines(session['target_text']))
        assert checked['state']['solved']
        path=read(client,path)
        if mode=='practice':
            path=next_activity(client,path)
        elif mode=='review':
            assert path['history'][-1]['outcome']['code']=='review_assisted_complete'
    assert path['review_count']==3 and path['status']=='completed'
    assert path['review_due_at'] is None


@pytest.mark.parametrize('text,code',[('60을 소인수분해하시오.','7101004'),
    ('48의 약수를 모두 구하여라.','7101009'),('48의 약수의 개수를 구하여라.','7101010'),
    ('두 수 24, 36의 공약수를 모두 구하여라.','7101016'),
    ('두 수 12, 18의 최소공배수를 구하여라.','7101020')])
def test_actual_db_fallback_when_templates_cannot_generate(study,monkeypatch,text,code):
    client,_,clock,database=study
    source=new_tutor(client,text)
    turn(client,source['id'],lines=solved_lines(source['target_text']))
    path=client.post(f"/tutor-sessions/{source['id']}/learning-path",json={}).json()
    monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
    path=next_activity(client,path)
    session=internal(client,path,database)
    assert not session['learning_context'].get('adaptive')
    assert gen.read_problem(session['target_text']).type_code==code


@pytest.mark.parametrize('text,code',[
    ('36의 약수를 모두 구하여라.','7101009'),
    ('36의 약수의 개수를 구하여라.','7101010'),
    ('2^2×3^2의 약수의 개수를 구하여라.','7101010'),
    ('최대공약수가 12인 두 자연수의 공약수를 모두 구하여라.','7101016'),
    ('최대공약수가 2^2×3인 두 자연수의 공약수의 개수를 구하여라.','7101016'),
    ('두 수 24, 36의 공약수의 개수를 구하여라.','7101016'),
    ('두 수 12, 18의 최소공배수를 구하여라.','7101020'),
    ('세 수 6, 10, 14의 최소공배수를 구하여라.','7101020'),
])
def test_new_templates_preserve_goal_profile_and_exact_answer(text,code):
    origin=gen.profile(text,code)
    assert origin is not None
    seen=[text]
    for i in range(8):
        item=gen.generate(code=code,origin=origin,previous=origin,result='assisted',
            mode='practice',review_round=1,seen=seen,seed=str(i))
        if item is None:
            break
        parsed=gen.read_problem(item['target_text'])
        assert gen.profile(item['target_text'],code)==origin
        assert parsed.key not in {gen.signature(t) for t in seen}
        expected=', '.join(map(str,parsed.answer)) if isinstance(parsed.answer,tuple) else str(parsed.answer)
        assert item['adaptive']['expected_answer']==expected
        if code=='7101020':
            assert int(expected)==lcm(*parsed.values)
        seen.append(item['target_text'])
    assert len(seen)>1


def test_previous_v1_profile_remains_usable():
    origin=gen.profile('60을 소인수분해하시오.','7101004')
    old={k:v for k,v in origin.items() if k not in {'goal','given_factorization'}}
    assert gen.policy(origin,old,'self_corrected','practice',1)==(origin,'maintain')


@pytest.mark.parametrize('text,code',[
    ('36의 약수를 모두 구하여라.','7101009'),
    ('36의 약수의 개수를 구하여라.','7101010'),
    ('최대공약수가 12인 두 자연수의 공약수의 개수를 구하여라.','7101016'),
    ('두 수 12, 18의 최소공배수를 구하여라.','7101020')])
def test_third_review_changes_presentation_after_clean_success(text,code):
    origin=gen.profile(text,code)
    item=gen.generate(code=code,origin=origin,previous=origin,result='independent',
        mode='review',review_round=3,seen=[text],seed='transfer')
    assert item is not None
    meta=item['adaptive']
    assert meta['decision']=='change_presentation' and meta['transfer']
    assert meta['profile']['goal']==origin['goal']
    if code!='7101020':
        assert meta['profile']['given_factorization'] != origin['given_factorization']
