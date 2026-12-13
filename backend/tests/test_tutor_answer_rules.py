"""Final answer format, equivalent values, unchanged units, and progressive help."""

from copy import deepcopy

import pytest

from app.tutor.answer_format import final_fraction_issues, numeric_final_value
from app.tutor.geometry_solids import prepare_solids
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_service import public_state
from test_tutor_policy import Model, PROBLEM, request as text_request
from test_visual_tutor import Solver, problem, request


@pytest.mark.parametrize('answer, wrong_format', [
    ('1/2', False), ('0.5', False), ('2/4', True), ('4/8', True),
    (r'\frac{2}{4}', True), (r'\dfrac{1}{2}', False), ('-2/4', True),
    ('0/8', True), ('2/1', False), ('0.500', False),
    ('4/8 = 1/2', False), ('x=4/8=0.5', False), ('1/0', False),
])
def test_final_fraction_format_does_not_reject_equivalent_decimal_or_reduction_work(answer, wrong_format):
    assert bool(final_fraction_issues(answer)) == wrong_format


@pytest.mark.parametrize('answer, judgement, reason', [
    ('1/2', 'correct', 'verified_current_work'),
    ('0.5', 'correct', 'verified_current_work'),
    ('2/4', 'incorrect', 'final_fraction_not_reduced'),
    ('8/4', 'incorrect', 'incorrect_work_without_hint'),
])
def test_text_tutor_distinguishes_wrong_value_from_unreduced_final_answer(answer, judgement, reason):
    value = dict(PROBLEM, target_text='2x=1', source_text='2x=1을 풀고 답을 기약분수로 나타내세요.')
    checked = run_turn(value, initial_state(), [], text_request('submit', '2x=1', f'x={answer}'), model_client=Model())
    response, state = checked['response'], checked['state']
    assert response['verification']['judgement'] == judgement
    assert response['reason'] == reason
    assert state['solved'] == (judgement == 'correct')
    if reason == 'final_fraction_not_reduced':
        assert response['answer_format']['value_judgement'] == 'correct'
        assert '계산 실수' not in response['message']
        assert not state['independent_verified'] and state['hint_count'] == 0


def test_equivalent_unreduced_answer_keeps_completion_when_format_is_optional():
    value = dict(PROBLEM, target_text='2x=1')
    checked = run_turn(value, initial_state(), [], text_request('submit', '2x=1', 'x=2/4'), model_client=Model())
    assert checked['state']['solved']
    assert checked['response']['answer_format']['required'] is False
    assert checked['response']['verification']['judgement'] == 'correct'


def test_intermediate_unreduced_fraction_and_later_reduced_final_answer_are_accepted():
    value = dict(PROBLEM, target_text='2x=1')
    for lines in [('2x=1', 'x=2/4', 'x=1/2'), ('2x=1', 'x=4/8=1/2')]:
        checked = run_turn(value, initial_state(), [], text_request('submit', *lines), model_client=Model())
        assert checked['state']['solved']
        assert 'answer_format' not in checked['response']


class NumericSolver(Solver):
    def __init__(self, *, wrong_representation=False):
        super().__init__()
        self.wrong_representation = wrong_representation

    def generate(self, problem, context):
        generated = super().generate(problem, context)
        value = generated['result']
        value['solution']['final_answer'] = '1/2'
        review = value['review']
        review.update(judgement='correct', completion='complete', first_error_step_id=None)
        review['steps'][-1]['role'] = 'final_answer'
        if self.wrong_representation:
            review.update(judgement='incorrect', first_error_step_id=review['steps'][-1]['step_id'])
            review['steps'][-1].update(judgement='incorrect', reason='분수와 소수의 표기가 다릅니다.')
            value['diagnosis'].update(error_kind='calculation', step_id=review['steps'][-1]['step_id'])
        return generated


@pytest.mark.parametrize('answer, action', [('1/2', 'tutor_complete'), ('0.5', 'tutor_complete'),
                                          ('2/4', 'retry'), ('4/8', 'retry')])
def test_visual_tutor_uses_the_same_final_fraction_policy(answer, action):
    steps = [{'id': 's1', 'text': '2x=1', 'state': 'active'},
             {'id': 's2', 'text': f'x={answer}', 'state': 'active'}]
    value = problem()
    value['source_text'] += ' 답을 기약분수로 나타내세요.'
    checked = run_turn(value, initial_state(), [], request('submit', steps), visual_client=NumericSolver())
    assert checked['response']['action'] == action
    if action == 'retry':
        assert checked['response']['visual_diagnosis']['error_kind'] == 'answer_format'
        assert checked['state']['visual_learning']['concepts'] == {}
        assert checked['state']['hint_count'] == 0


def test_visual_tutor_accepts_unreduced_answer_when_format_is_optional():
    steps = [{'id': 's1', 'text': '2x=1', 'state': 'active'},
             {'id': 's2', 'text': 'x=2/4', 'state': 'active'}]
    checked = run_turn(problem(), initial_state(), [], request('submit', steps), visual_client=NumericSolver())
    assert checked['response']['action'] == 'tutor_complete'
    assert checked['response']['answer_format']['required'] is False


def test_server_corrects_a_visual_fraction_decimal_representation_mismatch():
    steps = [{'id': 's1', 'text': '2x=1', 'state': 'active'},
             {'id': 's2', 'text': 'x=0.5', 'state': 'active'}]
    checked = run_turn(problem(), initial_state(), [], request('submit', steps),
                       visual_client=NumericSolver(wrong_representation=True))
    assert checked['response']['action'] == 'tutor_complete'
    assert checked['response']['visual_answer_review']['judgement'] == 'correct'
    assert checked['state']['hint_count'] == 0


