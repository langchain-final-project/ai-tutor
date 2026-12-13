"""같은 연산의 기호가 달라도 모든 등식과 원문 확인 상태를 유지한다."""

import pytest

from app.tutor.step_verifier import (
    ASSESSMENT_REASONING_REQUIRED, EXPRESSION_PROFILE, INEQUALITY_PROFILE,
    INTEGER_PROFILE, RATIONAL_PROFILE, SUBSTITUTION_PROFILE,
    normalize_math_operators, normalize_math_text, split_linear_work, verify,
)
from test_step_verifier import problem, work


@pytest.mark.parametrize('profile, source, lines', [
    (INTEGER_PROFILE, '2+3', (r'정답은 \(２＋３＝５\)입니다.',)),
    (RATIONAL_PROFILE, '-4+1/2', (r'$-4+\frac{1}{2}=-\frac{7}{2}$',)),
    (RATIONAL_PROFILE, r'3\times4', (r'3\cdot4=12',)),
    (RATIONAL_PROFILE, '1/2+1/4', (r'\[\dfrac12+\tfrac14=\frac34\]',)),
    (EXPRESSION_PROFILE, '2(x+1)', ('２·（ｘ＋１）＝２⋅ｘ＋２',)),
    (EXPRESSION_PROFILE, 'x/2+x/2', (r'\frac12 x+\frac12 x=x',)),
    (SUBSTITUTION_PROFILE, 'x=3일 때, 2x+1의 값을 구하여라.', ('2⋅3+1=7',)),
    (INEQUALITY_PROFILE, '2x+1>=7', (r'２⋅ｘ\geq６', 'ｘ≥３')),
    ('linear-equation-v1', '2x+1=7', (r'x=6\div2=3',)),
])
def test_same_exact_verification_for_confirmed_notation(profile, source, lines):
    result = verify(problem(source, profile=profile), work(*lines), require_reasoning=True)
    assert (result['judgement'], result['completion']) == ('correct', 'complete')
    assert [step['text'] for step in result['steps']] == list(lines)


@pytest.mark.parametrize('symbol', ['·', '⋅', '∙', '∗', '＊', r'\ast', r'\times', r'\cdot'])
def test_multiplication_matches_only_the_actual_product(symbol):
    original = problem('2*4', profile=RATIONAL_PROFILE)
    assert verify(original, work(f'2{symbol}4=8'))['judgement'] == 'correct'
    assert verify(original, work(f'2{symbol}4=9=8'))['first_error_step_id'] == 's1'


@pytest.mark.parametrize('symbol', ['∕', '⁄', '／', '÷', r'\div'])
def test_division_uses_exact_rationals_and_still_rejects_zero(symbol):
    original = problem('5/2', profile=RATIONAL_PROFILE)
    assert verify(original, work(f'5{symbol}2=2.5'))['judgement'] == 'correct'
    result = verify(original, work(f'5{symbol}0=2.5'))
    assert result['steps'][0]['reason_code'] == 'division_by_zero'
    assert result['first_error_step_id'] == 's1'


@pytest.mark.parametrize('line', [
    r'2\frac{1}{2}', r'２\frac{3}{-2}', r'2.\frac{3}{2}', r'2\frac{1+2}{2}',
    r'2\,1/2', r'$1$2', r'\(1\)\(2\)', r'1\quad2', '1 2', '3==3', '3=',
    '답은 3 또는 4', r'3\cdots1', r'3\timesx', '3일 것 같다', '3²', '３±０',
])
def test_ambiguous_or_unsupported_calculations_are_not_guessed(line):
    result = verify(problem('1+2', profile=RATIONAL_PROFILE), work(line))
    assert (result['judgement'], result['action']) == ('undetermined', 'ask_confirmation')


def test_reformatted_answer_alone_does_not_show_reasoning():
    result = verify(problem('-4+1/2', profile=RATIONAL_PROFILE),
                    work(r'답은 \(-\frac{7}{2}\)입니다.'), require_reasoning=True)
    assert result['reason_code'] == ASSESSMENT_REASONING_REQUIRED
    assert result['completion'] == 'incomplete'


