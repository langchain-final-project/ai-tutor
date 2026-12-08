"""A grid displacement needs the value of each cell on the requested axis."""

import pytest

from app.tutor.problem_target import prepare_session_target
from app.tutor.session_service import run_turn


MISSING_Y = (
    '어느 그래프에서 점 P는 원점보다 위로 네 칸에 있다. '
    '세로축의 눈금 숫자가 보이지 않는다. 점 P의 y좌표를 구하여라.'
)
MISSING_X = (
    '그래프에서 점 Q는 원점에서 왼쪽으로 3칸 떨어져 있다. '
    'x축 눈금 간격을 알 수 없다. 점 Q의 x좌표를 구하여라.'
)
FOLLOW_UP = {'intent': 'more_help', 'student_text': '눈금 숫자를 잘 못 읽겠는데 무엇을 확인해야 하나요?', 'steps': []}
MODEL_SCALE_GUESS = (
    '눈금 숫자가 보이지 않더라도, 그래프에서 점 P가 원점보다 위로 네 칸에 있다는 정보만으로 '
    "y좌표를 구할 수 있어요. 이때 '네 칸'은 y축의 눈금 단위를 의미하므로, y좌표는 4가 되겠죠.  \n이해가 되었나요?"
)


class ScriptedModel:
    def __init__(self, message):
        self.message = message
        self.calls = 0

    def generate(self, problem, context, action):
        self.calls += 1
        return {'message': self.message, 'model': 'scripted-tutor', 'usage': {}}


def _problem(body, *, notes=None, source=None):
    problem = {'target_text': body, 'source_text': source or body, 'target_confirmed': True}
    if notes is not None:
        problem.update(input_kind='photo', visual_context={'kind': '그래프', 'confirmed_conditions': notes})
    return problem


@pytest.mark.parametrize('problem, axis', [
    (_problem(MISSING_Y), '세로축'),
    (_problem(MISSING_Y.replace('보이지 않는다', '안 보여요')), '세로축'),
    (_problem(MISSING_X), '가로축'),
    (_problem(MISSING_Y) | {
        'input_kind': 'photo', 'visual_context': {'kind': '그래프', 'confirmed_conditions': None}
    }, '세로축'),
    (_problem(MISSING_Y, notes='가로축의 눈금 간격은 2이다.'), '세로축'),
    (_problem(MISSING_Y, notes='세로축의 눈금 간격은 2이다.', source=MISSING_X), '세로축'),
    (_problem(MISSING_Y, notes='세로축 한 칸은 2인가요?'), '세로축'),
    (_problem(MISSING_Y, notes='세로축 한 칸은 2. 세로축의 눈금 간격은 3.'), '세로축'),
    (_problem(
        '다음 그래프에서 점 P의 y좌표를 구하여라.',
        notes='점 P는 원점보다 네 칸 위에 있다. 세로축에서는 눈금 값이 보이지 않는다.',
    ), '세로축'),
])
def test_missing_requested_scale_asks_for_source_evidence_before_tutor_model(problem, axis):
    model = ScriptedModel(MODEL_SCALE_GUESS)
    result = run_turn(problem, {}, [], FOLLOW_UP, model_client=model)
    assert model.calls == 0
    assert result['response']['action'] == 'ask_confirmation'
    assert result['response']['reason'] == 'visual_conditions_missing'
    assert axis in result['response']['message']
    assert '한 칸' in result['response']['message'] and '눈금 두 개' in result['response']['message']
    assert result['state']['hint_count'] == 0
    assert not result['state']['answer_revealed'] and not result['state']['independent_verified']


@pytest.mark.parametrize('problem', [
    _problem(MISSING_Y.replace('눈금 숫자가 보이지 않는다.', '눈금은 한 칸에 2씩 증가한다.')),
    _problem(MISSING_Y.replace('눈금 숫자가 보이지 않는다.', '한 칸은 2이다.')),
    _problem(MISSING_Y.replace('보이지 않는다.', '보이지 않지만, 세로축 한 칸은 2이다.')),
    _problem(MISSING_Y.replace('세로축의', '가로축의')),
    _problem(MISSING_Y, notes='세로축 한 칸은 2이다.'),
    _problem(MISSING_Y, notes='세로축 한 칸의 값: 1/2'),
    _problem(MISSING_Y, notes='세로축 한 칸은 $0.5$입니다.'),
    _problem(MISSING_Y, notes=r'세로축 한 칸은 \(\frac{1}{2}\)이다.'),
    _problem(MISSING_X, notes='가로축의 눈금 간격은 0.5입니다.'),
])
def test_scale_clarification_does_not_block_known_scale_or_unasked_axis(problem):
    assert prepare_session_target(problem).clarification is None


@pytest.mark.parametrize(('model_message', 'expected_action'), [
    ('한 칸이 2일 때 원점 위 네 칸은 어떤 곱셈으로 나타낼 수 있을까요?', 'scaffold'),
    (MODEL_SCALE_GUESS, 'request_attempt'),
])
def test_confirmed_scale_allows_guidance_but_not_an_asserted_coordinate(model_message, expected_action):
    result = run_turn(
        _problem(MISSING_Y, notes='세로축 한 칸은 2이다.'), {}, [], FOLLOW_UP,
        model_client=ScriptedModel(model_message),
    )
    response = result['response']
    assert response['action'] == expected_action
    assert not response['tool_supported'] and not result['state']['answer_revealed']
    if expected_action == 'scaffold':
        assert response['message'] == model_message
    else:
        assert response.get('output_guard') == 'terminal_answer_removed'
        assert 'y좌표는 4' not in response['message']


def test_guidance_can_repeat_a_given_coordinate_of_a_different_point():
    problem = _problem(
        '좌표평면에서 점 A의 x좌표는 3이고 점 B는 점 A에서 왼쪽으로 두 칸 떨어져 있다. '
        '가로축 한 칸은 2이다. 점 B의 x좌표를 구하여라.'
    )
    request = {'intent': 'more_help', 'student_text': '왼쪽으로 이동할 때 어떻게 계산하나요?', 'steps': []}
    message = '점 A의 x좌표는 3이에요. 왼쪽으로 이동하면 x좌표가 커질까요, 작아질까요?'
    result = run_turn(problem, {}, [], request, model_client=ScriptedModel(message))
    assert result['response']['action'] == 'scaffold'
    assert result['response']['message'] == message
    assert not result['state']['answer_revealed']
