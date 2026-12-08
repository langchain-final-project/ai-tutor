import json

import pytest

from app.tutor.graph_drawing import matches_graph_drawing_answer, read_graph_drawing


def _submission(**payload):
    return '@drawing ' + json.dumps(payload, separators=(',', ':'))


def test_number_line_checks_exact_positions_and_label_order():
    problem = read_graph_drawing('수직선 위에 A(-3), B(-1/3), C(5/3)를 표시하여라.')
    assert problem.type_code == '7102006'
    assert problem.drawing == {
        'kind': 'number_line', 'x_min': -5, 'x_max': 5, 'subdivisions': 3, 'labels': ['A', 'B', 'C'],
    }
    assert problem.check_step(_submission(points={'A': '-3'}), set())[:3] == (True, False, 'drawing_partial')
    assert problem.check_step(_submission(points={'A': '-3', 'B': '-0.3333333'}), set())[:3] == (
        False, False, 'drawing_point_location',
    )
    assert problem.check_step(_submission(points={'C': '10/6', 'B': '-2/6', 'A': -3}), set(),
                              require_reasoning=True)[:2] == (True, True)
    assert matches_graph_drawing_answer(problem, '-3, -1/3, 5/3')
    assert not matches_graph_drawing_answer(problem, '5/3, -1/3, -3')
    with pytest.raises(ValueError, match='Repeated'):
        problem.check_step('@drawing {"points":{"A":"5","A":"-3"}}', set())


def test_coordinate_placement_does_not_swap_coordinates_or_accept_a_written_answer():
    problem = read_graph_drawing('다음 점 A(-4, 3)를 좌표평면에 표시하여라.')
    assert problem.type_code == '7104003'
    assert problem.drawing['labels'] == ['A']
    assert problem.check_step('(-4,3)', set())[:3] == (True, False, 'drawing_input_needed')
    assert problem.check_step(_submission(points={'A': ['3', '-4']}), set())[:3] == (
        False, False, 'drawing_point_location',
    )
    assert problem.check_step(_submission(points={'A': ['-4', '3']}), set())[:2] == (True, True)
    half = read_graph_drawing('좌표평면에 점 Q(0.1, -0.5)를 표시하여라.')
    with pytest.raises(ValueError):
        half.check_step('@drawing {"points":{"Q":[0.10000000000000001,-0.5]}}', set())
    assert half.check_step('@drawing {"points":{"Q":[0.1,-0.5]}}', set())[:2] == (True, True)


def test_direct_proportion_needs_a_real_line_and_independent_substitution():
    problem = read_graph_drawing('정비례 관계 y=-3x의 그래프를 그려라.')
    assert problem.type_code == '7104015'
    line = _submission(points=[['0', '0'], ['2/3', '-2']])
    assert problem.check_step('y=-3x', set())[:2] == (True, False)
    assert problem.check_step(_submission(points=[['0', '0']]), set())[:3] == (True, False, 'drawing_partial')
    assert problem.check_step(_submission(points=[['0', '0'], ['0', '0']]), set())[:3] == (
        False, False, 'drawing_distinct_points',
    )
    assert problem.check_step(_submission(points=[['0', '0'], ['1', '3']]), set())[:3] == (
        False, False, 'drawing_line_point',
    )
    assert problem.check_step(line, set(), require_reasoning=True)[:3] == (True, False, 'drawing_reason_needed')
    resolved = set()
    assert problem.check_step('x=1, y=3', resolved)[:3] == (False, False, 'drawing_line_substitution')
    assert problem.check_step('x=1일 때 y=-3*1', resolved)[:2] == (True, False)
    assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, True)


