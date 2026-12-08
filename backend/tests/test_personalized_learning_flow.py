"""학생용 API에서 입력부터 서로 다른 보충과 간격 복습까지 확인한다."""

from datetime import datetime, timedelta
from io import BytesIO

from app.tutor.linear_system import ELIMINATION_SYSTEM
from app.tutor.problem_target import prepare_target
from app.tutor.system_setup_problem import SYSTEM_SETUP_TYPE
from app.tutor.weighted_count_problem import PURCHASE_TOTAL_TYPE, WeightedCountProblem
from fastapi.testclient import TestClient
from PIL import Image
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import login, new_tutor, next_activity, read, start, turn

learner = _learner_fixture

PENCIL_PROBLEM = ('700원짜리 연필과 1100원짜리 공책을 총 13개 사고, 11100원을 냈다. '
                  '공책은 몇 개인지 구하여라.')
AQUARIUM_PROBLEM = ('수족관의 입장료가 어른은 1600원, 어린이는 900원이다. '
                    '총 21명이 입장하고, 총 26600원을 냈을 때, 어린이는 모두 몇 명인지 구하여라.')
ZOO_PROBLEM = ('동물원의 입장료가 어른은 1300원, 어린이는 750원이다. '
               '23100원을 내고 22명이 입장하였을 때, 어린이는 모두 몇 명인지 구하여라.')
DRINK_PROBLEM = ('1200원짜리 주스와 1500원짜리 음료수를 총 18병을 사고, 23400원을 냈다. '
                 '음료수는 몇 병인지 구하여라.')


def photo_tutor(app, client, text):
    class Transcription:
        def stream(self, image):
            assert image
            yield {'type': 'result', 'result': {'status': 'needs_review', 'text': text,
                'rotation_ccw': 0, 'issues': [], 'regions': []}}

    image = BytesIO()
    Image.new('RGB', (32, 24), 'white').save(image, format='PNG')
    submitted = client.post('/submissions/photo', files={'files': ('problem.png', image.getvalue(), 'image/png')})
    assert submitted.status_code == 201, submitted.text
    endpoint = f"/submissions/{submitted.json()['id']}"
    app.state.ocr_jobs.pipeline_factory = Transcription
    job = client.post(f'{endpoint}/ocr')
    assert job.status_code == 202, job.text
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    recognized = client.get(endpoint).json()['latest_input']
    assert recognized['content_text'] == text
    confirmed = client.post(f'{endpoint}/confirm', json={
        'content_text': text, 'expected_version_number': recognized['version_number'],
    })
    assert confirmed.status_code == 200, confirmed.text
    tutor = client.post(f'{endpoint}/tutor-sessions', json={
        'target_text': text, 'expected_input_version_number': confirmed.json()['latest_input']['version_number'],
    })
    assert tutor.status_code == 201, tutor.text
    assert tutor.json()['input_kind'] == 'photo'
    return tutor.json()


def record_error(client, source, lines, *, step, reason):
    result, _ = turn(client, source['id'], lines=lines)
    response = result['events'][-1]['response']
    assert response['action'] == 'error_hint'
    assert response['verification']['first_error_step_id'] == step
    assert response['evidence']['reason_code'] == reason
    availability = client.get(f"/tutor-sessions/{source['id']}/learning-availability")
    assert availability.status_code == 200, availability.text
    return availability.json().get('remediation_suggestion')


def solve(client, session, lines, *, independent=False):
    result, _ = turn(client, session['id'], lines=lines)
    assert result['state']['solved'], result['events'][-1]['response']
    if independent:
        assert result['state']['independent_verified']
        assert not result['state']['assisted']
    return result


def solve_purchase(client, session, *, independent=False):
    problem = prepare_target(session['target_text']).problem
    assert isinstance(problem, WeightedCountProblem) and problem.type_code == PURCHASE_TOTAL_TYPE
    x, y = problem.answers
    answer = f'({x},{y})' if problem.asked is None else f"{'xy'[problem.asked]}={problem.answers[problem.asked]}"
    return solve(client, session, (*problem.equations, answer), independent=independent)


