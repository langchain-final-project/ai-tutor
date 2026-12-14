"""Trusted recorded evidence: stable classification, privacy and real shared cycles."""
from copy import deepcopy
from datetime import timedelta
import json
import pytest
from app.tutor.learning_evidence import build_learning_evidence,performance_from_evidence,SCHEMA_VERSION
from app.tutor import adaptive_linear,adaptive_functions,adaptive_systems,adaptive_inequalities
from app.tutor.adaptive_m1_proofs import checked_solution
from app.db import learning_paths,tutor_sessions
from app.db.solution_records import solution_connection
from test_mobile_reviews import study
from test_learning_paths import new_tutor,turn,next_activity,read,equation_work
from test_adaptive_linear import internal


def event(intent='submit',*,id=1,judgement='correct',completion='complete',supported=True,action='complete',**extra):
    check={'judgement':judgement,'completion':completion,'first_error_step_id':'bad' if judgement=='incorrect' else None,
           'earliest_unresolved_step_id':None,'reason_code':'recorded-code','verifier_version':'recorded-verifier',
           'input_fingerprint':'stored-fingerprint','steps':[]}
    return dict(id=id,intent=intent,response={'action':action,'tool_supported':supported,'verification':check},**extra)


def sample(events=None,**state):
    return {'id':7,'submission_id':8,'input_version_number':2,'revision':3,'input_kind':'text',
            'attempt_mode':'independent','target_text':'2x+3=17',
            'state':dict({'solved':True},**state),'events':events if events is not None else [event()]}


@pytest.mark.parametrize('events,state,result',[
    ([],{},'unknown'),([event()],{},'independent'),
    ([event(completion='incomplete')],{'solved':False},'unknown'),
    ([event(supported=False)],{},'unknown'),
    ([event(judgement='incorrect',completion='incomplete'),event(id=2)],{},'self_corrected'),
    ([event(judgement='incorrect'),event(id=2,judgement='incorrect')],{'solved':False},'repeated_error'),
    ([event('hint',action='first_hint'),event(id=2)],{},'assisted'),
    ([event('more_help',action='guide'),event(id=2)],{},'assisted'),
    ([event('answer',action='answer'),event(id=2)],{'answer_revealed':True},'answer_seen'),
    ([event('hint',action='ask_confirmation'),event(id=2)],{},'independent'),
    ([event()],{'hint_count':1},'assisted'),([event()],{'assisted':True},'assisted'),
    ([event(judgement='undetermined',completion='incomplete')],{'solved':False},'unknown'),
])
def test_same_recorded_facts_produce_same_performance_in_all_modules(events,state,result):
    session=sample(events);session['state'].update(state)
    evidence=build_learning_evidence(session)
    assert evidence['outcome']['performance']==result
    assert performance_from_evidence(evidence)==result
    for module in (adaptive_linear,adaptive_functions,adaptive_systems,adaptive_inequalities):assert module.performance(session)==result


def test_correct_partial_submissions_are_not_false_errors_or_help():
    s=sample([event(completion='incomplete'),event(id=2,completion='incomplete'),event(id=3)],attempts=3,independent_verified=True)
    e=build_learning_evidence(s)
    assert e['history']['submit_count']==e['history']['recorded_attempt_count']==3
    assert e['history']['first_submit_completion']=='incomplete'
    assert e['history']['incorrect_submit_count']==0 and e['outcome']['performance']=='independent'


def test_requests_responses_state_and_screen_display_are_distinct():
    s=sample([event('hint',action='ask_confirmation'),event(id=2)],hint_count=0)
    e=build_learning_evidence(s)
    assert e['help']['hint_request_count']==1 and e['help']['hint_response_count']==0
    assert e['help']['recorded_hint_count']==0 and not e['help']['assistance_recorded']
    assert e['help']['hint_display_count'] is None and e['active_solve_seconds'] is None
    assert e['outcome']['performance']=='independent'  # A clarification request delivered no learning support.
    assert 'mastery_score' not in json.dumps(e)


def test_pending_failed_and_stale_requests_do_not_count_as_delivered_help():
    s=sample([event('hint',status='running'),event('answer',id=2,status='failed'),event(id=3)])
    e=build_learning_evidence(s)
    assert e['event_ids']==[3] and e['event_id']==3
    assert not e['help']['help_requested'] and not e['help']['answer_revealed']
    assert e['outcome']['performance']=='independent'


def test_legacy_help_is_retained_without_double_counting():
    e=build_learning_evidence(sample([event(action='error_hint'),event(id=2)],hint_count=4))
    assert e['help']['recorded_hint_count']==4 and e['help']['hint_response_count']==1
    assert e['outcome']['performance']=='assisted'


