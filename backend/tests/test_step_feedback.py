"""학생 화면에 내보내는 줄별 판정과 전체 학습 기록의 경계."""

from copy import deepcopy
import json
import sqlite3

import pytest

from app.db.tutor_sessions import _hide_assessment_diagnostics
from app.tutor.session_service import run_turn
from app.tutor.step_feedback import STEP_FEEDBACK_POLICY, attach_step_feedback
from test_selective_tutor import ABS, ABS_WORK, CIRCLE, CIRCLE_WORK, CONFIRMED, TABLE, TABLE_WORK, page, photo
from test_tutor_api import Runner, problem, start, turn, tutor
from test_tutor_policy import PROBLEM, request
from test_tutor_verdict_guard import CENTER, OppositeReview, Solver, center_request, value
from test_verified_tutor_paths import no_inference


def statuses(response):
    rows = response['step_feedback']
    assert all(set(row) == {'step_id', 'status', 'label'} and row['label'].strip() for row in rows)
    return [row['status'] for row in rows]


@pytest.mark.parametrize('target, lines, notes', [
    (ABS, ABS_WORK, ''), (CIRCLE, CIRCLE_WORK, ''), (TABLE, TABLE_WORK, CONFIRMED),
])
def test_trusted_handwriting_uses_math_without_model(target, lines, notes):
    item, load = photo(target, notes)
    body = dict(request('submit', *lines), work_input_mode='handwriting', notebook=[page()])
    result = no_inference(item, body, load_problem_images=load)
    load.assert_not_called()
    assert statuses(result['response']) == ['correct'] * len(lines)
    assert result['state']['solved'] and not result['state']['assisted']


@pytest.mark.parametrize('radius, expected', [
    (8, ['correct'] * 5), (9, ['correct'] * 3 + ['first_error', 'review']),
])
def test_visual_turn_can_show_checked_rows_without_granting_whole_problem_credit(radius, expected):
    body = center_request(radius)
    local = no_inference(dict(PROBLEM, source_text=CENTER, target_text=CENTER), body)
    visual = run_turn(value(CENTER), {}, [], body, visual_client=Solver())
    assert statuses(local['response']) == statuses(visual['response']) == expected
    assert visual['response']['verification']['action'] == 'unsupported'
    assert visual['response']['text_verification']['scope'] == 'confirmed_text_only'
    assert not any(visual['state'][flag] for flag in ('assisted', 'solved', 'independent_verified'))


def test_contradictory_model_and_ocr_never_create_false_errors():
    conflicted = run_turn(value(CENTER), {}, [], center_request(8), visual_client=OppositeReview())
    assert statuses(conflicted['response']) == ['correct'] * 3 + ['uncertain', 'review']
    handwritten = run_turn(value(CENTER), {}, [], center_request(9, 'handwriting'), visual_client=OppositeReview())
    assert set(statuses(handwritten['response'])) <= {'uncertain', 'review'}
    assert handwritten['response']['reason'] == 'transcription_conflict'


def test_confirming_unchanged_transcription_rechecks_the_lines_without_counting_a_hint():
    item, solver = value(CENTER), Solver()
    before = run_turn(item, {}, [], center_request(9, 'handwriting'), visual_client=solver)
    assert statuses(before['response']) == ['uncertain'] * 5
    after = run_turn(item, before['state'], [], center_request(9, 'keyboard'), visual_client=solver)
    assert statuses(after['response']) == ['correct'] * 3 + ['first_error', 'review']
    assert after['state']['hint_count'] == 0 and not after['state']['assisted']


def test_student_and_provider_agreement_cannot_supply_missing_table_conditions():
    item, load = photo(TABLE)
    result = run_turn(item, {}, [], request('submit', *TABLE_WORK), visual_client=Solver(), load_problem_images=load)
    assert set(statuses(result['response'])) <= {'ai_correct', 'uncertain', 'review'}
    assert result['response']['verification']['judgement'] == 'undetermined'
    assert result['response']['visual_review']['verified'] is False
    assert '맞아요' not in result['response']['message']
    assert not result['state']['solved'] and not result['state']['assisted']