def practice_and_transfer(client, source, practice_type, support_title):
    assert solve_purchase(client, source)['state']['assisted']
    path = start(client, source)
    assert path['remediation']['title'] == support_title
    path = next_activity(client, path)
    assert path['phase'] == 'practice'
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    problem = prepare_target(practice['target_text']).problem
    assert problem.type_code == practice_type
    lines = problem.equations
    if practice_type == ELIMINATION_SYSTEM:
        (a, b, c), (d, e, f) = problem.rows
        x, y = problem.answers
        lines = (*lines, f'{a*e-b*d}x={c*e-b*f}', f'x={x}', f'({x},{y})')
    solve(client, practice, lines)

    path = next_activity(client, read(client, path))
    assert path['phase'] == 'independent'
    assert path['history'][-1]['is_new_question']
    independent = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    solve_purchase(client, independent, independent=True)
    return read(client, path)


def test_two_accounts_follow_different_support_and_restore_spaced_reviews(learner):
    _, app, setup_client, _, clock = learner
    with TestClient(app) as calculation_client:
        calculation_email = 'learning-calculation@example.com'
        login(calculation_client, calculation_email)

        # 같은 문항을 텍스트와 사진으로 제출해도 한 문항의 오류로 센다.
        original = new_tutor(setup_client, PENCIL_PROBLEM)
        duplicate = photo_tutor(app, setup_client, PENCIL_PROBLEM)
        for source in (original, duplicate):
            assert record_error(setup_client, source, ('x+y=13', '700x+1100y=11200'),
                                step='line-2', reason='weighted_setup_total') is None
        setup_source = photo_tutor(app, setup_client, AQUARIUM_PROBLEM)
        setup_suggestion = record_error(setup_client, setup_source, ('x+y=21', '1600x+900y=26900'),
                                        step='line-2', reason='weighted_setup_total')
        assert '식 세우기' in setup_suggestion

        # 다른 계정에서 한 번 등장한 같은 식 세우기 오류는 반복으로 이어지지 않는다.
        calculation_source = new_tutor(calculation_client, ZOO_PROBLEM)
        assert record_error(calculation_client, calculation_source, ('x+y=23',),
                            step='line-1', reason='weighted_setup_count') is None
        assert record_error(calculation_client, calculation_source, ('x+y=22', '1300x+750y=23100', '550x=-6600'),
                            step='line-3', reason='weighted_calculation') is None
        calculation_source = photo_tutor(app, calculation_client, DRINK_PROBLEM)
        calculation_suggestion = record_error(calculation_client, calculation_source,
                                              ('x+y=18', '1200x+1500y=23400', '-300x=3600'),
                                              step='line-3', reason='weighted_calculation')
        assert '계산부터 연습' in calculation_suggestion

        setup_path = practice_and_transfer(setup_client, setup_source, SYSTEM_SETUP_TYPE, '문장의 두 조건을 각각 식으로 옮기기')
        calculation_path = practice_and_transfer(calculation_client, calculation_source, ELIMINATION_SYSTEM,
                                                 '세운 두 식에서 한 문자 소거하기')
        assert '조건을 식으로 옮기는' in setup_path['history'][0]['selection_reason']
        assert '문자를 없애는 계산' in calculation_path['history'][0]['selection_reason']
        assert setup_client.get(f"/learning-paths/{calculation_path['id']}").status_code == 404
        assert calculation_client.get(f"/learning-paths/{setup_path['id']}").status_code == 404

        learners = ((setup_client, 'learning-first@example.com', setup_path),
                    (calculation_client, calculation_email, calculation_path))
        for count, interval in enumerate((1, 3, 7), 1):
            due = clock['now'] + timedelta(days=interval)
            for client, email, path in learners:
                scheduled = read(client, path)
                assert scheduled['status'] == 'review_scheduled'
                assert datetime.fromisoformat(scheduled['review_due_at']) == due
                assert not scheduled['next_action']['available']
                assert client.post('/auth/logout').status_code == 204
                assert client.get(f"/learning-paths/{path['id']}").status_code == 401
                login(client, email, register=False)
                assert read(client, path)['review_due_at'] == scheduled['review_due_at']

            clock['now'] = due
            for client, _, path in learners:
                review = next_activity(client, read(client, path))
                assert review['phase'] == 'review' and review['history'][-1]['is_new_question']
                session = client.get(f"/tutor-sessions/{review['active_session_id']}").json()
                solve_purchase(client, session, independent=True)
                restored = read(client, path)
                assert restored['review_count'] == count
                assert restored['history'][-1]['outcome']['code'] == 'review_pass'

        for client, _, path in learners:
            history = read(client, path)['history']
            assert [activity['outcome']['code'] for activity in history] == [
                'practice_complete', 'independent_pass', 'review_pass', 'review_pass', 'review_pass',
            ]
            assert len({activity['source_question_id'] for activity in history}) == len(history)