def test_slope_intercept_graph_checks_requested_parameters_separately():
    problem = read_graph_drawing('일차함수 y=2x-3의 기울기와 y절편을 구하고 이를 이용하여 그래프를 그려라.')
    assert problem.type_code == '8105032'
    drawing = _submission(points=[['0', '-3'], ['1', '-1']])
    resolved = set()
    assert problem.check_step(drawing, resolved)[:3] == (True, False, 'drawing_reason_needed')
    assert problem.check_step('기울기=2', resolved)[:2] == (True, False)
    assert problem.check_step('y절편=3', resolved)[:3] == (False, False, 'drawing_line_parameter')
    assert problem.check_step('y절편은 -3', resolved)[:2] == (True, False)
    assert problem.check_step(drawing, resolved)[:2] == (True, True)
    assert matches_graph_drawing_answer(problem, '기울기 :2, y절편 :-3 (함수그래프)')
    assert not matches_graph_drawing_answer(problem, '기울기 :2, y절편 :3 (함수그래프)')
    given = read_graph_drawing('기울기가 2이고 y절편이 -3인 일차함수의 그래프를 그려라.')
    assert given.check_step(drawing, set())[:2] == (True, True)
    negative_fraction = read_graph_drawing(r'일차함수 $y=-\frac{3}{2}x+2$의 그래프를 그려라.')
    assert matches_graph_drawing_answer(negative_fraction, r'기울기 : $-\frac{3}{2}, y$ 절편 : $2$')


def test_inequality_solution_needs_drawing_and_checks_each_ray_condition():
    problem = read_graph_drawing(r'부등식 $-5x\leq20$을 풀고, 그 해를 수직선에 나타내어라.')
    assert problem.type_code == '8103013'
    assert problem.drawing['kind'] == 'inequality_ray'
    ray = _submission(endpoint='-4', closed=True, direction='right')
    assert problem.check_step(_submission(endpoint='-4', closed=True), set())[:3] == (True, False, 'drawing_partial')
    assert problem.check_step(_submission(endpoint='4', closed=True, direction='right'), set())[:3] == (
        False, False, 'drawing_ray_boundary',
    )
    assert problem.check_step(_submission(endpoint='-4', closed=False, direction='right'), set())[:3] == (
        False, False, 'drawing_ray_inclusion',
    )
    assert problem.check_step(_submission(endpoint='-4', closed=True, direction='left'), set())[:3] == (
        False, False, 'drawing_ray_direction',
    )
    assert problem.check_step(ray, set(), require_reasoning=True)[:3] == (True, False, 'drawing_reason_needed')
    resolved = set()
    assert problem.check_step(r'x \geq -4', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(ray, resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('prompt', 'answer'), [
    ('정비례 관계 y=-3x의 그래프를 그려라.', '두 점 (0,0),(1,-3)을 직선으로 연결한다.'),
    ('일차부등식 x+2<4의 해를 수직선에 나타내어라.',
     r'$ \begin{array}{l}x+2<4 \\ \Leftrightarrow x+2-2<4-2 \\ \Leftrightarrow x<2\end{array} $'),
    ('일차부등식 5x+4>2x-5의 해를 수직선에 나타내어라.', '$ 5 x+4>2 x-5 $ 에서 $ 5 x-2 x>-5-4   3 x>-9   x>-3 $'),
])
def test_catalogue_matches_a_stored_math_answer_without_bypassing_drawing(prompt, answer):
    problem = read_graph_drawing(prompt)
    assert matches_graph_drawing_answer(problem, answer)
    assert not matches_graph_drawing_answer(problem, 'x>100 또는 x<2')


@pytest.mark.parametrize('prompt', [
    '다음 그림의 수직선 위에 점 A를 표시하여라.',
    '3/17을 수직선 위에 표시하여라.',
    '함수 y=1/x의 그래프를 그려라.',
    '정비례 관계 y=-3x+2의 그래프를 그려라.',
    '수직선 위에 A(-1), A(2)를 표시하여라.',
    '수직선 위에 1, 2, 3, 4, 5, 6, 7을 표시하여라.',
])
def test_unknown_conditions_and_inexpressible_grids_do_not_open(prompt):
    assert read_graph_drawing(prompt) is None