def test_correct_final_keeps_prior_error_only_in_history():
    wrong=event(judgement='incorrect',completion='incomplete');wrong['response']['verification']['steps']=[{'step_id':'bad','state':'active','judgement':'incorrect','reason_code':'system_condition_changed'}]
    e=build_learning_evidence(sample([wrong,event(id=2)]))
    assert e['verification']['first_error_step_id'] is None
    assert e['history']['errors'][0]['step_id']=='bad'
    assert e['history']['errors'][0]['reason_code']=='system_condition_changed'
    assert e['history']['errors'][0]['concept_ids']==[] and e['focus_concept_ids']==[]
    assert e['outcome']['performance']=='self_corrected'


def test_only_the_existing_verified_rule_can_supply_kg_error_concepts():
    wrong=event(judgement='incorrect',completion='incomplete')
    wrong['response']['verification']['steps']=[{'step_id':'bad','state':'active','judgement':'incorrect','reason_code':'observed-sign-error'}]
    wrong['response']['evidence']={'target_side':'expression','concept_error':'negative_distribution_sign'}
    e=build_learning_evidence(sample([wrong],solved=False))
    assert e['focus_concept_ids']==['m1.s1.u03.c007']
    for change in ('unsupported','unresolved'):
        bad=deepcopy(wrong)
        if change=='unsupported':bad['response']['tool_supported']=False
        else:bad['response']['verification']['earliest_unresolved_step_id']='unknown'
        assert build_learning_evidence(sample([bad],solved=False))['focus_concept_ids']==[]


def test_mapping_does_not_promote_classifier_or_guess_missing_concepts():
    s=sample();s['type_match']={'is_provisional':True,'selected_type':{'source_topic_code':'8105045'}}
    e=build_learning_evidence(s)
    assert e['mapping']['type_code']=='8105045' and e['mapping']['status']=='provisional'
    assert e['mapping']['concept_ids']==[]
    confirmed=build_learning_evidence(s,type_code='8105045',concept_ids=['m2.s1.u05.c009'],mapping_source='validated_adaptive_graph')
    assert confirmed['mapping']['status']=='confirmed'
    assert confirmed['mapping']['recorded_is_provisional'] is True


def test_json_projection_is_deterministic_read_only_and_does_not_leak_work_or_answers():
    s=sample();s['events'][0]['student_text']='PRIVATE-STUDENT-WORK'
    s['learning_context']={'type_code':'7103047','adaptive':{'concept_ids':['m1.s1.u03.c019'],'expected_answer':'PRIVATE-ANSWER'}}
    old=deepcopy(s);a=build_learning_evidence(s,owner_id=99);b=build_learning_evidence(s,owner_id=99)
    assert a==b and s==old and json.loads(json.dumps(a))==a
    assert a['identity']['student_id']==99
    assert 'PRIVATE' not in json.dumps(a)
    a['mapping']['concept_ids'].append('modified');assert s==old
    assert a['outcome']['independent_verified'] is None


def test_saved_review_round_refers_to_evidenced_attempt_not_next_review():
    s=sample();s['attempt_mode']='review';s['learning_context']={'adaptive':{'review_round':1}}
    assert build_learning_evidence(s)['activity']['review_round']==1
    s['learning_context']={}
    assert build_learning_evidence(s)['activity']['review_round'] is None


def test_unknown_schema_version_is_rejected():
    e=build_learning_evidence(sample());e['schema_version']='learning_evidence.v2'
    with pytest.raises(ValueError):performance_from_evidence(e)


def test_authenticated_db_projection_is_read_only_and_not_public(study):
    client,path,_,database=study;uid=client.get('/me').json()['user_id'];sid=path['source_session_id']
    with solution_connection(database) as connection:
        before=[connection.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('tutor_sessions','tutor_turns','learning_paths','learning_activities')]
        schema=connection.execute('PRAGMA schema_version').fetchone()[0]
        e=tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=uid)
        assert e==tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=uid)
        assert before==[connection.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('tutor_sessions','tutor_turns','learning_paths','learning_activities')]
        assert schema==connection.execute('PRAGMA schema_version').fetchone()[0]
        with pytest.raises(LookupError):tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=-99999)
    assert e['schema_version']==SCHEMA_VERSION and e['identity']['student_id']==uid
    assert e['outcome']['performance']=='independent'
    path=next_activity(client,path);generated=internal(client,path,database)
    meta=generated['learning_context']['adaptive'];used=meta['learning_evidence']
    assert used['schema_version']==SCHEMA_VERSION and used['identity']['session_id']==sid
    assert used['outcome']['performance']==meta['performance']
    assert used['mapping']['status']=='confirmed' and used['mapping']['concept_ids']
    public=client.get(f"/tutor-sessions/{generated['id']}").json()
    assert 'learning_evidence' not in json.dumps(public) and 'adaptive' not in public['learning_context']


