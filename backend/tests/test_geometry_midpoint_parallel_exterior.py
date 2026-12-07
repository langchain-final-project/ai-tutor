import pytest

from app.tutor.geometry_circle import CIRCLE_CYCLIC_EXTERIOR, CIRCLE_CYCLIC_QUADRILATERAL, prepare_circle
from app.tutor.geometry_triangles import MIDPOINT_PARALLEL, SIMILAR_PARALLEL, TRIANGLE_MIDSEGMENT, prepare_triangles
from app.tutor.problem_target import prepare_session_target
from app.tutor.step_verifier import STRUCTURED_REASONING_PROFILE, verify
from test_step_verifier import problem as verifier_problem
from test_step_verifier import work


def _photo(body, notes):
    return prepare_session_target({
        'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True,
        'visual_context': {'confirmed_conditions': notes},
    })


def test_midpoint_parallel_photo_requires_parallel_mark_and_correct_correspondence():
    body = '다음 그림의 △ABC에서 x의 값을 구하여라.'
    notes = 'M은 AB의 중점이고 N은 AC 위에 있다. AB=8cm, AC=8cm, AN=x.'
    incomplete = _photo(body, notes)
    assert incomplete.problem is None and '평행한 다른 변' in incomplete.clarification
    result = _photo(body, notes + ' MN∥BC.')
    assert result.learning_type_code == MIDPOINT_PARALLEL
    resolved = set()
    assert result.problem.check_step('x=AB/2=4', resolved)[:3] == (False, False, 'geometry_triangle_evidence')
    assert result.problem.check_step('x=4', resolved, require_reasoning=True)[2].endswith('_reasoning_required')
    assert result.problem.check_step('x=AC/2=4', resolved, require_reasoning=True)[:2] == (True, True)
    assert result.problem.check_step('N은 AC의 중점이다', resolved)[:2] == (True, True)


@pytest.mark.parametrize('ratio', ('1:0', '1:(1/0)'))
def test_midpoint_parallel_zero_division_marks_the_submitted_row(ratio):
    body = ('△ABC에서 M은 AB의 중점이고 N은 AC 위에 있다. '
            'MN∥BC, AC=8cm일 때 AN의 길이를 구하여라.')
    result = verify(verifier_problem(body, profile=STRUCTURED_REASONING_PROFILE), work(f'AN:AC={ratio}'))
    assert result['first_error_step_id'] == 's1'
    assert result['steps'][0]['reason_code'] == 'division_by_zero'


@pytest.mark.parametrize(('conditions', 'code'), (
    ('AD=4, AB=8, AC=12, DE∥BC.', SIMILAR_PARALLEL),
    ('D는 AB의 중점이고 E는 AC의 중점이며 BC=16.', TRIANGLE_MIDSEGMENT),
    ('D는 AB의 중점이고 DE∥BC, BC=16.', MIDPOINT_PARALLEL),
))
def test_explicit_marks_keep_the_three_triangle_problems_distinct(conditions, code):
    given = 'AC=12, BC=16. ' if code == SIMILAR_PARALLEL else ''
    body = ('△ABC에서 D는 AB 위에, E는 AC 위에 있다. '
            f'{given}{conditions} DE의 길이를 구하여라.')
    problem, clarification = prepare_triangles(body)
    assert clarification is None and problem.type_code == code


def test_parallel_to_the_same_side_line_and_conflicting_scale():
    body = '다음 그림의 △ABC에서 DF의 길이를 구하여라.'
    notes = 'A-D-B, A-F-C는 순서대로 일직선 위에 있다. B-C-E는 일직선 위에 있다. AD=DB, DF∥BE, BC=12.'
    problem, clarification = prepare_triangles(body, notes)
    assert clarification is None and problem.type_code == MIDPOINT_PARALLEL
    assert problem.check_step('DF=BC/2=6', set(), require_reasoning=True)[:2] == (True, True)
    problem, clarification = prepare_triangles(body, notes + ' AF=4, AC=10.')
    assert problem is None and '서로 맞는지' in clarification


@pytest.mark.parametrize('extension', (
    '점 E는 변 BC의 연장선 위에 있다.',
    'C-B-E는 순서대로 일직선 위에 있다.',
    'B-C-E는 한 직선 위에 있는지 확인해야 한다.',
    'B-C-E는 일직선 위에 있지 않다.',
))
def test_cyclic_exterior_defers_with_unconfirmed_or_wrong_extension_direction(extension):
    body = '원에 내접하는 사각형 ABCD에서 ∠DCE의 크기를 구하여라.'
    result = _photo(body, f'∠BAD=110°. {extension}')
    assert result.problem is None and '어느 꼭짓점을 지나' in result.clarification


def test_cyclic_exterior_photo_distinguishes_opposite_interior_from_wrong_angles():
    body = '원에 내접하는 사각형 ABCD에서 ∠DCE의 크기를 구하여라.'
    notes = 'B-C-E는 순서대로 일직선 위에 있다. ∠BAD=110°, ∠ABC=110°.'
    result = _photo(body, notes)
    assert result.learning_type_code == CIRCLE_CYCLIC_EXTERIOR
    assert result.problem.check_step('∠DCE=110°', set(), require_reasoning=True)[2] == 'circle_reasoning_required'
    for bad in ('∠DCE=∠BCD', '∠DCE=∠ABC', '외각은 이웃한 내각과 같으므로 ∠DCE=110°'):
        assert result.problem.check_step(bad, set())[:3] == (False, False, 'circle_wrong_relation')
    for proof in ('∠DCE=∠BAD=110°', '내접사각형의 외각은 맞은편 내각과 같으므로 ∠DCE=110°'):
        assert result.problem.check_step(proof, set(), require_reasoning=True)[:2] == (True, True)
    conflict = _photo(body, notes + ' ∠BCD=85°. ')
    assert conflict.problem is None and '서로 맞는지' in conflict.clarification


def test_cyclic_exterior_inverse_and_unrelated_cyclic_interior():
    body = '사각형 ABCD가 원에 내접하고 점 E는 변 BC를 C 쪽으로 연장한 직선 위에 있다. '
    inverse, _ = prepare_circle(body + '∠DCE=114°일 때 ∠A의 크기를 구하여라.')
    assert inverse.type_code == CIRCLE_CYCLIC_EXTERIOR
    assert inverse.check_step('∠A=∠DCE=114°', set(), require_reasoning=True)[:2] == (True, True)
    interior, _ = prepare_circle(body + '∠B=75°일 때 ∠D의 크기를 구하여라.')
    assert interior.type_code == CIRCLE_CYCLIC_QUADRILATERAL
