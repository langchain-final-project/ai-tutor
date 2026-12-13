"""문항 번호나 외부 모델에 의존하지 않는 계산·힌트·원본 조회 경계."""

from unittest.mock import Mock, patch

import pytest

from app.tutor.problem_target import analyze_target
from app.tutor.session_service import run_turn
from test_notebook_tutor import page
from test_selective_tutor import photo
from test_tutor_policy import request


def no_inference(problem, body, **options):
    client = Mock()
    client.generate.side_effect = AssertionError('unexpected model call')
    with patch('app.tutor.session_service._model_context', side_effect=AssertionError('unused prompt')):
        return run_turn(problem, {}, [], body, model_client=client, visual_client=client, text_client=client, **options)


@pytest.mark.parametrize('equation,root,check', [
    ('0.2(4u-3)+0.3=(u+2)/2', 'u=13/3', '19/6'),
    ('1.4-0.2(3v-(v-2))=(v+3)/5', 'v=2/3', '11/15'),
    ('(3w+2)/4-0.25=(w-1)/3', 'w=-7/5', '-4/5'),
    ('0.35(2z+1)-0.5=(z-3)/5', 'z=-9/10', '-39/50'),
    ('2a+3=4a+3', 'a=0', '3'),
])
def test_first_request_uses_checked_solution_without_judging_unreadable_work(equation, root, check):
    body = request('answer', '읽을 수 없는 줄')
    body['steps'][0]['state'] = 'uncertain'
    result = no_inference({'target_text': equation}, body)
    response = result['response']
    assert response['action'] == 'answer' and response['source'] == 'verified_answer'
    assert root in response['message'] and f'양변은 모두 {check}' in response['message']
    assert response['verification']['judgement'] == 'undetermined'
    assert result['state']['answer_revealed'] and not result['state']['solved']
    assert not result['state']['independent_verified']


@pytest.mark.parametrize('target,correct,wrong', [
    ('3+(2-5)', ('3+(-3)=0',), '3+3=6'),
    ('(2*3)÷(4*5)', ('6÷20=3/10',), '6÷20=1/2'),
    ('(2+3)−1의 값을 구하시오.', ('5-1=4',), '5+1=6'),
    (r'\tfrac12+\dfrac{1}4', ('2/4+1/4=3/4',), '1/4+1/4=1/2'),
    (r'일차방정식 \frac12 x+1=3의 해는?', ('x/2=2', 'x=4'), 'x/2=3'),
    ('다음 방정식을 푸시오. 2x+1=7', ('2x=6', 'x=3'), '2x=8'),
    ('방정식 2y+1=7을 풀어라.', ('2y=6', 'y=3'), '2y=8'),
    ('2z+1=7의 해를 구하시오.', ('2z=6', 'z=3'), '2z=8'),
    ('x÷(1/2)=3', ('2x=3', 'x=3/2'), 'x/2=3'),
    ('일차부등식 -2x+1≥7을 푸시오.', ('-2x≥6', 'x≤-3'), 'x≥-3'),
    ('3n-1<8을 풀어라.', ('3n<9', 'n<3'), '3n<7'),
])
def test_supported_notation_checks_every_step_and_preserves_initial_error(target, correct, wrong):
    problem = {'target_text': target}
    accepted = no_inference(problem, request('submit', *correct))
    assert accepted['state']['solved']
    rejected = no_inference(problem, request('submit', wrong, *correct))
    assert rejected['response']['verification']['first_error_step_id'] == 's1'
    assert not rejected['state']['solved']


@pytest.mark.parametrize('target', ['x÷1/2=3', 'x÷1/2≥3', r'일차방정식 x\div 1/2=3의 해는?'])
def test_ambiguous_division_does_not_change_into_a_new_equation(target):
    result = no_inference({'target_text': target}, request('answer'))
    assert result['response']['action'] == 'ask_confirmation'
    assert '분수 전체' in result['response']['message']
    assert not result['state']['answer_revealed']


@pytest.mark.parametrize('target', [
    r'2\frac12x=5', r'\frac123x=2', r'\frac{1}{2}3x=2', '일차방정식 2x+1=7, x>4의 해는?',
    '방정식 2x+3=4이고 y=5일 때 x의 해를 구하시오.', '1 2+3의 값은?', '3(2+1)',
])
def test_ambiguous_boundaries_do_not_collapse_into_one_number_or_equation(target):
    assert analyze_target(target)['status'] == 'open_problem'