def checked_steps(target,code):
    steps=checked_solution(target,code)
    if steps is not None:return steps
    # Native one-variable equations have their own exact adapter, unchanged here.
    from app.tutor.step_verifier import _equation
    assert code in adaptive_linear.SUPPORTED
    return equation_work(target,_equation(target,'x')['root'])


@pytest.mark.parametrize('target,code',[
 ('2x+3=17','7103047'),
 ('일차부등식 3x+5<20의 해를 구하여라.','8103011'),
 ('연립방정식 2x+y=6;3x-2y=-5를 대입법으로 풀어라.','8104012'),
 ('기울기가 2이고 점 (1,5)를 지나는 일차함수의 식을 구하여라.','8105045')])
def test_same_evidence_drives_generation_and_three_helped_reviews(study,target,code):
    client,_,clock,database=study;source=new_tutor(client,target)
    solved,_=turn(client,source['id'],lines=checked_steps(target,code));assert solved['state']['solved']
    path=next_activity(client,client.post(f"/tutor-sessions/{source['id']}/learning-path",json={}).json())
    for phase in ('practice','independent','review','review','review'):
        if phase=='review':
            clock['now']=learning_paths._time(path['review_due_at'])+timedelta(days=1)
            path=next_activity(client,read(client,path))
        session=internal(client,path,database);meta=(session['learning_context'].get('adaptive') or {})
        if meta:
            e=meta['learning_evidence'];assert e['schema_version']==SCHEMA_VERSION
            assert performance_from_evidence(e)==meta['performance']
            if phase=='review' and path['review_count']>0:
                assert e['activity']['review_round']==path['review_count']
                assert meta['performance']=='assisted' and meta['decision']=='maintain'
        if phase=='review':turn(client,session['id'],intent='hint')
        steps=checked_steps(session['target_text'],code);assert steps
        solved,_=turn(client,session['id'],lines=steps);assert solved['state']['solved']
        path=read(client,path)
        if phase=='practice':path=next_activity(client,path)
    assert path['status']=='completed' and path['review_count']==3 and path['review_due_at'] is None


def test_replaying_same_request_does_not_duplicate_evidence_or_help(study):
    client,_,_,database=study;uid=client.get('/me').json()['user_id']
    source=new_tutor(client,'2x+3=17');sid=source['id']
    _,payload=turn(client,sid,intent='hint')
    with solution_connection(database) as connection:
        before=tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=uid)
    replay=client.post(f'/tutor-sessions/{sid}/turns',json=payload)
    assert replay.status_code==200
    with solution_connection(database) as connection:
        after=tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=uid)
    assert before==after
    assert after['help']['hint_request_count']==after['help']['hint_response_count']==1
    assert after['help']['recorded_hint_count']==1 and after['help']['hint_display_count'] is None
    turn(client,sid,lines=('2x=14','x=7'))
    with solution_connection(database) as connection:
        completed=tutor_sessions.learning_evidence(connection,session_id=sid,owner_id=uid)
    assert completed['outcome']['performance']=='assisted' and completed['history']['submit_count']==1
    assert 'learning_evidence' not in json.dumps(client.get('/learning-paths').json())


"""Public evidence boundaries and the local Terra integration."""

import json

from fastapi.testclient import TestClient

from app.db.learning_evidence import _GraphHistory, _visual_observation
from test_tutor_api import login as photo_login, problem as photo_problem, start as photo_start, tutor, turn as photo_turn
from test_visual_tutor import RECTANGLE_STEPS, RepairSolver, Solver, problem as visual_problem, request as visual_request
from app.tutor.session_service import run_turn


