import json
from fractions import Fraction

import pytest

from app.tutor.graph_drawing import AXIS_PARALLEL_LINE, SLOPE_LINE, matches_graph_drawing_answer, read_graph_drawing
from app.tutor.problem_target import prepare_session_target
from test_learning_paths import learner, new_tutor
from test_tutor_238_learning_flow import _check_cycle


def _drawing(*points):
    return f'@drawing {json.dumps({"points": points})}'


def test_vertical_line_requires_an_isolated_coordinate_and_two_distinct_graph_points():
    problem = read_graph_drawing(r'일차방정식 $3x-4=0$의 그래프를 그려라.')
    assert problem.type_code == AXIS_PARALLEL_LINE and problem.drawing['kind'] == 'straight_line'
    assert problem.variable == 'x' and problem.constant == Fraction(4, 3) and problem.drawing['subdivisions'] == 3
    resolved = set()
    drawing = _drawing(('4/3', '0'), ('4/3', '2'))
    assert problem.check_step(drawing, resolved)[:2] == (True, True)
    assert problem.check_step('3x=4', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(drawing, resolved, require_reasoning=True)[2] == 'drawing_reason_needed'
    assert problem.check_step('y=4/3', resolved)[:3] == (False, False, 'drawing_axis_equation')
    assert problem.check_step(r'$x=\frac{4}{3}$', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(_drawing(('4/3', '0')), resolved)[2] == 'drawing_partial'
    assert problem.check_step(_drawing(('4/3', '0'), ('8/6', '0')), resolved)[2] == 'drawing_distinct_points'
    assert problem.check_step(_drawing(('4/3', '0'), ('5/3', '2')), resolved)[2] == 'drawing_line_point'
    assert problem.check_step(drawing, resolved, require_reasoning=True)[:2] == (True, True)


def test_horizontal_line_accepts_sides_that_cancel_and_verified_model_answer():
    problem = read_graph_drawing(r'일차방정식 $x+y+5=1+x‒y$의 그래프를 좌표평면 위에 그려라.')
    assert problem.type_code == AXIS_PARALLEL_LINE and problem.variable == 'y' and problem.constant == -2
    resolved = set()
    assert problem.check_step('2y=-4', resolved)[:2] == (True, False)
    assert problem.check_step('-2=(y)', resolved)[:2] == (True, False)
    assert problem.check_step(_drawing(('0', '-2'), ('2', '-2')), resolved, require_reasoning=True)[:2] == (True, True)
    assert matches_graph_drawing_answer(problem, 'y=-2')
    assert matches_graph_drawing_answer(problem, _drawing(('0', '-2'), ('2', '-2')))
    assert not matches_graph_drawing_answer(problem, 'x=-2')


@pytest.mark.parametrize('prompt', [
    '일차방정식 x+y=x+y의 그래프를 그려라.',
    '일차방정식 x=1/13의 그래프를 그려라.',
    '일차방정식 x‒x=2의 그래프를 그려라.',
    '방정식 x/y=2의 그래프를 그려라.',
    'x=3과 y=1의 그래프의 교점을 구하여라.',
])
def test_axis_parallel_prompt_leaves_ambiguous_or_out_of_grid_problems_to_other_readers(prompt):
    assert read_graph_drawing(prompt) is None


def test_axis_parallel_reader_preserves_existing_slope_drawing_and_axis_coincidence():
    assert read_graph_drawing('일차함수 y=2x+1의 그래프를 그려라.').type_code == SLOPE_LINE
    initial = read_graph_drawing('식 x=0의 그래프를 그려라.')
    assert initial.type_code == AXIS_PARALLEL_LINE
    assert initial.check_drawing({'points': [['0', '-1'], ['0', '1']]})[:2] == (True, True)


def test_axis_parallel_photo_uses_the_confirmed_printed_equation():
    body = '방정식 x=3의 그래프를 좌표평면 위에 그려라.'
    session = {'input_kind': 'photo', 'target_text': body, 'source_text': body,
               'visual_context': {'confirmed_conditions': '축에 x=5가 적혀 있다.'}}
    prepared = prepare_session_target(session)
    assert prepared.learning_type_code == AXIS_PARALLEL_LINE and prepared.problem.constant == 3
    assert prepare_session_target(dict(session, target_confirmed=False)).clarification


def _axis_work(problem):
    fixed = str(problem.constant)
    if problem.variable == 'x':
        points = [(fixed, '0'), (fixed, '1')]
    else:
        points = [('0', fixed), ('1', fixed)]
    return f'{problem.variable}={fixed}', _drawing(*points)


def test_axis_parallel_text_uses_visible_verified_work_and_fresh_review(learner):
    _, _, client, _, clock = learner
    text = '일차방정식 $x-y-5=3-y$의 그래프를 좌표평면 위에 그려라.'
    source = new_tutor(client, text)
    assert source['target_selection']['drawing']['kind'] == 'straight_line'
    assert source['type_match']['selected_type']['source_topic_code'] == AXIS_PARALLEL_LINE
    _check_cycle(client, clock, source, AXIS_PARALLEL_LINE, 'y=8', ('x=8', _drawing(('8', '-1'), ('8', '1'))), _axis_work)
