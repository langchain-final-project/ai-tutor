"""Completed work ends tutoring without an extra oral concept examination."""

from copy import deepcopy

import pytest

from app.tutor.completion import tutoring_status
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_policy import learning_context
from app.tutor.visual_solver import input_key
from test_visual_tutor import Solver, problem, request


def cone_problem():
    value = problem()
    # Height is visible only in the diagram. A fully transcribed cone is handled
    # by the deterministic solid verifier and would never exercise this policy.
    value['target_text'] = value['source_text'] = (
        '오른쪽 그림에서 밑면의 반지름이 3cm인 원뿔의 부피를 구하여라.'
    )
    return value


class ConeSolver(Solver):
    def __init__(self, *, completion='complete', error_kind='concept_application',
                 unknown=False, wrong_check=False):
        super().__init__()
        self.completion, self.error_kind = completion, error_kind
        self.unknown, self.wrong_check = unknown, wrong_check

    def generate(self, problem, context):
        generated = super().generate(problem, context)
        value = generated['result']
        value['solution'].update(
            final_answer='12π cm³', problem_summary='원뿔의 부피',
            solution_summary='부피는 (1/3)×π×3²×4=12π cm³입니다.',
        )
        solution = value['solution']
        solution['conditions'][0].update(statement='높이 = 4cm', evidence='그림의 높이 표시 4cm')
        solution['conditions'][1].update(statement='반지름 = 3cm', evidence='본문의 밑면 반지름')
        solution['derived_conditions'][0].update(statement='밑면의 넓이 = 9π cm²', depends_on=['c2'])
        solution['goals'][0].update(goal='높이 확인', hint='높이 표시를 찾아보세요.', explanation='높이는 4cm입니다.')
        solution['goals'][1].update(goal='부피 구하기', hint='원뿔의 부피 공식을 떠올려 보세요.',
                                    explanation=solution['solution_summary'], condition_ids=['c1', 'd1'])
        review = value['review']
        for step in review['steps']:
            step.update(role='work', reason='현재 식과 계산이 맞습니다.')
        review['steps'][-1].update(role='final_answer')
        review.update(judgement='correct', completion=self.completion,
                      current_goal_id='g1', next_goal_id='g2')
        if self.unknown:
            review['steps'][0].update(judgement='undetermined')
        value['diagnosis'].update(
            error_kind=self.error_kind, step_id=None, condition_ids=[],
            concept_id='cone_volume' if self.error_kind != 'none' else None,
            concept_name='원뿔의 부피' if self.error_kind != 'none' else None,
            reason='공식은 맞지만 1/3의 의미를 설명하지 않았습니다.',
            check_question='1/3이 무엇을 뜻하는지 설명해 볼까요?',
        )
        if self.wrong_check:
            value['diagnosis'].update(check_id=context['pending_check']['id'],
                                      check_judgement='incorrect')
        value['message'] = '반지름을 이용해 밑면의 넓이를 다시 식으로 써 보세요.'
        value['guidance'] = dict.fromkeys(value['guidance'], value['message'])
        return generated


def work(text, identifier='s1'):
    return {'id': identifier, 'text': text, 'state': 'active'}


def test_fully_transcribed_cone_uses_verifier_even_when_layout_detected_a_figure():
    value = cone_problem()
    value['target_text'] = value['source_text'] = '밑면의 반지름이 3cm, 높이가 4cm인 원뿔의 부피를 구하여라.'
    solver = ConeSolver()
    result = run_turn(value, initial_state(), [], request('submit', [work('V=(1/3)*π*3^2*4=12π')]),
                      visual_client=solver)
    assert not solver.contexts
    assert result['response']['action'] == 'complete' and result['state']['solved']


@pytest.mark.parametrize('steps', [
    [work('V = (1/3) * π * 3^2 * 4 = 12π cm³')],
    [work('부피 = 1/3 × π × 3² × 4 = 12π')],
    [work(r'V=\frac{1}{3}\pi\cdot3^{2}\cdot4=12\pi')],
    [work('V = (1/3)*π*sqrt(9)^2*4 = 12π')],
    [work('밑면의 넓이 = π × 3²'), work('V = 12π cm³', 's2')],
])
@pytest.mark.parametrize('diagnostic', ['none', 'concept_application', 'insufficient_evidence'])
def test_first_correct_formula_and_answer_finish_without_optional_questions(steps, diagnostic):
    result = run_turn(cone_problem(), initial_state(), [], request('submit', steps),
                      visual_client=ConeSolver(error_kind=diagnostic))
    state, response = result['state'], result['response']
    assert response['source'] == 'visual_model'
    assert response['action'] == 'tutor_complete'
    assert response['visual_review']['current_completion'] == 'complete'
    assert response['visual_diagnosis']['error_kind'] == 'none'
    assert response['guidance'] == {'kind': 'notice', 'next_hint_intent': None}
    assert '1/3' not in response['message'] and '밑면' not in response['message']
    assert state['hint_count'] == 0 and not state['assisted']
    assert state['visual_tutoring']['first_attempt_correct']
    assert state['visual_tutoring']['outcome'] == 'completed_without_recorded_help'
    assert tutoring_status(state)['status'] == 'completed'
    assert state['visual_progress']['current_goal_id'] is None
    assert state['visual_progress']['next_goal_id'] is None
    assert state['visual_learning']['pending_check'] is None
    assert state['visual_learning']['concepts'] == {}
    assert not state['independent_verified'] and not state['visual_learning']['mastery_verified']


