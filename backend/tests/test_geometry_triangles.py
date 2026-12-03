from collections import Counter
from fractions import Fraction

import pytest

from app.tutor.geometry_triangles import (
    CONGRUENT_PARTS, CONGRUENCE_CONDITION, SIMILAR_CORRESPONDENCE,
    SIMILAR_PARTS, SIMILARITY_CONDITION, TRIANGLE_TYPES, prepare_triangles,
)
from app.tutor.learning_catalog import load_catalog


def test_unseen_congruent_triangle_requires_the_included_angle():
    target = 'AC=CD, BC=CE일 때 △ABC와 △DEC가 합동인 이유를 구하세요.'
    assert prepare_triangles(target)[0] is None
    problem, missing = prepare_triangles(target, 'A-C-D는 일직선, B-C-E는 일직선.')
    assert missing is None
    assert problem.type_code == CONGRUENCE_CONDITION
    assert problem.check_step('SSS 합동', set())[2] == 'geometry_triangle_condition'
    assert problem.check_step('△ABC≡△EDC', set())[2] == 'geometry_triangle_order'
    assert problem.check_step('SAS 합동', set(), require_reasoning=True)[2].endswith('_reasoning_required')
    resolved = set()
    assert problem.check_step('AC=CD, BC=CE, ∠ACB=∠DCE', resolved)[:2] == (True, False)
    assert problem.check_step('SAS 합동', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('given', 'reason'), (
    ('AB=5, BC=4, AC=3, DE=5, EF=4, DF=3', 'SSS'),
    ('AB=5, BC=4, DE=5, EF=4, ∠B=50°, ∠E=50°', 'SAS'),
    ('∠A=41°, ∠B=60°, ∠D=41°, ∠E=60°, AB=7, DE=7', 'ASA'),
))
def test_supported_congruence_certificates(given, reason):
    text = f'두 삼각형 △ABC와 △DEF의 합동 조건을 말하여라. {given}.'
    problem, missing = prepare_triangles(text)
    assert missing is None and problem.type_code == CONGRUENCE_CONDITION
    assert problem.check_step(f'{reason} 합동', set())[:2] == (True, True)


def test_correct_criterion_with_a_wrong_included_angle_is_rejected():
    target = ('△ABC와 △DEF의 합동 조건을 구하여라. '
              'AB=6, BC=4, DE=6, EF=4, ∠B=55°, ∠E=55°, ∠A=40°, ∠D=40°.')
    problem, missing = prepare_triangles(target)
    assert missing is None
    first_error = problem.check_step('AB=DE, BC=EF, ∠A=∠D이므로 SAS 합동', set())
    assert first_error[:3] == (False, False, 'geometry_triangle_condition')
    wrong_fact = problem.check_step('AB=EF, △ABC≡△DEF, SAS 합동', set())
    assert wrong_fact[:3] == (False, False, 'geometry_triangle_evidence')
    assert problem.check_step('AB=DE, BC=EF, ∠B=∠E이므로 SAS 합동', set(), require_reasoning=True)[:2] == (True, True)
    resolved = set()
    assert problem.check_step('AB=DE, BC=EF, AB=EF', resolved, require_reasoning=True)[:2] == (False, False)
    assert resolved == set()


