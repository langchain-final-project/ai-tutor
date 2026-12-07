from fractions import Fraction

import pytest

from app.tutor.linear_context import (
    GROUP_ADMISSION,
    ROUND_TRIP_SPEED,
    TEMPERATURE_RELATION,
    linear_context_clarification,
    read_linear_context,
)
from test_learning_paths import learner, new_tutor
from test_tutor_238_learning_flow import _check_cycle


SPEED = ('두 지점 A와 B를 같은 길로 왕복하는데 갈 때는 시속 4 km, 올 때는 시속 6 km로 이동하였더니 '
         '1시간 15분이 걸렸다. 두 지점 사이의 거리를 구하여라.')
FEE = ('한 사람당 입장료는 700원이고 35명 이상이면 입장료를 2할 할인한다. '
       '몇 명 이상이면 35명의 단체권을 사는 것이 유리한지 구하여라.')
TEMPERATURE = ('현재 물의 온도는 37℃이고 4분마다 6℃씩 식는다. '
               'x분 후의 온도를 y℃라고 할 때, y를 x에 관한 식으로 나타내어라.')


def _speed_work(problem):
    return (f'x/({problem.outward_speed})+x/({problem.return_speed})={problem.time_hours}',
            f'x={problem.one_way}', f'답: {problem.answer} km')


def _fee_work(problem):
    return (f'{problem.price}x>{problem.group_price}', f'x>{problem.group_price / problem.price}', f'답: {problem.answer}명')


def _temperature_work(problem):
    return (f'초기값: {problem.initial}', f'변화율: ({problem.change})/({problem.interval})={problem.rate}',
            f'y=({problem.initial})+({problem.rate})x')


@pytest.mark.parametrize(('code', 'body', 'wrong', 'work_for'), (
    (ROUND_TRIP_SPEED, SPEED, 'x/(4+6)=5/4', _speed_work),
    (GROUP_ADMISSION, FEE, '700x≥19600', _fee_work),
    (TEMPERATURE_RELATION, TEMPERATURE, 'y=37+3/2*x', _temperature_work),
))
def test_unseen_text_model_reaches_independent_and_review(learner, code, body, wrong, work_for):
    _, _, client, _, clock = learner
    problem = read_linear_context(body)
    assert problem.type_code == code
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, work_for(problem), work_for)


def test_speed_checks_model_before_solving_and_distinguishes_distances():
    problem = read_linear_context(SPEED.replace('두 지점 사이의 거리', '왕복한 거리'))
    assert problem.one_way == 3 and problem.answer == 6 and problem.time_hours == Fraction(5, 4)
    checked = set()
    assert problem.check_step('x/4+x/6=1.15', checked)[2] == 'round_trip_model'
    assert problem.check_step('x/4+x/6=5/4', checked)[:2] == (True, False)
    assert problem.check_step('x=4', checked)[2] == 'round_trip_calculation'
    assert problem.check_step('x=3', checked)[2] == 'round_trip_double_distance'
    assert problem.check_step('답: 6km', checked, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('6km', set(), require_reasoning=True)[2] == 'round_trip_reasoning'
    checked = set()
    assert problem.is_work('d는 왕복 거리')
    assert problem.check_step('d는 왕복 거리', checked)[:2] == (True, False)
    assert problem.check_step('(d/2)/4+(d/2)/6=5/4', checked)[:2] == (True, False)
    assert problem.check_step('d=6', checked, require_reasoning=True)[:2] == (True, True)


def test_admission_requires_strictly_lower_cost_and_the_first_integer():
    problem = read_linear_context(FEE.replace('2할', '20%'))
    checked = set()
    assert problem.group_price == 19600 and problem.answer == 29
    assert problem.check_step('700x>=19600', checked)[2] == 'group_admission_model'
    assert problem.check_step('19600<700x', checked)[:2] == (True, False)
    assert problem.check_step('28명', checked)[2] == 'group_admission_minimum'
    assert problem.check_step('29≤x', checked, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('답: 29명 이상', checked, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('답: 29명', set(), require_reasoning=True)[2] == 'group_admission_reasoning'
    assert problem.check_step('29≤x', set(), require_reasoning=True)[2] == 'group_admission_reasoning'
    noninteger = read_linear_context(FEE.replace('2할', '1.5할'))
    assert noninteger.group_price / noninteger.price == Fraction(119, 4) and noninteger.answer == 30


def test_temperature_checks_initial_rate_direction_and_same_units():
    problem = read_linear_context(TEMPERATURE)
    assert problem.answer == (Fraction(-3, 2), 37)
    checked = set()
    assert problem.check_step('변화율: 6/4=3/2', checked)[2] == 'temperature_rate'
    assert problem.check_step('y=38-1.5x', checked)[2] == 'temperature_initial'
    assert problem.check_step('y=37-1.5x', checked, require_reasoning=True)[2] == 'temperature_reasoning'
    for row in _temperature_work(problem)[:-1]:
        assert problem.check_step(row, checked)[:2] == (True, False)
    assert problem.check_step('37-1.5x=y', checked, require_reasoning=True)[:2] == (True, True)
    altitude = read_linear_context('지면의 기온은 18℃이고 1 km씩 높아질 때마다 기온은 6℃씩 내려간다. '
                                   '높이가 x m인 곳의 기온을 y℃라 할 때, x와 y 사이의 관계식을 구하여라.')
    assert altitude.answer == (Fraction(-3, 500), 18)


@pytest.mark.parametrize('text', (
    SPEED.replace('시속 6 km', '시속 6 km/분'),
    SPEED.replace('1시간 15분', '1시간 75분'),
    FEE.replace('35명의 단체권을', '30명의 단체권을'),
    FEE.replace('2할 할인한다.', '2할 할인하고 50명 이상이면 입장료를 3할 할인한다.'),
    TEMPERATURE.replace('4분마다', '4분마다 또는 6분마다'),
    TEMPERATURE.replace('6℃씩 식는다', '6℃씩'),
))
def test_conflicting_or_missing_conditions_ask_then_stay_unverified(text):
    assert read_linear_context(text) is None
    assert linear_context_clarification(text)


def test_unrelated_or_different_paths_keep_existing_routes():
    assert not read_linear_context(SPEED.replace('같은 길로', '다른 길로'))
    assert not linear_context_clarification(SPEED.replace('같은 길로', '다른 길로'))
    named_paths = SPEED.replace('같은 길로 ', '').replace('갈 때는', '갈 때는 A코스로').replace('올 때는', '올 때는 B코스로')
    assert not read_linear_context(named_paths)
    assert not read_linear_context('일차함수 y=2x+3의 기울기를 구하여라.')
