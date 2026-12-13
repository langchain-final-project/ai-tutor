"""Exact generation, policy, graph integrity and shared API lifecycle regressions."""
import copy
import json
from fractions import Fraction

import pytest

from app.tutor import adaptive_linear as gen
from app.tutor.step_verifier import _equation, _equation_sides


def base(family='integer', **values):
    return dict(family=family, both_sides=False, negative_coefficient=False, one_operation=False, **values)


@pytest.mark.parametrize('code,text', [('7103042','3x=12'),('7103047','2x+6=12'),('7103048','3(x-2)=12'),
    ('7103049','0.2x+0.6=1.2'),('7103050','x/3+2=5'),('7103051','0.5x+1/3=11/6')])
def test_generation_is_bounded_exact_distinct_and_linked(code, text):
    origin = gen.profile(text, code)
    seen = [text]
    for i in range(35):
        item = gen.generate(code=code,origin=origin,previous=origin,result='independent',mode='independent',
            review_round=1,seen=seen,seed=str(i))
        assert item is not None
        target, metadata = item['target_text'], item['adaptive']
        assert gen.signature(target) not in {gen.signature(t) for t in seen}
        root = _equation(target,'x')['root']
        assert root is not None and root.denominator == 1
        assert _equation(metadata['expected_answer'],'x')['root'] == root
        assert metadata['concept_ids'] == gen.load_graph()['types'][code]['concept_ids']
        assert item['type_code'] == code
        assert metadata['example_solution'][-1] == metadata['expected_answer']
        seen.append(target)


def test_mappings_and_graph_references_match_actual_concepts():
    graph = gen.load_graph()
    assert len(graph['types']) == 6
    assert 'm1.s1.u03.c016' in graph['types']['7103047']['reachable_concepts']
    assert 'm1.s1.u03.c007' in graph['types']['7103048']['concept_ids']


def test_only_one_difficulty_feature_changes_and_help_never_escalates():
    origin = base()
    upgraded, reason = gen.policy(origin, origin, 'independent', 'independent', 1)
    assert sum(origin[k] != upgraded[k] for k in origin) == 1
    assert upgraded['both_sides'] and reason == 'add_variable_side'
    for result in ['unknown','assisted','self_corrected']:
        assert gen.policy(origin, origin, result, 'independent', 1)[0] == origin
    negative = dict(upgraded,negative_coefficient=True)
    reduced, _ = gen.policy(origin,negative,'repeated_error','practice',1)
    assert reduced == negative


def test_review_resets_to_original_then_adapts_to_prior_review():
    origin=base()
    harder=dict(origin,both_sides=True,negative_coefficient=True)
    assert gen.policy(origin,harder,'independent','review',1) == (origin,'review_baseline')
    second,_=gen.policy(origin,origin,'independent','review',2)
    assert second['both_sides'] and not second['negative_coefficient']
    third,_=gen.policy(origin,second,'assisted','review',3)
    assert third == second
    item=gen.generate(code='7103047',origin=origin,previous=second,result='independent',mode='review',review_round=3,seen=[],seed='transfer')
    assert item['adaptive']['transfer'] is True and item['adaptive']['review_round'] == 3
    assert item['adaptive']['profile'] == second


def test_attempts_are_bounded_deterministic_and_reject_degenerate_work(monkeypatch):
    args=dict(code='7103047',origin=base(),previous=None,result='unknown',mode='practice',review_round=1,seen=[],seed='fixed')
    first=gen.generate(**args)
    assert first == gen.generate(**args)
    calls=[]
    def invalid(*args):
        calls.append(1)
        return '0x=0',Fraction(2),'bad'
    monkeypatch.setattr(gen,'draft',invalid)
    assert gen.generate(**args) is None
    assert len(calls) == gen.MAX_TRIES
    assert gen.profile('2x=3','7103047') is None
    assert gen.profile('x+1=x+2','7103047') is None
    assert gen.profile('x+1=2','unsupported') is None


def test_duplicate_normalization_and_invalid_graph_fail_closed(tmp_path,monkeypatch):
    assert gen.signature('2x+6=12') == gen.signature('12=2x+6') == gen.signature('4y+12=24')
    monkeypatch.setenv('DIDGO_CONCEPT_BANK_DIR',str(tmp_path))
    with pytest.raises(OSError):
        gen.load_graph()


