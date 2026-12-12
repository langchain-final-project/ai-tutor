from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.db import learning_paths
from app.db.submissions import submission_connection
from app.tutor.review_planner import POLICY, plan_review, record_help
from app.tutor.visual_solver import input_key
from test_tutor_api import tutor, problem, start, login
from test_bank_recommendations import bank_source, IDS, confirm_visual_type
from test_learning_paths import learner, equation_work


def test_help_categories_are_delivered_evidence_not_a_diagnosis():
    previous = {'hint_count': 0}
    state = {'hint_count': 1, 'assisted': True}
    response = {'action': 'first_hint', 'message': '넓이 공식을 적용해 보세요.', 'guidance': {'kind': 'hint'}}
    record_help(previous, state, {'request_id': 'formula-001', 'intent': 'more_help', 'student_text': '공식이 기억이 안 나요', 'steps': []}, response, '7103048')
    assert state['help_summary']['hint_count'] == 1
    assert state['help_summary']['counts'] == {'formula_guidance': 1}
    assert state['help_summary']['events'][0]['verified_concept_deficit'] is False
    next_state = {**state, 'hint_count': 2}
    record_help(state, next_state, {'request_id': 'calc-001', 'intent': 'hint', 'steps': []},
                {'action': 'error_hint', 'message': '계산을 확인해 보세요.', 'reason': 'numeric_calculation_error', 'guidance': {'kind': 'hint'}}, '7103048')
    assert next_state['help_summary']['counts']['calculation_correction'] == 1
    unchanged = deepcopy(next_state)
    record_help(next_state, unchanged, {'request_id': 'unclear-001', 'intent': 'hint', 'steps': []},
                {'action': 'ask_confirmation', 'message': '이미지를 확인해 주세요.', 'guidance': {'kind': 'notice'}}, '7103048')
    assert unchanged['help_summary']['hint_count'] == 2
    assert unchanged['help_summary']['counts'] == next_state['help_summary']['counts']


def test_langgraph_plans_one_three_seven_days_and_changes_goal_from_latest_help():
    anchor = '2026-12-12T10:00:00Z'
    summary = {'counts': {'formula_guidance': 1}, 'hint_count': 1}
    for round_number, days in enumerate((1, 3, 7), 1):
        planned = plan_review(summary, round_number=round_number, anchor=anchor)
        assert datetime.fromisoformat(planned['due_at']) == datetime.fromisoformat(anchor) + timedelta(days=days)
        assert planned['goal']['focus'] == 'formula_guidance' and not planned['goal']['mastery_claim']
    assert plan_review(summary, round_number=2, anchor=anchor, recent={'counts': {'calculation_correction': 1}})['goal']['focus'] == 'calculation_correction'


def test_old_formula_question_does_not_reclassify_every_later_hint():
    old_question = {'id':'old-question','text':'공식이 기억이 안 나요','state':'active'}
    old_need = {'id':'known-formula','kind':'formula_recall','status':'applied_with_help'}
    previous = {'last_steps':[old_question], 'help_summary':{'hint_count':1,'counts':{'formula_guidance':1},'support_ids':['known-formula']}}
    state = {'hint_count':2}
    record_help(previous,state,{'request_id':'new-direction','intent':'hint','steps':[old_question]},
        {'action':'scaffold','message':'이제 양변에서 같은 항을 빼 보세요.','guidance':{'kind':'hint'},'visual_learning_support':[old_need]}, '7103048')
    assert state['help_summary']['counts'] == {'formula_guidance':1,'strategy_guidance':1}


def test_visual_review_can_complete_without_claiming_verified_mastery():
    from app.tutor.session_service import initial_state, run_turn
    from test_visual_tutoring_flow import frequency_problem, FormulaSolver, ANSWER, EXPLANATION
    from test_visual_tutor import request
    value = frequency_problem()
    goal = plan_review({'counts': {'formula_guidance': 1}}, round_number=1, anchor='2026-12-12T10:00:00Z')['goal']
    value.update(attempt_mode='review', learning_context={'mode':'review', 'review_policy':POLICY, 'review_goal':goal})
    solver = FormulaSolver()
    checked = run_turn(value, initial_state(), [], request('submit', [ANSWER, EXPLANATION]), visual_client=solver)
    assert checked['response']['action'] == 'tutor_complete'
    assert checked['state']['visual_tutoring']['status'] == 'completed'
    assert not checked['state']['solved'] and not checked['state']['independent_verified']
    assert solver.contexts[0]['review_goal']['focus'] == 'formula_guidance'


