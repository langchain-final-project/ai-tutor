from copy import deepcopy
from datetime import datetime, timedelta
import json

import pytest

from app.db import learning_paths
from app.tutor.review_planner import POLICY, plan_review, record_help
from app.tutor.visual_solver import input_key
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


def test_original_completion_and_student_end_never_schedule_reviews(learner):
    _, _, client, source, _ = learner
    response = client.post(f"/tutor-sessions/{source['id']}/turns", json={
        'request_id':'unified-root-completion', 'expected_revision':source['revision'], 'intent':'submit',
        'steps':[{'id':'answer','text':'x=7','state':'active'}], 'student_text':'', 'schedule_review':True})
    assert response.status_code == 200, response.text
    assert response.json()['state']['solved'] is True
    assert client.get(f"/tutor-sessions/{source['id']}/learning-path").status_code == 404
    path = client.post(f"/tutor-sessions/{source['id']}/learning-path", json={}).json()
    assert path['phase'] == 'remediation' and path['review_due_at'] is None
    assert path['policy_version'] != POLICY
    from test_learning_paths import new_tutor
    other = new_tutor(client, '3x+2=11')
    ended = client.post(f"/tutor-sessions/{other['id']}/end", json={
        'request_id':'unified-ended', 'expected_revision':other['revision'],
        'steps':[], 'student_text':'', 'schedule_review':True})
    assert ended.status_code == 200, ended.text
    assert client.get(f"/tutor-sessions/{other['id']}/learning-path").status_code == 404


@pytest.mark.parametrize('count', [0, 1, 3])
def test_legacy_schedule_conversion_preserves_history_and_is_idempotent(learner, count):
    from app.db.solution_records import solution_connection
    from app.tutor.learning_catalog import POLICY_VERSION
    database, _, client, source, clock = learner
    from test_learning_paths import turn
    turn(client, source['id'], lines=('x=7',))
    path = client.post(f"/tutor-sessions/{source['id']}/learning-path", json={}).json()
    old_due = learning_paths._stamp(clock['now'] + timedelta(days=1))
    with solution_connection(database, write=True) as connection:
        connection.execute("UPDATE learning_paths SET policy_version=?,phase='review_due',review_due_at=?,review_count=? WHERE id=?", (POLICY,old_due,count,path['id']))
        root = connection.execute('SELECT state_json FROM tutor_sessions WHERE id=?',(source['id'],)).fetchone()
        state = json.loads(root[0]); state['review_plan'] = {'policy_version':POLICY,'due_at':old_due,'status':'scheduled'}
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?',(json.dumps(state),source['id']))
        before = connection.execute('SELECT * FROM tutor_turns WHERE session_id=?',(source['id'],)).fetchall()
        assert learning_paths.unify_review_policy(connection) == 1
        assert learning_paths.unify_review_policy(connection) == 0
        assert connection.execute('SELECT * FROM tutor_turns WHERE session_id=?',(source['id'],)).fetchall() == before
    updated = client.get(f"/learning-paths/{path['id']}").json()
    assert updated['policy_version'] == POLICY_VERSION
    assert updated['review_count'] == count and updated['review_due_at'] is None
    assert updated['phase'] == ('review_due' if count == 3 else 'remediation')
    if count == 3:
        assert updated['status'] == 'completed'
    else:
        assert updated['next_action']['available']
    current = client.get(f"/tutor-sessions/{source['id']}").json()
    archive = current['state']['review_policy_migration']
    assert archive['previous_due_at'] == old_due
    assert archive['review_count_preserved'] == count


def test_active_legacy_review_is_preserved_then_requires_missing_learning_stages(learner):
    from app.db.solution_records import solution_connection
    from test_learning_paths import next_activity, turn, read
    from app.tutor.step_verifier import _equation
    database, _, client, source, clock = learner
    path = client.post(f"/tutor-sessions/{source['id']}/learning-path",json={}).json()
    active = next_activity(client,path)
    with solution_connection(database, write=True) as connection:
        connection.execute("UPDATE learning_paths SET policy_version=?,phase='review' WHERE id=?",(POLICY,path['id']))
        connection.execute("UPDATE learning_activities SET mode='review' WHERE session_id=?",(active['active_session_id'],))
        learning_paths.unify_review_policy(connection)
    migrated = read(client,active)
    assert migrated['active_session_id'] == active['active_session_id']
    target = client.get(f"/tutor-sessions/{active['active_session_id']}").json()['target_text']
    answer = _equation(target,'x')['root']
    turn(client,active['active_session_id'],lines=equation_work(target,answer))
    done = read(client,active)
    assert done['review_count'] == 1 and done['phase'] == 'remediation'
    assert done['review_due_at'] is None and done['history'][-1]['status'] == 'completed'

    # Completed legacy reviews remain counted after the missing cycle is completed.
    practice = next_activity(client,done)
    target = client.get(f"/tutor-sessions/{practice['active_session_id']}").json()['target_text']
    turn(client,practice['active_session_id'],lines=equation_work(target,_equation(target,'x')['root']))
    solo = next_activity(client,read(client,practice))
    target = client.get(f"/tutor-sessions/{solo['active_session_id']}").json()['target_text']
    turn(client,solo['active_session_id'],lines=equation_work(target,_equation(target,'x')['root']))
    scheduled = read(client,solo)
    assert scheduled['review_count'] == 1 and scheduled['phase'] == 'review_due'
    assert learning_paths._time(scheduled['review_due_at']) == clock['now'] + timedelta(days=3)


