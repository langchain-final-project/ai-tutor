"""Verify the internal graph export against completed tutor turns."""

from datetime import timedelta

from app.db.learning_evidence import completed_graph_events
from app.db.solution_records import solution_connection
from app.tutor.linear_function import SLOPE_POINT_TYPE, read_graph_problem
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


def _owner(database, submission_id):
    with solution_connection(database) as connection:
        return connection.execute(
            'SELECT owner_id FROM problem_submissions WHERE id=?', (submission_id,),
        ).fetchone()[0]


def _read_graph(database, session_id, owner_id, **options):
    with solution_connection(database) as connection:
        return completed_graph_events(connection, session_id=session_id, owner_id=owner_id, **options)


def _line_work(path, *, error=0):
    problem = read_graph_problem(path['history'][-1]['target_text'])
    assert problem.type_code == SLOPE_POINT_TYPE
    slope, intercept = problem.answers
    return (f'y=({slope})*x+({intercept + error})',)


def test_graph_exports_verified_independent_self_correction_without_miscounting_retry(learner):
    database, _, client, _, clock = learner
    source = new_tutor(client, '기울기가 -3이고 점 (2,5)를 지나는 일차함수의 식을 구하여라.')
    path = next_activity(client, start(client, source))
    assert path['phase'] == 'practice'
    solved, _ = turn(client, path['active_session_id'], lines=_line_work(path))
    assert solved['state']['solved']
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent'
    session_id = path['active_session_id']
    owner_id = _owner(database, source['submission_id'])

    unresolved, _ = turn(client, session_id, lines=('?',))
    assert unresolved['events'][-1]['response']['verification']['judgement'] == 'undetermined'
    wrong, request = turn(client, session_id, lines=_line_work(path, error=1))
    assert wrong['events'][-1]['response']['verification']['judgement'] == 'incorrect'
    assert client.post(f'/tutor-sessions/{session_id}/turns', json=request).status_code == 200
    result, _ = turn(client, session_id, lines=_line_work(path))
    assert result['state']['independent_verified']

    first_page = _read_graph(database, session_id, owner_id, limit=1)
    unresolved_evidence, = first_page['events']
    assert first_page['has_more']
    assert unresolved_evidence['attempt_history']['first_evaluable_submit'] is None
    assert unresolved_evidence['performance'] == 'unknown'
    page = _read_graph(database, session_id, owner_id, after_turn_id=first_page['next_after_turn_id'])
    error, fixed = page['events']
    assert not page['has_more']
    assert fixed['schema_version'] == 'learning_evidence.v2'
    assert fixed['student_id'] != owner_id
    assert fixed['mapping']['type_code'] == SLOPE_POINT_TYPE
    assert fixed['mapping']['concept_ids'] == ['m2.s1.u05.c009']
    assert fixed['activity'] == {'mode': 'independent', 'review_round': None, 'is_new_question': True}
    assert fixed['verification']['first_error_step_id'] is None
    assert fixed['verification']['verified_complete']
    assert not error['verification']['verified_complete']
    assert error['verification']['first_error_step_id'] == 'line-1'
    assert fixed['attempt_history'] == {
        'verified_error_count': 1, 'error_codes': ['line_intercept_changed'],
        'error_attribution_status': 'unknown', 'submit_count': 3, 'independent_verified': True,
        'first_evaluable_submit': {'event_id': error['event_id'], 'judgement': 'incorrect', 'completion': 'incomplete'},
    }
    assert fixed['performance'] == 'self_corrected'
    assert fixed['help']['hint_display_count'] is None
    assert fixed['help']['hint_response_count'] == 0
    assert fixed['active_solve_seconds'] is None
    public = client.get(f'/tutor-sessions/{session_id}/learning-evidence').json()['events']
    assert public[1]['schema_version'] == 'learning_evidence.v1'
    assert public[1]['verification']['first_error_step_id'] is None

    clock['now'] += timedelta(days=1)
    first_review = next_activity(client, read(client, path))
    turn(client, first_review['active_session_id'], lines=_line_work(first_review))
    clock['now'] += timedelta(days=3)
    second_review = next_activity(client, read(client, first_review))
    turn(client, second_review['active_session_id'], lines=_line_work(second_review))
    first, = _read_graph(database, first_review['active_session_id'], owner_id)['events']
    second, = _read_graph(database, second_review['active_session_id'], owner_id)['events']
    assert (first['activity']['review_round'], second['activity']['review_round']) == (1, 2)