@pytest.fixture
def scheduled(bank_source, tutor, monkeypatch):
    database, app, client, owner, sid, submission = bank_source
    runner = tutor[3]
    clock = {'now': datetime(2026, 12, 12, 10, tzinfo=timezone.utc)}
    monkeypatch.setattr(learning_paths, '_now', lambda now=None: now or clock['now'])
    def run(self, problem, state, events, request):
        self.calls.append(deepcopy(request))
        updated = deepcopy(state)
        confirm_visual_type(problem, updated)
        updated.update(last_steps=request['steps'], last_student_text=request['student_text'])
        if request['intent'] in {'hint', 'more_help'}:
            updated.update(hint_count=state.get('hint_count', 0)+1, assisted=True)
            response = {'action': 'first_hint', 'reason': 'formula_help', 'message': '필요한 공식을 적용해 보세요.', 'guidance': {'kind': 'hint'}}
        else:
            updated.update(solved=False, independent_verified=False, attempts=state.get('attempts', 0)+1,
                           last_work_fingerprint='work-' + request['request_id'],
                           visual_tutoring={'status': 'completed', 'input_key': input_key(problem),
                                            'work_fingerprint': 'work-' + request['request_id'], 'source': 'ai_review', 'verified': False})
            response = {'action': 'tutor_complete', 'reason': 'visual_tutoring_complete', 'message': '풀이와 답을 확인했어요.',
                        'verification': {'judgement': 'undetermined', 'completion': 'unknown'}, 'tool_supported': False}
        response.update(policy_version='test', model='fake', usage={})
        return {'state': updated, 'response': response}
    monkeypatch.setattr(type(runner), '__call__', run)
    return database, client, runner, owner, sid, clock


def send(client, sid, intent='submit', text='풀이와 최종 답'):
    session = client.get(f'/tutor-sessions/{sid}').json()
    response = client.post(f'/tutor-sessions/{sid}/turns', json={
        'request_id': f'review-turn-{sid}-{session["revision"]}', 'expected_revision': session['revision'],
        'intent': intent, 'steps': [{'id': 'work', 'text': text, 'state': 'active'}], 'student_text': '', 'schedule_review': True})
    assert response.status_code == 200, response.text
    return response.json()


def path_for(client, sid):
    response = client.get(f'/tutor-sessions/{sid}/learning-path')
    assert response.status_code == 200, response.text
    return response.json()


def open_due(client, path):
    response = client.post(f'/learning-paths/{path["id"]}/next', json={'expected_revision': path['revision']})
    assert response.status_code == 200, response.text
    return response.json()


def test_auto_completion_schedules_and_three_fresh_reviews_follow_completion_dates(scheduled):
    database, client, runner, owner, sid, clock = scheduled
    # Help is recorded once; a correct assisted completion starts the first delay.
    send(client, sid, 'more_help', '공식이 기억이 안 나요')
    source = send(client, sid)
    assert source['state']['help_summary']['counts']['formula_guidance'] == 1
    assert source['state']['help_summary']['solved_after_help'] is True
    path = path_for(client, sid)
    assert path['policy_version'] == POLICY and path['review_count'] == 0
    assert datetime.fromisoformat(path['review_due_at']) == clock['now'] + timedelta(days=1)
    assert path['review_goal']['focus'] == 'formula_guidance'
    assert client.post(f'/learning-paths/{path["id"]}/next', json={'expected_revision':path['revision']}).status_code == 409
    seen = set()
    for review, next_days in ((1, 3), (2, 7), (3, None)):
        clock['now'] = datetime.fromisoformat(path['review_due_at']) + timedelta(hours=5)
        opened = open_due(client, path)
        attempt = opened['active_session_id']
        assert attempt not in seen
        seen.add(attempt)
        session = client.get(f'/tutor-sessions/{attempt}').json()
        assert session['attempt_mode'] == 'review' and session['review_goal']['round'] == review
        assert session['events'] == [] and not session['state']['assisted']
        assert opened['history'][-1]['source_question_id'] not in {row['source_question_id'] for row in opened['history'][:-1]}
        assert open_due(client, opened)['active_session_id'] == attempt  # Double click/retry reuses the attempt.
        send(client, attempt)
        path = path_for(client, sid)
        assert path['review_count'] == review and not path['mastery_claim']
        if next_days:
            assert datetime.fromisoformat(path['review_due_at']) == clock['now'] + timedelta(days=next_days)
        else:
            assert path['review_due_at'] is None and path['status'] == 'completed'
            assert not path['next_action']['available']
    assert len(seen) == 3


