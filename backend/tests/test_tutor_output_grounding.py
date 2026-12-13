"""Check generated mathematical claims against the evidence used for display."""

from unittest.mock import Mock

import pytest

from app.tutor.session_service import _evidence, _guard_output, run_turn


LINEAR = '2(x+2)=3(x-1)'
DECIMALS = '0.15(5x+2)=0.4x+1.8'
PROBABILITY = ('서로 다른 빨간 카드 3장과 파란 카드 2장 중 동시에 두 장을 뽑는다. '
               '같은 색의 카드를 뽑을 확률을 구하여라.')
COUNT = '빨간 카드 3장과 파란 카드 2장 중 두 장을 뽑을 때 같은 색의 카드가 나올 경우의 수를 구하여라.'
AREA = ('가로 16 cm, 세로 9 cm인 직사각형의 모서리에서 가로 5 cm, 세로 4 cm인 직사각형을 잘라냈다. '
        '남은 부분의 넓이를 구하여라.')


def guard(target, message, action='first_hint'):
    problem = {'target_text': target, 'subject': 'mathematics', 'target_confirmed': True}
    request = {'intent': 'answer' if action == 'answer' else 'hint'}
    observation = _evidence({'problem': problem, 'request': request, 'state': {}})['observation']
    return _guard_output({'message': message, 'action': action, 'source': 'model'}, observation, target_text=target)


@pytest.mark.parametrize('message', [
    '십칠 분의 십육을 대입해 볼까요?',
    '먼저 열일곱 분의 열여섯을 넣어 보세요.',
    '17분의 16을 먼저 대입해 볼까요?',
    '십칠 분의 십육을 원래 식에 넣어 볼까요?',
    '미지수의 값은 17분의 16이에요.',
    '엑스는 십칠분의 십육이에요.',
    'x를 16/17로 놓으면 어떨까요?',
    '분자가 16이고 분모가 17인 수를 넣어 보세요.',
    '미지수에 16을 17로 나눈 값을 넣어 보세요.',
    'x-16/17=0이 되도록 정리해 보세요.',
    '0=16/17-x가 되도록 정리해 보세요.',
])
def test_first_hint_does_not_reveal_spoken_solution(message):
    result = guard('x+(x+x/2)/2=6x-4', message)
    assert result['output_guard'] == 'terminal_answer_removed'
    assert result['message'] != message


def test_intermediate_number_can_still_be_used_as_an_operation():
    message = '양변에서 3을 빼면 어떻게 될까요?'
    assert guard('2x+3=9', message)['message'] == message


def test_solution_guard_preserves_intermediate_equation_and_original_zero_form():
    intermediate = '문자항을 모으면 17x=16이 돼요. 양변에 어떤 계산을 해야 할까요?'
    assert guard('x+(x+x/2)/2=6x-4', intermediate)['message'] == intermediate
    original = '주어진 x-3=0에서 양변에 같은 수를 더해 볼까요?'
    assert guard('x-3=0', original)['message'] == original


@pytest.mark.parametrize(('check', 'correct'), [
    ('검산하면 좌변은 18이고 우변은 100입니다.', False),
    ('검산하면 좌변과 우변은 각각 18과 100입니다.', False),
    ('검산: \n좌변=2*(7+2)=19, 우변=3*(7-1)=18', False),
    ('검산하면 왼쪽 값은 18이며 오른쪽 값은 100이므로 일치해요.', False),
    ('검산하면 좌변은 18이고 우변도 100이에요.', False),
    ('검산하면 좌변은 18이고 우변은 18입니다.', True),
    ('검산하면 좌변과 우변은 각각 18과 18입니다.', True),
    ('검산: \n좌변=2*(7+2)=18, 우변=3*(7-1)=18', True),
    (r'검산: \(\text{좌변}=2(7+2)=18\), \(\text{우변}=3(7-1)=18\)', True),
    ('모든 항을 왼쪽으로 모으면 우변은 0이에요. 검산하면 양변은 모두 18입니다.', True),
])
def test_substitution_checks_each_claimed_side(check, correct):
    message = f'정답은 x=7입니다. {check}'
    result = guard(LINEAR, message, 'answer')
    if correct:
        assert result['message'] == message
        assert result['output_verification']['status'] == 'checked'
    else:
        assert result['output_guard'] == 'generated_answer_replaced'
        assert '양변은 모두 18' in result['message']


@pytest.mark.parametrize('work', [
    '양변에 12를 곱하고 우변의 -1/3w를 좌변으로 이항해요.',
    '(3w+2)/4 - 0.25 = (w-1)/3에서 우변의 -1/3w를 좌변으로 이항해요.',
    '검산하면 좌변은 -4/5예요.',
])
def test_correct_root_alone_does_not_ground_a_generated_explanation(work):
    result = guard('(3w+2)/4 - 0.25 = (w-1)/3', f'정답은 w=-7/5예요. {work}', 'answer')
    assert result['output_guard'] == 'generated_answer_replaced'
    assert result['source'] == 'verified_answer'
    assert '정답은 w=-7/5' in result['message']
    assert '양변은 모두 -4/5' in result['message']


