"""교정한 계산식의 검토 표시와 독립 성공 판정을 구분한다."""

import json

import pytest

from app.db.tutor_sessions import _turn_events
from app.tutor.session_service import run_turn
from app.tutor.step_feedback import STEP_FEEDBACK_POLICY, attach_step_feedback
from app.tutor.visual_policy import numeric_checks
from test_step_feedback import ai_response, statuses
from test_visual_tutor import Solver, problem, request


class CorrectedReview(Solver):
    def generate(self, problem, context):
        output = super().generate(problem, context)
        result = output['result']
        result['solution']['final_answer'] = '8 cm'
        review = result['review']
        review.update(completion='complete', judgement='incorrect', first_error_step_id='s13')
        review['steps'][-2].update(role='final_answer', judgement='incorrect', superseded_by_step_id='s14')
        review['steps'][-1].update(role='final_answer')
        return output


def submission(answer='8'):
    steps = [
        {'id': 's12', 'state': 'active', 'text': r'=\frac{2}{3}\times12', 'source': 'photo'},
        {'id': 's13', 'state': 'active', 'text': '=4.', 'source': 'photo'},
        {'id': 's14', 'state': 'active', 'text': r'\frac{2}{3}\times12=' + answer, 'source': 'corrected'},
    ]
    return dict(request('submit', steps), work_input_mode='handwriting')


@pytest.mark.parametrize('answer, expected', [
    ('8', ['ai_correct', 'unreviewed', 'ai_correct']),
    ('9', ['ai_correct', 'ai_incorrect', 'review']),
])
def test_photo_with_corrected_last_step_does_not_grant_mastery(answer, expected):
    item = problem()
    text = ('물이 가득 차 있는 원기둥 모양의 그릇에 반지름의 길이가 12 cm인 쇠공을 넣었다가 '
            '다시 꺼냈을 때, 그릇에 남아 있는 물의 높이를 구하시오. 쇠공은 그릇에 꼭 맞게 들어간다.')
    item.update(target_text=text, source_text=text)
    result = run_turn(item, {}, [], submission(answer), visual_client=CorrectedReview())
    response = result['response']
    assert response['numeric_checks'][0]['step_id'] == 's14'
    assert (response['action'] == 'tutor_complete') == (answer == '8')
    assert statuses(response) == expected
    assert not result['state']['solved'] and not result['state']['independent_verified']


def test_stored_v3_feedback_is_reconstructed_only_for_practice_display():
    body = submission()
    steps = body['steps']
    response = ai_response(steps)
    response['visual_review']['steps'][1]['superseded_by_step_id'] = 's14'
    response.update(numeric_checks=numeric_checks(steps), step_feedback_policy_version='math-and-ai-review-v3',
                    step_feedback=[{'step_id': 's14', 'status': 'uncertain', 'label': '계산은 맞음 · 조건 확인 필요'}])
    saved = json.dumps(response)
    turn = dict(id=1, request_id='r', request_json=json.dumps(body), status='completed', response_json=saved,
                state_after_json='{}', completed_at='2026-12-14')

    def read(*, hidden=False, diagnostics=False):
        events, _ = _turn_events({}, [turn], hide_diagnostics=hidden, include_diagnostics=diagnostics)
        return events[0]['response']

    refreshed = read()
    assert statuses(refreshed) == ['ai_correct', 'unreviewed', 'ai_correct']
    assert refreshed['step_feedback_policy_version'] == STEP_FEEDBACK_POLICY
    assert 'step_feedback' not in read(hidden=True)
    assert read(diagnostics=True) == response
    assert turn['response_json'] == saved


@pytest.mark.parametrize('change, expected', [
    ({'role': 'question'}, 'unreviewed'),
    ({'role': 'ocr_candidate'}, 'uncertain'),
    ({'judgement': 'undetermined'}, 'uncertain'),
    ({'judgement': 'incorrect'}, 'uncertain'),
    ({'step_id': 'other'}, 'uncertain'),
])
def test_correct_arithmetic_needs_a_matching_positive_opinion(change, expected):
    steps = submission()['steps'][-1:]
    response = ai_response(steps)
    response['numeric_checks'] = numeric_checks(steps)
    response['visual_review']['steps'][0].update(change)
    attach_step_feedback(response, steps)
    assert statuses(response) == [expected]


@pytest.mark.parametrize('fields, review', [
    ({'action': 'ask_confirmation'}, {}),
    ({'reason': 'calculation_scope_conflict'}, {}),
    ({'reason': 'transcription_conflict'}, {}),
    ({}, {'current_completion': 'incomplete'}),
    ({}, {'current_judgement': 'undetermined'}),
    ({}, {'current_first_error_step_id': 's14'}),
])
def test_current_review_must_be_complete_and_uncontested(fields, review):
    steps = submission()['steps'][-1:]
    response = ai_response(steps)
    response.update(numeric_checks=numeric_checks(steps), **fields)
    response['visual_review'].update(review)
    attach_step_feedback(response, steps)
    assert statuses(response) == ['uncertain']
