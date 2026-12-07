"""Support first-error feedback and a full learning cycle for core geometry reasons."""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from app.tutor.geometry_basic_reasoning import CIRCUMCENTER_LOCATION, INCENTER_DISTANCE, REVOLUTION_SECTION
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_session_target, prepare_target
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture
MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/learning_authored_geometry_basics.json'
SECTION = '구를 회전축을 포함하는 평면으로 자르면 단면의 모양은 무엇인가?'
CENTER = '삼각형 ABC에서 ∠A=30°, ∠B=40°, ∠C=110°일 때 외심의 위치를 설명하여라.'
INCENTER = '점 I는 삼각형 ABC의 내심이다. 세 변 중 한 변까지의 거리가 5cm일 때 내접원의 반지름과 이유를 구하여라.'
IN_REASON = ('내심은 세 각의 이등분선의 교점이다. '
             '각의 이등분선 위의 점은 각을 이루는 두 변까지의 거리가 같다.')


def test_only_confirmed_photo_conditions_establish_the_revolution_section():
    body = '다음 회전체를 자를 때 생기는 단면의 모양을 구하여라.'
    session = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True}
    assert prepare_session_target(session).problem is None
    notes = '회전체: 원뿔. 회전축을 포함하는 평면.'
    session['visual_context'] = {'confirmed_conditions': notes}
    assert prepare_session_target(session).problem.answer == '이등변삼각형'
    session['visual_context']['confirmed_conditions'] += ' 회전축에 수직인 평면.'
    assert prepare_session_target(session).problem is None
    for negation in ('회전축에 수직이 아니다.', '회전축을 포함하지 않는다.', '회전축을 안 지난다.', '회전축과 평행인 평면.'):
        session['visual_context']['confirmed_conditions'] = notes + ' ' + negation
        prepared = prepare_session_target(session)
        assert prepared.problem is None and prepared.clarification
    touching_apex = '원뿔의 꼭짓점을 지나는 회전축에 수직인 평면으로 잘랐을 때 단면의 모양을 구하여라.'
    assert prepare_target(touching_apex).problem is None


def test_circumcenter_photo_verifies_only_angles_of_the_target_triangle():
    body = '삼각형 ABC의 외심의 위치를 설명하여라.'
    session = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True}
    for angles in ('∠D=30°, ∠E=40°, ∠F=110°', '∠DAF=30°, ∠GBH=40°, ∠ICJ=110°', '둔각삼각형 DEF'):
        session['visual_context'] = {'confirmed_conditions': angles}
        prepared = prepare_session_target(session)
        assert prepared.problem is None and prepared.clarification
    session['visual_context']['confirmed_conditions'] = '∠BAC=30°, ∠ABC=40°, ∠ACB=110°. ∠D=90°.'
    problem = prepare_session_target(session).problem
    assert problem.answer == '삼각형의 외부'
    assert problem.check_step('∠BCA=110°이므로 삼각형의 외부', set())[:2] == (True, True)
    assert problem.check_step('∠ICJ=110°이므로 삼각형의 외부', set())[:2] == (False, False)


