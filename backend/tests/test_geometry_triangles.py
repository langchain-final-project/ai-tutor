from collections import Counter
from fractions import Fraction

import pytest

from app.tutor.geometry_triangles import (
    CONGRUENT_PARTS, CONGRUENCE_CONDITION, SIMILAR_CORRESPONDENCE,
    SIMILAR_COMMON_ANGLE, SIMILAR_PARALLEL, SIMILAR_PARTS, SIMILARITY_CONDITION, TRIANGLE_TYPES,
    prepare_triangles,
)
from app.tutor.learning_catalog import load_catalog
from app.tutor.problem_target import prepare_session_target
from app.tutor.session_service import run_turn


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


@pytest.mark.parametrize(('mode', 'reason'), (
    ('practice', 'submitted_work_not_verified'),
    ('independent', 'assessment_not_verified'),
    ('review', 'assessment_not_verified'),
))
def test_confirmed_fold_area_is_outside_triangle_verification(mode, reason):
    body = ('그림의 직사각형 ABCD에서 M은 CD의 중점이다. BM을 접는 선으로 하여 C가 E에 오도록 접었다. '
            'E에서 AD에 내린 수선의 발이 F일 때 △DEF의 넓이를 구하여라.')
    facts = 'BC=4, CD=6, BM=5, DM=MC, EF⊥AD.'
    session = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True,
               'visual_context': {'kind': '그림', 'confirmed_conditions': facts}, 'attempt_mode': mode}
    prepared = prepare_session_target(session)
    assert prepared.problem is None and prepared.clarification is None

    result = run_turn(session, {}, [], {
        'intent': 'submit', 'student_text': '',
        'steps': [{'id': 's1', 'text': '넓이=1944/625', 'state': 'active'}],
    }, model_client=object())
    response = result['response']
    assert response['action'] == 'undetermined'
    assert response['reason'] == reason
    assert response['verification']['reason_code'] == 'unsupported_scope'
    assert not result['state']['independent_verified']


def test_folded_congruent_triangles_can_still_use_the_given_correspondence():
    body = ('△ABC를 접어 점 C가 점 D에 오도록 했다. M은 AB의 중점이다. '
            '△ABC≡△ABD이고 AB=3, BC=4, AC=5일 때 BD의 길이를 구하여라.')
    problem, clarification = prepare_triangles(body)
    assert clarification is None and problem.type_code == CONGRUENT_PARTS
    assert problem.expected == (Fraction(4),)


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


def test_common_angle_photo_needs_the_confirmed_second_equal_angle():
    body = '다음 그림에서 △ABC와 △ADE가 보인다. AE의 길이를 구하여라.'
    placement = '점 D는 선분 AB 위에, 점 E는 선분 AC 위에 있다. AB=18cm, AC=20cm, AD=5cm.'
    problem, clarification = prepare_triangles(body, placement)
    assert problem is None and '공통각' in clarification
    problem, clarification = prepare_triangles(body, placement + ' ∠ADE=∠ACB.')
    assert clarification is None and problem.type_code == SIMILAR_COMMON_ANGLE
    assert problem.check_step('△ABC∼△ADE', set())[2] == 'geometry_triangle_order'
    assert problem.check_step('AE=9/2cm', set(), require_reasoning=True)[2].endswith('_reasoning_required')
    assert problem.check_step('EA=BA*DA/CA=9/2cm', set(), require_reasoning=True)[:2] == (True, True)


def test_similarity_relation_and_length_both_need_to_be_answered():
    body = ('△ABC와 △ADE의 닮음 관계를 기호로 나타내고 x의 값을 구하여라. '
            'D는 변 AB 위에, E는 변 AC 위에 있다. ∠ADE=∠ACB, AB=18, AC=20, AD=5, AE=x.')
    problem, clarification = prepare_triangles(body)
    assert clarification is None and problem.type_code == SIMILAR_COMMON_ANGLE
    resolved = set()
    assert problem.check_step('△ABC∼△AED', resolved)[:2] == (True, False)
    assert problem.check_step('AB/AE=AC/AD, x=9/2', resolved, require_reasoning=True)[:2] == (True, True)


def test_parallel_photo_needs_a_confirmed_parallel_mark_and_target_side():
    body = '다음 그림의 △ABC에서 x의 값을 구하여라.'
    placement = '점 D는 변 AB 위에, 점 E는 변 AC 위에 있다. AD=6cm, AB=15cm, AC=25cm.'
    session = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True}
    session['visual_context'] = {'confirmed_conditions': placement + ' AE=x. ', 'candidate_text': 'DE∥BC'}
    assert prepare_session_target(session).problem is None
    session['visual_context']['confirmed_conditions'] = placement + ' DE∥BC.'
    assert 'x가 표시된 선분' in prepare_session_target(session).clarification
    session['visual_context']['confirmed_conditions'] = placement + ' DE∥BC. AE=x.'
    result = prepare_session_target(session)
    assert result.learning_type_code == SIMILAR_PARALLEL
    resolved = set()
    assert result.problem.check_step('AD:AB=x:AC', resolved, require_reasoning=True)[:2] == (True, False)
    assert result.problem.check_step('x=10cm', resolved, require_reasoning=True)[:2] == (True, True)


def test_parallel_similarity_rejects_crossed_ratios_even_when_lengths_match():
    body = ('△ABC에서 점 D는 변 AB 위에, 점 E는 변 AC 위에 있다. '
            'AB=12cm, AC=12cm, AD=6cm, DE∥BC이다. AE의 길이를 구하여라.')
    problem, clarification = prepare_triangles(body)
    assert clarification is None and problem.type_code == SIMILAR_PARALLEL
    resolved = set()
    assert problem.check_step('AD/AC=AE/AB, AE=6cm', resolved)[:3] == (
        False, False, 'geometry_triangle_evidence')
    assert resolved == set()
    assert problem.check_step('AD/AB=AE/AC, AE=6cm', resolved, require_reasoning=True)[:2] == (True, True)
    invalid, clarification = prepare_triangles(body, 'AE=7cm.')
    assert invalid is None and '서로 맞는지' in clarification