def test_performance_never_infers_mastery_from_a_hint_or_network_failure():
    def session(events,**state):
        return {'events':events,'state':state}
    correct={'intent':'submit','response':{'tool_supported':True,'verification':{'judgement':'correct','completion':'complete'}}}
    wrong={'intent':'submit','response':{'verification':{'judgement':'incorrect','completion':'incomplete'}}}
    assert gen.performance(session([correct],solved=True)) == 'independent'
    assert gen.performance(session([wrong,correct],solved=True)) == 'self_corrected'
    assert gen.performance(session([{'intent':'hint','response':{}},correct],solved=True)) == 'independent'
    assert gen.performance(session([{'intent':'hint','response':{'action':'first_hint'}},correct],solved=True)) == 'assisted'
    assert gen.performance(session([correct],solved=True,answer_revealed=True)) == 'answer_seen'
    assert gen.performance(session([wrong,wrong])) == 'repeated_error'
    assert gen.performance(session([])) == 'unknown'


# Real session APIs, temporary database, synthetic model. No live student data.
from test_mobile_reviews import study, adopt, submit
from test_learning_paths import next_activity, read


def internal(client,path,database):
    from app.db.solution_records import solution_connection
    from app.db import tutor_sessions
    with solution_connection(database) as connection:
        return tutor_sessions.snapshot(connection,session_id=path['active_session_id'],
            owner_id=client.get('/me').json()['user_id'],include_diagnostics=True)


def test_shared_flow_generates_persists_hides_answers_and_completes_three_reviews(study):
    from datetime import timedelta
    from app.db import learning_paths
    client,path,clock,database=study
    path=next_activity(client,adopt(client,path))
    first=internal(client,path,database)
    metadata=first['learning_context']['adaptive']
    assert path['history'][-1]['source_question_id'].startswith('generated-linear:')
    public=client.get(f"/tutor-sessions/{first['id']}").json()
    assert 'adaptive' not in public['learning_context']
    frozen=first['target_text']
    assert read(client,path)['history'][-1]['target_text'] == frozen
    assert client.post(f"/learning-paths/{path['id']}/next",json={'expected_revision':path['revision']-1}).status_code == 409
    path,_=submit(client,path)
    path=next_activity(client,path)
    assert internal(client,path,database)['learning_context']['adaptive']['decision'] in {'add_constant','add_variable_side','add_negative_coefficient','maintain_ceiling'}
    path,_=submit(client,path)
    assert path['phase'] == 'review_due' and path['review_count'] == 0
    for round_number,interval in [(1,1),(2,3),(3,7)]:
        assert learning_paths._time(path['review_due_at']) == clock['now']+timedelta(days=interval)
        clock['now']+=timedelta(days=interval)
        path=next_activity(client,path)
        review_meta=internal(client,path,database)['learning_context']['adaptive']
        assert review_meta['review_round'] == round_number
        if round_number==1:
            assert review_meta['profile'] == metadata['origin_profile']
        path,_=submit(client,path)
        assert path['review_count'] == round_number
    assert path['status'] == 'completed' and path['review_due_at'] is None
    assert client.post(f"/learning-paths/{path['id']}/next",json={'expected_revision':path['revision']}).status_code == 409


def test_failed_generation_uses_existing_same_type_db_selection(study,monkeypatch):
    client,path,_,_=study
    monkeypatch.setattr(gen,'generate',lambda **kwargs:None)
    path=next_activity(client,adopt(client,path))
    assert not path['history'][-1]['source_question_id'].startswith('generated-linear:')
    session=client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert session['type_match']['selected_type']['source_topic_code'] == path['type']['code']


def test_missing_graph_falls_back_without_breaking_existing_paths(study,monkeypatch,tmp_path):
    client,path,_,_=study
    monkeypatch.setenv('DIDGO_CONCEPT_BANK_DIR',str(tmp_path))
    path=next_activity(client,adopt(client,path))
    assert path['active_session_id'] is not None
    assert not path['history'][-1]['source_question_id'].startswith('generated-linear:')


def test_graph_template_gate_and_negative_upgrade(monkeypatch):
    origin=gen.profile('2x+3=17','7103047')
    previous=dict(origin,both_sides=True)
    for seed in range(100):
        item=gen.generate(code='7103047',origin=origin,previous=previous,result='independent',
            mode='independent',review_round=1,seen=[],seed=str(seed))
        assert item is not None
        assert item['adaptive']['decision'] == 'add_negative_coefficient'
        assert set(item['adaptive']['required_concept_ids']) <= set(item['adaptive']['graph_concepts'])
        left,right=_equation_sides(item['target_text'],'x')
        assert right.coefficient < 0 < left.coefficient
    graph=copy.deepcopy(gen.load_graph())
    graph['types']['7103047']['template_ids']=[]
    monkeypatch.setattr(gen,'load_graph',lambda:graph)
    assert gen.generate(code='7103047',origin=origin,previous=previous,result='independent',
        mode='independent',review_round=1,seen=[],seed='blocked') is None