def test_geometry_foundations_keep_calculation_and_reasoning_distinct():
    center = prepare_target(CENTER).problem
    resolved = set()
    assert center.check_step('삼각형의 외부', resolved, require_reasoning=True)[:2] == (True, False)
    assert center.check_step('직각삼각형', resolved, require_reasoning=True)[:2] == (False, False)
    assert center.check_step('가장 큰 각은 110°', resolved, require_reasoning=True)[:2] == (True, True)
    bad = CENTER.replace('∠B=40°', '∠B=50°')
    assert prepare_target(bad).problem is None
    baseline = '점 O는 삼각형 ABC의 외심이다. OA=5cm일 때 OB의 길이를 구하여라.'
    assert prepare_target(baseline).learning_type_code == '8206015'
    incenter = prepare_target(INCENTER).problem
    bad_reason = IN_REASON.replace('세 각의 이등분선', '세 변의 수직이등분선')
    assert incenter.check_step(bad_reason + ' 내접원의 반지름: 5cm', set())[:2] == (False, False)
    assert incenter.check_step('내접원의 반지름: 5cm', set(), require_reasoning=True)[:2] == (True, False)
    assert incenter.check_step(IN_REASON + ' 내접원의 반지름: 5cm', set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('prompt', (
    '직각삼각형 KLM에서 점 J는 삼각형 KLM의 내심이 아니라 외심이다. 점 J에서 세 변까지의 거리가 같은지 설명하여라.',
    '점 J는 삼각형 KLM의 내심인지 확실하지 않다. 점 J에서 세 변까지의 거리가 같은지 설명하여라.',
    '점 J는 삼각형 KLM의 내심이다. 점 P에서 세 변까지의 거리가 같은지 설명하여라.',
    '점 J는 삼각형 KLM의 내심이다. 점 J에서 삼각형 XYZ의 세 변까지의 거리가 같은지 설명하여라.',
    '점 J는 삼각형 KLM의 내심이다. 세 변 중 한 변까지의 거리가 8.5cm가 아닐 때 내접원의 반지름과 이유를 구하여라.',
))
def test_incenter_requires_affirmative_conditions_about_the_requested_point(prompt):
    prepared = prepare_target(prompt)
    assert prepared.problem is None and prepared.clarification


def test_incenter_photo_uses_only_consistent_confirmed_conditions():
    body = '다음 그림에서 점 W에서 삼각형 UVZ의 세 변까지의 거리가 같은지 설명하여라.'
    session = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True}
    assert prepare_session_target(session).problem is None
    confirmed = '점 W는 삼각형 UVZ의 내심이다.'
    session['visual_context'] = {'confirmed_conditions': confirmed}
    problem = prepare_session_target(session).problem
    assert problem.type_code == INCENTER_DISTANCE
    assert problem.check_step(IN_REASON + ' 세 변까지의 거리가 같다.', set(), require_reasoning=True)[:2] == (True, True)

    for notes in ('점 W는 삼각형 UVZ의 내심이 아니라 외심이다.',
                  '점 W는 삼각형 UVZ의 내심일 수도 있다.',
                  confirmed + ' 점 W는 외심이다.',
                  confirmed + ' 점 W는 삼각형 KLM의 내심이다.'):
        session['visual_context']['confirmed_conditions'] = notes
        prepared = prepare_session_target(session)
        assert prepared.problem is None and prepared.clarification

    radius = '점 J는 삼각형 KLM의 내심이다. 세 변 중 한 변까지의 거리가 8.5cm일 때 내접원의 반지름과 이유를 구하여라.'
    session.update(target_text=radius, source_text=radius, visual_context={'confirmed_conditions': ''})
    assert prepare_session_target(session).problem.answer == '8.5cm'
    session['visual_context']['confirmed_conditions'] = '세 변 중 다른 한 변까지의 거리가 9cm이다.'
    prepared = prepare_session_target(session)
    assert prepared.problem is None and prepared.clarification


def test_reasoning_stock_has_distinct_problems_and_checks_answers():
    items, error = load_catalog()
    assert error is None
    for code in (REVOLUTION_SECTION, CIRCUMCENTER_LOCATION, INCENTER_DISTANCE):
        expected = [entry for entry in json.loads(MANIFEST.read_text()) if entry['type_code'] == code]
        stock = [item for item in items if item['type_code'] == code and item.get('source_kind') == 'authored']
        assert len(expected) == len(stock) == len({problem_key(item['target_text']) for item in stock}) == 6
        for entry in expected:
            problem = prepare_target(entry['target_text']).problem
            assert problem.check_step(entry['expected_answer'], set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'right'), (
    (REVOLUTION_SECTION, SECTION, '회전축에 수직인 평면 → 원', '회전축을 포함하는 평면 → 원'),
    (CIRCUMCENTER_LOCATION, CENTER, '직각삼각형 → 삼각형의 외부', '둔각삼각형 → 삼각형의 외부'),
    (INCENTER_DISTANCE, INCENTER, '세 각의 수직이등분선 때문에 5cm', IN_REASON + ' 내접원의 반지름: 5cm'),
))
def test_geometry_reasoning_through_practice_independent_and_review(learner, code, prompt, wrong, right):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    wrong_result, _ = turn(client, source['id'], lines=(wrong,))
    check = wrong_result['events'][-1]['response']['verification']
    assert check['first_error_step_id'] == 'line-1'
    assert check['steps'][0]['reason_code'] == 'geometry_basic_wrong_reason'
    solved, _ = turn(client, source['id'], lines=(right,))
    assert solved['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    answers = {entry['target_text']: entry['expected_answer'] for entry in json.loads(MANIFEST.read_text())}
    originals = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        solved, _ = turn(client, attempt['id'], lines=(answers[attempt['target_text']],))
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == 3 and path['history'][-1]['outcome']['code'] == 'review_pass'