@pytest.mark.parametrize(('target', 'evidence', 'wrong', 'right'), (
    (
        '△ABC와 △DEF의 합동 조건을 구하여라. AB=6, BC=4, DE=6, EF=4, ∠B=55°, ∠E=55°.',
        ('AB=DE', 'BC=EF', '∠B=∠E'),
        '△ABC≡△DEF, △ABC≡△DFE, SAS 합동',
        '△ABC≡△DEF, △BCA≡△EFD, SAS 합동',
    ),
    (
        '△ABC와 △DEF의 닮음 조건과 닮음비를 구하여라. AB=3, BC=4, AC=5, DE=6, EF=8, DF=10.',
        ('AB/DE=BC/EF=AC/DF',),
        '△ABC∼△DEF, △ABC∼△DFE, SSS 닮음, 1:2',
        '△ABC∼△DEF, △BCA∼△EFD, SSS 닮음, 1:2',
    ),
))
def test_all_relations_in_a_proof_line_must_preserve_correspondence(target, evidence, wrong, right):
    problem, missing = prepare_triangles(target)
    assert missing is None
    resolved = set()
    for part in evidence:
        assert problem.check_step(part, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(wrong, set(resolved), require_reasoning=True)[:3] == (
        False, False, 'geometry_triangle_order')
    assert problem.check_step(right, resolved, require_reasoning=True)[:2] == (True, True)


def test_attaching_ssa_to_a_correct_congruence_relation_still_marks_an_error():
    problem, missing = prepare_triangles(
        '△ABC와 △DEF의 합동 조건을 구하여라. AB=6, BC=4, DE=6, EF=4, ∠B=55°, ∠E=55°.')
    assert missing is None
    assert problem.check_step('△ABC≡△DEF (SSA 합동)', set())[:3] == (
        False, False, 'geometry_triangle_condition')


def test_degenerate_sides_are_held_for_confirmation_before_similarity_check():
    problem, clarification = prepare_triangles(
        '△ABC와 △DEF의 닮음 조건을 구하여라. AB=1, BC=2, AC=3, DE=2, EF=4, DF=6.')
    assert problem is None and '각도·길이 표시' in clarification


@pytest.mark.parametrize(('given', 'reason'), (
    ('AB=3, BC=4, AC=5, DE=6, EF=8, DF=10', 'SSS'),
    ('AB=3, BC=4, DE=6, EF=8, ∠B=37°, ∠E=37°', 'SAS'),
    ('∠A=31°, ∠B=74°, ∠D=31°, ∠E=74°', 'AA'),
))
def test_supported_similarity_certificates(given, reason):
    text = f'△ABC와 △DEF의 닮음 조건을 구하여라. {given}.'
    problem, missing = prepare_triangles(text)
    assert missing is None and problem.type_code == SIMILARITY_CONDITION
    assert problem.check_step(f'{reason} 닮음', set())[:2] == (True, True)


def test_ordered_quadrilateral_correspondence_and_wrong_first_fact():
    problem, missing = prepare_triangles(
        r'$\square ABCD\sim\square EHGF$일 때, AD에 대응하는 변과 ∠C에 대응하는 각을 구하여라.')
    assert missing is None and problem.type_code == SIMILAR_CORRESPONDENCE
    assert problem.check_step('△ABCD∼△EFGH', set())[2] == 'geometry_triangle_order'
    assert problem.check_step('EH, ∠G', set())[:2] == (False, False)
    resolved = set()
    assert problem.check_step('AD에 대응변은 EF', resolved)[:2] == (True, False)
    assert problem.check_step('∠C의 대응각은 ∠G', resolved, require_reasoning=True)[:2] == (True, True)


def test_verified_congruent_value_does_not_accept_wrong_work_even_with_correct_answer():
    problem, missing = prepare_triangles('△ABC≡△EDF이다. AB=4cm, BC=6cm, AC=5cm. EF의 길이를 구하여라.')
    assert missing is None and problem.type_code == CONGRUENT_PARTS
    assert problem.expected == (Fraction(5),)
    assert problem.check_step('EF=5cm', set(), require_reasoning=True)[2].endswith('_reasoning_required')
    for irrelevant in ('EF=FE', 'EF=EF+0', 'AB=DE'):
        resolved = set()
        assert problem.check_step(irrelevant, resolved, require_reasoning=True)[:2] == (True, False)
        assert problem.check_step('EF=5cm', resolved, require_reasoning=True)[2].endswith('_reasoning_required')
    wrong = problem.check_step('EF=AB, EF=5cm', set(), require_reasoning=True)
    assert wrong[:3] == (False, False, 'geometry_triangle_evidence')
    assert problem.check_step('EF=AC=5cm', set(), require_reasoning=True)[:2] == (True, True)


def test_exact_length_ratio_and_conflicting_photo_observations():
    target = '△ABC∼△DEF이고 AB=6cm, DE=4cm, BC=9cm이다. EF의 길이를 구하여라.'
    problem, missing = prepare_triangles(target)
    assert missing is None and problem.type_code == SIMILAR_PARTS and problem.expected == (Fraction(6),)
    assert problem.check_step('EF=4*BC/AB=6cm', set(), require_reasoning=True)[:2] == (True, True)
    missing, clarification = prepare_triangles(target, 'DE=5cm이다.')
    assert missing is None and '서로 맞는지' in clarification


def test_triangles_each_have_five_originals_with_geometry_assets():
    items, error = load_catalog()
    assert not error
    counts = Counter({code: len({item['source_id'] for item in items if item['type_code'] == code})
                      for code in TRIANGLE_TYPES})
    assert counts == {code: 5 for code in TRIANGLE_TYPES}
    assert all(item['geometry_image']['question_id'] == item['source_question_id']
               for item in items if item['type_code'] in TRIANGLE_TYPES)