def test_graph_keeps_wrong_answer_separate_from_requested_help(learner):
    database, _, client, source, _ = learner
    wrong_turn, _ = turn(client, source['id'], lines=('2x=99', 'x=99/2'))
    assert not wrong_turn['state']['assisted']
    turn(client, source['id'], intent='hint', lines=('2x=99', 'x=99/2'))
    turn(client, source['id'], lines=('2x=14', 'x=7'))
    owner_id = _owner(database, source['submission_id'])
    wrong, hint, fixed = _read_graph(database, source['id'], owner_id)['events']
    assert wrong['help']['hint_request_count'] == 0
    assert wrong['help']['hint_response_count'] == 0
    assert hint['help']['hint_request_count'] == 1
    assert hint['help']['hint_response_count'] == 1
    assert fixed['performance'] == 'assisted'
    assert not fixed['attempt_history']['independent_verified']


def test_graph_counts_confirmed_errors_by_distinct_attempt_across_pages(learner):
    database, _, client, source, _ = learner
    session_id = source['id']
    owner_id = _owner(database, source['submission_id'])

    first, first_request = turn(client, session_id, lines=('x=8',))
    retry, retry_request = turn(client, session_id, lines=('x=8',))
    changed, _ = turn(client, session_id, lines=('x=9',))
    assert first_request['request_id'] != retry_request['request_id']
    assert [row['state']['attempts'] for row in (first, retry, changed)] == [1, 1, 2]

    events = _read_graph(database, session_id, owner_id)['events']
    assert [item['attempt_history']['verified_error_count'] for item in events] == [1, 1, 2]
    assert events[1]['performance'] != 'repeated_error'
    assert events[2]['performance'] == 'repeated_error'
    assert events[1]['attempt_history']['first_evaluable_submit']['event_id'] == events[0]['event_id']
    first_page = _read_graph(database, session_id, owner_id, limit=1)
    later = _read_graph(database, session_id, owner_id, after_turn_id=first_page['next_after_turn_id'])
    assert later['events'] == events[1:]
    assert events[0]['provenance']['input_fingerprint'] == events[1]['provenance']['input_fingerprint']
    assert events[0]['provenance']['input_fingerprint'] != events[2]['provenance']['input_fingerprint']
    assert events[0]['provenance']['verifier_version']
    assert events[0]['provenance']['policy_version']
    public = client.get(f'/tutor-sessions/{session_id}/learning-evidence').json()['events']
    assert all('provenance' not in item for item in public)


def test_graph_uses_recommendation_profile_over_manual_reference(learner):
    database, _, client, _, _ = learner
    body = '08 다음 방정식을 풀어라.\nx + (x + x/2) / 2 = 6x - 4'
    source = new_tutor(client, body, unit_code='03', topic_code='7103042')
    assert source['type_match']['selected_type']['source_topic_code'] == '7103042'
    turn(client, source['id'], lines=('x=16/17',))
    path = start(client, source)
    owner_id = _owner(database, source['submission_id'])
    event, = _read_graph(database, source['id'], owner_id)['events']

    assert event['mapping']['type_code'] == path['type']['code'] == '7103050'
    assert event['mapping']['source'] == 'confirmed_problem'
    assert event['mapping']['status'] == 'confirmed'
    public, = client.get(f"/tutor-sessions/{source['id']}/learning-evidence").json()['events']
    assert public['concept_mapping']['type_code'] == '7103042'
