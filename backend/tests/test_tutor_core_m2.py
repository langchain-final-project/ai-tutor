from fractions import Fraction

import pytest
from app.tutor import learning_catalog
from app.tutor.core_m2 import CORE_M2_TYPES, INEQUALITY_PROPERTY, read_core_m2


def test_finite_decimal_classification_checks_the_reduced_denominator():
    problem = read_core_m2(r'다음 분수 $\frac{45}{60}$이 유한소수인지 순환소수인지 판별하여라.')
    assert problem.type_code == '8101001' and problem.values == (Fraction(3, 4),)
    assert problem.check_step('무한소수', set())[:2] == (False, False)
    resolved = set()
    assert problem.check_step('유한소수', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('기약분수의 분모=60=2²×3×5', resolved)[2] == 'decimal_denominator_changed'
    assert problem.check_step('분모=2²', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('유한소수', resolved, require_reasoning=True)[:2] == (True, True)


def test_repeating_decimal_requires_an_exact_expansion_or_a_denominator_proof():
    problem = read_core_m2('분수 -5/6을 소수로 나타내고 유한소수인지 무한소수인지 구별하여라.')
    resolved = set()
    assert problem.check_step('-5/6=-0.83', resolved)[:2] == (False, False)
    assert problem.check_step('-0.8(3) (순환소수)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('-5/6=-0.83333… (유한소수)', resolved)[:2] == (False, False)
    assert problem.check_step('-5/6=-0.83333…', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('순환소수', resolved, require_reasoning=True)[:2] == (True, True)


def test_a_requested_decimal_expansion_cannot_be_replaced_with_just_its_kind():
    problem = read_core_m2('다음 분수를 소수로 나타내고 유한소수와 무한소수로 구분하여라. 3/20')
    resolved = set()
    assert problem.check_step('유한소수', resolved)[:3] == (True, False, 'decimal_expansion_needed')
    assert problem.check_step('분모=20=2²×5', resolved)[:2] == (True, False)
    assert problem.check_step('유한소수', resolved, require_reasoning=True)[:3] == (
        True, False, 'decimal_expansion_needed',
    )
    assert problem.check_step('0.15 (유한소수)', resolved, require_reasoning=True)[:2] == (True, True)
    assert '0.15' in problem.answer_help()


def test_selecting_nonterminating_fractions_needs_each_candidate_checked():
    problem = read_core_m2('다음 분수 중 무한소수를 모두 골라라. 3/12, -3/7, 8/12')
    assert problem.check_step('3/12,-3/7', set())[:2] == (False, False)
    resolved = set()
    assert problem.check_step('-3/7의 기약분수의 분모=7', resolved)[:2] == (True, False)
    assert problem.check_step('8/12의 분모=3', resolved)[:2] == (True, False)
    assert problem.check_step('-3/7,8/12', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('3/12=0.25', resolved)[:2] == (True, False)
    assert problem.check_step('8/12,-3/7', resolved, require_reasoning=True)[:2] == (True, True)


def test_inequality_model_checks_amounts_and_the_inclusive_limit():
    problem = read_core_m2('다음 문장을 부등식으로 나타내어라. 무게가 1.5kg인 상자에 무게가 xkg인 물건 4개를 넣으면 전체 무게는 13kg 이하이다.')
    assert problem.type_code == '8103002'
    resolved = set()
    assert problem.check_step('좌변=4x', resolved)[2] == 'inequality_model_quantity'
    assert problem.check_step('전체 무게=4x+1.5', resolved)[:2] == (True, False)
    assert problem.check_step('4x+1.5<13', resolved)[2] == 'inequality_model_inclusion'
    assert problem.check_step('4x+1.5>=13', resolved)[2] == 'inequality_model_direction'
    assert problem.check_step('13≥4x+1.5', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('x≤23/8', resolved)[:2] == (False, False)


def test_inequality_model_checks_each_side_with_a_variable():
    problem = read_core_m2('x의 3배는 x에 7을 더한 것의 두 배보다 작거나 같다를 부등식으로 나타내어라.')
    resolved = set()
    assert problem.check_step('3x≤2(x+7)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('좌변=3x', resolved)[:2] == (True, False)
    assert problem.check_step('3x≤2(x+7)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('우변=2x+14', resolved)[:2] == (True, False)
    assert problem.check_step(r'2(x+7)\geq3x', resolved, require_reasoning=True)[:2] == (True, True)


def test_negative_inequality_explanation_checks_real_numbers_and_the_given_operation():
    problem = read_core_m2('a<b일 때, -4a>-4b가 되는 이유를 수를 예로 들어 설명하여라.')
    assert problem.type_code == '8103005'
    resolved = set()
    assert problem.check_step('-4a>-4b', resolved, require_reasoning=True)[2] == 'inequality_property_example_needed'
    assert problem.check_step('양변에 음수를 곱하면 부등호 방향이 바뀐다', resolved)[:2] == (True, False)
    for wrong in ('예: 1<3 → -4<-12', '예: 1<3 → -2>-6', '예: 3<1 → -12>-4'):
        assert problem.check_step(wrong, resolved)[2] == 'inequality_property_example'
    assert problem.check_step('예: 1<3 → -4×1>-4×3', resolved, require_reasoning=True)[:2] == (True, True)
    assert read_core_m2('a<b일 때, -4a<-4b가 되는 이유를 수를 예로 들어 설명하여라.') is None


@pytest.mark.parametrize(('source', 'proof', 'correct', 'wrong'), [
    ('a<b일 때 부등호를 써라. 4-3(a+1) □ 4-3(b+1)', '양변에 -3을 곱하면 부등호 방향이 바뀐다', '>', '<'),
    ('a≤b일 때 부등호를 써라. a/(-2) □ b/(-2)', '양변을 -2로 나누면 방향이 바뀐다', '≥', '>'),
    ('a>b일 때 부등호를 써라. a+5 □ b+5', '양변에 5를 더하면 방향이 그대로다', '>', '<'),
])
def test_inequality_properties_keep_direction_and_boundary_inclusion(source, proof, correct, wrong):
    problem = read_core_m2(source)
    assert problem.type_code == '8103005'
    resolved = set()
    assert problem.check_step(wrong, resolved)[2] == 'inequality_property_direction'
    assert problem.check_step(correct, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(proof, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(correct, resolved, require_reasoning=True)[:2] == (True, True)


def test_an_unapplied_operation_does_not_supply_the_reason():
    problem = read_core_m2('a<b일 때 부등호를 써라. 5-2(a+1) □ 5-2(b+1)')
    resolved = set()
    assert problem.check_step('양변에 -3을 곱하면 방향이 바뀐다', resolved)[:2] == (False, False)
    assert problem.check_step('양변을 -2로 나누면 방향이 바뀐다', resolved)[:2] == (False, False)
    assert problem.check_step('양변에 -2를 곱하면 방향이 바뀌지 않는다', resolved)[:2] == (False, False)
    assert problem.check_step('>', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('양변에 음수를 곱하면 방향이 반대가 된다', resolved)[:2] == (True, False)
    assert problem.check_step('5-2(b+1)<5-2(a+1)', resolved, require_reasoning=True)[:2] == (True, True)


def test_three_core_m2_types_have_distinct_verified_catalog_sources():
    items, error = learning_catalog.load_catalog()
    assert not error
    import json
    from pathlib import Path
    new_rows=json.loads((Path(learning_catalog.__file__).with_name('learning_authored_m2_inequalities.json')).read_text(encoding='utf-8'))
    new_ids={row['id'] for row in new_rows}
    for code in CORE_M2_TYPES:
        chosen = [item for item in items if item['type_code'] == code]
        authored = [item for item in chosen if item.get('source_kind') == 'authored']
        legacy_authored=[item for item in authored if item['source_question_id'] not in new_ids]
        assert len(legacy_authored) == (2 if code == INEQUALITY_PROPERTY else 0)
        assert len(authored)-len(legacy_authored)==sum(row['type_code']==code for row in new_rows)
        assert len(chosen) == len({item['source_question_id'] for item in chosen}) == 5 + len(authored)
        assert len({learning_catalog.problem_key(item['target_text']) for item in chosen}) == len(chosen)
        assert all(read_core_m2(item['target_text']).needs_example for item in legacy_authored)