@pytest.mark.parametrize('text', ['V=12π', '答=12π', '12π', '1/3', '-12', 'x=3'])
def test_bare_answer_does_not_become_complete_work(text):
    checked = run_turn(cone_problem(), initial_state(), [], request('submit', [work(text)]),
                       visual_client=ConeSolver(error_kind='none'))
    assert checked['response']['source'] == 'visual_model'
    assert checked['response']['action'] != 'tutor_complete'
    assert tutoring_status(checked['state'])['status'] == 'in_progress'


@pytest.mark.parametrize('options, steps', [
    ({'unknown': True}, [work('V = (1/3)*π*3^2*4 = 12π')]),
    ({'completion': 'incomplete', 'error_kind': 'none'},
     [work('V = (1/3)*π*3^2*4 = 12π')]),
    ({'error_kind': 'visual_reading'}, [work('V = (1/3)*π*3^2*4 = 12π')]),
    ({'error_kind': 'calculation'}, [work('V = (1/3)*π*3^2*4 = 12π')]),
    ({}, [work('6/2=4'), work('V = 12π', 's2')]),
])
def test_actual_errors_uncertain_work_and_missing_requirements_still_block_completion(options, steps):
    checked = run_turn(cone_problem(), initial_state(), [], request('submit', steps),
                       visual_client=ConeSolver(**options))
    assert checked['response']['source'] == 'visual_model'
    assert checked['response']['action'] != 'tutor_complete'
    assert tutoring_status(checked['state'])['status'] == 'in_progress'


def test_completed_work_closes_previous_optional_check_without_another_hint():
    value, state = cone_problem(), initial_state()
    state.update(attempts=1, assisted=True, hint_count=1)
    learning = learning_context(state, input_key(value))
    learning['concepts']['cone_volume'] = {'name': '원뿔의 부피', 'status': 'needs_check',
                                          'observation_count': 1, 'check_count': 0, 'verified': False}
    learning['pending_check'] = {'id': 'old-concept-check', 'concept_id': 'cone_volume',
                                 'question': '1/3의 의미를 설명해 볼까요?'}
    state['visual_learning'] = deepcopy(learning)
    checked = run_turn(value, state, [], request('submit', [work('V=(1/3)*π*3^2*4=12π')]),
                       visual_client=ConeSolver(wrong_check=True))
    saved = checked['state']
    assert checked['response']['action'] == 'tutor_complete'
    assert saved['hint_count'] == 1
    assert not saved['visual_tutoring']['first_attempt_correct']
    assert saved['visual_tutoring']['outcome'] == 'completed_with_help'
    assert saved['visual_learning']['pending_check'] is None
    assert saved['visual_learning']['concepts']['cone_volume']['status'] == 'provisional_progress'
    assert not any(event['kind'] in {'check_response', 'error_candidate'}
                   for event in saved['visual_learning']['evidence'])


def test_old_policy_cached_review_is_refreshed():
    class FreshHint(ConeSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated['result']['guidance']['scaffold'] = '식을 한 번에 계산하지 말고 밑면 넓이와 높이를 먼저 구분해 보세요.'
            return generated

    solver = FreshHint(completion='incomplete', error_kind='none')
    steps = [work('V=(1/3)*π*3^2*4=12π')]
    first = run_turn(cone_problem(), initial_state(), [], request('submit', steps), visual_client=solver)
    cached = run_turn(cone_problem(), deepcopy(first['state']), [], request('hint', steps), visual_client=solver)
    assert len(solver.contexts) == 1
    assert cached['response']['source'] == 'saved_visual_turn' and cached['response']['usage']['cache_hit']
    first['state']['visual_solution']['policy_version'] = 'visual-tutor-policy-v7'
    refreshed = run_turn(cone_problem(), first['state'], [], request('hint', steps), visual_client=solver)
    assert len(solver.contexts) == 2
    assert refreshed['response']['source'] == 'visual_model' and not refreshed['response']['usage'].get('cache_hit')