@pytest.mark.parametrize('target,question,idea', [
    ('3+(2-5)', '무엇부터 계산하나요?', '가장 안쪽'),
    ('3-6×2', '계산 순서는 어떻게 되나요?', '왼쪽부터'),
    ('1/4+3/8', '왜 통분을 해야 하나요?', '조각의 크기'),
    ('2÷(1/3)', '왜 역수를 곱하나요?', '곱이 1'),
    ('(x+1)/4=(x+2)/6', '분모를 없애려면 양변에 뭘 곱하나요?', '최소공배수는 12'),
    ('2x+1=7', '이항할 때 부호가 왜 바뀌나요?', '양변에서 같은 항'),
])
def test_follow_up_uses_one_grounded_explanation_without_revealing_solution(target, question, idea):
    result = no_inference({'target_text': target}, dict(request('more_help'), student_text=question))
    assert idea in result['response']['message']
    assert result['response']['reason'] == 'verified_concept_follow_up'
    assert not result['state']['answer_revealed'] and not result['state']['attempts']


def test_correct_prefix_avoids_constructing_unused_prompt():
    result = no_inference({'target_text': '2(x+2)=3(x-1)'}, request('hint', '2x+4=3x-3'))
    assert result['response']['source'] == 'verified_next_step'
    assert result['response']['action'] == 'next_step'


@pytest.mark.parametrize('target,work,answer', [
    ('-2x+1≥7', '1단계: -2x≥6', r'정답은 \(x \leq -3\)입니다.'),
    ('x=3일 때, 2x+1의 값을 구하여라.', '풀이: 2×3+1=7', '정답은 7입니다.'),
])
def test_labels_preserve_inline_answers_and_independent_reasoning_requirements(target, work, answer):
    problem = {'target_text': target, 'attempt_mode': 'independent'}
    alone = no_inference(problem, dict(request('submit'), student_text=answer))
    assert not alone['state']['solved']
    assert alone['response']['verification']['steps'][0]['text'] == answer
    full = no_inference(problem, request('submit', work, answer))
    assert full['state']['independent_verified']
    assert [step['text'] for step in full['response']['verification']['steps']] == [work, answer]


def test_layout_spaces_and_notebook_fraction_do_not_change_a_request_for_the_problem_answer():
    problem, load = photo('2x+1=7')
    problem['source_text'] = '2x + 1\n= 7'
    body = dict(request('answer', r'\frac{1}{x+2}=3'), notebook=[page()], work_input_mode='handwriting')
    result = no_inference(problem, body, load_problem_images=load)
    load.assert_not_called()
    assert 'x=3' in result['response']['message']
    assert result['state']['last_notebook']['pages'][0]['sha256'] == body['notebook'][0]['sha256']


@pytest.mark.parametrize('changed', ['digits', 'facts', 'conditions'])
def test_unmatched_digits_or_positive_evidence_still_require_the_source(changed):
    problem, load = photo('12x+1=7')
    package = problem['visual_problem_package']
    if changed == 'digits':
        problem['source_text'] = '1 2x+1=7'
    else:
        package.update(visuals=[], vision_input_required=False,
                       visual_content_assessment={'content_type': 'text_only', 'vision_input_required': False})
        if changed == 'facts':
            package['visual_content_assessment']['visual_facts'] = ['표 안의 조건']
        else:
            package['visual_conditions'] = [{'statement': '사진에서 확인할 조건'}]
    with patch('app.tutor.visual_service.run_visual_turn') as review:
        run_turn(problem, {}, [], request('answer'), load_problem_images=load)
    load.assert_called_once()
    review.assert_called_once()


def test_uncertain_input_without_notebook_does_not_fetch_photo_to_ask_for_confirmation():
    problem, load = photo('오른쪽 그림에서 점선의 길이를 구하여라.')
    body = request('submit', '3cm')
    body['steps'][0]['state'] = 'uncertain'
    result = no_inference(problem, body, load_problem_images=load)
    load.assert_not_called()
    assert result['response']['action'] == 'ask_confirmation'
