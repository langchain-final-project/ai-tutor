"""Exercise the curve answer, source checks, and verified no-hint learning flow."""

import json
from collections import Counter
from datetime import timedelta
from fractions import Fraction

import pytest
from app.tutor import learning_catalog as catalog
from app.tutor.bank_type_matcher import question_focus
from app.tutor.graph_curves import (
    PARABOLA_DRAWING,
    PARABOLA_TRANSLATED_DRAWING,
    RECIPROCAL_DRAWING,
    read_curve_drawing,
)
from app.tutor.problem_target import prepare_target
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture


def _drawing(**payload):
    return '@drawing ' + json.dumps(payload)


def _work(problem):
    points = problem.model_points()
    x, y = points[-1]
    graphic = {'connection': 'separated', 'break_x': '0'} if problem.reciprocal else {'connection': 'continuous'}
    return f'x={x}, y={y}', _drawing(points=[list(map(str, point)) for point in points], **graphic)


def test_curve_recognizer_accepts_exact_text_and_rejects_other_graph_tasks():
    reciprocal = read_curve_drawing(r'$y=-\frac{2}{x}$의 그래프를 좌표평면에 그리시오.')
    parabola = read_curve_drawing(r'이차함수 $y=\frac{1}{2}x^{2}$의 그래프를 그려라.')
    assert reciprocal.key == (RECIPROCAL_DRAWING, -2)
    assert parabola.key == (PARABOLA_DRAWING, Fraction(1, 2))
    for malformed in (
        'y=2x의 그래프를 그려라.',
        '함수 y=0/x의 그래프를 그려라.',
        'y=3/(x+1)의 그래프를 그려라.',
        'y=3/x의 그래프가 지나는 점을 구하여라.',
        'x>0에서 y=3/x의 그래프를 그려라.',
        '반비례 y=x^2의 그래프를 그려라.',
        '이차함수 y=x^2의 그래프를 그려라. 단, 1≤x≤3이다.',
    ):
        assert read_curve_drawing(malformed) is None


def test_curve_checks_point_connection_and_incomplete_answer_separately():
    problem = read_curve_drawing('y=6/x의 그래프를 그려라.')
    valid_points = [[-3, -2], [-2, -3], [2, 3], [3, 2]]
    assert problem.check_drawing({'points': [[0, 0]]})[2] == 'drawing_curve_domain'
    assert problem.check_drawing({'points': [[-1, -6], [-1, -6]]})[2] == 'drawing_distinct_points'
    assert problem.check_drawing({'points': [[9, '2/3']]})[2] == 'drawing_curve_bounds'
    assert problem.check_drawing({'points': [[-3, 2]]})[2] == 'drawing_curve_point'
    wrong_slot = problem.check_drawing({'points': [None, None, [-3, 2]]})
    assert wrong_slot[2] == 'drawing_curve_point' and '3번 점' in wrong_slot[3]
    assert problem.check_drawing({'points': valid_points, 'connection': 'continuous'})[2] == 'drawing_curve_connection'
    assert problem.check_drawing({'points': valid_points, 'connection': 'separated', 'break_x': 1})[2] == 'drawing_curve_break'
    assert problem.check_drawing({'points': valid_points, 'connection': 'separated'})[:2] == (True, False)
    assert problem.check_drawing({'points': valid_points[:-1], 'connection': 'separated', 'break_x': 0})[:2] == (True, False)

    parabola = read_curve_drawing('y=-2x²의 그래프를 그려라.')
    points = [[-2, -8], [0, 0], [2, -8]]
    assert parabola.check_drawing({'points': points, 'connection': 'separated', 'break_x': 0})[2] == 'drawing_curve_connection'
    assert parabola.check_drawing({'points': points[1:], 'connection': 'continuous'})[:2] == (True, False)
    resolved = set()
    answer = _drawing(points=points, connection='continuous')
    assert parabola.check_step(answer, resolved, require_reasoning=True)[2] == 'curve_reasoning_required'
    assert parabola.check_step('x=-2, y=-2*(-2)^2=-7', resolved)[2] == 'drawing_curve_substitution'
    assert parabola.check_step(r'x=-2, y=-2(-2)^{2}=-8', resolved)[:2] == (True, False)
    assert parabola.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)
    with pytest.raises(ValueError):
        parabola.check_step('@drawing {"points":[],"points":[]}', set())