def test_previous_assisted_completion_is_recovered_once_without_claiming_independence(learner):
    from app.db.solution_records import solution_connection
    from test_learning_paths import independent, turn, read
    from app.tutor.step_verifier import _equation
    database, _, client, source, clock = learner
    active = independent(client,source)
    sid = active['active_session_id']
    turn(client,sid,intent='hint')
    target = client.get(f'/tutor-sessions/{sid}').json()['target_text']
    turn(client,sid,lines=equation_work(target,_equation(target,'x')['root']))
    completed = read(client,active)
    expected_due = completed['review_due_at']
    with solution_connection(database,write=True) as connection:
        row = connection.execute('SELECT outcome_json FROM learning_activities WHERE session_id=?',(sid,)).fetchone()
        outcome=json.loads(row[0]);outcome['code']='assisted_complete'
        connection.execute("UPDATE learning_activities SET status='needs_support',outcome_json=? WHERE session_id=?",(json.dumps(outcome),sid))
        connection.execute("UPDATE learning_paths SET phase='remediation',review_due_at=NULL,policy_version='didgo-learning-cycle-v23' WHERE id=?",(active['id'],))
        clock['now'] += timedelta(days=5)
        assert learning_paths.unify_review_policy(connection) == 1
        assert learning_paths.unify_review_policy(connection) == 0
    repaired = read(client,active)
    assert repaired['review_due_at'] == expected_due
    assert repaired['history'][-1]['outcome']['independent_verified'] is False
    assert repaired['history'][-1]['outcome']['code'] == 'independent_assisted_complete'


@pytest.mark.parametrize('current_work', [True,False])
def test_legacy_visual_completion_is_bound_to_the_actual_work_and_never_claims_verification(learner,monkeypatch,current_work):
    from app.db.solution_records import solution_connection
    from test_learning_paths import next_activity
    from test_visual_tutoring_flow import frequency_problem
    database, _, client, source, _ = learner
    path = client.post(f"/tutor-sessions/{source['id']}/learning-path",json={}).json()
    active = next_activity(client,path)
    sid = active['active_session_id']
    visual = frequency_problem()
    visual['learning_context'] = {'mode':'review','review_policy':POLICY}
    state = {'solved':False,'independent_verified':False,'last_work_fingerprint':'actual',
        'visual_tutoring':{'status':'completed','input_key':input_key(visual),
            'work_fingerprint':'actual' if current_work else 'stale'}}
    response = {'action':'tutor_complete','tool_supported':False,
        'verification':{'judgement':'undetermined','completion':'unknown'}}
    original = learning_paths.tutor_sessions.saved_problem
    monkeypatch.setattr(learning_paths.tutor_sessions,'saved_problem',
        lambda connection,session_id,owner_id: visual if session_id==sid else original(connection,session_id=session_id,owner_id=owner_id))
    with solution_connection(database,write=True) as connection:
        connection.execute("UPDATE learning_paths SET phase='review' WHERE id=?",(path['id'],))
        connection.execute("UPDATE learning_activities SET mode='review' WHERE session_id=?",(sid,))
        owner = connection.execute('SELECT s.owner_id FROM tutor_sessions t JOIN problem_submissions s ON s.id=t.submission_id WHERE t.id=?',(sid,)).fetchone()[0]
        learning_paths.record_tutor_result(connection,owner_id=owner,session_id=sid,intent='submit',result={'state':state,'response':response})
        activity=connection.execute('SELECT status,outcome_json FROM learning_activities WHERE session_id=?',(sid,)).fetchone()
        outcome=json.loads(activity[1])
        assert outcome['verified_complete'] is False and outcome['independent_verified'] is False
        assert outcome['tutoring_complete'] is current_work
        assert (activity[0]=='completed') is current_work