@pytest.mark.parametrize('state, expected', [
    ('uncertain', ['correct', 'uncertain', 'review']),
    ('deleted', ['correct', 'correct']),
    ('active', ['correct', 'first_error', 'review']),
])
def test_current_prefix_stops_at_first_problem_in_active_work(state, expected):
    body = request('submit', '2x+4=3x-3', 'x=6', 'x=7')
    body['steps'][1]['state'] = state
    response = no_inference(PROBLEM, body)['response']
    assert statuses(response) == expected
    assert [row['step_id'] for row in response['step_feedback']] == (
        ['s1', 's3'] if state == 'deleted' else ['s1', 's2', 's3'])


def test_same_id_with_different_text_does_not_reuse_proof():
    body = request('submit', '2x+4=3x-3', 'x=7')
    response = no_inference(PROBLEM, body)['response']
    before = deepcopy(response['verification'])
    body['steps'][0]['text'] = '2x+4=3x+3'
    attach_step_feedback(response, body['steps'])
    assert statuses(response) == ['uncertain', 'review']
    assert response['verification'] == before


def ai_response(steps):
    return {'action': 'tutor_complete', 'reason': 'visual_tutoring_complete',
            'verification': {'action': 'unsupported', 'judgement': 'undetermined', 'steps': []},
            'visual_review': {'verified': False, 'judgement': 'correct', 'completion': 'complete',
                              'steps': [{'step_id': step['id'], 'role': 'work', 'judgement': 'correct'}
                                        for step in steps]}}


def test_complete_geometry_ai_review_displays_all_eight_rows_without_creating_proof():
    steps = request('submit', '각 COB=90', '각 COD=a', '각 AOB=5a', '세 각의 합=180',
                    '90+a+5a=180', '6a=90', 'a=15', '각 AOB=75')['steps']
    response = ai_response(steps)
    before = deepcopy(response)
    attach_step_feedback(response, steps, mode='handwriting')
    assert statuses(response) == ['ai_correct'] * 8
    assert all(row['label'] == 'AI 검토: 맞음' for row in response['step_feedback'])
    assert response['verification'] == before['verification']
    assert response['visual_review'] == before['visual_review']
    assert response['step_feedback_policy_version'] == STEP_FEEDBACK_POLICY


@pytest.mark.parametrize('judgement,status', [('undetermined', 'uncertain'), ('incorrect', 'ai_incorrect')])
def test_real_uncertainty_and_ai_errors_still_block_dependent_rows(judgement, status):
    steps = request('submit', '그림 조건', '사용한 관계', '마지막 답')['steps']
    response = ai_response(steps)
    response['visual_review']['steps'][1]['judgement'] = judgement
    attach_step_feedback(response, steps)
    assert statuses(response) == ['ai_correct', status, 'review']


@pytest.mark.parametrize('reason', ['transcription_conflict', 'calculation_scope_conflict', 'visual_conditions_missing'])
def test_ai_positive_does_not_hide_input_or_calculation_conflicts(reason):
    steps = request('submit', '첫 줄', '둘째 줄')['steps']
    response = ai_response(steps)
    response['reason'] = reason
    attach_step_feedback(response, steps)
    assert not any(row['status'].startswith('ai_') for row in response['step_feedback'])


def test_ai_completion_stays_distinct_from_independent_success():
    from test_visual_tutor import Solver as VisualSolver, problem as visual_problem, request as visual_request

    class Complete(VisualSolver):
        def generate(self, problem, context):
            output = super().generate(problem, context)
            output['result']['review'].update(judgement='correct', completion='complete')
            output['result']['review']['steps'][-1]['role'] = 'final_answer'
            return output

    steps = [{'id': 's1', 'text': '마주 보는 변의 길이가 같아요.', 'state': 'active'},
             {'id': 's2', 'text': 'AB=12', 'state': 'active'}]
    result = run_turn(visual_problem(), {}, [], visual_request('submit', steps), visual_client=Complete())
    assert statuses(result['response']) == ['ai_correct', 'ai_correct']
    assert result['response']['action'] == 'tutor_complete'
    assert not result['state']['solved'] and not result['state']['independent_verified']