def test_translated_parabola_uses_the_horizontal_symmetry_of_its_vertex():
    vertex_form = read_curve_drawing('이차함수 y=2(x-1)^2+3의 그래프를 그려라.')
    expanded = read_curve_drawing('이차함수 f(x)=2x^2-4x+5의 그래프를 그려라.')
    assert vertex_form.key == expanded.key == (PARABOLA_TRANSLATED_DRAWING, 2, 1, 3)
    assert expanded.check_drawing({'points': [[-1, 11], [1, 3], [2, 5]]})[2] == 'drawing_curve_bounds'
    assert expanded.check_drawing({'points': [[0, 3]]})[2] == 'drawing_curve_point'
    assert expanded.check_drawing({'points': [[0, 5], [2, 5]], 'connection': 'continuous'})[:2] == (True, False)
    assert expanded.check_drawing({'points': [[0, 5], [1, 3], [2, 5]], 'connection': 'continuous'})[:2] == (True, True)
    assert expanded.check_drawing({'points': [['-1/2', '15/2'], [1, 3], [2, 5]], 'connection': 'continuous'})[:2] == (True, True)
    assert catalog.problem_key(vertex_form.source_text) == catalog.problem_key(expanded.source_text)

    fractional = read_curve_drawing('이차함수 y=2x^2-2x+1의 그래프를 그려라.')
    assert fractional.vertex == (Fraction(1, 2), Fraction(1, 2))
    work, drawing = _work(fractional)
    resolved = set()
    fractional.check_step('x=1/2, y=1/2', resolved)
    assert fractional.check_step(drawing, resolved, require_reasoning=True)[2] == 'curve_reasoning_required'
    fractional.check_step(work, resolved)
    assert fractional.check_step(drawing, resolved, require_reasoning=True)[:2] == (True, True)
    higher = read_curve_drawing('이차함수 y=(x-4)^2+10의 그래프를 그려라.')
    assert higher.drawing['y_max'] == 15


def test_curve_catalog_has_distinct_questions_per_kind(monkeypatch):
    catalog_items, error = catalog.load_catalog()
    assert error is None
    expected = {RECIPROCAL_DRAWING: 5, PARABOLA_DRAWING: 5, PARABOLA_TRANSLATED_DRAWING: 6}
    items = [item for item in catalog_items if item['type_code'] in expected]
    with monkeypatch.context() as legacy:
        legacy.setattr(catalog, 'AUTHORED_EXPANSIONS', tuple(p for p in catalog.AUTHORED_EXPANSIONS if p.stem!='learning_authored_m1_proportions'))
        original, original_error=catalog.load_catalog()
    assert original_error is None
    old=[item for item in original if item['type_code'] in expected]
    assert Counter(item['type_code'] for item in old)==expected
    current={item['id']:item for item in items}
    assert all(item['id'] in current and current[item['id']]['target_text']==item['target_text'] for item in old)
    assert Counter(item['type_code'] for item in items)[RECIPROCAL_DRAWING]>expected[RECIPROCAL_DRAWING]
    assert len({item['source_id'] for item in items}) == len(items)
    assert len({catalog.problem_key(item['target_text']) for item in items}) == len(items)
    assert Counter(item['type_code'] for item in items if item.get('source_kind') != 'authored') == {
        RECIPROCAL_DRAWING: 2, PARABOLA_DRAWING: 1,
    }
    for item in items:
        prepared = prepare_target(item['target_text'])
        assert prepared.learning_type_code == question_focus(item['target_text'])[0] == item['type_code']
        assert prepared.analysis['drawing'] == {
            'kind': 'curve', 'x_min': -8, 'x_max': 8, 'y_min': -10, 'y_max': 10,
        }
        assert not item.keys() & {'answer', 'expected_answer', 'verified_model_answer'}


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'reason'), [
    (RECIPROCAL_DRAWING, '반비례 관계 y=-6/x의 그래프를 그려라.',
     _drawing(points=[[-3, -2]]), 'drawing_curve_point'),
    (PARABOLA_DRAWING, '이차함수 y=-3x^2의 그래프를 그려라.',
     _drawing(points=[[-1, -3], [0, 0], [1, -3]], connection='separated', break_x='0'), 'drawing_curve_connection'),
    (PARABOLA_TRANSLATED_DRAWING, '이차함수 y=-2x^2+4x+1의 그래프를 그려라.',
     _drawing(points=[[1, 0]], connection='continuous'), 'drawing_curve_point'),
])
def test_curve_api_records_first_error_new_independent_work_and_review(learner, code, prompt, wrong, reason):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['target_selection']['drawing']['kind'] == 'curve'
    failed, _ = turn(client, source['id'], lines=(wrong,))
    verification = failed['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == reason

    fixed, _ = turn(client, source['id'], lines=_work(prepare_target(prompt).problem))
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    originals = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        assert attempt['target_selection']['drawing']['kind'] == 'curve'
        solution = _work(prepare_target(attempt['target_text']).problem)
        if phase == 'independent':
            incomplete, _ = turn(client, attempt['id'], lines=solution[-1:])
            assert not incomplete['state']['independent_verified']
            response = incomplete['events'][-1]['response']
            assert response['reason'] == 'assessment_incomplete_without_hint'
            assert 'reason_code' not in response['verification']['steps'][-1]
        solved, _ = turn(client, attempt['id'], lines=solution)
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        reopened = client.get(f"/tutor-sessions/{attempt['id']}").json()
        assert reopened['events'][-1]['steps'][-1]['text'] == solution[-1]
        path = read(client, path)
    assert len(originals) == 3
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
