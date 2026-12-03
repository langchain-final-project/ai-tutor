from collections import Counter
from pathlib import Path

from app.tutor.geometry_circle import CIRCLE_CENTRAL_ANGLE, CIRCLE_CHORD, CIRCLE_DIAMETER, CIRCLE_SAME_ARC, CIRCLE_TANGENTS
from app.tutor.geometry_problem import prepare_geometry, read_geometry
from app.tutor.learning_catalog import load_catalog


def _assess(problem, *work):
    resolved = set()
    return [problem.check_step(line, resolved, require_reasoning=True) for line in work]


def test_circle_bank_figures_have_five_distinct_originals_per_type():
    items, error = load_catalog()
    assert error is None
    counts = {code: 5 for code in (CIRCLE_CHORD, CIRCLE_TANGENTS, CIRCLE_CENTRAL_ANGLE, CIRCLE_SAME_ARC, CIRCLE_DIAMETER)}
    circle = [item for item in items if item['type_code'] in counts]
    assert Counter(item['type_code'] for item in circle) == counts
    assert len({item['source_id'] for item in circle}) == len({read_geometry(item['target_text']).key for item in circle}) == 25


def test_unseen_circle_photo_uses_arc_not_containing_vertex():
    assert (Path(__file__).with_name('fixtures') / 'geometry_photos' / 'M3_2_06_00044_43357.png').is_file()
    body = '다음 그림의 원 O에서 ∠AOB=120°일 때, ∠APB의 크기를 구하여라.'
    assert prepare_geometry(body)[0] is None
    assert prepare_geometry(body, 'P는 작은 호 AB 위에 있다. P는 큰 호 AB 위에 있다.')[0] is None
    problem, clarification = prepare_geometry(body, 'P는 작은 호 AB 위에 있다.')
    assert clarification is None
    assert problem.type_code == CIRCLE_CENTRAL_ANGLE
    assert problem.check_step('∠APB=120cm', set())[:3] == (False, False, 'circle_wrong_unit')
    assert _assess(problem, '∠APB=120°/2=60°', '120°')[0][:3] == (False, False, 'circle_wrong_relation')
    assert _assess(problem, '120°')[-1][:3] == (True, False, 'circle_reasoning_required')
    assert _assess(problem, '99+21=120', '120°')[-1][:3] == (True, False, 'circle_reasoning_required')
    assert problem.check_step('∠APB=∠BPA+0', set())[:2] == (True, False)
    for coincident in ('∠APB=∠AOB', '∠APB=120+0', '120+120-120'):
        assert _assess(problem, coincident)[-1][:3] == (True, False, 'circle_reasoning_required')
    assert _assess(problem, '∠APB=(360°-120°)/2=120°')[-1][:2] == (True, True)


def test_circle_chord_uses_perpendicular_bisector_and_exact_radical():
    body = '원 O에서 OH⊥AB, OA=6 cm, OH=3 cm일 때, AB의 길이를 구하여라.'
    assert prepare_geometry(body)[0] is None
    problem, clarification = prepare_geometry(body, 'H는 현 AB 위의 점이다. PQ=12 cm.')
    assert clarification is None
    assert problem.type_code == CIRCLE_CHORD
    assert _assess(problem, 'AH=AB', 'AB=6√3')[0][0] is False
    assert _assess(problem, 'AH²=OA²-OH²=27', 'AB=2*AH=6√3')[-1][:2] == (True, True)


def test_tangent_radii_and_diameter_are_grounded_in_marks():
    body = 'PA, PB는 원 O의 접선이고 두 점 A, B는 접점이다. ∠AOB=100°일 때, ∠APB의 크기를 구하여라.'
    problem, clarification = prepare_geometry(body)
    assert clarification is None
    assert problem.type_code == CIRCLE_TANGENTS
    assert _assess(problem, '∠OAP=90°', '∠APB=180°-∠AOB=80°')[-1][:2] == (True, True)
    assert _assess(problem, '∠OAP=100°', '80°')[0][0] is False

    body = '다음 그림에서 ∠x의 크기를 구하여라.'
    problem, clarification = prepare_geometry(body, '원 위 점 순서: A,B,P. AB는 원의 지름이다. ∠PAB=35°. ∠ABP=x.')
    assert clarification is None
    assert problem.type_code == CIRCLE_DIAMETER
    assert _assess(problem, '∠APB=90°', '∠x=180°-∠APB-∠PAB=55°')[-1][:2] == (True, True)


def test_equal_measures_on_different_arcs_do_not_support_same_arc_rule():
    body = '다음 그림에서 ∠x의 크기를 구하여라.'
    notes = '원 위 점 순서: A,B,C,D. ∠ACB=30°. ∠BAC=30°. ∠BDC=x.'
    problem, clarification = prepare_geometry(body, notes)
    assert clarification is None
    assert problem.type_code == CIRCLE_SAME_ARC
    assert _assess(problem, '같은 호의 원주각이므로 ∠BDC=∠ACB=30°')[0][0] is False
    assert _assess(problem, '∠BDC=∠ACB=30°')[-1][:3] == (True, False, 'circle_reasoning_required')
    assert _assess(problem, '같은 호의 원주각이므로 ∠BDC=∠BAC=30°')[-1][:2] == (True, True)