@pytest.mark.parametrize(('target', 'message', 'correct'), [
    (DECIMALS, '양변에 10을 곱하면 소수가 모두 없어져요.', False),
    (DECIMALS, '양변을 100으로 나누어 소수를 제거해 보세요.', False),
    (DECIMALS, '소수를 없애려면 양변을 10배 하세요.', False),
    (DECIMALS, '양변에 100을 곱하면 소수가 없어져요.', True),
    (DECIMALS, '양변에 10을 곱해 일부 소수 항부터 정리해 볼까요?', True),
    (DECIMALS, '양변에 10을 곱하면 소수가 모두 없어지지 않아요.', True),
    (DECIMALS, '양변에 10을 곱하면 소수가 없어지는지 확인해 보세요.', True),
    ('0.15(6x+2)=0.4x+1.8', '양변에 10을 곱하면 소수가 모두 없어져요.', True),
    ('(4k+2)/3=(k-1)/2+1/6', '양변에 3을 곱하면 분모가 모두 없어져요.', False),
    ('(4k+2)/3=(k-1)/2+1/6', '양변에 6을 곱하면 분모가 모두 없어져요.', True),
])
def test_claimed_scaling_effect_depends_on_actual_equation(target, message, correct):
    result = guard(target, message)
    if correct:
        assert result['message'] == message
    else:
        assert result['output_guard'] == 'generated_math_not_verified'
        assert not result.get('answer_exposure_blocked', False)


@pytest.mark.parametrize(('target', 'work', 'wrong', 'correct'), [
    ('0.16(5p+2)=0.3p-0.48', r'''
정답은 \(p=-\frac{8}{5}\)입니다.
따라서 방정식은 \(0.8p+0.32=0.3p-0.48\)입니다.
양변에서 \(0.3p\)를 빼고, \(0.32\)를 {operation}.
\(0.8p-0.3p=-0.48-0.32\)
\(0.5p=-0.8\)
''', '더해줍니다', '빼줍니다'),
    ('-3/8=(3x+1)/8+0.25(x-4)', '''
정답은 $x=4/5$입니다.
양변을 정리하면 $-3=5x-7$입니다.
마지막으로, ${operation}$을 양변에 더하면 $4=5x$가 됩니다.
''', '1', '7'),
    ('-0.75(4k+2)=1.5(-k+3)-6', '''
정답은 $k=0$입니다.
괄호를 풀면 $-3k-1.5=-1.5k-1.5$입니다.
양변에 $1.5$를 더하면, $-3k=-1.5k$.
양변에 $3k-1.5k=1.5k$를 더하면, ${operation}$.
검산하면 좌변과 우변은 각각 -1.5와 -1.5입니다.
''', '0=0', '-1.5k=0'),
])
def test_claimed_additive_step_must_match_the_next_displayed_equation(target, work, wrong, correct):
    wrong_response = guard(target, work.replace('{operation}', wrong), 'answer')
    assert wrong_response['source'] == 'verified_answer'
    assert wrong_response['output_guard'] == 'generated_answer_replaced'
    assert wrong_response['output_verification']['prose_verified'] is False

    valid = work.replace('{operation}', correct)
    correct_response = guard(target, valid, 'answer')
    assert correct_response['message'] == valid
    assert correct_response['output_verification']['prose_verified'] is False


@pytest.mark.parametrize('steps', [
    '2x+4=3x-3입니다. 양변에서 2x를 빼면 x-3=4입니다. 양변에 3을 더하면 x=7입니다.',
    '2x+4=3x-3입니다. 양변에서 3x를 빼면 -x+4=-3입니다. 양변에 -4를 더하면 -x=-7입니다.',
    '2x+4=3x-3입니다. 양변에서 2x를 빼고 2를 곱한 뒤 정리하면 2x=14입니다.',
    '2x+4=3x-3입니다. 양변에서 2x를 빼면 4=x-3입니다. 검산하면 18-18=0입니다.',
])
def test_valid_alternate_additive_steps_and_scalar_checks_survive(steps):
    message = f'정답은 x=7입니다. {steps}'
    assert guard(LINEAR, message, 'answer')['message'] == message