@pytest.mark.parametrize('text', ['12πcm³', '12cm³', '50%', '1/2=0.6', '1/0'])
def test_numeric_equivalence_does_not_override_units_symbols_or_wrong_computation(text):
    assert numeric_final_value(text) is None


@pytest.mark.parametrize('answer, correct', [
    ('V=12π', True), ('V=12πcm^3', True), ('V=12πcm^2', False), ('V=12πm^3', False),
])
def test_existing_cone_unit_policy_is_unchanged(answer, correct):
    solid, clarification = prepare_solids('밑면의 반지름이 3cm이고 높이가 4cm인 원뿔의 부피를 구하여라.')
    assert solid is not None, clarification
    assert solid.check_step(answer, set())[0] is correct


class SmallerHints(Solver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        messages = ['그림에서 주어진 길이를 먼저 찾아볼까요?',
                    '같은 길이 표시를 찾아 두 선분의 관계를 적어 보세요.',
                    '그 관계에서 이미 아는 길이에 표시를 하고 모르는 길이만 남겨 보세요.',
                    '복잡하면 선분 하나만 따로 그려서 양 끝의 점 이름을 적어 보세요.']
        message = messages[min(context['help_request_index'] - 1, len(messages) - 1)]
        generated['result']['guidance'] = dict.fromkeys(generated['result']['guidance'], message)
        generated['result']['message'] = message
        return generated


def test_repeated_visual_help_gets_fresh_smaller_steps_and_keeps_the_button_enabled():
    solver, state, messages = SmallerHints(), initial_state(), []
    for index, intent in enumerate(['hint', 'more_help', 'more_help', 'more_help'], 1):
        checked = run_turn(problem(), state, [], request(intent), visual_client=solver)
        state, response = checked['state'], checked['response']
        messages.append(response['message'])
        assert response['help_progress']['step'] == index
        assert response['guidance']['next_hint_intent'] == 'more_help'
        assert state['hint_count'] == index
        assert solver.contexts[-1]['help_request_index'] == index
    assert len(set(messages)) == 4 and len(solver.contexts) == 4
    assert len({context['scaffold_strategy'] for context in solver.contexts}) == 4
    assert solver.contexts[2]['previous_help'][-1]['message'] == messages[1]
    assert '_help_progress' not in public_state(state)


def test_a_repeated_generated_hint_is_regenerated_once_without_counting_two_hints():
    class RepeatsOnce(SmallerHints):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            if len(self.contexts) == 2:
                message = context['previous_help'][-1]['message']
                generated['result']['guidance']['scaffold'] = message
            return generated

    solver = RepeatsOnce()
    first = run_turn(problem(), initial_state(), [], request('hint'), visual_client=solver)
    second = run_turn(problem(), first['state'], [], request('more_help'), visual_client=solver)
    assert len(solver.contexts) == 3
    assert solver.contexts[-1]['rejected_repeated_hint'] == first['response']['message']
    assert second['state']['hint_count'] == 2
    assert second['response']['message'] != first['response']['message']


def test_repeated_explanation_returns_notice_without_consuming_another_hint():
    solver = Solver()
    first = run_turn(problem(), initial_state(), [], request('hint'), visual_client=solver)
    saved = deepcopy(first['state'])
    retry = run_turn(problem(), saved, [], request('more_help'), visual_client=solver)
    assert retry['response']['action'] == 'request_attempt'
    assert retry['response']['message'] != first['response']['message']
    assert retry['response']['usage']['terra_calls'] == 2
    assert retry['state']['hint_count'] == saved['hint_count'] == 1
    assert retry['state']['_help_progress'] == saved['_help_progress']
    assert saved == first['state']


def test_open_ended_text_hints_supply_history_and_finer_strategy_on_repeated_help():
    class TextHints(Model):
        def __init__(self):
            super().__init__()
            self.contexts = []

        def generate(self, problem, context, action):
            self.contexts.append(deepcopy(context))
            message = {
                1: '사다리꼴의 두 평행한 변을 먼저 찾아보세요.',
                2: '평행한 두 변의 길이를 각각 윗변과 아랫변으로 적어 보세요.',
                3: '평행한 두 변 사이의 수직 거리도 함께 표시해 보세요.',
            }[context['help_request_index']]
            if len(self.contexts) == 2:
                message = context['previous_help'][-1]['message']
            return {'message': message, 'model': 'test', 'usage': {}}

    target = '사다리꼴의 넓이를 구하는 방법을 설명하세요.'
    model, value = TextHints(), dict(PROBLEM, target_text=target, source_text=target)
    state, events = initial_state(), []
    for intent in ('hint', 'more_help', 'more_help'):
        payload = text_request(intent)
        turn = run_turn(value, state, events, payload, model_client=model)
        state, response = turn['state'], turn['response']
        events.append({**payload, 'response': response})
    assert len({event['response']['message'] for event in events}) == 3
    assert [context['help_request_index'] for context in model.contexts] == [1, 2, 2, 3]
    assert model.contexts[2]['rejected_repeated_hint'] == events[0]['response']['message']
    assert model.contexts[3]['previous_help'][-1]['message'] == events[1]['response']['message']
    assert state['hint_count'] == 3
    assert response['guidance']['next_hint_intent'] == 'more_help'