def test_wrong_expression_in_chain_and_unconfirmed_work_are_preserved():
    source = problem('x/2+x/2', profile=EXPRESSION_PROFILE)
    wrong = verify(source, work(r'\frac12 x+\frac13 x=x', 'ｘ'))
    assert wrong['first_error_step_id'] == 's1'
    uncertain = work(r'\frac12 x+\frac12 x=x')
    uncertain['steps'][0]['confirmed'] = False
    result = verify(source, uncertain)
    assert result['steps'][0]['reason_code'] == 'step_unconfirmed'
    assert result['judgement'] == 'undetermined'


def test_normalization_preserves_geometry_labels_and_division_sign_when_requested():
    assert normalize_math_text('점 A·B·C와 예각·둔각') == '점 A·B·C와 예각·둔각'
    assert normalize_math_operators(r'６\div３', preserve_division=True) == '6÷3'
    assert normalize_math_text(r'경우를 세어 보세요. \(\frac25\)') == '경우를 세어 보세요. (2/5)'


@pytest.mark.parametrize('line', [r'1. \(\frac{2}{5}\)', r'2. $\frac25$'])
def test_list_marker_in_prose_is_not_part_of_a_mixed_number(line):
    assert normalize_math_text(line).endswith('. (2/5)')
    # 수식 한 줄을 읽을 때는 숫자를 목록 번호라고 가정해 지우거나 곱하지 않는다.
    result = verify(problem('1/5+1/5', profile=RATIONAL_PROFILE), work(line))
    assert result['judgement'] == 'undetermined'


@pytest.mark.parametrize('line', [r'x=2\frac32', r'x=2.\frac32', r'x=2. \frac32',
                                  r'x=2.0\frac32', r'ｘ＝２．\frac{3}{2}'])
def test_ambiguous_mixed_fraction_cannot_turn_into_a_correct_product(line):
    source = problem('2x=6')
    result = verify(source, work(line))
    assert result['steps'][0]['reason_code'] == 'ambiguous_notation'
    assert result['judgement'] == 'undetermined'
    assert verify(source, work(r'x=2.0\cdot\frac32'))['judgement'] == 'correct'


@pytest.mark.parametrize('answer', ['답: 3', '정답은 3입니다.', '정답：３', r'답은 \(\frac{6}{2}\)이에요.'])
def test_explicit_number_answers_need_the_problem_variable_and_independent_reasoning(answer):
    original = problem('2y+1=7', variable='y')
    assert split_linear_work(answer, variable='y')[0].startswith('y=')
    assert '=' not in split_linear_work(answer)[0]
    direct = verify(original, work(answer))
    assert (direct['judgement'], direct['completion']) == ('correct', 'complete')
    alone = verify(original, work(answer), require_reasoning=True)
    assert alone['reason_code'] == ASSESSMENT_REASONING_REQUIRED
    full = verify(original, work('1단계: 양변에서 1을 빼면 2y=6', answer), require_reasoning=True)
    assert (full['judgement'], full['completion']) == ('correct', 'complete')
    wrong = verify(original, work('풀이：2y=8', answer))
    assert wrong['first_error_step_id'] == 's1'


def test_fraction_as_answer_is_not_a_record_of_dividing_both_sides():
    source = problem('2x=3')
    result = verify(source, work('답: 3/2'), require_reasoning=True)
    assert result['reason_code'] == ASSESSMENT_REASONING_REQUIRED
    assert verify(source, work('정답은 3/4입니다.'))['first_error_step_id'] == 's1'
    assert verify(problem('2x=-3'), work(r'정답: $-\frac{3}{2}$'))['completion'] == 'complete'


@pytest.mark.parametrize('line', ['3', '∴ 3', '따라서 3', '풀이: 3', '1단계: 3', '답: 1+2',
                                  '답: 1 2', '답: 3 또는 4', '답: 3=3=4', '내 생각: x=3'])
def test_unsupported_labels_or_arbitrary_work_are_never_treated_as_a_scalar_answer(line):
    result = verify(problem('2x+1=7'), work(line))
    assert result['judgement'] != 'correct'


def test_step_labels_preserve_numbers_and_each_claim():
    source = problem('2+3', profile=INTEGER_PROFILE)
    assert verify(source, work('1단계: 2+3=5'))['completion'] == 'complete'
    assert verify(source, work('풀이: 2+3=4=5'))['first_error_step_id'] == 's1'
    assert verify(source, work('1. 2+3=5'))['judgement'] != 'correct'
