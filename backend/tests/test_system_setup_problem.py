"""조건을 세우는 문항은 원문의 두 식으로 완료한다."""

import pytest

from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.system_setup_problem import SYSTEM_SETUP_TYPE, check_stored_setup_answer, read_system_setup_problem


NOTEBOOKS = ('문방구에서 $500$원짜리 공책 $ x $ 권과 $600$원짜리 공책 $ y $ 권을 합하여 $8$권 구입하고 '
             '그 값으로 $4200$원을 지불할 때, 미지수가 $2$개인 연립일차 방정식을 구하여라.')
ANIMALS = ('강아지 $x$마리와 닭 $y$마리를 기르는데 강아지와 닭이 모두 $9$마리이고, 그 다리의 수는 $30$개일 때, '
           '미지수가 $2$개인 연립일차방정식을 구하여라.')
BASKETBALL = ('프로농구 경기에서 어떤 농구 선수가 $2$점짜리 골과 $3$점짜리 골을 합해서 모두 $8$골을 성공시켜 '
              '$20$점을 획득하였다고 할 때, $2$점짜리 골을 $x$개, $3$점짜리 골을 $y$개라 하고 미지수가 '
              '$2$개인 연립방정식을 만들어라.')
WATER = (r'다음 문장을 $x,y$에 관한 연립방정식으로 나타내어라. $x\mathrm{~L}$의 물에 $y\mathrm{~L}$의 '
         r'물을 합하면 $45\mathrm{~L}$가 되고, $x\mathrm{~L}$의 물에서 $y\mathrm{~L}$의 물을 덜어내면 '
         r'$5\mathrm{~L}$가 된다.')
NUMBERS = ('두 자연수 $x, y$가 있다. $x$와 $y$를 더하면 $7$이고, $x$의 $3$배와 $y$의 $2$배를 더하면 $18$이다. '
           '두 수를 구하는 연립방정식을 만들어라.')


class NoModel:
    def generate(self, *args, **kwargs):
        pytest.fail('검증 가능한 두 조건을 모델에 맡기지 않습니다.')


def _turn(text, intent, *steps, mode='practice'):
    source = {'id': 1, 'input_version_number': 1, 'subject': 'mathematics', 'source_text': text,
              'target_text': text, 'attempt_mode': mode}
    work = [{'id': f'line-{index}', 'text': step, 'state': 'active'} for index, step in enumerate(steps, 1)]
    return run_turn(source, {}, [], {'intent': intent, 'student_text': '', 'steps': work}, model_client=NoModel())


@pytest.mark.parametrize(('stem', 'equations'), (
    (NOTEBOOKS, ('x+y=8', '500x+600y=4200')),
    (ANIMALS, ('x+y=9', '4x+2y=30')),
    (BASKETBALL, ('x+y=8', '2x+3y=20')),
    (WATER, ('x+y=45', 'x-y=5')),
    (NUMBERS, ('x+y=7', '3x+2y=18')),
))
def test_setup_only_checks_both_conditions_without_solving(stem, equations):
    prepared = prepare_target(stem)
    assert prepared.learning_type_code == SYSTEM_SETUP_TYPE
    assert prepared.problem.equations == equations
    stored = r'\(\left\{\begin{array}{l}' + r' \\ '.join(equations) + r'\end{array}\right.\)'
    assert check_stored_setup_answer(prepared.problem, stored)
    assert not check_stored_setup_answer(prepared.problem, equations[0])

    item = _turn(stem, 'submit', *equations, mode='independent')
    assert item['state']['independent_verified']
    assert item['response']['action'] == 'complete'
    assert item['response']['verification']['steps'][-1]['reason_code'] == 'system_setup_complete'


def test_correct_setup_hints_and_first_error_while_keeping_accepted_line():
    first_hint = _turn(NOTEBOOKS, 'hint')['response']
    assert '개수' in first_hint['message']
    assert 'x+y=8' not in first_hint['message']
    second_hint = _turn(NOTEBOOKS, 'hint', 'x+y=8')['response']
    assert '한 조건은 올바르게' in second_hint['message']
    assert '단가' in second_hint['message']
    assert '500x+600y=4200' not in second_hint['message']

    wrong = _turn(NOTEBOOKS, 'submit', 'x+y=8', '600x+500y=4200')['response']
    assert wrong['action'] == 'retry'
    assert wrong['verification']['first_error_step_id'] == 'line-2'
    assert wrong['verification']['steps'][0]['judgement'] == 'correct'
    assert '단가' not in wrong['message']
    explicit=_turn(NOTEBOOKS,'hint','x+y=8','600x+500y=4200')['response']
    assert explicit['action']=='error_hint' and '단가' in explicit['message']

    answer = _turn(NOTEBOOKS, 'answer')['response']
    assert 'x+y=8' in answer['message']
    assert '500x+600y=4200' in answer['message']
    assert 'x=6' not in answer['message']


def test_scaled_reversed_equations_and_correct_explicit_assignments():
    result = _turn(NOTEBOOKS, 'submit', '500원 공책의 권수를 x, 600원짜리 공책 수를 y로 둔다',
                   '42=5x+6y; 8=y+x')
    assert result['state']['solved']
    assert result['response']['verification']['steps'][0]['reason_code'] == 'system_setup_roles'
    wrong = _turn(NOTEBOOKS, 'submit', 'x=600원 공책 수, y=500원짜리 공책 수')
    assert wrong['response']['verification']['first_error_step_id'] == 'line-1'
    assert not wrong['state']['solved']


def test_same_solution_does_not_prove_both_original_conditions():
    prepared = prepare_target(NOTEBOOKS).problem
    wrong_system = 'x+y=8;400x+500y=3400'
    assert not check_stored_setup_answer(prepared, wrong_system)
    for work in (wrong_system, 'x+y=8; x+y=8', 'x=6; y=2', '(6,2)'):
        assert not _turn(NOTEBOOKS, 'submit', work)['state']['solved']
    assert not read_system_setup_problem(NOTEBOOKS.replace('연립일차 방정식을 구하여라', '공책의 수를 구하여라'))
    assert not read_system_setup_problem(NOTEBOOKS.replace('4200', '4 200'))
