from datetime import timedelta
from fractions import Fraction

import pytest
from app.tutor import learning_catalog
from app.tutor.bank_type_matcher import question_focus
from app.tutor.number_properties import (
    COMMON_DIVISORS,
    DIVISOR_COUNT,
    LEAST_COMMON_MULTIPLE,
    NUMBER_PROPERTY_TYPES,
    POWER_NOTATION,
    PRIME_FACTORS,
    PRIME_SELECTION,
    SQUARE_COMPLETION,
    matches_number_property_answer,
    read_number_property,
)
from app.tutor.problem_target import prepare_target
from app.tutor.recurring_decimal import RECURRING_NOTATION_TYPE, read_recurring_notation
from test_learning_paths import learner as learner  # noqa: PLC0414
from test_learning_paths import new_tutor, next_activity, read, start, turn


@pytest.mark.parametrize('code,text,wrong,bare,evidence', [
    (PRIME_SELECTION, '다음 수 중 소수를 모두 골라라. 1, 4, 7, 13, 25', '1, 7, 13', '7,13', '7의 약수는 1,7'),
    (PRIME_FACTORS, '84의 소인수를 모두 구하여라.', '2,2,3,7', '2,3,7', '84=2^2×3×7'),
    (DIVISOR_COUNT, '72의 약수의 개수를 구하여라.', '8', '12', '72=2^3×3^2'),
    (COMMON_DIVISORS, '두 수 24, 36의 공약수를 모두 구하여라.', '1,2,3,4,6,24', '1,2,3,4,6,12', '최대공약수=12'),
])
def test_checked_number_reasoning(code, text, wrong, bare, evidence):
    problem = read_number_property(text)
    assert problem.type_code == code
    assert prepare_target(text).problem.key == problem.key
    assert question_focus(text)[0] == code
    assert problem.check_step(wrong, set(), require_reasoning=True)[:2] == (False, False)
    seen = set()
    assert problem.check_step(bare, seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(evidence, seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(bare, seen, require_reasoning=True)[:2] == (True, True)


def test_power_rewriting_keeps_base_counts():
    text = '다음 곱을 거듭제곱으로 나타내어라. 2×2×5×5×5'
    problem = read_number_property(text)
    assert prepare_target(text).learning_type_code == POWER_NOTATION
    assert problem.check_step('4×5^3', set())[:2] == (False, False)
    assert problem.check_step('2^2×5^3', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('2×2×5×5×5=5^3×2^2', set(), require_reasoning=True)[:2] == (True, True)


def test_composite_counts_exclude_one_and_support_zero():
    problem = read_number_property('다음 수 중 합성수의 개수를 구하여라. 1, 2, 3')
    assert problem.check_step('0개', set())[:2] == (True, True)
    assert problem.check_step('1개', set())[:2] == (False, False)


def test_divisor_formula_keeps_each_prime_exponent():
    problem = read_number_property('72의 약수의 개수를 구하여라.')
    seen = set()
    assert problem.check_step('(1+1)×(5+1)=12', seen, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('12', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(3+1)×(2+1)=12', seen, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('text,answer', [
    ('두 자연수 12와 18의 최소공배수를 구하여라.', 36),
    ('다음 두 수의 최소공배수를 구하시오. 8, 15', 120),
    ('9와 27의 최소공배수를 구해줘.', 27),
    ('세 자연수 6, 10, 14의 최소공배수를 구하여라.', 210),
    ('소인수분해를 이용하여 다음 두 수 16과 24의 최소공배수를 구하여라.', 48),
])
def test_basic_least_common_multiple_target(text, answer):
    problem = read_number_property(text)
    assert problem.type_code == LEAST_COMMON_MULTIPLE
    assert prepare_target(text).problem.key == problem.key
    assert question_focus(text)[0] == LEAST_COMMON_MULTIPLE
    assert matches_number_property_answer(problem, str(answer))
    assert not matches_number_property_answer(problem, str(2 * answer))


@pytest.mark.parametrize('text', [
    '두 수 a와 40의 최소공배수가 40일 때 a의 값을 구하여라.',
    '최소공배수가 48인 세 자연수를 구하여라.',
    '두 자연수 6, 10, 14의 최소공배수를 구하여라.',
    '0과 12의 최소공배수를 구하여라.',
])
def test_lcm_reader_does_not_infer_missing_or_unsupported_values(text):
    assert read_number_property(text) is None


def test_lcm_factorization_must_support_each_input_and_the_least_result():
    problem = read_number_property('두 자연수 12와 18의 최소공배수를 구하여라.')
    seen = set()

    def check(step):
        return problem.check_step(step, seen, require_reasoning=True)[:3]

    assert check('12=2×5=2^2×3') == (False, False, 'number_decomposition')
    assert check('12=2×6') == (True, False, 'number_decomposition')
    assert check('18=2×3²') == (True, False, 'number_decomposition')
    assert check('36') == (True, False, 'lcm_reasoning_needed')
    assert check('12=3×4=3×2²') == (True, False, 'number_decomposition')
    assert check('최소공배수=6') == (False, False, 'lcm_not_common')
    assert check('최소공배수=72') == (False, False, 'lcm_not_least')
    assert check('최소공배수=2×3²=36') == (False, False, 'lcm_not_common')
    assert check('최소공배수=2²×3²=36') == (True, True, 'lcm_answer')


def test_lcm_multiple_lists_must_cover_the_values_before_the_first_shared_one():
    problem = read_number_property('두 자연수 12와 18의 최소공배수를 구하여라.')
    seen = set()
    assert problem.check_step('12의 배수는 12,18', seen)[:3] == (False, False, 'lcm_multiples_changed')
    assert problem.check_step('12의 배수는 12,36', seen)[:2] == (True, False)
    assert problem.check_step('18의 배수는 18,36', seen)[:2] == (True, False)
    assert problem.check_step('36', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('12의 배수: 12,24,36,48', seen)[:2] == (True, False)
    assert problem.check_step('36', seen, require_reasoning=True)[:2] == (True, True)


def test_lcm_with_one_and_primes():
    problem = read_number_property('세 수 1, 5, 7의 최소공배수를 구하여라.')
    seen = set()
    for line in ('1=1', '5=5', '7=7'):
        assert problem.check_step(line, seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('35', seen, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('text,basis,answer,factors,odd,nonminimal,checked', [
    ('108에 가장 작은 자연수를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. 곱해야 할 수를 구하여라.',
     108, 3, '2²×3³', '3', '12', '108×3=324=18²'),
    ('448을 자연수로 나누어 어떤 자연수의 제곱이 되도록 할 때, 나눌 수 있는 가장 작은 자연수를 구하여라.',
     448, 7, '2^6×7', '7', '28', '448÷7=64=8²'),
    ('36에 가장 작은 자연수를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. 곱해야 할 수를 구하여라.',
     36, 1, '2²×3²', '없음', '4', '36×1=36=6²'),
])
def test_square_completion_checks_parity_operation_and_minimality(text, basis, answer, factors, odd, nonminimal, checked):
    problem = prepare_target(text).problem
    assert problem.type_code == SQUARE_COMPLETION
    assert question_focus(text)[0] == SQUARE_COMPLETION
    assert problem.answer == answer
    wrong_operation = '나누어야 할 수' if problem.goal == 'multiply' else '곱해야 할 수'
    state = set()
    assert problem.check_step(f'{wrong_operation}={answer}', state)[:3] == (False, False, 'square_operation')
    assert problem.check_step(nonminimal, state)[:3] == (False, False, 'square_not_least')
    assert problem.check_step('0', state)[:3] == (False, False, 'square_not_natural')
    assert problem.check_step(str(answer), state, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(f'{basis}={factors}', state)[:2] == (True, False)
    assert problem.check_step('홀수 지수의 소인수=2', state)[:3] == (False, False, 'square_odd_powers')
    assert problem.check_step(checked, state)[:2] == (True, False)
    assert problem.check_step(str(answer), state, require_reasoning=True)[:2] == (True, False)
    assert problem.is_work(f'홀수 지수의 소인수={odd}')
    assert problem.check_step(f'홀수 지수의 소인수={odd}', state)[:2] == (True, False)
    assert problem.check_step(str(answer), state, require_reasoning=True)[:2] == (True, True)


def test_square_completion_accepts_the_product_of_proven_odd_exponents():
    problem = read_number_property('60에 가장 작은 자연수를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. 곱해야 할 수를 구하여라.')
    state = set()
    assert problem.check_step('60=2^2×3×5', state)[:2] == (True, False)
    assert problem.check_step('3×5=15', state, require_reasoning=True)[:2] == (True, True)


def test_square_completion_checks_the_explicit_answer_variable():
    prompt = '18에 자연수 a를 곱하여 완전제곱수가 되도록 할 때, a의 값 중 가장 작은 수를 구하여라.'
    problem = read_number_property(prompt)
    assert problem is not None and problem.answer_variable == 'a'
    assert problem.check_step('b=2', set())[:3] == (False, False, 'square_wrong_variable')
    seen = set()
    assert problem.check_step('18=2*3^2', seen)[:2] == (True, False)
    assert problem.check_step('지수가 홀수인 소인수=2', seen)[:2] == (True, False)
    assert problem.check_step('z=2', seen, require_reasoning=True)[:3] == (False, False, 'square_wrong_variable')
    assert problem.check_step('a=2', seen, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('2', seen, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('text', [
    '어떤 수에 가장 작은 자연수를 곱하여 완전제곱수가 되도록 하려고 한다. 곱해야 할 수를 구하여라.',
    '72에 곱할 수 있는 자연수 중 두 번째로 작은 자연수를 구하여라. 곱해서 제곱수가 되어야 한다.',
    '60에 가장 작은 자연수를 곱하거나 나누어 어떤 자연수의 제곱이 되게 하려고 한다. 곱해야 할 수를 구하여라.',
])
def test_square_completion_requires_one_explicit_operation_and_minimum(text):
    assert read_number_property(text) is None


def test_recurring_notation_shows_shortest_period_and_preserves_leading_zero():
    text = '다음 수를 순환소수로 나타내어라. 1.30707…'
    problem = read_recurring_notation(text)
    assert prepare_target(text).learning_type_code == RECURRING_NOTATION_TYPE
    assert question_focus(text)[0] == RECURRING_NOTATION_TYPE
    assert problem.answer == Fraction(647, 495)
    seen = set()
    assert problem.check_step('순환마디=7', seen, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('1.3(07)', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('순환마디=07', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('1.3(0707)', seen, require_reasoning=True)[2] == 'recurring_shortest_period'
    assert problem.check_step(r'1.3\dot{0}\dot{7}', seen, require_reasoning=True)[:2] == (True, True)


def _notation_work(problem):
    whole, prefix, repeat = problem.parts
    return f'{whole}.{prefix}{repeat * 2}…={whole}.{prefix}({repeat})'


def test_recurring_notation_unseen_cycle_reaches_independent_and_review(learner):
    _, _, client, _, clock = learner
    text = '다음 분수를 순환소수로 나타내어라. 23/45'
    source = new_tutor(client, text)
    wrong, _ = turn(client, source['id'], '0.5(2)')
    assert not wrong['state']['solved']
    solved, _ = turn(client, source['id'], _notation_work(read_recurring_notation(text)))
    assert solved['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == RECURRING_NOTATION_TYPE
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        session_id = path['active_session_id']
        target = client.get(f'/tutor-sessions/{session_id}').json()['target_text']
        problem = read_recurring_notation(target)
        if phase == 'independent':
            whole, prefix, period = problem.parts
            absent, _ = turn(client, session_id, f'{whole}.{prefix}({period})')
            assert not absent['state']['independent_verified']
        result, _ = turn(client, session_id, _notation_work(problem))
        assert result['state']['solved']
        path = read(client, path)
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


def test_each_new_number_type_has_five_distinct_checked_originals():
    items, error = learning_catalog.load_catalog()
    assert not error
    for code in NUMBER_PROPERTY_TYPES.keys() | {RECURRING_NOTATION_TYPE}:
        selected = [item for item in items if item['type_code'] == code]
        assert len(selected) == 5
        assert len({item['source_id'] for item in selected}) == 5
        assert len({learning_catalog.problem_key(item['target_text']) for item in selected}) == 5