def test_evidence_api_is_owner_scoped_cursor_bound_and_rejects_stale_input(tutor):
    _, app, client, _, _ = tutor
    submission_id = photo_problem(client)
    session = photo_start(client, submission_id)
    url = f"/tutor-sessions/{session['id']}/learning-evidence"
    assert client.get(url).json() == {'events': [], 'next_after_turn_id': 0, 'has_more': False}
    for index, intent in enumerate(('hint', 'submit')):
        result = client.post(f"/tutor-sessions/{session['id']}/turns", json=photo_turn(
            f'evidence-request-{index:03}', revision=index, intent=intent))
        assert result.status_code == 200, result.text
    first = client.get(url, params={'limit': 1})
    assert first.status_code == 200
    assert first.headers['cache-control'] == 'private, no-store'
    page = first.json()
    assert page['has_more']
    assert page['events'][0]['verification'] is None
    second = client.get(url, params={'after_turn_id': page['next_after_turn_id']}).json()
    assert not second['has_more']
    event, = second['events']
    assert event['verification'] is None  # The fixture runner makes no proof claims.
    assert event['help']['hint_requests'] == 1
    assert 'steps' not in json.dumps(event)
    assert client.get(url, params={'limit': 0}).status_code == 422
    with TestClient(app) as other:
        assert other.get(url).status_code == 401
        photo_login(other, 'evidence-other@example.com')
        assert other.get(url).status_code == 404
    updated = client.patch(f'/submissions/{submission_id}/input', json={
        'content_text': '2x=8', 'expected_version_number': 1,
    })
    assert updated.status_code == 200, updated.text
    assert client.get(url).status_code == 409


def test_terra_completion_exports_ai_corrections_without_verified_mastery():
    result = run_turn(visual_problem(), {}, [], visual_request('submit', RECTANGLE_STEPS), visual_client=RepairSolver())
    observation = _visual_observation(result['response'])
    assert observation['verified'] is False
    assert observation['tutoring_completed']
    assert observation['corrections'] == [
        {'step_id': 's3', 'superseded_by_step_id': 's4'},
        {'step_id': 's6', 'superseded_by_step_id': 's8'},
    ]
    assert 'solution_summary' not in json.dumps(observation)
    event = {
        'event_id': 'tutor-turn:1', 'occurred_at': '2026-12-10T00:00:00Z',
        'learner_id': 'anonymous-student', 'session_id': 1, 'session_revision': 1,
        'intent': 'submit', 'attempt_mode': 'practice',
        'problem_ref': {'submission_id': 1, 'input_version_number': 1,
                        'target_choice_id': None, 'bank_question_id': None},
        'concept_mapping': {'status': 'unknown'},
        'verification': {'tool_supported': False, 'judgement': 'undetermined', 'completion': 'unknown'},
        'attempt': {'submit_count': 1, 'independent_verified': result['state']['independent_verified']},
        'help': {'hint_requests': 0, 'more_help_requests': 0, 'hints_delivered': 0,
                 'photo_explanations_viewed': 0, 'answer_revealed': False, 'assisted': False},
        'visual_observation': observation,
    }
    exported = _GraphHistory(None, None).project(event, response=result['response'], solved=result['state']['solved'])
    assert exported['performance'] == 'unknown'
    assert exported['verification']['verified_complete'] is False
    assert exported['attempt_history']['independent_verified'] is False
    assert exported['attempt_history']['verified_error_count'] == 0
    assert exported['visual_observation'] == observation


def test_visual_guidance_uses_the_same_escalation_and_completion_contract():
    solver = Solver()
    first = run_turn(visual_problem(), {}, [], visual_request('hint'), visual_client=solver)
    assert first['response']['guidance'] == {'kind': 'hint', 'next_hint_intent': 'more_help'}
    solver.message = '같은 길이 표시가 붙은 변을 찾아 한 쌍씩 비교해 보세요.'
    second = run_turn(visual_problem(), first['state'], [], visual_request('more_help'), visual_client=solver)
    assert second['response']['guidance'] == {'kind': 'hint', 'next_hint_intent': 'more_help'}
    assert second['response']['message'] == solver.message


def test_duplicate_wrong_turns_do_not_increase_recommendation_difficulty_signal():
    wrong = event(judgement='incorrect', state_after={'attempts': 1},
                  steps=[{'id': 'a', 'state': 'active', 'text': 'x=8'}])
    retry = deepcopy(wrong)
    retry.update(id=2, request_id='another-delivery')
    again = build_learning_evidence(sample([wrong, retry], solved=False, attempts=1))
    assert again['history']['submit_count'] == 2
    assert again['history']['incorrect_submit_count'] == 1
    assert again['outcome']['performance'] == 'unknown'
    retry['steps'][0]['text'] = 'x=9'
    retry['state_after']['attempts'] = 2
    changed = build_learning_evidence(sample([wrong, retry], solved=False, attempts=2))
    assert changed['history']['incorrect_submit_count'] == 2
    assert changed['outcome']['performance'] == 'repeated_error'
