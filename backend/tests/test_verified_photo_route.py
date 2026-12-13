"""확인한 원문과 서버가 저장한 정규화 식 사이의 검증 경계."""

from unittest.mock import patch

import pytest

from app.tutor.problem_target import analyze_target
from app.tutor.session_service import run_turn
from app.tutor.visual_classification import METHOD, POLICY, classification_key
from test_notebook_tutor import page
from test_selective_tutor import photo
from test_tutor_policy import request
from test_verified_tutor_paths import no_inference


EQUATION = '다음 방정식을 푸시오. 2x + 1 = 7'


def normalized_photo(source=EQUATION):
    # tutor_sessions.create keeps both the confirmed body and its parsed target.
    problem, load = photo(analyze_target(source)['normalized_text'])
    problem.update(source_text=source, target_input_text=source)
    return problem, load


@pytest.mark.parametrize('source, lines', [
    (EQUATION, ('2x=6', 'x=3')),
    (r'일차방정식 \frac12 x+1=3의 해는?', ('x/2=2', 'x=4')),
    ('다음 식을 계산하여라. 2x+1+x+3', ('3x+4',)),
    ('다음을 계산하여라. 5-3', ('2',)),
    ('3 + (2 - 5)의 값을 구하시오.', ('3+(-3)=0',)),
    ('x=3일 때, 2x+1의 값을 구하여라.', ('2×3+1=7', '7')),
    ('다음 수를 작은 수부터 차례로 나열하여라. -0.5, 0, -1.25', ('-1.25, -1/2, 0',)),
])
def test_confirmed_single_target_uses_verified_rows_without_loading_original(source, lines):
    problem, load = normalized_photo(source)
    problem['type_match'] = {'method': METHOD, 'crosscheck': {
        'policy_version': POLICY, 'input_key': classification_key(problem),
        'status': 'agreed', 'observation': {'representation': 'text'}}}
    body = dict(request('submit', *lines), notebook=[page()], work_input_mode='handwriting')
    result = no_inference(problem, body, load_problem_images=load)
    load.assert_not_called()
    assert result['state']['solved'] and not result['state']['assisted']
    rows = result['response']['verification']['steps']
    assert [(row['text'], row['judgement']) for row in rows] == [(line, 'correct') for line in lines]


def test_normalized_photo_shows_local_first_error_before_later_corrections():
    problem, load = normalized_photo()
    result = no_inference(problem, request('submit', '2x=6', 'x=4', 'x=3'), load_problem_images=load)
    feedback = result['response']['step_feedback']
    assert [item['status'] for item in feedback] == ['correct', 'first_error', 'review']
    assert not result['state']['solved']
    load.assert_not_called()


def test_normalized_photo_preserves_assessment_rules():
    problem, load = normalized_photo()
    problem['attempt_mode'] = 'independent'
    wrong = no_inference(problem, request('submit', '2x=6', 'x=4', 'x=3'), load_problem_images=load)
    assert wrong['response']['verification']['first_error_step_id'] == 's2'
    assert not wrong['state']['independent_verified']
    answer = no_inference(problem, request('submit', 'x=3'), load_problem_images=load)
    assert not answer['state']['independent_verified']
    complete = no_inference(problem, request('submit', '2x=6', 'x=3'), load_problem_images=load)
    assert complete['state']['independent_verified']
    load.assert_not_called()


def require_original_review(problem, load, body):
    with patch('app.tutor.visual_service.run_visual_turn') as review:
        run_turn(problem, {}, [], body, load_problem_images=load)
    review.assert_called_once()
    load.assert_called_once()


@pytest.mark.parametrize('changes', [
    {'source_text': '3x + 1 = 10의 해는?', 'target_input_text': '3x + 1 = 10의 해는?'},
    {'target_input_text': '2x+1=7'},
    {'target_choice_id': 'subquestion-1'},
    {'visual_context': {'kind': '표', 'confirmed_conditions': '추가 조건'}},
    {'visual_selection': {'choices': {'table': 'first'}}},
    {'type_match': {'crosscheck': {'status': 'conflict'}}},
    {'type_match': {'crosscheck': {'status': 'pending'}}},
])
def test_different_input_or_pending_conditions_require_review(changes):
    problem, load = normalized_photo()
    problem.update(changes)
    require_original_review(problem, load, request('submit', '2x=6', 'x=3'))


@pytest.mark.parametrize('changes', [
    {'input_version_number': 2},
    {'input_version_number': None},
    {'visual_conditions': [{'statement': '그림의 각도'}]},
    {'visual_routing': {'groups': [{'id': 'graph'}]}},
    {'visual_content_assessment': {'content_type': 'mixed'}},
])
def test_visual_evidence_or_missing_version_requires_review(changes):
    problem, load = normalized_photo()
    problem['visual_problem_package'].update(changes)
    require_original_review(problem, load, request('submit', '2x=6', 'x=3'))


@pytest.mark.parametrize('body', [
    request('hint', '2x=6'),
    request('submit', '다른 식으로 풀었어요'),
    dict(request('submit', '2x=6'), student_text='그림을 확인해 주세요.'),
    dict(request('submit', '2x=6'), notebook=[page(diagram=True)], work_input_mode='handwriting'),
])
def test_visual_requests_and_unsupported_work_keep_their_review_route(body):
    problem, load = normalized_photo()
    require_original_review(problem, load, body)


@pytest.mark.parametrize('uncertain', ['target', 'step'])
def test_unconfirmed_input_does_not_establish_a_result_or_fetch_the_photo(uncertain):
    problem, load = normalized_photo()
    body = request('submit', '2x=6', 'x=3')
    if uncertain == 'target':
        problem['target_confirmed'] = False
    else:
        body['steps'][0]['state'] = 'uncertain'
    result = no_inference(problem, body, load_problem_images=load)
    assert result['response']['action'] == 'ask_confirmation'
    assert not result['state']['solved']
    load.assert_not_called()