def test_direct_end_books_first_review_but_ending_review_never_passes_round(scheduled):
    _, client, runner, _, sid, clock = scheduled
    before = client.get(f'/tutor-sessions/{sid}').json()
    response = client.post(f'/tutor-sessions/{sid}/end', json={'request_id':'review-end-source', 'expected_revision':before['revision'], 'steps':[], 'student_text':'', 'schedule_review':True})
    assert response.status_code == 200, response.text
    path = path_for(client, sid)
    assert path['review_count'] == 0 and runner.calls == []
    clock['now'] = datetime.fromisoformat(path['review_due_at'])
    opened = open_due(client, path)
    attempt = client.get(f'/tutor-sessions/{opened["active_session_id"]}').json()
    ended = client.post(f'/tutor-sessions/{attempt["id"]}/end', json={'request_id':'review-end-attempt', 'expected_revision':attempt['revision'], 'steps':[], 'student_text':'', 'schedule_review':True})
    assert ended.status_code == 200, ended.text
    after = path_for(client, sid)
    assert after['review_count'] == 0 and after['review_due_at'] == path['review_due_at']
    assert after['history'][-1]['outcome']['review_passed'] is False
    assert after['history'][-1]['status'] == 'needs_support'
    assert not ended.json()['state']['independent_verified'] and runner.calls == []
    replacement = open_due(client, after)
    assert replacement['active_session_id'] != attempt['id']


def test_due_reviews_are_owner_scoped_and_overdue_stays_available(scheduled):
    _, client, _, _, sid, clock = scheduled
    send(client, sid)
    path = path_for(client, sid)
    clock['now'] = datetime.fromisoformat(path['review_due_at']) + timedelta(days=5)
    overdue = path_for(client, sid)
    assert overdue['next_action']['available'] is True
    login(client, 'review-other-owner@example.com')
    assert client.get(f'/learning-paths/{path["id"]}').status_code == 404
    assert client.post(f'/learning-paths/{path["id"]}/next', json={'expected_revision':path['revision']}).status_code == 404


def test_missing_fresh_bank_assets_keeps_the_schedule_without_failing_home(scheduled, monkeypatch):
    _, client, _, _, sid, clock = scheduled
    send(client, sid)
    path = path_for(client, sid)
    clock['now'] = datetime.fromisoformat(path['review_due_at'])
    monkeypatch.setattr('app.tutor.bank_recommendations.question_asset', lambda ident: None)
    waiting = path_for(client, sid)
    assert waiting['status'] == 'unavailable' and waiting['review_count'] == 0
    assert waiting['review_due_at'] == path['review_due_at']
    assert not waiting['next_action']['available']
    assert client.get('/mobile/learning-records').status_code == 200


def test_help_during_review_updates_next_goal_without_becoming_independent(scheduled):
    _, client, _, _, sid, clock = scheduled
    send(client, sid)
    path = path_for(client, sid)
    clock['now'] = datetime.fromisoformat(path['review_due_at'])
    opened = open_due(client, path)
    attempt = opened['active_session_id']
    send(client, attempt, 'hint', '공식이 뭐였죠?')
    completed = send(client, attempt)
    result = path_for(client, sid)
    assert result['review_count'] == 1
    assert result['review_goal']['focus'] == 'formula_guidance'
    assert result['history'][-1]['outcome']['assisted'] is True
    assert result['history'][-1]['outcome']['independent_verified'] is False
    assert completed['state']['help_summary']['solved_after_help'] is True


def test_verified_text_tutor_uses_fresh_curated_review_with_the_same_delays(learner, monkeypatch):
    from app.tutor.step_verifier import _equation
    monkeypatch.setattr('app.tutor.bank_recommendations.recommendations', lambda *args, **kwargs: None)
    _, _, client, source, clock = learner
    response = client.post(f'/tutor-sessions/{source["id"]}/turns', json={
        'request_id':'verified-spaced-source', 'expected_revision':source['revision'], 'intent':'submit',
        'steps':[{'id':'answer','text':'x=7','state':'active'}], 'student_text':'', 'schedule_review':True})
    assert response.status_code == 200, response.text
    assert response.json()['state']['solved'] is True
    path = path_for(client, source['id'])
    assert datetime.fromisoformat(path['review_due_at']) == clock['now'] + timedelta(days=1)
    clock['now'] = datetime.fromisoformat(path['review_due_at'])
    opened = open_due(client, path)
    attempt = client.get(f'/tutor-sessions/{opened["active_session_id"]}').json()
    target = attempt['target_text']
    answer = _equation(target, 'x')['root']
    response = client.post(f'/tutor-sessions/{attempt["id"]}/turns', json={
        'request_id':'verified-spaced-review', 'expected_revision':attempt['revision'], 'intent':'submit',
        'student_text':'','schedule_review':True,
        'steps':[{'id':f'work-{i}','text':text,'state':'active'} for i,text in enumerate(equation_work(target, answer))]})
    assert response.status_code == 200, response.text
    assert response.json()['state']['independent_verified'] is True
    after = path_for(client, source['id'])
    assert after['review_count'] == 1
    assert datetime.fromisoformat(after['review_due_at']) == clock['now'] + timedelta(days=3)
