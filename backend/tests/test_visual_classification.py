"""Visual type decisions must not silently relabel recommendations or reviews."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.db import tutor_sessions
from app.db.help_reviews import type_reference
from app.db.submissions import confirm_input_version, create_text_submission, submission_connection
from app.tutor.bank_recommendations import recommendations
from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.learning_evidence import build_learning_evidence
from app.tutor.learning_catalog import POLICY_VERSION
from app.tutor.learning_profile import resolve_learning_profile
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_classification import (
    VisualClassification, classification_blocked, classification_context,
    needs_visual_classification, reconcile_classification, reference_for_problem,
)
from app.tutor.visual_service import public_state
from app.tutor.visual_solver import VisualTutorResponse, VisualTutorFollowupResponse, input_key
from test_tutor_api import problem as source_submission, start as start_source, tutor
from test_visual_tutor import TEXT, Solver, ocr_result, photo, problem, request


GEOMETRY = {'source_topic_code': '7205001', 'source_topic_name': '점과 직선의 위치 관계'}
SCATTER = {'source_topic_code': '9207025', 'source_topic_name': '산점도와 상관관계'}
G_SCOPE = {'grade': 1, 'semester': 2, 'unit_code': '05', 'unit_name': '기본 도형'}
S_SCOPE = {'grade': 3, 'semester': 2, 'unit_code': '07', 'unit_name': '통계'}


def visual_problem():
    value = problem()
    value['type_match'] = {'status': 'classified', 'method': 'retrieval',
        'selected_type': dict(GEOMETRY), 'scope': dict(G_SCOPE),
        'candidates': [dict(GEOMETRY), dict(SCATTER)]}
    return value


def bank():
    return SimpleNamespace(catalog={GEOMETRY['source_topic_code']: GEOMETRY['source_topic_name'],
                                   SCATTER['source_topic_code']: SCATTER['source_topic_name']},
        scopes={GEOMETRY['source_topic_code']: G_SCOPE, SCATTER['source_topic_code']: S_SCOPE},
        data_version='test-catalog')


def observation(**changes):
    value = {'status': 'ready', 'representation': 'geometry', 'grade': 1, 'semester': 2,
        'unit_code': '05', 'concept_name': '점과 직선', 'task': '점과 직선의 관계를 판단한다.',
        'candidate_topic_code': GEOMETRY['source_topic_code'],
        'evidence': ['PRIVATE_CLASSIFICATION_EVIDENCE'], 'image_ids': ['source']}
    return VisualClassification.model_validate({**value, **changes})


def reconcile(value, result):
    return reconcile_classification(value, result, classification_context(value, bank()), image_ids={'source'})


def test_visual_pending_hides_even_a_strong_selected_type_until_image_review():
    value = visual_problem()
    reference = reference_for_problem(value)
    assert reference['selected_type'] is None and reference['scope'] is None
    assert reference['crosscheck']['status'] == 'pending'
    assert reference['classifier_reference']['selected_type'] == GEOMETRY
    assert classification_blocked(value)
    assert reference_for_problem({**value, 'type_match': reference}) == reference


def test_agreement_selects_only_the_server_owned_name_and_keeps_it_provisional():
    value = visual_problem()
    reference = reconcile(value, observation())
    assert reference['selected_type'] == GEOMETRY
    assert reference['crosscheck']['status'] == 'agreed'
    assert reference['is_provisional'] and not reference['crosscheck']['verified']
    assert not classification_blocked({**value, 'type_match': reference})


def test_confident_geometry_candidate_is_corrected_to_a_real_scatterplot_catalog_type():
    value = visual_problem()
    reference = reconcile(value, observation(representation='scatterplot', grade=3, semester=2,
        unit_code='07', concept_name='산점도와 상관관계', candidate_topic_code=SCATTER['source_topic_code']))
    assert reference['crosscheck']['status'] == 'corrected'
    assert reference['selected_type'] == SCATTER and reference['scope'] == S_SCOPE
    assert reference['classifier_reference']['selected_type'] == GEOMETRY


def test_no_prior_selection_allows_an_existing_candidate_chosen_from_the_image():
    value = visual_problem()
    value['type_match']['selected_type'] = None
    reference = reconcile(value, observation(representation='scatterplot', grade=3, semester=2,
        unit_code='07', candidate_topic_code=SCATTER['source_topic_code']))
    assert reference['crosscheck']['status'] == 'agreed'
    assert reference['selected_type'] == SCATTER


@pytest.mark.parametrize('code', ['9207999'])
def test_missing_or_invented_bank_type_does_not_create_a_type_or_recommendation(code):
    value = visual_problem()
    value['type_match']['selected_type'] = None
    reference = reconcile(value, observation(representation='scatterplot', grade=3, semester=2,
        unit_code='07', candidate_topic_code=code))
    value['type_match'] = reference
    assert reference['crosscheck']['status'] == 'unmapped'
    assert type_reference({'type_match': reference}, value) == (None, None)
    assert recommendations(None, {'type_match': reference}, value, 'owner', None) is None
    with pytest.raises(ValueError, match='시각 유형'):
        resolve_learning_profile(value)


def test_scatterplot_cannot_be_mapped_to_a_mean_type_in_the_same_statistics_unit():
    value = visual_problem()
    value['type_match']['selected_type'] = None
    matcher = bank()
    matcher.catalog[SCATTER['source_topic_code']] = '평균 구하기'
    reference = reconcile_classification(value, observation(representation='scatterplot', grade=3,
        semester=2, unit_code='07', candidate_topic_code=SCATTER['source_topic_code']),
        classification_context(value, matcher), image_ids={'source'})
    assert reference['crosscheck']['status'] == 'unmapped'


@pytest.mark.parametrize('changes', [
    {'status': 'uncertain'}, {'image_ids': ['ink-image-p1']},
    {'image_ids': ['nonexistent']}, {'evidence': [' ']}, {'grade': None},
])
def test_uncertain_or_student_image_evidence_cannot_confirm_a_type(changes):
    assert reconcile(visual_problem(), observation(**changes))['crosscheck']['status'] == 'uncertain'


def test_catalog_outage_does_not_promote_a_raw_terra_code():
    value = visual_problem()
    reference = reconcile_classification(value, observation(), classification_context(value), image_ids={'source'})
    assert reference['crosscheck']['status'] == 'catalog_unavailable'


def test_text_problem_and_student_diagram_alone_keep_existing_classification():
    value = {'target_text': 'x+1=2', 'type_match': {'selected_type': GEOMETRY},
             '_visual_images': [{'id': 'ink-p1', 'kind': 'student_work'}]}
    assert not needs_visual_classification(value)
    assert classification_context(value, bank()) is None
    assert reference_for_problem(value) == value['type_match']
    assert not classification_blocked(value)


def test_text_only_image_package_does_not_trigger_visual_classification():
    value = visual_problem()
    value['visual_problem_package'] = {'visual_content_assessment': {
        'content_type': 'text_only', 'vision_input_required': False}, 'vision_input_required': False}
    assert not needs_visual_classification(value)


def test_image_or_subquestion_changes_invalidate_an_earlier_agreement():
    value = visual_problem()
    value['type_match'] = reconcile(value, observation())
    value['target_input_text'] = '다른 소문항의 넓이를 구하여라.'
    assert reference_for_problem(value)['crosscheck']['status'] == 'pending'
    assert classification_blocked(value)


def test_context_is_catalog_metadata_not_reference_answers_or_student_work():
    value = visual_problem()
    value['type_match']['candidates'].append({'source_topic_code': '9999999', 'source_topic_name': '위조 유형'})
    context = classification_context(value, bank())
    assert len(context['candidate_types']) == 2
    assert '위조 유형' not in json.dumps(context, ensure_ascii=False)
    assert all(set(item) == {'source_topic_code', 'source_topic_name', 'scope'} for item in context['candidate_types'])


def test_conflict_suppresses_type_attribution_even_with_a_saved_learning_context():
    value = visual_problem()
    value['type_match'] = reconcile(value, observation(status='uncertain'))
    evidence = build_learning_evidence({'type_match': value['type_match'],
        'learning_context': {'type_code': GEOMETRY['source_topic_code'],
                             'adaptive': {'concept_ids': ['incorrect-prior-concept']}}, 'state': {}})
    assert evidence['mapping']['type_code'] is None
    assert evidence['mapping']['concept_ids'] == []
    assert evidence['mapping']['status'] == 'unknown'


class ClassifyingSolver(Solver):
    def __init__(self, classification=None):
        super().__init__()
        self.classification = classification or observation()

    def generate(self, value, context):
        generated = super().generate(value, context)
        generated['result']['classification'] = self.classification.model_dump()
        return generated


def test_classification_uses_the_existing_solve_call_and_saves_private_evidence():
    value = visual_problem()
    value['_visual_type_context'] = classification_context(value, bank())
    solver = ClassifyingSolver()
    outcome = run_turn(value, initial_state(), [], request(), visual_client=solver)
    assert len(solver.contexts) == 1
    assert solver.contexts[0]['visual_type_context']['catalog_available']
    review = outcome['state']['_visual_type_review']
    assert review['input_key'] == input_key(value)
    assert review['type_match']['crosscheck']['status'] == 'agreed'
    assert review['observation']['evidence'] == ['PRIVATE_CLASSIFICATION_EVIDENCE']
    public = json.dumps({'state': public_state(outcome['state']), 'response': outcome['response']})
    assert 'PRIVATE_CLASSIFICATION_EVIDENCE' not in public
    assert outcome['state']['goal_concept'] == GEOMETRY['source_topic_name']


def test_curated_problem_image_without_a_handwriting_diagram_is_also_reviewed():
    value = visual_problem()
    value.pop('visual_problem_package')
    value['geometry_image'] = {'question_id': 'curated', 'sha256': value['_visual_images'][0]['sha256']}
    value['_visual_type_context'] = classification_context(value, bank())
    solver = ClassifyingSolver()
    checked = run_turn(value, initial_state(), [], request(), visual_client=solver)
    assert len(solver.contexts) == 1
    assert checked['state']['_visual_type_review']['type_match']['crosscheck']['status'] == 'agreed'


def test_pending_type_still_checks_the_active_attempt_before_skipping_review_credit(monkeypatch):
    from app.db import learning_paths
    from app.db.solution_records import ConflictError
    def changed(*args, **kwargs):
        raise ConflictError('activity changed')
    monkeypatch.setattr(learning_paths, 'require_active_attempt', changed)
    with pytest.raises(ConflictError, match='activity changed'):
        learning_paths.record_tutor_result(None, owner_id='owner', session_id=1, intent='submit',
            result={'state': {}, 'response': {}}, type_pending=True)


@pytest.mark.parametrize('model', [VisualTutorResponse, VisualTutorFollowupResponse])
def test_live_strict_response_schemas_require_nullable_classification(model):
    schema = model.model_json_schema()
    assert 'classification' in schema['required']
    assert schema['properties']['classification']['anyOf'][-1] == {'type': 'null'}
    assert set(schema['$defs']['VisualClassification']['properties']) == set(
        schema['$defs']['VisualClassification']['required'])


@pytest.mark.parametrize('conflict', [False, True])
def test_api_persists_crosscheck_and_retry_does_not_call_the_model_twice(tutor, monkeypatch, conflict):
    database, app, client, runner, owner = tutor
    matcher = BankTypeMatcher([dict(id='visual-reference', question_text=TEXT, figure_text=None,
        source_topic_code=GEOMETRY['source_topic_code'], source_topic_name=GEOMETRY['source_topic_name'], **G_SCOPE)])
    monkeypatch.setattr('app.submission_api.get_unit_matcher', lambda _: matcher)
    monkeypatch.setattr('app.tutor_api.get_unit_matcher', lambda _: matcher)
    monkeypatch.setattr(tutor_sessions, 'get_unit_matcher', lambda _: matcher)

    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': ocr_result()}

    app.state.ocr_jobs.pipeline_factory = Pipeline
    uploaded = client.post('/submissions/photo', files={'files': ('figure.png', photo(), 'image/png')})
    assert uploaded.status_code == 201, uploaded.text
    sid = uploaded.json()['id']
    assert client.post(f'/submissions/{sid}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f'/submissions/{sid}/confirm', json={'content_text': TEXT, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{sid}/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'], 'target_text': TEXT})
    assert started.status_code == 201, started.text
    session = started.json()
    assert session['type_match']['crosscheck']['status'] == 'pending'
    assert session['type_match']['selected_type'] is None
    classified = observation(representation='scatterplot', grade=3, semester=2, unit_code='07',
        candidate_topic_code=None) if conflict else observation()
    solver = ClassifyingSolver(classified)
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r, visual_client=solver))
    endpoint = f"/tutor-sessions/{session['id']}"
    body = {'request_id': 'visual-type-request-001', 'expected_revision': 0, **request()}
    checked = client.post(endpoint + '/turns', json=body)
    assert checked.status_code == 200, checked.text
    value = checked.json()
    assert value['type_match']['crosscheck']['status'] == ('unmapped' if conflict else 'agreed')
    assert value['type_match']['selected_type'] == (None if conflict else GEOMETRY)
    assert '_visual_type_review' not in value['state']
    assert 'PRIVATE_CLASSIFICATION_EVIDENCE' not in checked.text
    assert client.get(endpoint).json()['type_match'] == value['type_match']
    assert client.post(endpoint + '/turns', json=body).status_code == 200
    assert len(solver.contexts) == 1
    with submission_connection(database) as connection:
        saved = tutor_sessions.saved_problem(connection, session_id=session['id'], owner_id=owner)
        assert saved['type_match']['crosscheck']['status'] == ('unmapped' if conflict else 'agreed')
        private = tutor_sessions.snapshot(connection, session_id=session['id'], owner_id=owner, include_diagnostics=True)
        assert private['state']['_visual_type_review']['observation']['evidence'] == ['PRIVATE_CLASSIFICATION_EVIDENCE']
    if conflict:
        ended = client.post(endpoint + '/end', json={'request_id': 'visual-type-ending-001',
            'expected_revision': value['revision'], 'student_text': '', 'steps': [], 'schedule_review': True})
        assert ended.status_code == 200, ended.text
        assert ended.json()['state']['help_summary']['type_code'] is None
        # Ending the original session cannot start a review schedule.
        assert 'review_plan' not in ended.json()['state']
        available = client.get(endpoint + '/learning-availability').json()
        assert not available['available'] and 'bank_recommendations' not in available
        assert client.get(endpoint + '/learning-path').status_code == 404


def test_confirmed_scatterplot_corrects_a_confident_geometry_candidate():
    value = visual_problem()
    reference = reconcile(value, observation(representation='scatterplot', grade=3, semester=2,
        unit_code='07', concept_name='산점도와 상관관계', candidate_topic_code=SCATTER['source_topic_code']))
    assert reference['crosscheck']['status'] == 'corrected'
    assert reference['selected_type'] == SCATTER and reference['scope'] == S_SCOPE
    assert reference['classifier_reference']['selected_type'] == GEOMETRY


def test_missing_followup_classification_preserves_agreement_for_the_same_input():
    value = visual_problem()
    value['_visual_type_context'] = classification_context(value, bank())
    first = run_turn(value, initial_state(), [], request(), visual_client=ClassifyingSolver())
    next_turn = run_turn(value, first['state'], [], request('submit'), visual_client=Solver())
    assert first['state']['_visual_type_review']['type_match']['crosscheck']['status'] == 'agreed'
    assert next_turn['state']['_visual_type_review'] == first['state']['_visual_type_review']


def test_curated_geometry_assessment_keeps_owned_type_and_deterministic_completion(tutor, monkeypatch):
    database, _, client, runner, owner = tutor
    text = '두 직선이 한 점에서 만난다. 맞꼭지각의 크기는 각각 x°, 53°이다. ∠x의 크기를 구하여라.'
    origin = start_source(client, source_submission(client))
    context = {'type_code': '7205016', 'type_name': '맞꼭지각', 'mode': 'independent'}
    with submission_connection(database, write=True) as connection:
        path_id = connection.execute(
            "INSERT INTO learning_paths (source_session_id,type_code,type_name,phase,policy_version) "
            "VALUES (?,?,?,'independent',?)",
            (origin['id'], context['type_code'], context['type_name'], POLICY_VERSION)).lastrowid
        activity_id = connection.execute(
            "INSERT INTO learning_activities (path_id,catalog_item_id,source_question_id,question_text,target_text,"
            "mode,is_new_question,selection_reason,outcome_json) VALUES (?,'curated','source',?,?,'independent',1,'test','{}')",
            (path_id, text, text)).lastrowid
        submitted = create_text_submission(connection, owner_id=owner, content_text=text)
        submission_id = submitted['submission_id']
        confirm_input_version(connection, submission_id=submission_id, owner_id=owner, expected_version_number=1)
        session = tutor_sessions.create(connection, owner_id=owner, submission_id=submission_id,
            expected_input_version_number=1, target_text=text,
            learning_context={**context, 'path_id': path_id, 'activity_id': activity_id},
            geometry_image={'question_id': 'curated-geometry', 'sha256': 'a' * 64})
        connection.execute('UPDATE learning_activities SET session_id=? WHERE id=?', (session['id'], activity_id))
        connection.execute('UPDATE learning_paths SET current_activity_id=? WHERE id=?', (activity_id, path_id))
        diagnostics = tutor_sessions.snapshot(connection, owner_id=owner, session_id=session['id'], include_diagnostics=True)
    assert diagnostics['type_match']['selected_type']['source_topic_code'] == context['type_code']
    assert 'crosscheck' not in diagnostics['type_match']

    def unexpected(*args, **kwargs):
        pytest.fail('An existing deterministic assessment must not load a curated image for Terra')

    monkeypatch.setattr('app.tutor_api.geometry_image', unexpected)
    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', unexpected)
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r))
    steps = [{'id': 'reason', 'text': '맞꼭지각의 크기는 같으므로 x=53', 'state': 'active'},
             {'id': 'answer', 'text': 'x=53', 'state': 'active'}]
    response = client.post(f"/tutor-sessions/{session['id']}/turns", json={
        'request_id': 'curated-geometry-tool-001', 'expected_revision': 0, **request('submit', steps)})
    assert response.status_code == 200, response.text
    snapshot = response.json()
    assert snapshot['events'][0]['response']['action'] == 'complete'
    assert snapshot['state']['independent_verified']
    assert snapshot['type_match'] is None  # Keep hints about type private during assessment.
    with submission_connection(database) as connection:
        status, outcome = connection.execute('SELECT status,outcome_json FROM learning_activities WHERE id=?',
                                             (activity_id,)).fetchone()
    assert status == 'completed' and json.loads(outcome)['code'] == 'independent_pass'


def test_verified_problem_bank_reference_is_not_replaced_by_an_ocr_crosscheck():
    value = {**visual_problem(), 'bank_reference': {'type_code': GEOMETRY['source_topic_code']},
             'input_confirmation_source': 'problem_bank'}
    assert not needs_visual_classification(value)
    assert reference_for_problem(value) == value['type_match']
    assert not classification_blocked(value)
