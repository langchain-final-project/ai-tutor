"""Ownership, type binding, verified alternatives and observed difficulty."""
import json
from uuid import uuid4

import pytest

from app.db import diagnostics, tutor_sessions
from app.db.learning_evidence import completed_graph_events
from app.db.solution_records import solution_connection
from app.ocr.terra import MODEL
from app.tutor import learning_catalog
from app.tutor.diagnostic import answer_evidence
from app.tutor.frequency_problem import FREQUENCY_TOTAL_TYPE
from app.tutor.learning_evidence import build_learning_evidence, independent_credit
from app.tutor.session_service import run_turn
from app.tutor.step_verifier import _equation
from app.tutor.type_fallback import TerraTypeReviewer, TypeObservation
from app.tutor.unit_type_matcher import get_unit_matcher
from app.tutor.visual_classification import classification_key
from test_diagnostic_learning import item, raw, start as begin_diagnostic, store, submit as answer
from test_learning_paths import independent, learner, next_activity, read, turn, equation_work, start, new_tutor
from test_tutor_api import tutor
from test_visual_tutor import photo, ocr_result, problem as visual_problem

TARGET = ('오른쪽 표는 100 m 달리기 기록을 조사하여 나타낸 도수분포표이다. '
          '16초 이상 18초 미만인 계급에 속하는 학생이 전체의 40%일 때, 전체 학생은 몇 명인지 구하시오.')
CONFIRMED = TARGET + '\n\n[사진에서 확인한 조건]\n16초 이상 18초 미만인 계급의 도수는 12명'


def test_classification_binds_note_without_merging_subquestions():
    parent = {**visual_problem(), 'source_text': CONFIRMED, 'target_text': CONFIRMED}
    session = {**parent, 'target_input_text': TARGET, 'target_text': TARGET}
    assert classification_key(parent) == classification_key(session)
    for changed in ({'source_text': CONFIRMED.replace('12명', '13명')}, {'input_version_number': 2},
                    {'target_input_text': '다른 소문항'}, {'target_choice_id': 'first'},
                    {'visual_problem_package': {**parent['visual_problem_package'], 'selected_region': [1, 2, 3, 4]}}):
        assert classification_key({**session, **changed}) != classification_key(session)
    assert classification_key(dict(session, target_choice_id='first')) != classification_key(
        dict(session, target_choice_id='second'))
    selected = dict(session, visual_selection={'choices': {'table': 'manual'}},
                    visual_context={'confirmed_conditions': '다른 표'})
    assert classification_key(selected) != classification_key(session)


def test_terra_session_retry_uses_the_same_confirmed_notes_once():
    class Transport:
        def generate_response(self, payload):
            value = json.loads(payload['input'][0]['content'][0]['text'])
            assert value['problem_text'] == CONFIRMED
            observation = TypeObservation(status='uncertain', representation='table', grade=None,
                semester=None, unit_code=None, concept_name='도수', task='전체 학생 수', candidate_topic_code=None,
                evidence=['학생이 확인한 도수'], image_ids=[])
            return {'model': MODEL, 'status': 'completed', 'text': observation.model_dump_json()}

    session = {**visual_problem(), 'source_text': CONFIRMED, 'target_input_text': TARGET, 'target_text': TARGET,
               'visual_context': {'confirmed_conditions': CONFIRMED.splitlines()[-1]}}
    for text in (TARGET, CONFIRMED):
        TerraTypeReviewer(Transport()).classify({**session, 'target_text': text}, {}, [])