def test_independent_questions_and_confirmed_arithmetic_only():
    steps = request('submit', '이것은?', '1+1=3', '2+2=5', '그래서 답', '3+3=6', '4+4=7')['steps']
    steps.append({'id': 'ink-image-original', 'state': 'active', 'text': '학생 필기 원본 대조'})
    check = dict(verified=True, scope='numeric_equality_only', judgement='incorrect')
    response = {
        'visual_review': {
            'steps': [{'step_id': 's1', 'role': 'question'},
                      {'step_id': 's2', 'superseded_by_step_id': 's3'},
                      {'step_id': 's3', 'judgement': 'correct'}],
            'item_reviews': [{'step_ids': ['s1', 's2', 's3', 's4']}, {'step_ids': ['s5']}, {'step_ids': ['s6']}],
        },
        'numeric_checks': [dict(check, step_id='s2'), dict(check, step_id='s3'),
                           dict(check, step_id='s5', judgement='correct'),
                           dict(check, step_id='s6', input_source='ocr_transcription', ignored_as_ocr_mismatch=True),
                           dict(check, step_id='s6')],
    }
    attach_step_feedback(response, steps)
    assert statuses(response) == ['unreviewed', 'unreviewed', 'first_error', 'review', 'uncertain', 'uncertain']
    assert '계산은 맞음' in response['step_feedback'][4]['label']
    assert '인식' in response['step_feedback'][5]['label']


@pytest.mark.parametrize('mode', ['independent', 'review'])
def test_no_practice_diagnostics_in_assessment(mode):
    item = dict(PROBLEM, attempt_mode=mode)
    response = no_inference(item, request('submit', '2x+4=3x-3', 'x=7'))['response']
    assert 'step_feedback' not in response
    response['step_feedback'] = [{'step_id': 's1', 'status': 'correct'}]
    _hide_assessment_diagnostics(response)
    assert 'step_feedback' not in response


def test_api_and_legacy_replay_use_saved_evidence_without_writing_or_calling_provider(tutor, monkeypatch):
    database, _, client, runner, _ = tutor
    session = start(client, problem(client))
    url = f"/tutor-sessions/{session['id']}"

    def run(self, item, state, events, body):
        self.calls.append(body)
        return no_inference(item, body)

    monkeypatch.setattr(Runner, '__call__', run)
    body = dict(turn(intent='submit'), student_text='', steps=request('submit', '2x+4=3x-3', 'x=6', 'x=7')['steps'])
    posted = client.post(url + '/turns', json=body)
    assert posted.status_code == 200, posted.text
    response = posted.json()['events'][-1]['response']
    assert statuses(response) == ['correct', 'first_error', 'review']
    expected = response.pop('step_feedback')
    with sqlite3.connect(database) as connection:
        connection.execute('UPDATE tutor_turns SET response_json=? WHERE session_id=?', (json.dumps(response), session['id']))
        connection.commit()
        replay = client.get(url).json()['events'][-1]['response']
        assert replay['step_feedback'] == expected
        stored, = connection.execute('SELECT response_json FROM tutor_turns WHERE session_id=?', (session['id'],)).fetchone()
        assert 'step_feedback' not in json.loads(stored)
        # Already stored legacy yellow labels must also refresh without another model call or DB write.
        legacy = ai_response(body['steps'])
        legacy['step_feedback'] = [{'step_id': step['id'], 'status': 'uncertain', 'label': '풀이 확인 필요'}
                                   for step in body['steps']]
        encoded = json.dumps(legacy)
        connection.execute('UPDATE tutor_turns SET response_json=? WHERE session_id=?', (encoded, session['id']))
        connection.commit()
        replay = client.get(url).json()['events'][-1]['response']
        assert statuses(replay) == ['ai_correct'] * len(body['steps'])
        assert replay['step_feedback_policy_version'] == STEP_FEEDBACK_POLICY
        stored, = connection.execute('SELECT response_json FROM tutor_turns WHERE session_id=?', (session['id'],)).fetchone()
        assert stored == encoded
    assert len(runner.calls) == 1