def test_generated_path_listing_reads_history_once_per_request(study,monkeypatch):
    from app.db import learning_paths
    from test_learning_paths import new_tutor, start
    client,path,_,_=study
    start(client,new_tutor(client,'5x-2=38'))
    original=learning_paths._adaptive_history
    calls=[]
    def record(connection,owner_id):
        calls.append(owner_id)
        return original(connection,owner_id)
    monkeypatch.setattr(learning_paths,'_adaptive_history',record)
    for count in (1,2):
        response=client.get('/learning-paths')
        assert response.status_code == 200 and len(response.json()) == 2
        assert all(p['next_action']['available'] for p in response.json())
        assert len(calls) == count


def test_availability_before_a_path_exists_is_read_only_and_generates(study):
    from test_learning_paths import new_tutor
    client,_,_,_=study
    source=new_tutor(client,'3x+2=17')
    url=f"/tutor-sessions/{source['id']}/learning-availability"
    before=client.get('/learning-paths').json()
    first=client.get(url)
    assert first.status_code == 200 and first.json()['available'] is True
    assert client.get(url).json() == first.json()
    assert client.get('/learning-paths').json() == before
    assert client.get(f"/tutor-sessions/{source['id']}/learning-path").status_code == 404


def test_line_by_line_correct_work_upgrades_and_schedules_review(study):
    from test_learning_paths import new_tutor,turn,start,equation_work
    client,_,_,database=study
    source=new_tutor(client,'2x+3=17')
    partial,_=turn(client,source['id'],lines=('2x=14',))
    assert partial['state']['hint_count'] == 0
    solved,_=turn(client,source['id'],lines=('2x=14','x=7'))
    assert solved['state']['solved'] and not solved['state']['assisted']
    path=next_activity(client,start(client,source))
    generated=internal(client,path,database)
    assert generated['learning_context']['adaptive']['decision'] == 'add_variable_side'
    from app.tutor.step_verifier import _equation
    for mode in ('practice','independent'):
        target=path['history'][-1]['target_text']
        lines=equation_work(target,_equation(target,'x')['root'])
        for end in range(1,len(lines)+1):
            result,_=turn(client,path['active_session_id'],lines=lines[:end])
            assert result['state']['hint_count'] == 0 and not result['state']['assisted']
            if result['state']['solved']:
                break
        path=read(client,path)
        if mode=='practice':
            path=next_activity(client,path)
            assert internal(client,path,database)['learning_context']['adaptive']['decision'] == 'add_negative_coefficient'
    assert path['phase'] == 'review_due' and path['review_due_at']


def test_hinted_reviews_finish_after_three_without_independent_claim(study):
    from datetime import timedelta
    client,path,clock,database=study
    path=next_activity(client,adopt(client,path))
    path,_=submit(client,path)
    path=next_activity(client,path)
    path,_=submit(client,path)
    for round_number,interval in [(1,1),(2,3),(3,7)]:
        clock['now']+=timedelta(days=interval)
        path=next_activity(client,path)
        session=internal(client,path,database)
        from test_learning_paths import turn
        turn(client,session['id'],intent='hint')
        path,_=submit(client,path)
        solved=client.get(f"/tutor-sessions/{session['id']}").json()
        assert solved['state']['assisted'] and not solved['state']['independent_verified']
        assert path['review_count'] == round_number
        assert path['history'][-1]['outcome']['code'] == 'review_assisted_complete'
        assert path['mobile_review']['last_completed_session_id'] == session['id']
        from test_mobile_reviews import complete
        assert complete(client,path,session['id']).status_code == 200
    assert path['status'] == 'completed' and path['review_due_at'] is None


def test_self_correction_holds_then_clean_success_increases_one_feature():
    origin=base()
    same,decision=gen.policy(origin,origin,'self_corrected','practice',1)
    assert same == origin and decision == 'maintain'
    harder,_=gen.policy(origin,same,'independent','independent',1)
    assert sum(same[k] != harder[k] for k in same) == 1


def test_real_retries_preserve_lines_without_help_and_hold_next_difficulty(study):
    from test_learning_paths import turn
    client,path,clock,database=study
    path=next_activity(client,adopt(client,path))
    session=internal(client,path,database)
    original=session['learning_context']['adaptive']['profile']
    for _ in range(2):
        wrong,_=turn(client,session['id'],lines=('x=9999',))
        assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
        assert not wrong['state']['assisted'] and wrong['state']['hint_count'] == 0
    path,_=submit(client,path)
    path=next_activity(client,path)
    metadata=internal(client,path,database)['learning_context']['adaptive']
    assert metadata['performance'] == 'self_corrected'
    assert metadata['profile'] == original and metadata['decision'] == 'maintain'