@pytest.mark.parametrize(('target', 'message'), [
    (PROBABILITY, '같은 색의 카드를 뽑을 확률은 1/3이에요.'),
    (PROBABILITY, '같은 색의 카드를 뽑을 확률은 1/3이고 그 이유를 확인해 볼까요?'),
    (PROBABILITY, '확률은 삼 분의 일이에요.'),
    (PROBABILITY, r'\(\frac{1}{3}\)이 같은 색을 뽑을 확률이에요.'),
    (PROBABILITY, '정답은 ③이에요.'),
    (PROBABILITY, '2/5예요.'),
    (PROBABILITY, '같은 색을 뽑을 확률:\n2/5예요.'),
    (PROBABILITY, r'전체 경우를 세어 보세요. \(\frac{2}{5}\)입니다.'),
    (PROBABILITY, r'따라서 \(40\%\)예요.'),
    (PROBABILITY, '⅖입니다.'),
    (COUNT, '같은 색을 뽑는 경우는 모두 4가지예요.'),
    (COUNT, '네 가지예요.'),
    (AREA, '남은 부분의 면적은 124 제곱센티미터입니다.'),
    (AREA, r'남은 넓이 = \(16\times9 - 5\times4\)'),
    (AREA, '그러므로 124cm²입니다.'),
])
def test_solved_target_is_replaced_with_a_request_for_work(target, message):
    result = guard(target, message)
    assert result['action'] == 'request_attempt'
    assert result['output_guard'] == 'terminal_answer_removed'
    assert result['answer_exposure_blocked']
    assert result['message'] != message


@pytest.mark.parametrize('message', [
    '1/3입니다.',
    '따라서 40%예요.',
    '두 카드의 색이 같을 가능성은 40%예요.',
    '정답이 삼 분의 일이라는 걸 확인할까요?',
    '정답은 나와 있어요. 어떻게 풀까요?',
])
def test_unverified_answer_request_cannot_show_an_unchecked_conclusion(message):
    problem = {'target_text': PROBABILITY, 'subject': 'mathematics', 'target_confirmed': True}
    observation = _evidence({'problem': problem, 'request': {'intent': 'answer'}, 'state': {}})['observation']
    response = {'message': message, 'action': 'scaffold', 'source': 'model', 'reason': 'answer_not_verified'}
    result = _guard_output(response, observation, target_text=PROBABILITY)
    assert result['action'] == 'request_attempt'
    assert result['message'] != message
    assert result['output_verification']['status'] == 'replaced'


@pytest.mark.parametrize(('target', 'message'), [
    (PROBABILITY, '두 장을 뽑는 전체 경우를 어떻게 셀 수 있을까요?'),
    (PROBABILITY, '전체 경우의 수는 10가지예요. 같은 색끼리 짝을 만드는 방법을 적어 볼까요?'),
    (PROBABILITY, '전체 경우의 수:\n10가지예요. 같은 색끼리 짝을 만드는 방법을 적어 볼까요?'),
    (PROBABILITY, '1. 먼저 두 장을 뽑는 전체 경우를 어떻게 나열할까요?'),
    (PROBABILITY, '2장을 고른 결과를 어떤 기준으로 나누면 좋을까요?'),
    (COUNT, '전체 경우의 수는 10가지예요. 문제의 조건을 만족하는 짝만 세어 볼까요?'),
    (AREA, '원래 직사각형의 넓이는 144cm²예요. 잘라낸 부분을 빼는 이유는 무엇일까요?'),
    (AREA, '잘라 낸 부분의 넓이는 20cm²예요. 이 넓이를 어느 부분에서 빼야 할까요?'),
])
def test_intermediate_quantities_and_conceptual_questions_are_preserved(target, message):
    result = guard(target, message)
    assert result['action'] == 'first_hint'
    assert result['message'] == message


def test_model_hint_is_not_repeated_after_an_intervening_question():
    problem = {'target_text': PROBABILITY, 'subject': 'mathematics', 'target_confirmed': True}
    model = Mock()
    first_hint = '두 장을 뽑는 전체 경우를 어떻게 셀 수 있을까요?'
    model.generate.side_effect = [
        {'message': first_hint},
        {'message': '가능한 결과를 모두 센 뒤 그중 조건을 만족하는 결과를 찾을 수 있어요.'},
        {'message': first_hint.replace(' ', '  ')},
        {'message': first_hint},
    ]
    first_request = {'intent': 'hint', 'steps': [], 'student_text': ''}
    first = run_turn(problem, {}, [], first_request, model_client=model)
    first_event = {'request': first_request, 'response': first['response']}
    question = {'intent': 'more_help', 'steps': [], 'student_text': '왜 전체 경우를 먼저 세나요?'}
    follow_up = run_turn(problem, first['state'], [first_event], question, model_client=model)
    follow_up_event = {'request': question, 'response': follow_up['response']}
    more_help = dict(first_request, intent='more_help')
    result = run_turn(problem, follow_up['state'], [first_event, follow_up_event], more_help, model_client=model)

    assert follow_up['response']['reason'] == 'student_follow_up'
    assert follow_up['state']['hint_count'] == 2
    assert model.generate.call_count == 4
    assert model.generate.call_args.args[1]['rejected_repeated_hint'] == first_hint.replace(' ', '  ')
    assert result['response']['action'] == 'request_attempt'
    assert result['response']['reason'] == 'scaffold_already_shown'
    assert result['state']['hint_count'] == 2
