"""실제 쿠키·임시 DB·모델 대역으로 학습 순환과 독립 수행의 저장 경계를 확인한다."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from math import ceil
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.db.auth import metadata
from app.db.connection import build_engine
from app.db import learning_paths, tutor_sessions
from app.db.solution_records import solution_connection
from app.student_api import create_student_app
from app.tutor import learning_catalog
from app.tutor.coordinate_problem import COORDINATE_TYPES, QUADRANT_TYPE
from app.tutor.frequency_relative import RELATIVE_FREQUENCY_TYPE, RelativeFrequencyProblem
from app.tutor.learning_profile import resolve_learning_profile
from app.tutor.learning_state import WORK_CONFIRMATION_MESSAGE
from app.tutor.line_reasoning import (
    CONCURRENT_LINES, LINE_FEATURES, LINE_REWRITE, LINE_THROUGH_INTERSECTION,
    ExtendedLineProblem, _line_answer,
)
from app.tutor.linear_function import (
    GRAPH_TYPES, LINEAR_FUNCTION_TYPE, PARALLEL_INTERCEPT_TYPE, PARALLEL_POINT_TYPE,
    SLOPE_INTERCEPT_TYPE, SLOPE_POINT_TYPE, SLOPE_TYPE,
    read_graph_problem, read_linear_function,
)
from app.tutor.linear_inequality import INEQUALITY_TYPES, read_linear_inequality
from app.tutor.linear_system import (
    ELIMINATION_SYSTEM, ISOLATE_THEN_SUBSTITUTE_SYSTEM, LINE_INTERSECTION, SYSTEM_TYPES, LinearSystem, _row, read_linear_system,
)
from app.tutor.linear_transform import NEW_TRANSFORM_TYPES, read_linear_transform
from app.tutor.expression_recovery import read_expression_recovery
from app.tutor.number_theory import GREATEST_COMMON_DIVISOR, PRIME_FACTORIZATION, _prime_product
from app.tutor.problem_target import prepare_target
from app.tutor.quadratic import QUADRATIC_TYPES
from app.tutor.rational_order import NUMERIC_ORDER_TYPES, check_order_step, read_order_problem
from app.tutor.recurring_decimal import RECURRING_DECIMAL_TYPE
from app.tutor.reciprocal_problem import RECIPROCAL_POINT_TYPE, ReciprocalPointProblem
from app.tutor.session_service import _linear_text, run_turn
from app.tutor.step_verifier import _equation_sides
from app.tutor.substitution_problem import Substitution, read_substitution
from app.tutor.system_setup_problem import SYSTEM_SETUP_TYPE
from app.tutor.unit_type_matcher import DEFAULT_BANK, classify_for_tutoring, get_unit_matcher


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/setup_solution_flow.py'
spec = importlib.util.spec_from_file_location('learning_path_setup', SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)
PASSWORD = 'learning-path-test-password'


class Model:
    def generate(self, problem, context, action):
        return {'message': '양변에 같은 계산을 하는지 확인하고 한 단계씩 적어 보세요.', 'model': 'test', 'usage': {}}


def no_pipeline():
    raise AssertionError('학습 경로 검사에서 실제 OCR 모델을 실행하면 안 됩니다.')


def runner(problem, state, events, request):
    return run_turn(problem, state, events, request, model_client=Model())


def login(client, email='learning-first@example.com', register=True):
    if register:
        assert client.post('/auth/signup', json={'name': '학습 검사', 'email': email,
            'password': PASSWORD, 'password_confirmation': PASSWORD}).status_code == 201
    assert client.post('/auth/login', json={'email': email, 'password': PASSWORD}).status_code == 200


def new_tutor(client, text, **selection):
    submitted = client.post('/submissions/text', json={'content_text': text}).json()
    assert client.post(f"/submissions/{submitted['id']}/confirm", json={
        'content_text': text, 'expected_version_number': 1}).status_code == 200
    started = client.post(f"/submissions/{submitted['id']}/tutor-sessions", json={
        'expected_input_version_number': 1, 'target_text': text, **selection})
    assert started.status_code == 201, started.text
    return started.json()


@pytest.fixture
def learner(tmp_path, monkeypatch):
    # These regressions intentionally assert reviewed bank IDs/answers and fallback exhaustion.
    # Generated-question lifecycles run with generation enabled in test_adaptive_linear.py.
    from app.tutor import adaptive_linear, adaptive_number_theory, adaptive_m1_foundations, adaptive_coordinates, adaptive_proportions, adaptive_inequalities, adaptive_systems, adaptive_functions
    monkeypatch.setattr('app.submission_api.check_photo_quality', lambda _: {
        'policy_version': 'test', 'status': 'no_warning', 'warnings': [],
    })
    monkeypatch.setattr(adaptive_linear, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_number_theory, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_m1_foundations, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_coordinates, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_proportions, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_inequalities, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_systems, 'generate', lambda **kwargs: None)
    monkeypatch.setattr(adaptive_functions, 'generate', lambda **kwargs: None)
    database = tmp_path / 'learning.sqlite3'
    setup.prepare(database, create_empty=True)
    engine = build_engine(f'sqlite:///{database}')
    try:
        metadata.create_all(engine)
    finally:
        engine.dispose()
    clock = {'now': datetime(2026, 11, 23, tzinfo=timezone.utc)}
    monkeypatch.setattr(learning_paths, '_now', lambda now=None: now or clock['now'])
    app = create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)
    with TestClient(app) as client:
        login(client)
        yield database, app, client, new_tutor(client, '2x+3=17'), clock


def start(client, source):
    response = client.post(f"/tutor-sessions/{source['id']}/learning-path", json={})
    assert response.status_code == 200, response.text
    return response.json()


def next_activity(client, path):
    response = client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']})
    assert response.status_code == 200, response.text
    return response.json()


def turn(client, session_id, text='', intent='submit', *, lines=()):
    session = client.get(f'/tutor-sessions/{session_id}').json()
    payload = {'request_id': f"learning-turn-{session['revision']:04}", 'expected_revision': session['revision'],
               'intent': intent, 'student_text': text, 'steps': [
                   {'id': f'line-{i}', 'text': line} for i, line in enumerate(lines, 1)]}
    response = client.post(f'/tutor-sessions/{session_id}/turns', json=payload)
    assert response.status_code == 200, response.text
    return response.json(), payload


def read(client, path):
    response = client.get(f"/learning-paths/{path['id']}")
    assert response.status_code == 200, response.text
    return response.json()


def independent(client, source):
    path = next_activity(client, start(client, source))
    assert path['phase'] == 'practice'
    turn(client, path['active_session_id'], 'x=-1')
    return next_activity(client, read(client, path))


def equation_work(target, answer):
    left, right = _equation_sides(target, 'x')
    coefficient = left.coefficient - right.coefficient
    numerator = right.constant - left.constant
    if coefficient == 1:
        if not left.constant:
            # In a reversed review such as 6x=5x+5, x=5/1 only repeats the answer.
            return f'x=({numerator})/({left.coefficient}-({right.coefficient}))', f'x={answer}'
        if right.coefficient:
            # Show the cancellation when both sides contain x; x=D-B alone is
            # only the final answer and cannot establish independent reasoning.
            return (f'({left.coefficient})*x=({right.coefficient})*x+({numerator})',
                    f'x=({right.constant})-({left.constant})', f'x={answer}')
        return f'x=({right.constant})-({left.constant})', f'x={answer}'
    return f'({coefficient})*x={numerator}', f'x=({numerator})/({coefficient})', f'x={answer}'


def test_selected_subquestion_stays_verifiable_when_type_lookup_fails(learner, monkeypatch):
    _, _, client, _, _ = learner

    def unavailable(_database):
        raise sqlite3.OperationalError('problem bank unavailable')

    monkeypatch.setattr(tutor_sessions, 'get_unit_matcher', unavailable)
    session = new_tutor(
        client, '1. 다음 일차방정식을 풀어라. $2x+3=17$\n2. 다음 일차방정식을 풀어라. $5x-2=18$',
        target_choice_id='subquestion-1', target_text='다음 일차방정식을 풀어라. $2x+3=17$',
    )
    assert session['type_match'] is None
    result, _ = turn(client, session['id'], 'x=7')
    assert result['state']['solved'] is True


@pytest.mark.parametrize(('code', 'text', 'wrong', 'right'), (
    ('7103016', '$x=-3$일 때, $2x+5$의 값을 구하여라.', '2*3+5', '2*(-3)+5=-1'),
    ('7103017', '$a=-2,b=3$일 때, $3a-4b$의 값을 구하여라.', '3*(-2)-4*(-3)', '3*(-2)-4*3=-18'),
    ('7103018', r'$a=\frac{1}{2}$일 때, $a/2$의 값을 구하여라.', '1/2', '(1/2)/2=0.25'),
))
def test_substitution_links_checked_work_to_distinct_learning_activities(learner, code, text, wrong, right):
    _, _, client, _, clock = learner
    source = new_tutor(client, text)
    assert source['target_selection']['substitution_type_code'] == code
    unresolved, _ = turn(client, source['id'], lines=('?+2',))
    assert unresolved['events'][-1]['response']['verification']['earliest_unresolved_step_id'] == 'line-1'
    incorrect, _ = turn(client, source['id'], lines=(wrong,))
    incorrect, _ = turn(client, source['id'], intent='hint')
    response = incorrect['events'][-1]['response']
    error = response['verification']['steps'][0]
    assert response['action'] == 'error_hint' and not incorrect['state']['answer_revealed']
    assert error['reason_code'] == ('numeric_value_changed' if code == '7103018' else 'substitution_value_changed')
    fixed, _ = turn(client, source['id'], lines=(right,))
    assert fixed['state']['learning_status'] == 'solved_with_help'

    path = next_activity(client, start(client, source))
    assert path['type']['code'] == code and path['phase'] == 'practice'
    used = set()
    for mode in ('practice', 'independent', 'review'):
        assert path['phase'] == mode
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        catalog_id = path['history'][-1]['catalog_item_id']
        assert catalog_id not in used and read_substitution(attempt['target_text']).type_code == code
        used.add(catalog_id)
        problem = read_substitution(attempt['target_text'])
        result, _ = turn(client, attempt['id'], lines=(problem.substituted, str(problem.answer)))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
        if mode == 'independent':
            assert path['status'] == 'review_scheduled'
            assert not path['next_action']['available']
            clock['now'] += timedelta(days=1)
        if mode != 'review':
            path = next_activity(client, read(client, path))
    assert path['history'][-1]['outcome']['code'] == 'review_pass'


def test_substitution_selection_preserves_assignments_and_leaves_unknown_notation_ungraded(learner):
    _, _, client, _, _ = learner
    source = r'$a=-2, b=3$일 때, 다음 식의 값을 구하여라. (1) $3a-4b$ (2) $a-b^2$'
    submission = client.post('/submissions/text', json={'content_text': source}).json()
    prefix = f"/submissions/{submission['id']}"
    assert client.post(f'{prefix}/confirm', json={'content_text': source, 'expected_version_number': 1}).status_code == 200
    targets = client.get(f'{prefix}/tutor-targets').json()
    assert targets['status'] == 'open_problem' and not targets['choices']
    assert [q['question_text'] for q in targets['question_items']] == ['$3a-4b$', '$a-b^2$']
    created = client.post(f'{prefix}/tutor-sessions', json={'expected_input_version_number': 1, 'target_text': source})
    assert created.status_code == 201, created.text
    assert created.json()['target_text'] == source
    assert created.json()['target_selection']['question_items'] == targets['question_items']
    for expr, status in (('3a-4b', 'substitution'), ('a-b^2', 'open_problem')):
        assert prepare_target(f'$a=-2,b=3$일 때, ${expr}$의 값을 구하여라.').analysis['status'] == status


@pytest.mark.parametrize(('code', 'text', 'wrong', 'right'), (
    ('7102013', r'다음 □ 안에 알맞은 부등호를 써넣어라. $-0.4 \square -1/2$', '<', '-1/2 < -2/5'),
    ('7102014', '다음 수를 작은 수부터 차례로 나열하여라. -0.5, 0, -1.25', '-0.5, -1.25, 0', '-1.25, -1/2, 0'),
    ('7102015', 'a는 -3보다 크고 2 이하이다. 부등호를 사용하여 나타내어라.', '-3<=a<=2', '2≥a>-3'),
))
def test_rational_order_feedback_and_learning_cycle(learner, code, text, wrong, right):
    _, _, client, _, clock = learner
    source = new_tutor(client, text)
    assert source['target_selection']['order_type_code'] == code
    invalid, _ = turn(client, source['id'], lines=('?',))
    assert invalid['events'][-1]['response']['verification']['earliest_unresolved_step_id'] == 'line-1'
    incorrect, _ = turn(client, source['id'], lines=(wrong,))
    incorrect, _ = turn(client, source['id'], intent='hint')
    response = incorrect['events'][-1]['response']
    assert response['action'] == 'error_hint' and response['model'] is None
    assert not incorrect['state']['answer_revealed']
    assert response['verification']['first_error_step_id'] == 'line-1'
    fixed, _ = turn(client, source['id'], lines=(right,))
    assert fixed['state']['learning_status'] == 'solved_with_help'

    path = next_activity(client, start(client, source))
    assert path['type']['code'] == code
    used = set()
    for mode in ('practice', 'independent', 'review'):
        assert path['phase'] == mode
        activity = path['history'][-1]
        problem = read_order_problem(activity['target_text'])
        assert problem.type_code == code and activity['source_question_id'] not in used
        used.add(activity['source_question_id'])
        result, _ = turn(client, path['active_session_id'], lines=(problem.answer,))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
        if mode == 'independent':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            clock['now'] += timedelta(days=1)
        if mode != 'review':
            path = next_activity(client, path)
    assert path['history'][-1]['outcome']['code'] == 'review_pass'


def test_rational_order_keeps_source_notation_and_distinguishes_partial_answers(learner):
    _, _, client, _, _ = learner
    source = r'다음 □ 안에 알맞은 부등호를 써넣어라. (1) $-1/2 \square -0.5$ (2) $1 \square -2$'
    submission = client.post('/submissions/text', json={'content_text': source}).json()
    prefix = f"/submissions/{submission['id']}"
    assert client.post(f'{prefix}/confirm', json={'content_text': source, 'expected_version_number': 1}).status_code == 200
    targets = client.get(f'{prefix}/tutor-targets').json()
    assert targets['status'] == 'open_problem' and not targets['choices']
    first, second = targets['question_items']
    assert '-0.5' in first['question_text'] and '-1/2' in first['question_text']
    assert '-2' in second['question_text']
    session = new_tutor(client, '다음 □ 안에 알맞은 부등호를 써넣어라. ' + first['question_text'])
    result, _ = turn(client, session['id'], lines=('=',))
    assert result['state']['solved']

    interval = read_order_problem('x는 -2보다 작지 않고 3보다 작다. 부등호를 사용하여 나타내어라.')
    assert '작지 않고' in interval.target_text
    assert check_order_step(interval, 'x >= -2')[:2] == (True, False)
    assert check_order_step(interval, 'x>=-2, x<3')[:2] == (True, True)
    with pytest.raises(ValueError):
        check_order_step(interval, '-2<=x<1 2')

    sort = read_order_problem('다음 수를 작은 수부터 차례로 나열하여라. -0.5, 0, 1')
    assert check_order_step(sort, '-1/2, 0')[:2] == (True, False)
    assert check_order_step(sort, '1>0>-1/2')[:2] == (True, True)
    with pytest.raises(ValueError):
        check_order_step(sort, '-0.5, -1/2, 1')


def test_repeated_sign_error_across_distinct_problems_offers_existing_remediation(learner):
    _, app, client, _, _ = learner

    def availability(browser, session):
        response = browser.get(f"/tutor-sessions/{session['id']}/learning-availability")
        assert response.status_code == 200, response.text
        return response.json()

    first = new_tutor(client, '-2(x-3)=8')
    turn(client, first['id'], '-2x-6=8')
    turn(client, first['id'], '-2x-6=8')
    assert 'remediation_suggestion' not in availability(client, first)

    same_problem = new_tutor(client, '8=-2(y-3)')
    turn(client, same_problem['id'], '8=-2y-6')
    assert 'remediation_suggestion' not in availability(client, same_problem)

    with TestClient(app) as other:
        login(other, 'learning-second@example.com')
        other_problem = new_tutor(other, '-3(x-2)=12')
        turn(other, other_problem['id'], '-3x-6=12')
        assert 'remediation_suggestion' not in availability(other, other_problem)

    second = new_tutor(client, '-3(x-2)=12')
    turn(client, second['id'], '-3x-5=12')
    assert 'remediation_suggestion' not in availability(client, second)

    snapshot, _ = turn(client, second['id'], '-3x-6=12')
    assert '음수 곱셈과 분배법칙' in availability(client, second)['remediation_suggestion']
    assert snapshot['events'][-1]['response']['verification']['judgement'] == 'incorrect'
    # 덧붙인 힌트 요청이나 화면 재진입 후에도 마지막 제출의 추천을 볼 수 있다.
    turn(client, second['id'], intent='more_help')
    assert 'remediation_suggestion' in availability(client, second)
    assert client.get(f"/tutor-sessions/{second['id']}/learning-path").status_code == 404

    path = start(client, second)
    assert path['phase'] == 'remediation'
    assert '음수끼리 곱하면 양수' in path['remediation']['text']
    assert any(card['concept_id'] == 'm1.s1.u03.c007' for card in path['remediation']['concept_cards'])
    assert turn(client, second['id'], 'x=-2')[0]['state']['solved']
    assert '음수 곱셈과 분배법칙' in availability(client, second)['remediation_suggestion']
    assert next_activity(client, path)['phase'] == 'practice'


def test_cycle_uses_new_attempts_waits_for_review_and_restores(learner):
    database, _, client, source, clock = learner
    assert client.get(f"/tutor-sessions/{source['id']}/learning-path").status_code == 404
    first = start(client, source)
    assert start(client, source)['id'] == first['id']
    assert first['remediation'] and first['mastery_claim'] is False
    path = independent(client, source)
    independent_id = path['active_session_id']
    assert path['phase'] == 'independent'
    incorrect, _ = turn(client, independent_id, 'x=0')
    assert incorrect['state']['assisted'] is False
    completed, replay = turn(client, independent_id, lines=equation_work(path['history'][-1]['target_text'], 2))
    assert completed['state']['independent_verified'] is True
    path = read(client, path)
    assert path['phase'] == 'review_due' and path['status'] == 'review_scheduled'
    assert path['active_session_id'] is None and path['mastery_claim'] is False
    assert len({item['session_id'] for item in path['history']}) == 2
    assert path['history'][-1]['outcome']['code'] == 'independent_pass'
    assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
    # 완료 요청 재전송은 같은 결과지만 종료된 독립 시도에 새 힌트를 추가할 수 없다.
    assert client.post(f'/tutor-sessions/{independent_id}/turns', json=replay).status_code == 200
    assert client.post(f'/tutor-sessions/{independent_id}/turns', json={**replay,
        'request_id': 'another-help-001', 'expected_revision': completed['revision'], 'intent': 'hint'}).status_code == 409
    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'review' and path['history'][-1]['is_new_question'] is True
    turn(client, path['active_session_id'], lines=equation_work(path['history'][-1]['target_text'], 4))
    path = read(client, path)
    assert path['phase'] == 'review_due' and path['review_count'] == 1
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
    assert path['review_due_at'].startswith('2026-11-27')
    # 서버를 다시 만들어도 같은 계정의 순환과 복습 예약을 복원한다.
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path
        assert restored.get(f'/tutor-sessions/{independent_id}/learning-path').json()['id'] == path['id']


def test_expression_uses_equation_error_for_remediation_and_completes_learning_cycle(learner):
    database, _, client, _, clock = learner
    first = new_tutor(client, '-2(x-3)=8')
    wrong, _ = turn(client, first['id'], '-2x-6=8')
    assert wrong['events'][-1]['response']['action'] == 'retry'

    expression = new_tutor(client, '-3(x-2)+4x')
    wrong, _ = turn(client, expression['id'], '-3x-6+4x')
    assert wrong['events'][-1]['response']['evidence']['concept_error'] == 'negative_distribution_sign'
    availability = client.get(f"/tutor-sessions/{expression['id']}/learning-availability").json()
    assert '음수 곱셈과 분배법칙' in availability['remediation_suggestion']
    source = start(client, expression)
    assert source['type']['code'] == '7103030'
    assert '음수 곱셈과 분배법칙' in source['remediation']['title']
    assert {'m1.s1.u02.c015', 'm1.s1.u02.c019'} <= {card['concept_id'] for card in source['remediation']['concept_cards']}
    solved, _ = turn(client, expression['id'], 'x+6')
    assert solved['state']['solved'] is True

    path = next_activity(client, read(client, source))
    assert path['phase'] == 'practice'
    turn(client, path['active_session_id'], '4x+2')
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent'
    wrong, _ = turn(client, path['active_session_id'], '3x+1')
    assert wrong['events'][-1]['response']['action'] == 'retry' and not wrong['state']['assisted']
    solved, _ = turn(client, path['active_session_id'], lines=(path['history'][-1]['target_text'] + '=3x-1',))
    assert solved['state']['independent_verified'] is True
    path = read(client, path)
    assert path['status'] == 'review_scheduled'
    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'review'
    turn(client, path['active_session_id'], lines=(path['history'][-1]['target_text'] + '=5x-3',))
    path = read(client, path)
    assert [activity['outcome']['code'] for activity in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']
    assert len({activity['source_question_id'] for activity in path['history']}) == 3

    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path


@pytest.mark.parametrize('type_code, source_text, wrong, corrected, concept_ids, answers', [
    ('7102035', '(-3/5)*(-10/9)', '-2/3', '2/3', {'m1.s1.u02.c015', 'm1.s1.u02.c017'}, ('1/8', '-2/3', '-9/8')),
    ('7102042', '(-3/4)÷(1/2)*(-2)', '-3/4', '3',
     {'m1.s1.u02.c015', 'm1.s1.u02.c020', 'm1.s1.u02.c022', 'm1.s1.u02.c023', 'm1.s1.u02.c024'}, ('12/5', '-9', '21')),
    ('7102018', '(+18)+(-9)', '27', '9', {'m1.s1.u02.c009', 'm1.s1.u02.c010'}, ('-5', '-9', '-4')),
    ('7102022', '(-8)-(-3)', '-11', '-5', {'m1.s1.u02.c012'}, ('10', '-10', '11')),
    ('7102020', r'다음을 계산하여라. $\frac{3}{8}+(-\frac{1}{8})$', '1/8', '0.25',
     {'m1.s1.u02.c009', 'm1.s1.u02.c010'}, ('-11/6', '-4.9', '7.7')),
    ('7102023', '(+2.5)-(-1.25)', '1.25', '15/4', {'m1.s1.u02.c012'}, ('11.3', '-43/24', '-1')),
    ('7102029', '(+2)-(-3)+(-4)', '-5', '1', {'m1.s1.u02.c013'}, ('5.8', '10', '0')),
    ('7102030', '2/3-1/6+1/2', '1/2', '1', {'m1.s1.u02.c013', 'm1.s1.u02.c014'}, ('0.7', '-6', '-1/10')),
])
def test_arithmetic_cycle_uses_same_bank_matcher_and_second_unit_cards(learner, type_code, source_text, wrong, corrected,
                                                                      concept_ids, answers):
    database, _, client, _, clock = learner
    source = new_tutor(client, source_text)
    matched = client.get(f"/submissions/{source['submission_id']}").json()['type_match']
    bank = get_unit_matcher(DEFAULT_BANK)
    assert matched['scope'] == bank.scopes[type_code]
    assert matched['selected_type'] == {'source_topic_code': type_code, 'source_topic_name': bank.catalog[type_code]}
    assert source['type_match']['selected_type'] == matched['selected_type']
    assert matched['method'] == 'confirmed_problem_rule'
    assert source['target_selection']['arithmetic_type_code'] == type_code
    wrong_turn, _ = turn(client, source['id'], wrong)
    wrong_turn, _ = turn(client, source['id'], intent='hint')
    feedback = wrong_turn['events'][-1]['response']
    assert feedback['verification']['first_error_step_id'] == 'response'
    assert feedback['action'] == 'error_hint'
    corrected_turn, _ = turn(client, source['id'], corrected)
    assert corrected_turn['state']['solved'] is True

    path = start(client, source)
    assert path['type']['code'] == type_code
    assert {card['concept_id'] for card in path['remediation']['concept_cards']} == concept_ids
    path = next_activity(client, path)
    turn(client, path['active_session_id'], answers[0])
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent' and path['history'][-1]['is_new_question'] is True
    result, _ = turn(client, path['active_session_id'], lines=(path['history'][-1]['target_text'] + '=' + answers[1],))
    assert result['state']['independent_verified'] is True and not result['state']['assisted']
    path = read(client, path)
    assert path['status'] == 'review_scheduled'

    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'review' and path['history'][-1]['is_new_question'] is True
    turn(client, path['active_session_id'], lines=(path['history'][-1]['target_text'] + '=' + answers[2],))
    path = read(client, path)
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path


@pytest.mark.parametrize('code, text, wrong, corrected, attempts', [
    ('7102026', '6-(2-5)+□=7', ('x+9=8', '-2'), ('x+9=7', '-2'),
     (('-9',), ('0.25',), ('4.75',))),
    ('7102027', '어떤 수에서 -3을 빼야 할 것을 잘못하여 더했더니 -1이 되었다. 바르게 계산한 답을 구하여라.',
     ('y+(-3)=-1', 'y=2', '2'), ('y+(-3)=-1', 'y=2', '2-(-3)=5'), (
         ('x-(-5)=-2', 'x=-7', '-12'), ('y-(-4)=13', 'y=9', '9+(-4)=5'), ('x+(-16)=-2', 'x=14', '30'))),
])
def test_number_problems_support_verified_retry_and_delayed_review(learner, code, text, wrong, corrected, attempts):
    database, _, client, _, clock = learner
    source = new_tutor(client, text)
    assert source['target_text'] == text and source['target_selection']['number_type_code'] == code
    hint, _ = turn(client, source['id'], intent='hint')
    assert hint['events'][-1]['response']['model'] is None and hint['state']['assisted']
    wrong_turn, _ = turn(client, source['id'], lines=wrong)
    verification = wrong_turn['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == ('line-1' if code == '7102026' else 'line-3')
    assert not wrong_turn['state']['solved']
    if code == '7102027':
        partial, _ = turn(client, source['id'], lines=corrected[:-1])
        assert partial['events'][-1]['response']['verification']['reason_code'] == 'word_answer_required'
        assert not partial['state']['solved']
    solved, _ = turn(client, source['id'], lines=corrected)
    assert solved['state']['solved']

    path = start(client, source)
    assert path['type']['code'] == code and path['remediation']['concept_cards']
    for mode, lines in zip(('practice', 'independent', 'review'), attempts):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        assert path['phase'] == mode and path['history'][-1]['is_new_question']
        result, _ = turn(client, path['active_session_id'], lines=lines)
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] == (mode != 'practice')
        path = read(client, path)
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']
    assert len({item['source_question_id'] for item in path['history']}) == 3
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path


@pytest.mark.parametrize("ask_for_help", [False, True])
def test_consecutive_sum_reaches_new_independent_work_and_delayed_review(learner, ask_for_help):
    database, _, client, _, clock = learner
    source = new_tutor(client, '연속한 두 짝수의 합이 58일 때, 두 수 중 큰 수를 구하여라.')
    assert source['target_selection']['word_type_code'] == '7103064'
    assert source['target_selection']['normalized_text'] is None
    gap_error, _ = turn(client, source['id'], lines=('x+(x+1)=58', '30'))
    assert gap_error['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    assert gap_error['state']['solved'] is False
    fixed, _ = turn(client, source['id'], lines=('x+(x+2)=58', 'x=28', '30'))
    assert fixed['state']['solved'] is True
    path = start(client, source)
    assert path['type']['code'] == '7103064' and path['remediation']['concept_cards']
    assert learning_catalog.problem_key(source['target_text']) == learning_catalog.problem_key(
        '연속하는 두 짝수의 합이 58일 때, 이 두 짝수를 구하여라.')
    path = next_activity(client, path)
    practice = path['history'][-1]
    assert practice['target_text'] == practice['question_text'] and '홀수' in practice['target_text']
    turn(client, practice['session_id'], lines=('x+(x+2)=48', 'x=23', '23, 25'))

    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent' and path['history'][-1]['is_new_question'] is True
    assert path['history'][-1]['question_text'].endswith('구하여라.')
    independent_id = path['active_session_id']
    intermediate, _ = turn(client, independent_id, lines=('(n-2)+n+(n+2)=84', 'n=28'))
    assert intermediate['state']['independent_verified'] is False and intermediate['state']['assisted'] is False
    if ask_for_help:
        helped, payload = turn(client, independent_id, intent='more_help')
        response = helped['events'][-1]['response']
        assert response['verification']['reason_code'] == 'word_answer_required'
        assert helped['state']['hint_count'] == 1 and helped['state']['assisted'] is True
        replay = client.post(f'/tutor-sessions/{independent_id}/turns', json=payload)
        assert replay.status_code == 200 and replay.json()['state']['hint_count'] == 1
    completed, _ = turn(client, independent_id, lines=('(n-2)+n+(n+2)=84', 'n=28', '26,28,30'))
    assert completed['state']['solved'] is True
    assert completed['state']['independent_verified'] == (not ask_for_help)
    path = read(client, path)
    if ask_for_help:
        assert path['phase'] == 'review_due' and path['review_due_at'] is not None
        assert path['history'][-1]['outcome']['code'] == 'independent_assisted_complete'
        assert not path['history'][-1]['outcome']['independent_verified']
    else:
        assert path['status'] == 'review_scheduled'
        clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == 'review' and path['history'][-1]['is_new_question'] is True
        turn(client, path['active_session_id'], lines=('(x-2)+(x-1)+x=30', 'x=11'))
        path = read(client, path)
        assert path['history'][-1]['outcome']['code'] == 'review_pass'
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path


def test_word_problem_lifecycle_requires_setup_and_preserves_question(learner):
    database, _, client, _, clock = learner
    text = '어떤 수를 4배 하여 2를 뺀 수는 그 수의 3배보다 8만큼 크다. 어떤 수를 구하여라.'
    source = new_tutor(client, text)
    reversed_text = '그 수의 3배는 어떤 수를 4배 하여 2를 뺀 수보다 8만큼 작다. 어떤 수를 구하여라.'
    assert learning_catalog.problem_key(text) == learning_catalog.problem_key(reversed_text)
    different_direction = reversed_text.replace('작다', '크다')
    assert learning_catalog.problem_key(text) != learning_catalog.problem_key(different_direction)
    session_url = f"/submissions/{source['submission_id']}/tutor-sessions"
    reopened = client.post(session_url, json={'expected_input_version_number': 1, 'target_text': 'x=10'})
    assert reopened.status_code == 201 and reopened.json()['id'] == source['id']
    assert source['target_selection']['status'] == 'word_problem' and source['target_text'] == text

    wrong, _ = turn(client, source['id'], lines=('4x-2=3x-8', 'x=10'))
    check = wrong['events'][-1]['response']['verification']
    assert check['first_error_step_id'] == 'line-1' and check['reason_code'] == 'word_setup_mismatch'
    corrected, _ = turn(client, source['id'], lines=('4x-2=3x+8', 'x=10'))
    assert corrected['state']['solved'] is True

    path = start(client, source)
    assert path['type']['code'] == '7103063' and path['remediation']['concept_cards']
    path = next_activity(client, path)
    practice = path['history'][-1]
    assert practice['target_text'] == practice['question_text'] and '어떤 수' in practice['target_text']
    assert '2(x+5)=4x-6' not in client.get(f"/tutor-sessions/{practice['session_id']}").text
    turn(client, practice['session_id'], lines=('2(x+5)=4x-6', 'x=8'))
    path = next_activity(client, read(client, path))
    independent_id = path['active_session_id']
    assert path['history'][-1]['is_new_question'] is True
    answer_only, _ = turn(client, independent_id, lines=('x=18',))
    assert answer_only['state']['solved'] is False and answer_only['state']['assisted'] is False
    verified, _ = turn(client, independent_id, lines=('x+40=3x+4', 'x=18'))
    assert verified['state']['independent_verified'] is True
    path = read(client, path)
    assert path['status'] == 'review_scheduled'

    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'review' and path['history'][-1]['is_new_question'] is True
    assert path['history'][-1]['source_question_id'] not in {activity['source_question_id'] for activity in path['history'][:-1]}
    turn(client, path['active_session_id'], lines=('5x-3=4x+1', 'x=4'))
    path = read(client, path)
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
        login(restored, register=False)
        assert read(restored, path) == path


@pytest.fixture
def limited_equation_catalog(monkeypatch):
    items, error = learning_catalog.load_catalog()
    assert error is None
    # 운영 문항이 보강되어도 이 두 테스트는 의도적으로 새 문항이 소진되는 상황을 재현한다.
    equations = [item['id'] for item in items if item['type_code'] == '7103047'][:4]
    limited = [item for item in items if item['type_code'] != '7103047' or item['id'] in equations]
    monkeypatch.setattr(learning_catalog, 'load_catalog', lambda _bank: (limited, None))


def test_independent_help_is_not_a_pass_and_delayed_review_can_reuse(learner, limited_equation_catalog):
    _, _, client, source, clock = learner
    path = independent(client, source)
    for intent in ('hint', 'more_help', 'answer'):
        # 답을 입력한 채 도움을 요청해도 제출 전에는 독립 풀이가 끝나지 않는다.
        help_response, _ = turn(client, path['active_session_id'], intent=intent, lines=('x=2',))
        assert not help_response['state']['solved'] and not help_response['state']['independent_verified']
        assert help_response['state']['attempts'] == 0
        waiting = read(client, path)
        assert waiting['phase'] == 'independent' and waiting['review_due_at'] is None
        assert waiting['history'][-1]['outcome']['verified_complete'] is False
    assert help_response['state']['assisted'] is True
    turn(client, path['active_session_id'], 'x=0')
    still_active = read(client, path)
    assert still_active['phase'] == 'independent' and still_active['history'][-1]['outcome']['code'] == 'incorrect'
    turn(client, path['active_session_id'], lines=equation_work(path['history'][-1]['target_text'], 2))
    path = read(client, path)
    assert path['phase'] == 'review_due' and path['review_due_at'] is not None
    assert path['history'][-1]['outcome']['code'] == 'independent_assisted_complete'
    assert not path['history'][-1]['outcome']['independent_verified']
    from app.tutor.step_verifier import _equation
    reused = False
    sessions = {item['session_id'] for item in path['history']}
    for round_number in (1, 2, 3):
        clock['now'] = learning_paths._time(path['review_due_at'])
        path = next_activity(client,read(client,path))
        item = path['history'][-1]
        assert path['phase'] == 'review' and item['session_id'] not in sessions
        sessions.add(item['session_id'])
        if not item['is_new_question']:
            reused = True
            assert '지연 복습' in item['selection_reason']
        turn(client,item['session_id'],lines=equation_work(item['target_text'],_equation(item['target_text'],'x')['root']))
        path = read(client,path)
        assert path['review_count'] == round_number
    assert reused and path['status'] == 'completed' and path['review_due_at'] is None


def test_confirmed_problem_resolves_instead_of_provisional_matcher_hint():
    for body, reference_code, expected in (
        ('08 다음 방정식을 풀어라.\nx+(x+x/2)/2=6x-4', '7103042', '7103050'),
        ('$x=-3$일 때, $2x+5$의 값을 구하여라.', '8102043', '7103016'),
    ):
        profile = resolve_learning_profile({
            'source_text': body, 'target_text': body, 'input_kind': 'photo',
            'type_match': {'method': 'matcher', 'is_provisional': True,
                           'selected_type': {'source_topic_code': reference_code}},
        })
        assert (profile.type_code, profile.source) == (expected, 'confirmed_problem')


def test_explicit_equality_property_prompt_keeps_its_practice_type(learner):
    _, _, client, _, _ = learner
    source = new_tutor(client, '등식의 성질을 이용하여 다음 방정식을 풀어라. 3x-7=20',
                       grade=1, semester=1, unit_code='03', topic_code='7103050')
    assert source['type_match']['selected_type']['source_topic_code'] == '7103050'
    assert start(client, source)['type']['code'] == '7103042'


def test_fraction_uses_bank_questions_and_concept_cards(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, r'\frac{x+3}{2}=x-1')
    assert source['target_text'] == '(x+3)/2=x-1'
    availability = f"/tutor-sessions/{source['id']}/learning-availability"
    assert client.get(availability).json()['available'] is True
    assert client.get(f"/tutor-sessions/{source['id']}/learning-path").status_code == 404
    path = start(client, source)
    assert path['type']['code'] == '7103050'
    assert any(card['concept_id'] == 'm1.s1.u03.c021' for card in path['remediation']['concept_cards'])
    items, error = learning_catalog.load_catalog()
    assert error is None
    bank_equations = {item['source_question_id']: item['target_text'] for item in items if item['type_code'] == '7103050'}
    seen = {learning_catalog.problem_key(source['target_text'])}
    for phase in ('practice', 'independent'):
        path = next_activity(client, read(client, path))
        activity = path['history'][-1]
        assert path['phase'] == phase and activity['is_new_question']
        target = activity['target_text']
        assert bank_equations[activity['source_question_id']] == target and '/' in target
        signature = learning_catalog.problem_key(target)
        assert signature not in seen
        seen.add(signature)
        answer = learning_catalog._equation(target, 'x')['root']
        correct, _ = turn(client, path['active_session_id'], lines=equation_work(target, answer))
        assert correct['state']['solved']
        if phase == 'independent':
            assert correct['state']['independent_verified'] is True
    path = read(client, path)
    assert path['status'] == 'review_scheduled'
    clock['now'] += timedelta(days=1)
    assert next_activity(client, read(client, path))['phase'] == 'review'

    unsupported = new_tutor(client, 'x=x+1')
    assert unsupported['type_match']['crosscheck']['status'] == 'pending'
    blocked = client.get(f"/tutor-sessions/{unsupported['id']}/learning-availability").json()
    assert not blocked['available'] and '유형' in blocked['reason']
    with pytest.raises(ValueError, match='검수한 유일해 일차방정식'):
        resolve_learning_profile({'target_text': 'x=x+1'})


def test_cookie_ownership_and_duplicate_next_are_enforced(learner):
    _, app, client, source, _ = learner
    path = start(client, source)
    body = {'expected_revision': path['revision']}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(f"/learning-paths/{path['id']}/next", json=body).status_code, range(2)))
    assert sorted(results) == [200, 409]
    assert len(read(client, path)['history']) == 1
    with TestClient(app) as second:
        assert second.get('/learning-paths').status_code == 401
        login(second, 'learning-second@example.com')
        assert second.get('/learning-paths').json() == []
        assert second.get(f"/learning-paths/{path['id']}").status_code == 404
        assert second.post(f"/learning-paths/{path['id']}/next", json=body).status_code == 404
        assert second.get(f"/tutor-sessions/{source['id']}/learning-path").status_code == 404
        assert second.get(f"/tutor-sessions/{source['id']}/learning-availability").status_code == 404
        assert second.post(f"/tutor-sessions/{source['id']}/learning-path", json={}).status_code == 404


def test_new_questions_exclude_the_students_other_paths_and_answer_history(learner, limited_equation_catalog):
    _, app, client, source, _ = learner
    viewed = new_tutor(client, '2*y-3=-5')
    answered, _ = turn(client, viewed['id'], intent='answer')
    assert answered['state']['answer_revealed'] is True
    with TestClient(app) as other:
        login(other, 'learning-other-history@example.com')
        someone_elses = new_tutor(other, '-3x+4=-2')
        turn(other, someone_elses['id'], intent='answer')
    path = next_activity(client, start(client, source))
    # 다른 학생에게 공개한 문항은 이 학생의 새 문항 후보에서 제외하지 않는다.
    assert path['history'][-1]['target_text'] == '-3x+4=-2'
    turn(client, path['active_session_id'], 'x=2')
    path = next_activity(client, read(client, path))
    assert path['history'][-1]['target_text'] == 'x=3x-8'
    assert path['phase'] == 'independent'
    another = next_activity(client, start(client, new_tutor(client, '4x+5=33')))
    assert another['history'][-1]['target_text'] == '-3x=2x-10'
    turn(client, another['active_session_id'], 'x=2')
    exhausted = read(client, another)
    assert exhausted['status'] == 'unavailable'
    assert '새 문항이 부족' in exhausted['next_action']['reason']
    assert client.post(f"/learning-paths/{another['id']}/next", json={'expected_revision': exhausted['revision']}).status_code == 409


@pytest.mark.parametrize('edit_original', [True, False])
def test_changed_source_blocks_path_and_changed_activity_can_be_replaced(learner, edit_original):
    _, _, client, source, _ = learner
    path = next_activity(client, start(client, source))
    active = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    target = source if edit_original else active
    response = client.post(f"/submissions/{target['submission_id']}/confirm", json={
        'content_text': '2x+3=19', 'expected_version_number': 1})
    assert response.status_code == 200, response.text
    stale = read(client, path)
    assert stale['status'] == ('source_changed' if edit_original else 'activity_changed')
    assert stale['active_session_id'] is None
    assert client.post(f"/tutor-sessions/{active['id']}/turns", json={
        'request_id': 'stale-study-001', 'expected_revision': 0,
        'intent': 'submit', 'student_text': 'x=-1', 'steps': []}).status_code == 409
    if edit_original:
        assert not stale['next_action']['available']
        assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': stale['revision']}).status_code == 409
        return
    reopened = start(client, source)
    assert reopened['id'] == path['id'] and reopened['next_action']['available']
    replacement = next_activity(client, reopened)
    stopped, fresh = replacement['history']
    assert stopped['session_id'] == active['id'] and stopped['outcome']['code'] == 'activity_changed'
    assert fresh['session_id'] != stopped['session_id'] and fresh['catalog_item_id'] != stopped['catalog_item_id']
    assert fresh['is_new_question'] and fresh['mode'] == replacement['phase'] == path['phase']
    answer = learning_catalog._equation(fresh['target_text'], 'x')['root']
    assert turn(client, fresh['session_id'], f'x={answer}')[0]['state']['solved']
    assert next_activity(client, read(client, replacement))['phase'] == 'independent'


@pytest.mark.parametrize(('text', 'code', 'wrong', 'correct', 'stage', 'independent_type'), (
    ('2(3x-2)+□=4x+3에서 □ 안에 알맞은 식을 구하여라.', '7103032',
     ('□=10x-1',), ('□=(4x+3)-2(3x-2)=-2x+7',), 'recovery_inverse', '7103033'),
    ('어떤 일차식에서 3x-4를 빼어야 할 것을 잘못하여 더했더니 -2x+3이 되었다. 옳게 계산한 식을 구하여라.',
     '7103033', ('-5x+7', '-2x+3'), ('-5x+7', '-8x+11'), 'recovery_apply', '7103033'),
))
def test_expression_recovery_uses_observed_stage_in_next_learning(learner, text, code, wrong, correct, stage, independent_type):
    database, _, client, _, clock = learner
    source = new_tutor(client, text)
    assert source['target_text'] == text
    assert source['target_selection']['recovery_type_code'] == code
    error, _ = turn(client, source['id'], lines=wrong)
    error, _ = turn(client, source['id'], intent='hint')
    response = error['events'][-1]['response']
    assert response['action'] == 'error_hint' and response['model'] is None
    assert response['verification']['first_error_step_id'] == f'line-{len(wrong)}'
    assert response['evidence']['concept_error'] == stage
    assert ('원래 하라고' if stage == 'recovery_apply' else '반대 연산') in response['message']
    additional, _ = turn(client, source['id'], intent='more_help')
    assert additional['events'][-1]['response']['message'] != response['message']
    solved, _ = turn(client, source['id'], lines=correct)
    assert solved['state']['learning_status'] == 'solved_with_help'

    path = start(client, source)
    assert path['type']['code'] == code
    first_card = path['remediation']['concept_cards'][0]['concept_id']
    assert first_card == ('m1.s1.u03.c011' if stage == 'recovery_apply' else 'm1.s1.u03.c012')
    for mode, expected_type in (('practice', code), ('independent', independent_type), ('review', code)):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            assert not path['next_action']['available']
            with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        attempt_id = path['active_session_id']
        session = client.get(f'/tutor-sessions/{attempt_id}').json()
        problem = read_expression_recovery(session['target_text'])
        assert problem.type_code == expected_type
        if mode == 'practice':
            assert session['type_match']['selected_type']['source_topic_code'] == expected_type
        else:
            assert session['type_match'] is None
        recovered = _linear_text(*problem.recovered, problem.variable)
        answer = _linear_text(*problem.answer, problem.variable)
        if mode == 'independent' and problem.corrected_template:
            partial, _ = turn(client, attempt_id, lines=(answer,))
            assert not partial['state']['independent_verified'] and not partial['state']['assisted']
        lines = (recovered, answer) if problem.corrected_template else (answer,)
        result, _ = turn(client, attempt_id, lines=lines)
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len({item['source_question_id'] for item in path['history']}) == 3
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


@pytest.mark.parametrize(('text', 'code', 'wrong_setup', 'setup', 'wrong_answer', 'answer', 'hint'), (
    ('x에 대한 방정식 2ax-6=3의 해가 x=-2일 때, a의 값을 구하여라.', '7103057',
     '4a-6=3', '-4a-6=3', 'a=9/4', 'a=-9/4', '대입'),
    ('비례식 (3x-1):2=(2x+3):5를 만족하는 x의 값을 구하여라.', '7103052',
     '2(3x-1)=5(2x+3)', '5(3x-1)=2(2x+3)', 'x=2', 'x=1', '내항'),
))
def test_linear_transform_reuses_setup_for_learning_cycle(learner, text, code, wrong_setup, setup, wrong_answer, answer, hint):
    database, _, client, _, clock = learner
    source = new_tutor(client, text)
    assert source['target_text'] == text and source['target_selection']['transform_type_code'] == code
    wrong, _ = turn(client, source['id'], lines=(wrong_setup,))
    wrong, _ = turn(client, source['id'], intent='hint')
    response = wrong['events'][-1]['response']
    assert response['action'] == 'error_hint' and response['model'] is None
    assert response['verification']['first_error_step_id'] == 'line-1'
    assert response['evidence']['reason_code'] == 'transform_setup'
    assert hint in response['message'] and not wrong['state']['answer_revealed']
    correct_setup, _ = turn(client, source['id'], lines=(setup, wrong_answer))
    correct_setup, _ = turn(client, source['id'], intent='hint')
    second = correct_setup['events'][-1]['response']
    assert second['verification']['first_error_step_id'] == 'line-2'
    assert second['evidence']['reason_code'] == 'transform_solve' and '양변' in second['message']
    problem = read_linear_transform(text)
    restated = f'{problem.given[0]}={problem.given[1]}' if problem.given else problem.original_relation
    solved, _ = turn(client, source['id'], lines=(restated, setup, answer))
    assert solved['state']['learning_status'] == 'solved_with_help'

    path = start(client, source)
    assert path['type']['code'] == code and path['remediation']['concept_cards']
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = read_linear_transform(attempt['target_text'])
        assert problem.type_code == code and path['history'][-1]['is_new_question']
        if mode == 'independent':
            partial, _ = turn(client, attempt['id'], lines=(str(problem.answer),))
            assert not partial['state']['independent_verified'] and not partial['state']['assisted']
        result, _ = turn(client, attempt['id'], lines=(problem.equation, str(problem.answer)))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len({item['source_question_id'] for item in path['history']}) == 3
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


def test_proportion_holds_when_cross_multiplied_root_makes_divisor_zero(learner):
    _, _, client, _, _ = learner
    source = new_tutor(client, '비례식 x:x=2:1을 만족하는 x의 값을 구하여라.')
    assert source['target_selection']['status'] == 'open_problem'
    result, _ = turn(client, source['id'], lines=('x=2x', 'x=0'))
    assert result['events'][-1]['response']['verification']['judgement'] == 'undetermined'
    assert not result['state']['solved']


def test_inequality_feedback_transfers_to_new_type_and_review(learner):
    _, app, client, _, clock = learner
    source = new_tutor(client, '일차부등식 -2x+4≥10의 해를 구하여라.')
    assert source['target_selection']['status'] == 'linear_inequality'
    matches = classify_for_tutoring(get_unit_matcher(), '다음 일차부등식을 풀어라. 3(x-4)+1 > 2x+7')
    assert matches['scope']['grade'] == 2
    assert matches['selected_type']['source_topic_code'] == '8103014'
    for wrong, expected in (('x<=-4', 'inequality_boundary'), ('x<-3', 'inequality_inclusion'), ('x>=-3', 'inequality_direction')):
        snapshot, _ = turn(client, source['id'], lines=('-2x>=6', wrong))
        response = snapshot['events'][-1]['response']
        assert response['verification']['first_error_step_id'] == 'line-2'
        assert response['evidence']['concept_error'] == expected and response['model'] is None
    snapshot, _ = turn(client, source['id'], intent='hint')
    response = snapshot['events'][-1]['response']
    assert '음수' in response['message'] and not snapshot['state']['answer_revealed']
    scaffold, _ = turn(client, source['id'], intent='more_help')
    assert '반대 방향' in scaffold['events'][-1]['response']['message']
    fixed, _ = turn(client, source['id'], lines=('-2x>=6', '-3>=x'))
    assert fixed['state']['learning_status'] == 'solved_with_help'
    path = start(client, source)
    assert path['type']['code'] == '8103011'
    assert [card['concept_id'] for card in path['remediation']['concept_cards']] == ['m2.s1.u03.c003', 'm2.s1.u03.c005']

    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            with TestClient(app) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        attempt_id = path['active_session_id']
        attempt = client.get(f'/tutor-sessions/{attempt_id}').json()
        problem = read_linear_inequality(attempt['target_text'])
        step = problem.original
        if mode == 'independent':
            assert problem.type_code != '8103011' and step.coefficient < 0
            wrong, _ = turn(client, attempt_id, lines=(f'{problem.variable}={step.boundary}',))
            assert not wrong['state']['independent_verified'] and not wrong['state']['assisted']
        isolated = f'{step.coefficient}{problem.variable} {step.original_relation} {-step.constant}'
        boundary = f'({-step.constant})/({step.coefficient})'
        if step.coefficient == 1 and step.left.constant:
            boundary = f'({step.right.constant})-({step.left.constant})'
        solved, _ = turn(client, attempt_id,
                         lines=(isolated, f'{problem.variable} {step.relation} {boundary}'))
        assert solved['state']['solved'] and not solved['state']['assisted']
        assert solved['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len({item['source_question_id'] for item in path['history']}) == 3
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


@pytest.mark.parametrize(('text', 'wrong_lines', 'right_lines', 'reason'), (
    ('일차함수 y=-2x+3에서 x=-2일 때 y의 값을 구하여라.',
     ('y=-2*(2)+3',), ('y=-2*(-2)+3', 'y=7'), 'substitution_value_changed'),
    ('일차함수 f(x)=2x-3에서 f(k)=5일 때 k의 값을 구하여라.',
     ('2k-3=-5',), ('2k-3=5', 'k=4'), 'transform_setup'),
))
def test_linear_function_learns_in_the_requested_direction(learner, text, wrong_lines, right_lines, reason):
    _, app, client, _, clock = learner
    source = new_tutor(client, text)
    source_problem = read_linear_function(text)
    if isinstance(source_problem, Substitution):
        wrong_calc, _ = turn(client, source['id'], lines=('y=-2*(-2)+3', 'y=-1'))
        check = wrong_calc['events'][-1]['response']['verification']
        assert check['first_error_step_id'] == 'line-2' and check['steps'][1]['reason_code'] == 'numeric_value_changed'
    wrong, _ = turn(client, source['id'], lines=wrong_lines)
    response = wrong['events'][-1]['response']
    assert response['verification']['steps'][0]['reason_code'] == reason and response['model'] is None
    assert not wrong['state']['solved']
    fixed, _ = turn(client, source['id'], lines=right_lines)
    assert fixed['state']['learning_status'] == 'solved_without_recorded_help'
    path = start(client, source)
    assert path['type']['code'] == LINEAR_FUNCTION_TYPE

    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            with TestClient(app) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        session_id = path['active_session_id']
        attempt = client.get(f"/tutor-sessions/{session_id}").json()
        problem = read_linear_function(attempt['target_text'])
        assert type(problem) is type(source_problem) and path['history'][-1]['is_new_question']
        if isinstance(problem, Substitution):
            label = problem.result_label
            lines = (f'{label}={problem.substituted}', f'{label}={problem.answer}')
        else:
            lines = (problem.equation, f'{problem.variable}={problem.answer}')
        solved, _ = turn(client, session_id, lines=lines)
        assert solved['state']['solved'] and not solved['state']['assisted']
        assert solved['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len({item['source_question_id'] for item in path['history']}) == 3
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


def test_graph_help_and_learning_path(learner):
    _, app, client, _, clock = learner
    first = new_tutor(client, '두 점 (8,1),(10,9)을 지나는 직선의 기울기를 구하여라.')
    turn(client, first['id'], lines=('(9-1)/(8-10)',))
    url = f"/tutor-sessions/{first['id']}/learning-availability"
    assert not client.get(url).json().get('remediation_suggestion')
    source = new_tutor(client, '두 점 (3,4),(7,12)을 지나는 직선의 기울기를 구하여라.')
    wrong, _ = turn(client, source['id'], lines=('(12-4)/(3-7)', '2'))
    wrong, _ = turn(client, source['id'], intent='hint')
    response = wrong['events'][-1]['response']
    assert response['verification']['first_error_step_id'] == 'line-1'
    assert response['evidence']['concept_error'] == 'slope_point_order'
    assert response['action'] == 'error_hint' and response['model'] is None
    assert '같은 점' in response['message'] and not wrong['state']['solved']
    assert '순서' in client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()['remediation_suggestion']
    path = start(client, source)
    assert path['type']['code'] == SLOPE_TYPE
    assert path['remediation']['concept_cards'][0]['concept_id'] == 'm2.s1.u05.c006'
    fixed, _ = turn(client, source['id'], lines=('(4-12)/(3-7)', '2'))
    assert fixed['state']['learning_status'] == 'solved_with_help'

    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            with TestClient(app) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = read_graph_problem(attempt['target_text'])
        assert problem.type_code == SLOPE_TYPE and path['history'][-1]['is_new_question']
        solved, _ = turn(client, attempt['id'], lines=(str(problem.answers[0]),))
        assert solved['state']['solved'] and not solved['state']['assisted']
        assert solved['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len({item['source_question_id'] for item in path['history']}) == 3


def test_graph_intercepts_require_both_answers(learner):
    _, _, client, _, _ = learner
    source = new_tutor(client, '일차함수 y=2x-8의 그래프에서 x절편과 y절편을 각각 구하여라.')
    assert source['target_selection']['work_instruction']
    partial, _ = turn(client, source['id'], lines=('0=2x-8', 'x=4'))
    assert partial['events'][-1]['response']['verification']['completion'] == 'incomplete'
    wrong, _ = turn(client, source['id'], lines=('x=4', 'y=8', 'y=-8'))
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-2'
    assert not wrong['state']['solved']
    solved, _ = turn(client, source['id'], lines=('y=2(0)-8', 'x=4'))
    assert solved['state']['solved']


@pytest.mark.parametrize(('code', 'text', 'wrong_lines', 'code_of_error', 'partial_lines', 'final'), (
    (SLOPE_INTERCEPT_TYPE, '기울기가 4이고 y절편이 -7인 일차함수의 식을 구하여라.',
     ('y=4x+7',), 'line_intercept_changed', ('a=4', 'b=-7'), '4x-7=y'),
    (SLOPE_POINT_TYPE, '기울기가 -3이고 점 (2,5)를 지나는 일차함수의 식을 구하여라.',
     ('y=-3x+b', '5=-3*(-2)+b', 'y=-3x+11'), 'line_intercept_changed',
     ('y=-3x+b', '5=-3*2+b', 'b=11'), 'y=-3x+11'),
    (PARALLEL_INTERCEPT_TYPE, '직선 y=-4x+2와 평행하고 y절편이 7인 직선의 식을 구하여라.',
     ('a=4',), 'line_slope_changed', ('a=-4', 'b=7'), 'y=-4x+7'),
    (PARALLEL_POINT_TYPE, '직선 y=3x-1과 평행하고 점 (2,4)를 지나는 직선의 식을 구하여라.',
     ('a=3', '4=3*(-2)+b'), 'line_intercept_changed',
     ('a=3', '4=3*2+b', 'b=-2'), 'y=3x-2'),
))
def test_line_equation_learning_uses_verified_steps_and_distinct_activities(
    learner, code, text, wrong_lines, code_of_error, partial_lines, final,
):
    _, app, client, _, clock = learner
    source = new_tutor(client, text)
    assert 'y를 x의 식' in source['target_selection']['work_instruction']
    wrong, _ = turn(client, source['id'], lines=wrong_lines)
    wrong, _ = turn(client, source['id'], intent='hint')
    response = wrong['events'][-1]['response']
    verification = response['verification']
    assert response['action'] == 'error_hint' and response['model'] is None
    assert verification['first_error_step_id'] == f'line-{1 if code in (SLOPE_INTERCEPT_TYPE, PARALLEL_INTERCEPT_TYPE) else 2}'
    assert code_of_error in {row['reason_code'] for row in verification['steps']}

    partial, _ = turn(client, source['id'], lines=partial_lines)
    assert partial['events'][-1]['response']['action'] == 'work_confirmation'
    assert partial['events'][-1]['response']['message'] == WORK_CONFIRMATION_MESSAGE
    assert partial['state']['hint_count'] == wrong['state']['hint_count']
    assert not partial['state']['solved']
    fixed, _ = turn(client, source['id'], lines=(*partial_lines, final))
    assert fixed['state']['learning_status'] == 'solved_with_help'
    path = start(client, source)
    assert path['type']['code'] == code
    assert path['remediation']['concept_cards'][0]['concept_id'] == 'm2.s1.u05.c009'
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            with TestClient(app) as restored:
                login(restored, register=False)
                assert read(restored, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = read_graph_problem(attempt['target_text'])
        slope, intercept = problem.answers
        assert problem.type_code == code and path['history'][-1]['is_new_question']
        solved, _ = turn(client, attempt['id'], lines=(f'y=({slope})*x+({intercept})',))
        assert solved['state']['solved'] and not solved['state']['assisted']
        assert solved['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']
    assert len({item['source_question_id'] for item in path['history']}) == 3


def test_coordinate_learning_reuses_current_path_and_text_answer(learner):
    _, _, client, _, _ = learner
    source = new_tutor(client, '점 A(-7,2)은 어느 사분면 위에 있는지 구하여라.')
    assert '사분면' in source['target_selection']['work_instruction']
    wrong, _ = turn(client, source['id'], '제4사분면')
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'response'
    fixed, _ = turn(client, source['id'], lines=('x<0', 'y>0', '제2사분면'))
    assert fixed['state']['learning_status'] == 'solved_without_recorded_help'
    path = start(client, source)
    assert path['type']['code'] == QUADRANT_TYPE
    for mode in ('practice', 'independent'):
        path = next_activity(client, path)
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = read_graph_problem(attempt['target_text'])
        assert path['history'][-1]['is_new_question']
        solved, _ = turn(client, attempt['id'], lines=(str(problem.answers[0]),))
        assert solved['state']['independent_verified'] is (mode == 'independent')
        path = read(client, path)
    assert path['status'] == 'review_scheduled'


def test_equivalent_line_equations_share_recommendation_identity():
    from_intercept = '기울기가 2이고 y절편이 -1인 일차함수의 식을 구하여라.'
    from_point = '기울기가 2이고 점 (1,1)을 지나는 일차함수의 식을 구하여라.'
    assert learning_catalog.problem_key(from_intercept) == learning_catalog.problem_key(from_point)


def test_slope_recommendation_keeps_different_lines():
    first = '일차함수 y=2x+1의 그래프의 기울기를 구하여라.'
    same = '일차함수 y=x+x+1의 그래프의 기울기를 구하여라.'
    other_line = '일차함수 y=2x+3의 그래프의 기울기를 구하여라.'
    assert learning_catalog.problem_key(first) == learning_catalog.problem_key(same)
    assert learning_catalog.problem_key(first) != learning_catalog.problem_key(other_line)


def test_catalog_skips_a_single_bad_row(monkeypatch):
    before, _ = learning_catalog.load_catalog()
    original = learning_catalog._curated_target
    bad_id = before[0]['source_question_id']

    def malformed(row, entry):
        if row['id'] == bad_id:
            raise ValueError('불완전한 괄호')
        return original(row, entry)

    monkeypatch.setattr(learning_catalog, '_curated_target', malformed)
    items, error = learning_catalog.load_catalog()
    assert error is None
    assert items == [item for item in before if item['source_question_id'] != bad_id]


def test_catalog_skips_malformed_entries_without_reordering_valid_items(tmp_path, monkeypatch):
    before, error = learning_catalog.load_catalog()
    assert error is None
    entries = json.loads(learning_catalog.CURATED_DATA.read_text(encoding='utf-8'))
    first = entries[0]
    entries[1:1] = [dict(first, type_code='9999999'), dict(first, question_id=['invalid']),
                    dict(first, question_id=''), dict(first, target_text=[]), {'type_code': first['type_code']}, None,
                    dict(first)]
    curated = tmp_path / 'curated.json'
    curated.write_text(json.dumps(entries), encoding='utf-8')
    monkeypatch.setattr(learning_catalog, 'CURATED_DATA', curated)
    assert learning_catalog.load_catalog() == (before, None)


def test_catalog_loads_source_rows_in_batches(monkeypatch):
    original = learning_catalog.bank_connection
    queries = []

    @contextmanager
    def trace_bank(database):
        with original(database) as connection:
            connection.set_trace_callback(queries.append)
            yield connection

    monkeypatch.setattr(learning_catalog, 'bank_connection', trace_bank)
    items, error = learning_catalog.load_catalog()
    assert error is None and len(items) > 900
    source_queries = [statement for statement in queries if statement.startswith('SELECT q.*')]
    manifests = (learning_catalog.CURATED_DATA, *learning_catalog.TEXT_CURATED_DATA, *learning_catalog.FIGURE_CURATED_DATA)
    source_ids = {entry['question_id'] for path in manifests for _, _, entry in learning_catalog._read_manifest(path)}
    batch_count = ceil(len(source_ids) / learning_catalog._BANK_BATCH)
    assert len(source_queries) == batch_count + 1  # 검수 원본 묶음과 일차식 후보 조회


def test_path_listing_reuses_the_catalog_and_reads_owner_history_once_per_request(learner, monkeypatch):
    _, _, client, source, _ = learner
    paths = [start(client, source)]
    paths.extend(start(client, new_tutor(client, text)) for text in ('5x-2=38', '7x-4=10'))
    expected = [read(client, path) for path in reversed(paths)]
    original_context = learning_paths._selection_context
    original_key = learning_catalog.problem_key
    contexts, parsed = [], Counter()

    def record_context(connection, bank_database, owner_id):
        contexts.append(owner_id)
        return original_context(connection, bank_database, owner_id)

    def record_key(text):
        parsed[text] += 1
        return original_key(text)

    monkeypatch.setattr(learning_paths, '_selection_context', record_context)
    monkeypatch.setattr(learning_catalog, 'problem_key', record_key)
    learning_catalog._catalog_problem_key.cache_clear()
    learning_catalog._cached_catalog_index.cache_clear()
    for request_number in (1, 2):
        parsed.clear()
        response = client.get('/learning-paths')
        assert response.status_code == 200 and response.json() == expected
        assert len(contexts) == request_number
        if request_number == 1:
            assert len(parsed) > 400 and set(parsed.values()) == {1}
        else:
            assert set(parsed) == {'2x+3=17', '5x-2=38', '7x-4=10'} and set(parsed.values()) == {1}


@pytest.mark.parametrize(('code', 'text', 'work'), [
    ('7102012', '|x|<6인 음의 정수 x의 개수를 구하여라.', ('-6<x<0', '5개')),
    ('7102016', '-2.5<x<=2인 정수 x의 개수를 구하여라.', ('5',)),
    ('7102025', '-6보다 5만큼 큰 수를 a, 4보다 5만큼 작은 수를 b라 할 때, a-b의 값을 구하여라.', ('a=-6+5', 'b=4-5', 'a-b=0')),
    ('7103044', '방정식 -2x-2=-5x+3을 풀기 위해 이항하여 정리하였더니 ax=5가 되었다. 이때, a의 값을 구하여라.', ('3x=5', 'a=3')),
    ('7104004', 'y축 위에 있고 y좌표가 -5인 점의 좌표를 구하여라.', ('(0,-5)',)),
    ('7104020', '함수 y=-3x의 그래프가 점 (a+3,3a)을 지날 때, a의 값을 구하여라.', ('-3(a+3)=3a', 'a=-3/2')),
    ('8103018', '일차부등식 2x-a<3의 해가 x<4일 때, 상수 a의 값을 구하여라.', ('2*4-a=3', 'a=5')),
    ('8103020', '일차부등식 ax-4<0의 해가 x>-2일 때, 상수 a의 값을 구하여라.', ('a*(-2)-4=0', 'a=-2')),
    ('8103022', '일차부등식 3x-6>12와 x-2<3x-a의 해가 서로 같을 때, 상수 a의 값을 구하여라.', ('x>6', '6-2=18-a', 'a=14')),
])
def test_new_problem_types_use_shared_tutor_and_learning_path(learner, code, text, work):
    _, _, client, _, _ = learner
    source = new_tutor(client, text)
    solved, _ = turn(client, source['id'], lines=work)
    assert solved['events'][-1]['response']['verification']['completion'] == 'complete'
    path = start(client, source)
    assert path['type']['code'] == code
    assert path['next_action']['available']


def test_inequality_parameter_requires_the_same_direction_and_inclusion():
    assert read_linear_transform('일차부등식 ax-4<0의 해가 x<-2일 때, a의 값을 구하여라.') is None
    assert read_linear_transform('일차부등식 ax-4<0의 해가 x>=-2일 때, a의 값을 구하여라.') is None


def test_relative_numbers_require_the_requested_expression():
    problem = read_order_problem('-6보다 5만큼 큰 수를 a, 4보다 5만큼 작은 수를 b라 할 때, a-b의 값을 구하여라.')
    assert check_order_step(problem, 'a-a=0')[:2] == (False, False)
    assert check_order_step(problem, 'a-b=0')[:2] == (True, True)


def test_transposition_preserves_the_terms_of_the_original_equation():
    problem = '방정식 2x-3=7을 이항하여 정리하였더니 ax=20이 되었다. 이때, a의 값을 구하여라.'
    assert read_linear_transform(problem) is None
    assert read_linear_transform(problem.replace('20', '10')).answer == 2


def test_new_range_count_learning_cycle(learner, monkeypatch):
    _, _, client, _, clock = learner
    source = new_tutor(client, '두 유리수 -3.7과 2.5 사이에 있는 정수의 개수를 구하여라.')
    wrong, _ = turn(client, source['id'], lines=('7개',))
    assert wrong['events'][-1]['response']['verification']['judgement'] == 'incorrect'
    corrected, _ = turn(client, source['id'], lines=('-3.7<x<2.5', '6개'))
    assert corrected['state']['learning_status'] == 'solved_without_recorded_help'
    path = start(client, source)
    original = learning_paths._candidate
    selections = []

    def count_selection(*args, **kwargs):
        selections.append(args[3])
        return original(*args, **kwargs)

    monkeypatch.setattr(learning_paths, '_candidate', count_selection)
    for mode in ('practice', 'independent'):
        selections.clear()
        path = next_activity(client, path)
        assert selections == [mode]
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = prepare_target(attempt['target_text']).problem
        solved, _ = turn(client, attempt['id'], lines=(str(problem.answer),))
        assert solved['state']['independent_verified'] is (mode == 'independent')
        path = read(client, path)
    assert path['status'] == 'review_scheduled'
    clock['now'] += timedelta(days=2)
    path = next_activity(client, read(client, path))
    attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    problem = prepare_target(attempt['target_text']).problem
    solved, _ = turn(client, attempt['id'], lines=(str(problem.answer),))
    assert solved['state']['independent_verified']
    assert read(client, path)['review_count'] == 1


@pytest.mark.parametrize('text', (
    '연립방정식 x+y=11; x-y=3을 풀어라.',
    '연립방정식 x+y=11; x-y=3을 가감법으로 풀어라.',
    '두 일차방정식 x+y=11, x-y=3의 그래프의 교점의 좌표를 구하여라.',
))
def test_system_practice_accepts_elimination_and_reserves_review_for_two_verified_values(learner, text):
    _, _, client, _, clock = learner
    source = new_tutor(client, text)
    wrong, _ = turn(client, source['id'], lines=('2x=15',))
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    partial, _ = turn(client, source['id'], lines=('2x=14', 'x=7'))
    assert partial['state']['solved'] is False
    assert partial['events'][-1]['response']['verification']['judgement'] == 'correct'
    fixed, _ = turn(client, source['id'], lines=('2x=14', 'x=7', 'y=4'))
    assert fixed['state']['learning_status'] == 'solved_without_recorded_help'
    path = start(client, source)
    ids = set()
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=2)
            path = read(client, path)
        path = next_activity(client, path)
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        system = read_linear_system(attempt['target_text'])
        pair = f'({system.answers[0]}, {system.answers[1]})'
        work = (*system.equations, pair) if system.type_code == LINE_INTERSECTION and mode != 'practice' else (pair,)
        solved, _ = turn(client, attempt['id'], lines=work)
        assert solved['state']['independent_verified'] is (mode in {'independent', 'review'})
        ids.add(path['history'][-1]['source_question_id'])
        path = read(client, path)
    assert len(ids) == 3 and path['review_count'] == 1


@pytest.mark.parametrize(('code', 'text'), (
    ('8104032', '박물관의 입장료가 어른이 1000원, 어린이가 500원이다. '
               '9500원을 내고 17명이 입장하였을 때, 입장한 어린이는 모두 몇 명인지 구하여라.'),
    ('8104033', '어느 자전거 보관대에 두발자전거와 네발자전거가 모두 합하여 13대가 있고, '
               '바퀴 수의 합은 34개라고 한다. 이때, 두발자전거는 모두 몇 대인지 구하여라.'),
))
def test_weighted_count_setup_and_arithmetic_stay_in_shared_learning_cycle(learner, code, text):
    _, app, client, _, clock = learner
    source = new_tutor(client, text)
    problem = prepare_target(source['target_text']).problem
    assert problem.type_code == code and source['source_text'] == text
    assert problem.equations[0] not in source['target_text']

    bad_setup, _ = turn(client, source['id'], lines=(f"x+y={problem.rows[0][2] + 1}",))
    bad_setup, _ = turn(client, source['id'], intent='hint')
    setup_reply = bad_setup['events'][-1]['response']
    assert setup_reply['verification']['first_error_step_id'] == 'line-1'
    assert setup_reply['verification']['steps'][0]['reason_code'] == 'weighted_setup_count'
    assert '개수' in setup_reply['message'] and not bad_setup['state']['answer_revealed']

    bad_calculation, _ = turn(client, source['id'], lines=(*problem.equations, 'x=0'))
    bad_calculation, _ = turn(client, source['id'], intent='hint')
    reply = bad_calculation['events'][-1]['response']
    assert reply['verification']['first_error_step_id'] == 'line-3'
    assert reply['verification']['steps'][-1]['reason_code'] == 'weighted_calculation'
    assert '계산' in reply['message'] and not bad_calculation['state']['answer_revealed']

    def correct_work(parsed):
        if parsed.asked is None:
            answer = f'({parsed.answers[0]},{parsed.answers[1]})'
        else:
            answer = f"{'xy'[parsed.asked]}={parsed.answers[parsed.asked]}"
        return (*parsed.equations, answer)

    solved, _ = turn(client, source['id'], lines=correct_work(problem))
    assert solved['state']['learning_status'] == 'solved_with_help'
    path = start(client, source)
    assert path['type']['code'] == code
    source_ids = set()
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            with TestClient(app) as reopened:
                login(reopened, register=False)
                assert read(reopened, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=2)
            path = read(client, path)
        path = next_activity(client, path)
        assert path['phase'] == mode
        source_ids.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        new_problem = prepare_target(attempt['target_text']).problem
        assert new_problem.type_code == code and new_problem.equations[0] not in attempt['target_text']
        if mode == 'independent':
            wrong, _ = turn(client, attempt['id'], lines=(f'x+y={new_problem.rows[0][2] + 1}',))
            event = wrong['events'][-1]
            assert event['response']['action'] == 'retry' and wrong['state']['hint_count'] == 0
            assert 'reason' not in event['response']['verification']['steps'][0]
            assert 'evidence' not in event['response']
            reloaded = client.get(f"/tutor-sessions/{attempt['id']}").json()
            assert reloaded['events'][-1]['response'] == event['response']
        result, _ = turn(client, attempt['id'], lines=correct_work(new_problem))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len(source_ids) == 3 and path['review_count'] == 1


def test_system_setup_only_uses_shared_learning_cycle_without_solving(learner):
    _, _, client, _, clock = learner
    text = ('문방구에서 500원짜리 공책 x권과 600원짜리 공책 y권을 합하여 9권 구입하고 '
            '그 값으로 4900원을 지불할 때, 미지수가 2개인 연립일차방정식을 구하여라.')
    source = new_tutor(client, text)
    assert source['target_text'] == text
    partial, _ = turn(client, source['id'], lines=('x+y=9',))
    assert partial['events'][-1]['response']['action'] == 'work_confirmation'
    assert partial['events'][-1]['response']['message'] == WORK_CONFIRMATION_MESSAGE and not partial['state']['solved']
    assert not partial['state']['assisted']
    wrong, _ = turn(client, source['id'], lines=('x+y=9', '500x+600y=5000'))
    response = wrong['events'][-1]['response']
    assert response['verification']['first_error_step_id'] == 'line-2'
    assert response['verification']['steps'][0]['judgement'] == 'correct'
    fixed, _ = turn(client, source['id'], lines=('x+y=9', '500x+600y=4900'))
    assert fixed['state']['learning_status'] == 'solved_without_recorded_help'
    assert not fixed['state']['answer_revealed']

    path = start(client, source)
    assert path['type']['code'] == '8104007'
    families = set()
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and path['review_due_at']
            assert read(client, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=2)
            path = read(client, path)
        path = next_activity(client, path)
        assert path['phase'] == mode
        families.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        parsed = prepare_target(attempt['target_text'])
        assert parsed.learning_type_code == '8104007' and parsed.analysis['normalized_text'] is None
        result, _ = turn(client, attempt['id'], lines=parsed.problem.equations)
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len(families) == 3 and path['history'][-1]['outcome']['code'] == 'review_pass'


_NEW_TYPE_PROBLEMS = (
    ('8104012', '연립방정식 2x+y=8;3x-2y=-2를 대입법으로 풀어라.'),
    ('8104020', '연립방정식 3x+y=4x-2y=9의 해를 구하여라.'),
    ('8104019', '연립방정식 (x+1):y=2:1;x:(y+1)=3:2을 풀어라.'),
    (LINE_REWRITE, '일차방정식 x-3y+9=0을 y=ax+b의 꼴로 고쳐라.'),
    (LINE_FEATURES, '일차방정식 3x-2y-8=0의 그래프의 기울기와 y절편을 구하여라.'),
    (LINE_THROUGH_INTERSECTION, '두 직선 x+y=6과 x-y=2의 교점과 점 (0,4)를 지나는 직선의 방정식을 구하여라.'),
    (CONCURRENT_LINES, '두 직선 y=2x+1, y=-x+7의 교점이 직선 y=ax-1 위에 있을 때, 상수 a의 값을 구하여라.'),
    (RELATIVE_FREQUENCY_TYPE, '도수의 총합이 52인 도수분포표에서 어떤 계급의 도수가 13일 때, 이 계급의 상대도수를 구하여라.'),
    (RECIPROCAL_POINT_TYPE, '함수 y=a/x의 그래프가 두 점 (-6,4),(3,b)를 지날 때, a-b의 값을 구하여라.'),
)


def _worked_type_answer(problem):
    if isinstance(problem, LinearSystem):
        x, y = problem.answers
        if problem.type_code == ISOLATE_THEN_SUBSTITUTE_SYSTEM:
            a, b, c = problem.rows[0]
            isolated = _line_answer(-a / b, c / b) if b else f'x={c/a}'
            return (isolated, f'({x},{y})')
        return (*problem.equations, f'({x},{y})')
    if isinstance(problem, RelativeFrequencyProblem):
        return (f'{problem.subtotal}/{problem.total}={problem.answer}',)
    if isinstance(problem, ReciprocalPointProblem):
        product = f'a=({problem.x})*({problem.y})'
        if problem.other_x is None:
            return (product,)
        return product, f'({problem.other_x})*b={problem.variable_value}', str(problem.answer)
    assert isinstance(problem, ExtendedLineProblem)
    if problem.type_code == LINE_REWRITE:
        slope, offset = problem.answers
        return f'2y=({2 * slope})x+({2 * offset})', _line_answer(slope, offset)
    if problem.type_code == LINE_FEATURES:
        a, b, c = _row(problem.equation)
        return _line_answer(-a / b, c / b), ', '.join(f'{name}={value}' for name, value in zip(problem.fields, problem.answers))
    x, y = problem.intersection.answers
    point = f'교점: ({x},{y})'
    if problem.type_code == CONCURRENT_LINES:
        return point, f'{problem.parameter}={problem.answers[0]}'
    a, b, c = problem.answers
    return point, _line_answer(-a / b, c / b) if b else f'x={c/a}'


@pytest.mark.parametrize(('code', 'source_text'), _NEW_TYPE_PROBLEMS)
def test_nine_expansion_types_use_shared_learning_cycle(learner, code, source_text):
    _, _, client, _, clock = learner
    source = new_tutor(client, source_text)
    prepared = prepare_target(source['target_text'])
    assert prepared.learning_type_code == code
    hint, _ = turn(client, source['id'], intent='hint')
    assert hint['events'][-1]['response']['action'] == 'first_hint' and not hint['state']['answer_revealed']
    solved, _ = turn(client, source['id'], lines=_worked_type_answer(prepared.problem))
    assert solved['state']['learning_status'] == 'solved_with_help'

    path = start(client, source)
    assert path['type']['code'] == code
    families = set()
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and path['review_due_at']
            assert read(client, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=2)
            path = read(client, path)
        path = next_activity(client, path)
        assert path['phase'] == mode and path['history'][-1]['is_new_question']
        families.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        parsed = prepare_target(attempt['target_text'])
        assert parsed.learning_type_code == code
        work = _worked_type_answer(parsed.problem)
        if mode == 'practice':
            draft, _ = turn(client, attempt['id'], intent='hint', lines=work)
            assert draft['events'][-1]['response']['action'] == 'request_attempt'
            assert draft['state']['attempts'] == 0 and not draft['state']['solved']
            still_practice = read(client, path)
            assert still_practice['phase'] == 'practice' and not still_practice['next_action']['available']
        result, _ = turn(client, attempt['id'], lines=work)
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert len(families) == 3 and path['history'][-1]['outcome']['code'] == 'review_pass'


def test_catalog_is_bounded_and_missing_bank_is_unavailable(learner, tmp_path, monkeypatch):
    _, _, client, source, _ = learner
    items, error = learning_catalog.load_catalog()
    assert error is None
    new_codes = {code for code, _ in _NEW_TYPE_PROBLEMS}
    # Keep the 2001-item historical baseline separate from authored supplements.
    from app.tutor.m1_unit2 import UNIT2_TYPES
    from app.tutor.m1_coordinates import SUPPORTED as COORDINATE_ADAPTIVE_TYPES
    from app.tutor.m1_proportions import SUPPORTED as PROPORTION_ADAPTIVE_TYPES
    from app.tutor.m2_inequalities import SUPPORTED as INEQUALITY_ADAPTIVE_TYPES
    from app.tutor.m2_systems import SUPPORTED as SYSTEM_ADAPTIVE_TYPES
    from app.tutor.m2_functions import SUPPORTED as FUNCTION_ADAPTIVE_TYPES
    original_manifests=learning_catalog.AUTHORED_EXPANSIONS
    with monkeypatch.context() as baseline:
        baseline.setattr(learning_catalog, 'AUTHORED_EXPANSIONS', tuple(p for p in original_manifests if p.stem not in {'learning_authored_m1_coordinates','learning_authored_m1_proportions','learning_authored_m2_inequalities','learning_authored_m2_systems','learning_authored_m2_functions','learning_authored_scheduled_geometry_reviews'}))
        original_items, original_error=learning_catalog.load_catalog()
    assert original_error is None and len(original_items)==2001
    current_items={item['id']:item for item in items}
    assert all(item['id'] in current_items and current_items[item['id']]['target_text']==item['target_text'] for item in original_items)
    assert len([item for item in items if item['type_code'] in UNIT2_TYPES])==312
    assert len(items)>2001
    assert len({item['unit'] for item in items}) == 24
    for code in new_codes:
        assert len({item['source_id'] for item in items if item['type_code'] == code}) >= 3
    for code in (PRIME_FACTORIZATION, GREATEST_COMMON_DIVISOR):
        assert len({item['source_id'] for item in items if item['type_code'] == code}) == 6
    for code in learning_catalog.CHECKED_WORD_TYPES:
        selected_items = [item for item in items if item['type_code'] == code]
        assert len({item['source_id'] for item in selected_items}) >= 3
        assert all(prepare_target(item['target_text']).learning_type_code == code for item in selected_items)
    purchases = [item for item in items if item['type_code'] == '8104032']
    assert len({item['source_id'] for item in original_items if item['type_code']=='8104032'}) == 6
    assert len({item['source_id'] for item in purchases}) == 12
    assert len({learning_catalog.problem_key(item['target_text']) for item in purchases}) == 12
    assert learning_catalog._verified_equation({'equation_latex': '2+3', 'answer': '5'}) is None
    assert {item['type_code'] for item in items} == {
        *UNIT2_TYPES, *COORDINATE_ADAPTIVE_TYPES, *PROPORTION_ADAPTIVE_TYPES, *INEQUALITY_ADAPTIVE_TYPES, *SYSTEM_ADAPTIVE_TYPES, *FUNCTION_ADAPTIVE_TYPES,
        '7102013', '7102014', '7102015', '7102018', '7102020', '7102022', '7102023', '7102026', '7102027', '7102029', '7102030',
        '7102035', '7102042', '7103016', '7103017', '7103018', '7103024', '7103025', '7103028', '7103029', '7103030',
        '7103032', '7103033', '7103042', '7103047', '7103048', '7103049', '7103050', '7103051', '7103052', '7103057', '7103058',
        '7103063', '7103064', '8102043',
        *INEQUALITY_TYPES, LINEAR_FUNCTION_TYPE, *GRAPH_TYPES, *COORDINATE_TYPES,
        *NUMERIC_ORDER_TYPES, *NEW_TRANSFORM_TYPES, *SYSTEM_TYPES, *learning_catalog.CHECKED_WORD_TYPES,
        RECIPROCAL_POINT_TYPE, PRIME_FACTORIZATION, GREATEST_COMMON_DIVISOR,
        RECURRING_DECIMAL_TYPE, *QUADRATIC_TYPES,
        *learning_catalog.GEOMETRY_TYPES, *learning_catalog.PROBABILITY_TYPES,
        *learning_catalog.RADICAL_TYPES, *learning_catalog.QUADRATIC_FUNCTION_TYPES, *learning_catalog.STATISTICS_TYPES,
        *learning_catalog.ALGEBRA_TYPES, *learning_catalog.NUMBER_PROPERTY_TYPES,
        *learning_catalog.RECURRING_NOTATION_TYPES, *learning_catalog.QUADRATIC_METHOD_TYPES,
        *learning_catalog.CORE_M1_TYPES, *learning_catalog.CORE_M2_TYPES,
        *learning_catalog.CORE_207_TEXT_TYPES, *learning_catalog.DRAWING_TYPES, *learning_catalog.QUADRATIC_KIND_TYPES,
        *learning_catalog.POLYNOMIAL_CLASSIFICATION_TYPES, *learning_catalog.POLYNOMIAL_EXPANSION_TYPES,
        *learning_catalog.STATISTICS_VISUAL_TYPES,
        *learning_catalog.NUMBER_RELATION_TYPES, *learning_catalog.CANDIDATE_SUBSTITUTION_TYPES,
        *learning_catalog.RECURRING_DIGIT_TYPES, *learning_catalog.GROUPED_FACTORIZATION_TYPES,
        *learning_catalog.QUADRATIC_DOUBLE_ROOT_TYPES,
        *learning_catalog.LINEAR_CONTEXT_TYPES, *learning_catalog.CURVE_TYPES,
        *learning_catalog.STATISTICS_DRAWING_TYPES, *learning_catalog.BASIC_TEXT_TYPES,
        *learning_catalog.CONCEPT_DECISION_TYPES, *learning_catalog.DATA_INVESTIGATION_TYPES,
        *learning_catalog.CONSTRUCTION_TYPES, *learning_catalog.RADICAL_POSITION_TYPES,
        *learning_catalog.PROPORTION_CONTEXT_TYPES, *learning_catalog.BASIC_GEOMETRY_REASONING_TYPES,
        *learning_catalog.INQUIRY_TYPES,
    }
    assert {(code, sum(item['type_code'] == code for item in items)) for code in ('7102018', '7102022')} == {
        ('7102018', 5), ('7102022', 5),
    }
    assert sum(item['type_code'] == '7103064' for item in items) == 6
    assert [sum(item['type_code'] == code for item in original_items) for code in INEQUALITY_TYPES] == [8, 5, 5, 5, 5]
    assert [sum(item['type_code'] == code for item in items) for code in INEQUALITY_TYPES] == [14, 11, 11, 11, 11]
    assert all('answer' not in item for item in items)
    # 곱셈 기호·변수 표기만 바꾼 원문을 새 독립 문항으로 내지 않는다.
    selected, fresh, _ = learning_catalog.choose(items, type_code='7103047',
        source_text='2*y-3=-5', source_target='2*y-3=-5', used_ids=[], mode='independent')
    assert fresh and selected['target_text'] != '2x-3=-5'
    missing = tmp_path / 'missing-bank.sqlite3'
    available, reason = learning_catalog.load_catalog(missing)
    assert available == [] and reason and not missing.exists()
    monkeypatch.setattr(learning_catalog, 'load_catalog', lambda _bank: (available, reason))
    assert client.get(f"/tutor-sessions/{source['id']}/learning-availability").json() == {
        'available': False, 'reason': reason,
    }
    path = start(client, source)
    assert path['status'] == 'unavailable' and path['next_action']['available'] is False
    assert '문제은행' in path['next_action']['reason']
    assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': 0}).status_code == 409


def test_product_catalog_preserves_choice_provenance_and_equivalent_problem_history():
    items, error = learning_catalog.load_catalog()
    assert error is None
    products = [item for item in items if item['type_code'] == '7102035']
    divisions = [item for item in items if item['type_code'] == '7102042']
    assert len(products) == 5 and len(divisions) == 5
    assert len({item['source_question_id'] for item in divisions}) == 5
    bank = [item for item in divisions if item.get('source_kind') != 'authored']
    assert len(bank) == 3
    assert all('원문 보기' in item['question_text'] for item in bank)
    assert all(item['source_question_text'] != item['question_text'] for item in bank)
    # 표기·순서만 바꾼 곱셈과 역수로 고친 나눗셈은 새 독립 문제로 세지 않는다.
    key = learning_catalog.problem_key
    assert key('0.5*(-3)') == key('(-3)*(1/2)')
    assert key('6÷(3/4)') == key('6*(4/3)')
    assert key('8÷2*3') != key('8÷(2*3)')


def test_independent_excludes_siblings_of_a_free_entry_and_equivalent_used_items():
    def item(ident, family, target, code='7102030'):
        return dict(id=ident, source_id=family, type_code=code, target_text=target,
                    source_question_text=ident)

    candidates = [item('a', '원본1', '1+2-3', '7102032'), item('b', '원본1', '9+8-6'),
                  item('c', '원본2', '2-3+1'), item('d', '원본3', '7+5-3')]
    args = dict(type_code='7102030', source_text='다른 시작 문제', source_target='20+2-1',
                mode='independent')
    for history in (dict(used_ids=['a']), dict(used_ids=[], seen_questions=[
            dict(source_text='이전에 직접 입력', target_text='1-3+2')])):
        selected, fresh, _ = learning_catalog.choose(candidates, **args, **history)
        assert fresh and selected['id'] == 'd'
        selected, fresh, _ = learning_catalog.choose(candidates[:-1], **args, **history)
        assert selected is None and not fresh
    selected, fresh, _ = learning_catalog.choose(candidates, **dict(args, source_target='1-3+2'), used_ids=[])
    assert fresh and selected['id'] == 'd'


def test_independent_equation_excludes_swapped_sides_from_tutor_history(learner):
    _, _, client, source, _ = learner
    seen = new_tutor(client, '-2=-3x+4')
    key = learning_catalog.problem_key
    assert key(seen['target_text']) == key('-3x+4=-2')
    assert key(seen['target_text']) != key('-6x+8=-4')  # Same solution, different starting equation.

    path = independent(client, source)
    assert [activity['target_text'] for activity in path['history']] == ['2x-3=-5', 'x=3x-8']
    assert path['history'][-1]['is_new_question'] and path['phase'] == 'independent'


def test_weighted_money_identity_keeps_the_item_prices_and_asked_quantity(learner):
    _, _, client, _, _ = learner
    original = ('700원짜리 연필과 1100원짜리 공책을 총 13개 사고, 11100원을 냈다. '
                '공책은 몇 개인지 구하여라.')
    reordered = ('1100원짜리 공책과 700원짜리 연필을 총 13개 사고, 11100원을 냈다. '
                 '공책은 몇 개인지 구하여라.')
    renamed = reordered.replace('공책', '노트')
    changed_total = reordered.replace('11100원', '11500원')
    key = learning_catalog.problem_key
    assert key(original) is not None
    assert key(original) == key(reordered)
    assert key(original) == key(renamed)
    for different in (
        reordered.replace('공책은 몇', '연필은 몇'),
        reordered.replace('1100원짜리 공책과 700원짜리 연필', '700원짜리 공책과 1100원짜리 연필'),
        reordered.replace('700원짜리 연필', '780원짜리 연필'),
        changed_total,
    ):
        assert key(different) is not None and key(original) != key(different)

    for text, repeated_error in ((original, False), (reordered, False), (renamed, False), (changed_total, True)):
        session = new_tutor(client, text)
        result, _ = turn(client, session['id'], lines=('x+y=14',))
        assert result['events'][-1]['response']['evidence']['reason_code'] == 'weighted_setup_count'
        availability = client.get(f"/tutor-sessions/{session['id']}/learning-availability")
        assert availability.status_code == 200
        assert ('remediation_suggestion' in availability.json()) is repeated_error


def test_history_excludes_exact_target_even_without_a_symbolic_signature():
    target = '원본 자료로 풀이 방법을 설명해 보세요.'
    assert learning_catalog.problem_key(target) is None
    items = [
        dict(id='seen', source_id='a', type_code='7102030', target_text=target, source_question_text='원본 A'),
        dict(id='new', source_id='b', type_code='7102030', target_text='1+2+3', source_question_text='원본 B'),
    ]
    selected, fresh, _ = learning_catalog.choose(
        items, type_code='7102030', source_text='지금 푸는 문제', source_target='21+12',
        used_ids=[], seen_questions=[{'source_text': '직접 입력', 'target_text': '원본 자료로 풀이 방법을 설명해  보세요.'}],
        mode='independent',
    )
    assert fresh and selected['id'] == 'new'


def test_confirmed_geometry_keeps_distinct_figures_with_the_same_printed_prompt():
    prompt = '다음 그림에서 ∠x의 크기를 구하여라.'
    first = '두 직선이 한 점에서 만난다. 맞꼭지각의 크기는 각각 x°, 53°이다. ∠x의 크기를 구하여라.'
    second = first.replace('53', '67')
    third = first.replace('53', '79')
    assert len({learning_catalog.problem_key(target) for target in (first, second, third)}) == 3
    items = [
        dict(id=ident, source_id=family, source_question_text=prompt, target_text=target,
             type_code='7205016', geometry_image={'question_id': ident})
        for ident, family, target in [('a', 'one', first), ('b', 'one', second), ('c', 'two', third)]
    ]
    args = dict(type_code='7205016', source_text=prompt, used_ids=[], mode='independent')
    selected, fresh, _ = learning_catalog.choose(items, source_target=first, **args)
    assert fresh and selected['id'] == 'c'
    selected, fresh, _ = learning_catalog.choose(
        items, source_target=first, seen_questions=[{'source_text': prompt, 'target_text': prompt}], **args,
    )
    assert fresh and selected['id'] == 'c'
    selected, fresh, _ = learning_catalog.choose(items, source_target=prompt, **args)
    assert selected is None and not fresh
    new_figure = first.replace('53', '88')
    selected, fresh, _ = learning_catalog.choose(items, source_target=new_figure, **args)
    assert fresh and selected['id'] == 'a'
    selected, fresh, _ = learning_catalog.choose(
        items, source_target=first, seen_questions=[{'source_text': prompt, 'target_text': new_figure}], **args,
    )
    assert fresh and selected['id'] == 'c'


def test_review_fallback_uses_catalog_order_for_same_session_and_history_order_across_sessions():
    items = [
        dict(id='b', source_id='source-b', type_code='7102030', target_text='9+8-6', source_question_text='B'),
        dict(id='a', source_id='source-a', type_code='7102030', target_text='1+2-3', source_question_text='A'),
    ]
    args = dict(type_code='7102030', source_text='원본 문제', source_target='20+2-1', mode='review')
    seen = [{'source_text': 'A', 'target_text': '8-6+9'}]
    selected, fresh, _ = learning_catalog.choose(items, **args, used_ids=[], seen_questions=seen)
    assert selected['id'] == 'b' and not fresh
    seen.append({'source_text': '다른 문제', 'target_text': '8-6+9'})
    selected, fresh, _ = learning_catalog.choose(items, **args, used_ids=[], seen_questions=seen)
    assert selected['id'] == 'a' and not fresh


@pytest.mark.parametrize('code, text, wrong, correct, selection', [
    ('7103042', '등식의 성질을 이용하여 다음 방정식을 풀어라. 3x-7=20',
     ('3x=13',), ('3x=27', 'x=9'), {}),
    ('7103058', '두 일차방정식 2x+3=11, 3x+a=20의 해가 같을 때, 상수 a의 값은?',
     ('x=3',), ('2x=8', 'x=4', '3*4+a=20', 'a=8'), {}),
    ('8102043', 'a=2, b=-3일 때, [2a-b]-3[a-2b]의 값을 구하여라.',
     ('(2*2-3)-3*(2-2*3)',), ('(2*2-(-3))-3*(2-2*(-3))', '-17'),
     {'grade': 2, 'semester': 1, 'unit_code': '02', 'topic_code': '8102043'}),
    ('8105047', '두 점 (2,5), (5,-4)를 지나는 직선을 그래프로 하는 일차함수의 식을 구하여라.',
     ('m=3',), ('m=(-4-5)/(5-2)', '3x+y=11', 'y=-3x+11'), {}),
    ('8105050', 'x절편이 4이고 y절편이 -8인 직선을 그래프로 하는 일차함수의 식을 구하여라.',
     ('y=-2x-8',), ('m=(0-(-8))/(4-0)', 'y=2x-8'), {}),
])
def test_new_types_use_shared_tutor_and_recommendations(learner, code, text, wrong, correct, selection):
    _, _, client, _, _ = learner
    source = new_tutor(client, text, **selection)
    ident = source['id']
    wrong_turn, _ = turn(client, ident, lines=wrong)
    verdict = wrong_turn['events'][-1]['response']['verification']
    assert verdict['judgement'] == 'incorrect' and verdict['first_error_step_id'] == 'line-1'
    if code == '7103058':
        partial, _ = turn(client, ident, lines=correct[:2])
        response = partial['events'][-1]['response']
        assert response['verification']['completion'] != 'complete'
        assert response['action'] == 'work_confirmation' and 'a=8' not in response['message']
    if code == '8105047':
        for unsupported in ('3xy=11', '3x+y=11+(x-x)*y'):
            hold, _ = turn(client, ident, lines=(unsupported,))
            assert hold['events'][-1]['response']['verification']['judgement'] == 'undetermined'
        partial, _ = turn(client, ident, lines=correct[:-1])
        assert partial['events'][-1]['response']['verification']['completion'] != 'complete'
    solved, _ = turn(client, ident, lines=correct)
    assert solved['state']['solved'] and not solved['state']['assisted']
    path = start(client, source)
    assert path['type']['code'] == code and path['next_action']['available']
    items, error = learning_catalog.load_catalog()
    assert not error
    first, _, _ = learning_catalog.choose(items, type_code=code, source_text=text, source_target=source['target_text'],
                                          used_ids=[], mode='practice')
    assert first
    second, fresh, _ = learning_catalog.choose(items, type_code=code, source_text=text, source_target=source['target_text'],
                                              used_ids=[first['id']], mode='independent')
    assert fresh and second['source_id'] != first['source_id']


@pytest.mark.parametrize('code, text, wrong, correct', [
    ('7103024', '-4(2a-3)', '-8a-12', '-8a+12'),
    ('7103025', '(-6a+9)/3', '-2a+9', '-2a+3'),
    ('7103029', 'x/3+(x+2)/6', 'x/2+2', 'x/2+1/3'),
    ('7103049', '방정식 $0.3x+1.2=2.7$를 풀어라.', 'x=4', 'x=5'),
    ('7103051', '(x+1)/2=0.75x', 'x=1', 'x=2'),
])
def test_linear_types_follow_curated_paths(learner, code, text, wrong, correct):
    _, _, client, _, clock = learner
    source = new_tutor(client, text)
    miss, _ = turn(client, source['id'], wrong)
    miss, _ = turn(client, source['id'], intent='hint')
    feedback = miss['events'][-1]['response']
    assert feedback['action'] == 'error_hint'
    assert feedback['verification']['first_error_step_id'] == 'response'
    solved, _ = turn(client, source['id'], correct)
    assert solved['state']['solved']

    path = start(client, source)
    assert path['type']['code'] == code
    assert path['remediation']['concept_cards']
    entries = json.loads(learning_catalog.CURATED_DATA.read_text(encoding='utf-8'))
    answers = {entry['question_id']: entry['expected_answer'] for entry in entries if entry['type_code'] == code}
    for mode in ('practice', 'independent', 'review'):
        path = next_activity(client, path)
        assert path['phase'] == mode
        session_id = path['active_session_id']
        session = client.get(f'/tutor-sessions/{session_id}').json()
        answer = answers[path['history'][-1]['source_question_id']]
        target = session['target_text']
        if code in learning_catalog.EXPRESSION_TYPES:
            lines = (f'{target}={answer}',)
        else:
            lines = equation_work(target, answer)
        if mode == 'practice':
            assert session['type_match']['selected_type']['source_topic_code'] == code
        else:
            assert session['type_match'] is None
        result, _ = turn(client, session_id, lines=lines)
        assert result['state']['solved']
        path = read(client, path)
        if mode == 'independent':
            assert result['state']['independent_verified'] and not result['state']['assisted']
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']
    assert len({item['source_question_id'] for item in path['history']}) == 3


@pytest.mark.parametrize(('family', 'reason', 'practice_type', 'concept_id'), (
    ('parallel', 'geometry_angle_reason_changed', '7205037', 'm1.s2.u05.c015'),
    ('congruence', 'geometry_triangle_order', '7205071', 'm1.s2.u05.c032'),
    ('similarity', 'geometry_triangle_order', '8207002', 'm2.s2.u07.c001'),
))
def test_repeated_geometry_error_selects_prerequisite_practice(learner, family, reason, practice_type, concept_id):
    _, _, client, _, _ = learner
    if family == 'parallel':
        def question(number):
            return ('평행한 두 직선 l, m을 한 직선이 가로지른다. '
                    f'동위각의 크기가 각각 (x+10)°, {number}°이다. ∠x의 크기를 구하여라.')

        first, second = question(69), question(73)
        wrong = ('맞꼭지각이므로 x+10=73',)
        proof = ('동위각이므로 x+10=73', 'x=63')
        source_type = '7205037'
    else:
        similar = family == 'similarity'
        relation, symbol, scale = ('닮음', '∼', 2) if similar else ('합동', '≡', 1)

        def question(a, b, c):
            return (f'그림에서 AB={a}, BC={b}, AC={c}, DE={a*scale}, EF={b*scale}, DF={c*scale}이다. '
                    f'△ABC와 △DEF의 {relation} 조건을 구하여라.')

        first, second = question(4, 7, 8), question(5, 7, 9)
        wrong = (f'△ABC{symbol}△DFE',)
        evidence = ('AB/DE=BC/EF=AC/DF',) if similar else ('AB=DE', 'BC=EF', 'AC=DF')
        proof = (*evidence, f'SSS {relation}')
        source_type = '8207009' if similar else '7205074'

    for body in (first, first, second):
        source = new_tutor(client, body)
        assert prepare_target(source['target_text']).learning_type_code == source_type
        result, _ = turn(client, source['id'], lines=wrong)
        feedback = result['events'][-1]['response']
        assert feedback['verification']['first_error_step_id'] == 'line-1', feedback
        assert feedback['evidence']['reason_code'] == reason
        available = client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()
        assert ('remediation_suggestion' in available) is (body == second)

    result, _ = turn(client, source['id'], lines=proof)
    assert result['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == source_type
    assert path['remediation']['concept_cards'][0]['concept_id'] == concept_id
    path = next_activity(client, path)
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert prepare_target(practice['target_text']).learning_type_code == practice_type
    assert path['history'][-1]['is_new_question']


@pytest.mark.parametrize(('calculation', 'practice_type', 'concept_id'), (
    (False, SYSTEM_SETUP_TYPE, 'm2.s1.u04.c007'),
    (True, ELIMINATION_SYSTEM, 'm2.s1.u04.c003'),
))
def test_repeated_word_problem_errors_select_focused_practice(learner, calculation, practice_type, concept_id):
    _, _, client, _, clock = learner

    def question(cost, visitors):
        return (f'박물관의 입장료가 어른이 1000원, 어린이가 500원이다. {cost}원을 내고 '
                f'{visitors}명이 입장하였을 때, 입장한 어린이는 모두 몇 명인지 구하여라.')

    def wrong_answer(source):
        problem = prepare_target(source['target_text']).problem
        work = (*problem.equations, 'x=0') if calculation else (f'x+y={problem.rows[0][2]+1}',)
        result, _ = turn(client, source['id'], lines=work)
        assert result['events'][-1]['response']['verification']['first_error_step_id'] == (
            'line-3' if calculation else 'line-1')

    def availability(source):
        return client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()

    first = new_tutor(client, question(8500, 15))
    wrong_answer(first)
    repeated_source = new_tutor(client, question(8500, 15))
    wrong_answer(repeated_source)
    assert 'remediation_suggestion' not in availability(repeated_source)

    source = new_tutor(client, question(9500, 17))
    wrong_answer(source)
    assert 'remediation_suggestion' in availability(source)
    missed_without_diagnosis, _ = turn(client, source['id'], lines=('x=999',))
    assert missed_without_diagnosis['events'][-1]['response']['evidence']['reason_code'] == 'weighted_setup_required'
    assert 'remediation_suggestion' in availability(source)

    def complete(active, *lines):
        result, _ = turn(client, active['id'], lines=lines)
        assert result['state']['solved'], result['events'][-1]['response']
        return result

    problem = prepare_target(source['target_text']).problem
    complete(source, *problem.equations, f'y={problem.answers[1]}')
    path = start(client, source)
    assert path['remediation']['concept_cards'][0]['concept_id'] == concept_id
    path = next_activity(client, path)
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    practice_problem = prepare_target(practice['target_text']).problem
    assert practice_problem.type_code == practice_type
    lines = practice_problem.equations
    if calculation:
        x, y = practice_problem.answers
        (a, b, c), (d, e, f) = practice_problem.rows
        lines = (*lines, f'{a*e-b*d}x={c*e-b*f}', f'x={x}', f'({x},{y})')
    complete(practice, *lines)

    path = next_activity(client, read(client, path))
    independent = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    problem = prepare_target(independent['target_text']).problem
    assert path['phase'] == 'independent' and problem.type_code == '8104032'
    x, y = problem.answers
    answer = f'({x},{y})' if problem.asked is None else f"{'xy'[problem.asked]}={problem.answers[problem.asked]}"
    result = complete(independent, *problem.equations, answer)
    assert result['state']['independent_verified']
    path = read(client, path)
    assert path['status'] == 'review_scheduled'
    assert path['review_due_at'].startswith((clock['now'] + timedelta(days=1)).date().isoformat())


def test_repeat_discovered_in_practice_assigns_one_prerequisite_before_independent(learner):
    _, _, client, _, _ = learner
    first = new_tutor(client, '600원짜리 공책과 400원짜리 연필을 모두 11개 사고 5600원을 냈다. 공책은 모두 몇 개인가?')
    original = new_tutor(client, '과학관의 입장료가 어른은 1500원, 어린이는 800원이다. '
                                 '14200원을 내고 16명이 들어갔을 때, 어린이는 모두 몇 명인가?')
    problem = prepare_target(first['target_text']).problem
    turn(client, first['id'], lines=(problem.equations[0], '5x+4y=80'))

    path = next_activity(client, start(client, original))
    practice = path['history'][-1]
    problem = prepare_target(practice['target_text']).problem
    assert path['phase'] == 'practice' and problem.type_code == '8104032'
    turn(client, practice['session_id'], lines=(problem.equations[0], '5x+4y=80'))
    answer = (f'({problem.answers[0]},{problem.answers[1]})' if problem.asked is None
              else f"{'xy'[problem.asked]}={problem.answers[problem.asked]}")
    result, _ = turn(client, practice['session_id'], lines=(*problem.equations, answer))
    assert result['state']['solved']

    path = next_activity(client, read(client, path))
    support = path['history'][-1]
    problem = prepare_target(support['target_text']).problem
    assert path['phase'] == 'practice' and problem.type_code == SYSTEM_SETUP_TYPE
    result, _ = turn(client, support['session_id'], lines=problem.equations)
    assert result['state']['solved']

    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent'
    assert prepare_target(path['history'][-1]['target_text']).learning_type_code == '8104032'
    assert [item['mode'] for item in path['history']] == ['practice', 'practice', 'independent']


def test_repeated_error_follows_turn_completion_order(learner):
    database, _, client, _, _ = learner
    sources = (
        new_tutor(client, '600원짜리 공책과 400원짜리 연필을 모두 11개 사고 5600원을 냈다. 공책은 모두 몇 개인가?'),
        new_tutor(client, '과학관의 입장료가 어른은 1500원, 어린이는 800원이다. '
                          '14200원을 내고 16명이 들어갔을 때, 어린이는 모두 몇 명인가?'),
    )
    with solution_connection(database) as connection:
        owner_id = connection.execute('SELECT owner_id FROM problem_submissions WHERE id=?',
                                      (sources[0]['submission_id'],)).fetchone()[0]
    pending = []
    for source in sources:
        problem = prepare_target(source['target_text']).problem
        request = {'request_id': 'concurrent-setup-error', 'expected_revision': 0, 'intent': 'submit',
                   'student_text': '', 'steps': [
                       {'id': 'line-1', 'text': problem.equations[0], 'state': 'active'},
                       {'id': 'line-2', 'text': '5x+4y=80', 'state': 'active'},
                   ]}
        with solution_connection(database, write=True) as connection:
            reservation, _ = tutor_sessions.reserve(connection, owner_id=owner_id, session_id=source['id'], request=request)
        result = runner(reservation['problem'], reservation['state'], reservation['events'], request)
        assert result['response']['evidence']['reason_code'] == 'weighted_setup_total'
        pending.append((source['id'], reservation, result))

    for count, (session_id, reservation, result) in enumerate(reversed(pending)):
        with solution_connection(database, write=True) as connection:
            assert tutor_sessions.finish(connection, owner_id=owner_id, session_id=session_id,
                                         reservation=reservation, result=result)
            connection.execute('UPDATE tutor_turns SET completed_at=? WHERE id=?',
                               (f'2026-11-23T00:00:0{count}.000Z', reservation['turn_id']))
    for index, source in enumerate(sources):
        availability = client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()
        assert ('remediation_suggestion' in availability) is (index == 0)


@pytest.mark.parametrize('recovery', ('retry', 'assisted_calculation', 'assisted_without_diagnosis'))
def test_review_uses_recent_weighted_work_to_choose_follow_up(learner, recovery):
    _, _, client, _, clock = learner
    earlier = new_tutor(client, '600원짜리 공책과 400원짜리 연필을 모두 11개 사고 5600원을 냈다. '
                               '공책은 모두 몇 개인가?')
    source = new_tutor(client, '과학관의 입장료가 어른은 1500원, 어린이는 800원이다. '
                              '14200원을 내고 16명이 들어갔을 때, 어린이는 모두 몇 명인가?')
    for session in (earlier, source):
        problem = prepare_target(session['target_text']).problem
        _, _ = turn(client, session['id'], lines=(problem.equations[0], '5x+4y=80'))

    path = start(client, source)
    assert path['remediation']['concept_cards'][0]['concept_id'] == 'm2.s1.u04.c007'
    path = next_activity(client, path)
    practice = prepare_target(path['history'][-1]['target_text']).problem
    assert practice.type_code == SYSTEM_SETUP_TYPE
    assert turn(client, path['active_session_id'], lines=practice.equations)[0]['state']['solved']

    def weighted_work(activity):
        problem = prepare_target(activity['history'][-1]['target_text']).problem
        x, y = problem.answers
        answer = f'({x},{y})' if problem.asked is None else f"{'xy'[problem.asked]}={problem.answers[problem.asked]}"
        return (*problem.equations, answer)

    path = next_activity(client, read(client, path))
    assert turn(client, path['active_session_id'], lines=weighted_work(path))[0]['state']['independent_verified']
    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    assert path['phase'] == 'review'
    session_id = path['active_session_id']
    work = weighted_work(path)
    bad_work = ('x=999',) if recovery == 'assisted_without_diagnosis' else (*work[:2], 'x=999')
    missed, _ = turn(client, session_id, lines=bad_work)
    assert missed['events'][-1]['response']['action'] == 'retry'
    still_review = read(client, path)
    assert still_review['phase'] == 'review' and not still_review['next_action']['available']
    if recovery != 'retry':
        helped, _ = turn(client, session_id, intent='more_help', lines=bad_work)
        assert helped['state']['assisted']
    checked, _ = turn(client, session_id, lines=work)
    path = read(client, path)
    if recovery == 'retry':
        assert checked['state']['independent_verified']
        assert path['status'] == 'review_scheduled' and path['review_count'] == 1
        return
    assert not checked['state']['independent_verified']
    assert path['phase'] == 'review_due' and path['review_count'] == 1
    assert path['status'] == 'review_scheduled'
    assert path['history'][-1]['outcome']['code'] == 'review_assisted_complete'



@pytest.mark.parametrize(('code', 'text', 'bad', 'good'), (
    (PRIME_FACTORIZATION, '462를 소인수분해하시오.', '462=2*3*7*10', '462=11*7*3*2'),
    (GREATEST_COMMON_DIVISOR, '114와 190의 최대공약수를 구하시오.', '최대공약수=19', '최대공약수=38'),
))
def test_number_theory_connects_new_problems_to_learning_cycle(learner, code, text, bad, good):
    from math import gcd

    _, app, client, _, clock = learner
    source = new_tutor(client, text)
    hinted, _ = turn(client, source['id'], intent='hint')
    assert hinted['events'][-1]['response']['source'] == 'verified_first_hint'
    wrong, _ = turn(client, source['id'], lines=(bad,))
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    solved, _ = turn(client, source['id'], lines=(good,))
    assert solved['state']['solved'] and solved['state']['assisted']

    path = start(client, source)
    assert path['type']['code'] == code and path['remediation']['concept_cards']
    questions = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            with TestClient(app) as reopened:
                login(reopened, register=False)
                assert read(reopened, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        questions.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = prepare_target(attempt['target_text']).problem
        assert problem.type_code == code
        if code == PRIME_FACTORIZATION:
            number = problem.values[0]
            work = (f'{number}={_prime_product(number)}',)
        else:
            answer = f'최대공약수={gcd(*problem.values)}'
            if phase == 'independent':
                bare, _ = turn(client, attempt['id'], lines=(answer,))
                assert bare['events'][-1]['response']['action'] == 'continue'
                assert not bare['state']['independent_verified']
            work = (*(f'{number}={_prime_product(number)}' for number in problem.values), answer)
        solved, _ = turn(client, attempt['id'], lines=work)
        assert solved['state']['solved'] and not solved['state']['assisted']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(questions) == 3 and path['review_count'] == 1


def test_learning_state_read_is_owner_scoped_and_does_not_start_practice(learner):
    _, _, client, source, _ = learner
    url = f"/tutor-sessions/{source['id']}/learning-path"
    assert client.get(url).status_code == 404
    before = client.get('/learning-paths').json()
    state = client.get(url, params={'include_availability': True}).json()
    assert state['path'] is None and state['availability']['available']
    legacy = client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()
    assert legacy == {key: value for key, value in state['availability'].items() if key != 'concept_links'}
    links = state['availability']['concept_links']
    assert links and all(set(item) == {'concept_id', 'title'} for item in links)
    assert client.get('/learning-paths').json() == before
    path = client.post(url, json={}).json()
    resumed = client.get(url, params={'include_availability': True}).json()
    assert resumed['path']['id'] == path['id'] and resumed['availability'] is None
    assert resumed['path']['concept_links'] == links
    assert client.get('/tutor-sessions/999999999/learning-path?include_availability=true').status_code == 404