@pytest.mark.parametrize('retry', [False, True])
def test_confirmed_photo_type_and_retry_reach_the_same_learning_path(tutor, monkeypatch, retry):
    database, app, client, runner, owner_id = tutor
    bank = get_unit_matcher()
    monkeypatch.setattr('app.submission_api.get_unit_matcher', lambda _: bank)
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r))

    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': {**ocr_result(), 'text': TARGET}}

    class Reviewer:
        calls = 0

        def classify(self, problem, context, images):
            self.calls += 1
            assert images and problem['source_text'] == CONFIRMED
            if retry and self.calls == 1:
                raise RuntimeError('temporary type reviewer outage')
            scope = bank.scopes[FREQUENCY_TOTAL_TYPE]
            return TypeObservation(status='ready', representation='table', grade=scope['grade'],
                semester=scope['semester'], unit_code=scope['unit_code'], concept_name='도수분포표',
                task='도수의 총합', candidate_topic_code=FREQUENCY_TOTAL_TYPE,
                evidence=['계급과 도수를 제시한 표'], image_ids=[images[0]['id']])

    reviewer = Reviewer()
    monkeypatch.setattr(TerraTypeReviewer, 'from_env', staticmethod(lambda: reviewer))
    app.state.ocr_jobs.pipeline_factory = Pipeline
    uploaded = client.post('/submissions/photo', files={'files': ('table.png', photo(), 'image/png')})
    submission = f"/submissions/{uploaded.json()['id']}"
    assert client.post(submission + '/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    saved = client.post(submission + '/confirm', json={'content_text': CONFIRMED, 'expected_version_number': 1})
    assert saved.status_code == 200, saved.text
    version = saved.json()['latest_input']['version_number']
    start = {'expected_input_version_number': version, 'target_text': TARGET}
    session = client.post(submission + '/tutor-sessions', json=start).json()
    assert session['type_match']['crosscheck']['status'] in (('pending',) if retry else ('agreed', 'corrected'))
    endpoint = f"/tutor-sessions/{session['id']}"
    if retry:
        assert not client.get(endpoint + '/learning-availability').json()['available']
        refreshed = client.post(submission + '/type-match', json={'expected_version_number': version})
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()['selected_type']['source_topic_code'] == FREQUENCY_TOTAL_TYPE
        assert client.post(submission + '/tutor-sessions', json=start).json()['id'] == session['id']
    assert client.get(endpoint).json()['type_match']['selected_type']['source_topic_code'] == FREQUENCY_TOTAL_TYPE
    solved, payload = turn(client, session['id'], lines=('40%x=12', '30명'))
    assert solved['state']['solved'] and solved['events'][-1]['response']['verification']['completion'] == 'complete'
    assert client.get(endpoint + '/learning-availability').json()['available']
    path = client.post(endpoint + '/learning-path', json={}).json()
    assert path['type']['code'] == FREQUENCY_TOTAL_TYPE
    assert client.post(endpoint + '/turns', json=payload).status_code == 200
    assert reviewer.calls == 1 + int(retry)
    with solution_connection(database) as connection:
        exported, = completed_graph_events(connection, session_id=session['id'], owner_id=owner_id)['events']
        assert exported['mapping']['type_code'] == FREQUENCY_TOTAL_TYPE
        assert exported['verification']['verified_complete']


def test_ai_only_assessment_can_switch_to_a_verifiable_item_without_credit(learner):
    database, _, client, source, _ = learner
    path = independent(client, source)
    sid = path['active_session_id']
    owner_id = client.get('/me').json()['user_id']
    with solution_connection(database, write=True) as connection:
        reservation, _ = tutor_sessions.reserve(connection, owner_id=owner_id, session_id=sid, request={
            'request_id': str(uuid4()), 'expected_revision': 0, 'intent': 'submit',
            'student_text': '', 'steps': [{'id': 's1', 'text': 'x=8', 'state': 'active'}]})
        result = {'state': {**reservation['state'], 'solved': False, 'independent_verified': False,
                            'visual_progress': {'completion': 'complete'}},
                  'response': {'action': 'undetermined', 'reason': 'visual_assessment_ai_review',
                               'tool_supported': False, 'visual_review': {
                                   'current_judgement': 'correct', 'current_completion': 'complete',
                                   'item_reviews': [{'judgement': 'correct', 'complete': True}]},
                               'verification': {'judgement': 'undetermined', 'completion': 'unknown'}}}
        assert tutor_sessions.finish(connection, owner_id=owner_id, session_id=sid,
                                     reservation=reservation, result=result)
    original = client.get(f'/tutor-sessions/{sid}').json()
    assert original['alternative_practice'] and original['can_submit']
    assert not original['state']['solved'] and not original['state']['independent_verified']
    assert 'visual_progress' not in original['state'] and 'visual_progress' not in original['events'][0]['state_after']
    visible = original['events'][0]['response']['visual_review']
    assert visible['judgement'] == 'undetermined' and 'current_judgement' not in visible and not visible['item_reviews']
    with solution_connection(database) as connection:
        event, = completed_graph_events(connection, session_id=sid, owner_id=owner_id)['events']
        assert event['visual_observation']['judgement'] == 'correct'
        assert not event['verification']['verified_complete'] and event['performance'] == 'unknown'
    path = read(client, path)
    assert path['next_action']['available'] and path['next_action']['alternative_practice']
    assert path['status'] == 'in_progress' and path['active_session_id'] == sid
    replacement = next_activity(client, path)
    assert replacement['phase'] == path['phase'] == 'independent'
    assert replacement['review_count'] == 0 and replacement['review_due_at'] is None
    assert replacement['active_session_id'] != sid
    assert replacement['history'][-2]['status'] == 'needs_support'
    assert replacement['history'][-2]['outcome']['independent_verified'] is False
    assert not client.get(f'/tutor-sessions/{sid}').json()['can_submit']
    assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
    target = replacement['history'][-1]['target_text']
    solved, _ = turn(client, replacement['active_session_id'], lines=equation_work(target, _equation(target, 'x')['root']))
    assert solved['state']['independent_verified']
    assert read(client, replacement)['status'] == 'review_scheduled'


def test_help_request_in_text_and_restored_lines_is_not_automatically_help_delivered():
    old = {'id': 's1', 'text': '다음 단계는 어떻게 하나요?', 'state': 'active'}
    first = {'intent': 'submit', 'steps': [old], 'state_after': {'last_steps': [old]},
             'response': {'action': 'ask_confirmation'}}
    second = {'intent': 'submit', 'student_text': '여기까지 맞나요?', 'steps': [old],
              'response': {'action': 'work_confirmation'}}
    evidence = build_learning_evidence({'events': [first, second], 'state': {}})
    assert evidence['help']['help_requested'] and evidence['help']['text_help_request_count'] == 1
    assert not evidence['help']['assistance_recorded']
    first['response']['action'] = 'guide'
    assert build_learning_evidence({'events': [first, second], 'state': {}})['help']['assistance_recorded']


def test_help_requested_in_text_is_consistent_on_retry_and_across_exports(learner):
    database, _, client, source, _ = learner
    sid = source['id']
    owner_id = client.get('/me').json()['user_id']
    endpoint = f'/tutor-sessions/{sid}/turns'
    payload = {'request_id': str(uuid4()), 'expected_revision': 0, 'intent': 'submit',
               'student_text': '다음은 어떻게 하나요?', 'steps': [{'id': 's1', 'text': '2x=14'}],
               'schedule_review': True}
    for _ in range(2):
        response = client.post(endpoint, json=payload)
        assert response.status_code == 200, response.text
        state = response.json()['state']
        assert state['help_summary']['request_count'] == 1
        assert state['help_summary']['help_requested'] and state['assisted']
    with solution_connection(database) as connection:
        scope = {'session_id': sid, 'owner_id': owner_id}
        session = tutor_sessions.learning_evidence(connection, **scope)
        graph, = completed_graph_events(connection, **scope)['events']
    for evidence in (session, graph):
        assert evidence['help']['text_help_request_count'] == 1
        assert evidence['help']['help_requested'] and evidence['help']['hint_response_count'] == 1
    assert not graph['attempt_history']['independent_verified']


def test_independent_credit_requires_full_proof_and_no_help():
    state = {'solved': True, 'independent_verified': True}
    response = {'action': 'complete', 'tool_supported': True,
                'verification': {'judgement': 'correct', 'completion': 'complete'}}
    assert independent_credit('independent', 'submit', state, response)
    for flag in ('assisted', 'answer_revealed', 'hint_count', 'photo_explanations_viewed'):
        assert not independent_credit('independent', 'submit', dict(state, **{flag: 1}), response)
    assert not independent_credit('practice', 'submit', state, response)
    assert not independent_credit('review', 'submit', state, dict(response, tool_supported=False))
    response['verification']['earliest_unresolved_step_id'] = 's1'
    assert not independent_credit('review', 'submit', state, response)


@pytest.mark.parametrize('effective,correct,expected', [(2, True, 2), (2, False, 1), (None, True, 5)])
def test_only_served_difficulty_becomes_evidence(store, effective, correct, expected):
    state = begin_diagnostic(store)
    current = raw(store, state)
    current['types']['7103047']['level'] = 5
    difficulty = {'requested_level': 5, 'effective_level': effective, 'basis': 'test'}
    current['current'] = {**item(3), 'diagnostic_difficulty': difficulty}
    diagnostics._save(store, 'a', current, current['revision'])
    state = diagnostics.snapshot(store, owner_id='a', assessment_id=state['id'])
    updated = answer(store, state, '3' if correct else '9')
    assert updated['types'][0]['level'] == expected
    assert updated['last_result']['effective_level'] == effective
    saved = raw(store, updated)['events'][-1]['evidence']
    assert saved['assessment']['difficulty'] == difficulty
    assert saved['outcome']['independent_verified'] is None


def test_level_test_bank_label_is_distinct_from_progression_stage():
    source = {**item(2), 'difficulty': {'basis': 'bank_source_level', 'level': 3}}
    evidence = answer_evidence(assessment_id='test', owner_id='owner', item=source,
                               event_id='round-1', mode='level_test', correct=True)
    assert evidence['assessment']['difficulty'] == {
        'basis': 'bank_source_level', 'source_level': 3, 'effective_level': None}
    assert evidence['outcome']['independent_verified'] is None


def test_tutor_preserves_issued_bank_difficulty_after_catalog_change(learner, monkeypatch):
    database, _, client, source, _ = learner
    owner = client.get('/me').json()['user_id']
    path = start(client, source)
    row = {'id': 'bank-test', 'source_id': 'fresh-bank', 'question_filename': None, 'question_text': '3x+2=20',
           'source_topic_code': path['type']['code'], 'source_topic_name': '일차방정식', 'source_difficulty': 2}
    issued = learning_catalog._item(row, row['question_text'])
    index = learning_catalog.CatalogIndex([issued])
    monkeypatch.setattr(learning_catalog, 'recommendation_index', lambda _: (index, None))
    practice = next_activity(client, path)
    sid = practice['active_session_id']
    assert practice['history'][-1]['source_question_id'] == row['id']
    issued['source_difficulty'] = 3
    turn(client, sid, lines=('3x=18', 'x=6'))
    with solution_connection(database) as connection:
        graph, = completed_graph_events(connection, session_id=sid, owner_id=owner)['events']
        evidence = tutor_sessions.learning_evidence(connection, session_id=sid, owner_id=owner)
    for result in (graph, evidence):
        assert result['mapping']['difficulty'] == 2
        assert result['mapping']['difficulty_basis'] == 'bank_source_level'


def test_ai_reviewed_source_can_start_verifiable_practice_without_promoting_mapping(learner, approved_visual_type):
    database, _, client, _, _ = learner
    owner = client.get('/me').json()['user_id']
    approved_visual_type('7103047')
    source = new_tutor(client, '일차방정식의 해를 구할 때 등식의 성질을 어떻게 이용하는지 설명하시오.')
    sid = source['id']
    assert source['type_match']['crosscheck']['status'] in {'agreed', 'corrected'}
    with solution_connection(database, write=True) as connection:
        reservation, _ = tutor_sessions.reserve(connection, owner_id=owner, session_id=sid, request={
            'request_id': str(uuid4()), 'expected_revision': 0, 'intent': 'submit',
            'student_text': '', 'steps': [{'id': 's1', 'text': '양변에 같은 수를 뺀다.', 'state': 'active'}]})
        result = {'state': {**reservation['state'], 'solved': False, 'independent_verified': False,
                            'visual_tutoring': {'status': 'completed'}},
                  'response': {'action': 'tutor_complete', 'tool_supported': False,
                               'verification': {'judgement': 'undetermined', 'completion': 'unknown'}}}
        assert tutor_sessions.finish(connection, owner_id=owner, session_id=sid,
                                     reservation=reservation, result=result)
    assert client.get(f'/tutor-sessions/{sid}').json()['alternative_practice']
    assert client.get(f'/tutor-sessions/{sid}/learning-availability').json()['available']
    practice = next_activity(client, start(client, source))
    assert practice['phase'] == 'practice' and practice['type']['code'] == '7103047'
    with solution_connection(database) as connection:
        graph, = completed_graph_events(connection, session_id=sid, owner_id=owner)['events']
    assert graph['mapping']['status'] == 'provisional'
    assert not graph['verification']['verified_complete'] and graph['performance'] == 'unknown'
