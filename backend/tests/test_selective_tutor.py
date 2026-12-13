"""실제 튜터 턴에서 원본이 필요한 요청과 이미 검증 가능한 요청을 구분한다."""

from unittest.mock import Mock, patch

import pytest

from app.tutor.session_service import run_turn
from test_absolute_extrema import TARGET as ABS, WORK as ABS_WORK
from test_circumcenter_radius_work import TARGET as CIRCLE, WORK as CIRCLE_WORK
from test_frequency_step_review import TARGET as TABLE, CONFIRMED, WORK as TABLE_WORK
from test_notebook_tutor import page
from test_tutor_policy import Model, request
from test_visual_tutor import problem as photo_problem, Solver


def photo(target, notes=''):
    problem = photo_problem()
    problem.update(source_text=target, target_text=target)
    if notes:
        problem['visual_context'] = {'kind': '표', 'confirmed_conditions': notes}
    images = problem.pop('_visual_images')
    return problem, Mock(return_value=images)


@pytest.mark.parametrize('target,lines,notes', [
    (ABS, ABS_WORK, ''), (CIRCLE, CIRCLE_WORK, ''), (TABLE, TABLE_WORK, CONFIRMED),
])
def test_confirmed_work_with_image_package_needs_neither_original_nor_model(target, lines, notes):
    problem, load = photo(target, notes)
    body = dict(request('submit', *lines), work_input_mode='handwriting', notebook=[page()])
    old = {'visual_tutoring': {'status': 'completed'}}
    with patch('app.tutor.text_fallback.configured_terra_timeout', return_value=30), \
            patch('app.tutor.visual_service.run_visual_turn', side_effect=AssertionError('unexpected Terra call')), \
            patch('app.tutor.session_service.create_tutor_client', side_effect=AssertionError('unexpected Qwen call')):
        result = run_turn(problem, old, [], body, load_problem_images=load)
    load.assert_not_called()
    assert 'visual_tutoring' not in result['state']
    assert old['visual_tutoring']['status'] == 'completed'
    assert result['response']['action'] == 'complete'
    assert [s['judgement'] for s in result['response']['verification']['steps']] == ['correct'] * len(lines)


def test_missing_table_count_requires_original_even_with_exact_student_solution():
    problem, load = photo(TABLE)
    client = Solver()
    response = run_turn(problem, {}, [], request('submit', *TABLE_WORK),
                        load_problem_images=load, visual_client=client)['response']
    load.assert_called_once()
    assert len(client.contexts) == 1
    assert client.contexts[0]['text_verification'] is None
    assert response['verification']['action'] == 'unsupported'
    assert not response['visual_review']['verified']
    assert len(response['visual_review']['steps']) == 7
    assert '_visual_images' not in problem


@pytest.mark.parametrize('diagram,line', [(True, 'AO=BO=CO'), (False, r'\frac{2}{x+1}=3')])
def test_drawings_and_ambiguous_handwritten_denominators_still_reach_vision(diagram, line):
    problem, load = photo(CIRCLE)
    body = dict(request('submit', line), work_input_mode='handwriting', notebook=[page(diagram=diagram)])
    with patch('app.tutor.visual_service.run_visual_turn') as visual:
        run_turn(problem, {}, [], body, load_problem_images=load, visual_client=Solver())
    load.assert_called_once()
    visual.assert_called_once()
    images = visual.call_args.args[0]['_visual_images']
    assert len([i for i in images if i['kind'] == 'student_work']) == 1
    assert images[0]['id'] == 'source'


def test_unconfirmed_or_uncertain_work_is_never_promoted_to_proof():
    problem, load = photo(ABS)
    body = request('submit', *ABS_WORK)
    body['steps'][2]['state'] = 'uncertain'
    response = run_turn(problem, {}, [], body, load_problem_images=load)['response']
    assert response['action'] == 'ask_confirmation'
    assert response['verification']['earliest_unresolved_step_id'] == 's3'
    load.assert_not_called()
    problem['target_confirmed'] = False
    client = Solver()
    response = run_turn(problem, {}, [], request('submit', *ABS_WORK),
                        load_problem_images=load, visual_client=client)['response']
    assert response['action'] == 'ask_confirmation' and not client.contexts


def test_different_changes_to_constants_are_not_described_as_equal():
    model = Model()
    response = run_turn({'target_text': '6p+9=2p-7'}, {}, [], request('hint', '6p+7=2p-11'),
                        model_client=model)['response']
    assert not model.calls
    assert '왼쪽 상수항은 2만큼 줄었' in response['message']
    assert '오른쪽 상수항은 4만큼 줄었' in response['message']


@pytest.mark.parametrize('equation,question,explanation', [
    ('7-3(2x-1)=4x-20', '괄호 안에 -1이 있는데 왜 전개하면 +3이 되나요?', '(-3) × (-1) = 3'),
    ('2-4(3u-2)=5', '-4에 -2를 곱하면 -8 아닌가요?', '(-4) × (-2) = 8'),
    ('(4k+2)/3=(k-1)/2+1/6', '양변에 6을 곱할 때 오른쪽 마지막 1/6에도 곱하나요?', '6 × (1/6) = 1'),
])
def test_grounded_follow_up_only_computes_the_term_asked_about(equation, question, explanation):
    model = Model()
    result = run_turn({'target_text': equation}, {}, [], dict(request('more_help'), student_text=question),
                      model_client=model)
    assert not model.calls and not result['state']['answer_revealed']
    assert explanation in result['response']['message']


@pytest.mark.parametrize('answer', ['y = -3x + 11', 'y+3x=11', 'f(x)=-3x+11'])
def test_hint_cannot_give_the_line_equation(answer):
    question = '기울기가 -3이고 점 (2,5)를 지나는 일차함수의 식을 구하여라.'
    body = dict(request('more_help', 'b=11'), student_text='다른 형태의 식도 쓸 수 있나요?')
    result = run_turn({'target_text': question}, {}, [], body, model_client=Model(answer + '입니다.'))
    assert result['response']['output_guard'] == 'terminal_answer_removed'
    assert answer not in result['response']['message']
    assert not result['state']['answer_revealed']
