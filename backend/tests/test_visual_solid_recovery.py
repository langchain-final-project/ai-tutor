"""Evidence-bound visual retrieval for new and previously reviewed photo problems."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.db import mobile_learning_records
from app.db.submissions import submission_connection
from app.tutor.solver_config import TERRA_MODEL
from app.tutor.visual_classification import (
    classification_context, reconcile_classification, recover_unmapped_type, with_saved_classification,
)
from app.tutor.visual_service import _prepare_terra_type
from app.tutor.visual_solver import input_key
from test_tutor_api import tutor
from test_visual_classification import observation
from test_visual_tutor import ocr_result, photo, problem


TEXT = ('물이 가득 차 있는 원기둥 모양의 그릇에 반지름의 길이가 12 cm인 쇠공을 넣었다가 다시 꺼냈을 때 '
        '남은 물의 높이를 구하시오. 단, 쇠공은 원기둥 모양의 그릇에 꼭 맞게 들어간다.')
SCOPE = dict(grade=1, semester=2, unit_code='07', unit_name='입체도형')
CODE = '7207099'  # Synthetic catalog, not the production identifier.
NAME = '원기둥에 꼭 맞게 들어가는 구, 원뿔'
IMAGE = 'M1_2_07_00099_00001.png'


def image_review(**changes):
    values = dict(grade=1, semester=2, unit_code='07', representation='geometry',
                  concept_name='구와 원기둥의 부피', task='쇠공을 꺼낸 후 남은 물의 높이 구하기',
                  candidate_topic_code=None)
    return observation(**{**values, **changes})


def catalog(value, *, ambiguous=False):
    names = {f'7207{i:03}': f'그림에 있는 도형의 부피 {i}' for i in range(20)}
    names.update({CODE: NAME, '7207098': '구, 원뿔, 원기둥', '7207097': '입체도형에 꼭 맞게 들어가는 도형'})
    if ambiguous:
        names['7207096'] = '원기둥에 꼭 맞게 들어가는 구의 부피'
    bank = SimpleNamespace(catalog=names, scopes={code: SCOPE for code in names})
    return classification_context(value, bank)


def legacy_state(value, **changes):
    seen = image_review(**changes)
    old = reconcile_classification(value, seen, {'catalog_available': True, 'candidate_types': []},
                                   image_ids=set(seen.image_ids))
    old['crosscheck']['observation'] = seen.model_dump(include={'concept_name', 'task', 'representation'})
    return {'_visual_type_review': {'input_key': input_key(value), 'model': TERRA_MODEL, 'attempted': True,
                                    'observation': seen.model_dump(), 'type_match': old}}


@pytest.mark.parametrize('body', ['쇠공', '구', '원뿔'])
def test_explicit_relation_beats_generic_shapes_and_common_words(body):
    text = TEXT.replace('쇠공', body)
    value = dict(problem(), source_text=text, target_text=text)
    context = catalog(value)
    assert context['candidate_types'][0]['source_topic_code'] == CODE
    seen = image_review(concept_name=body + '와 원기둥의 부피', task='물의 높이 구하기')
    match = reconcile_classification(value, seen, context, image_ids={'source'})
    assert match['selected_type']['source_topic_code'] == CODE
    assert match['is_provisional'] and not match['crosscheck']['verified']


@pytest.mark.parametrize('changes', [
    {'concept_name': '원뿔의 부피'}, {'representation': 'function_graph'}, {'grade': 2},
    {'candidate_topic_code': '7207000'}, {'candidate_topic_code': '7207999'},
    {'image_ids': ['ink-p1']}, {'status': 'uncertain'},
])
def test_review_cannot_override_geometry_or_scope_conflicts(changes):
    value = dict(problem(), source_text=TEXT, target_text=TEXT)
    match = reconcile_classification(value, image_review(**changes), catalog(value), image_ids={'source'})
    assert not match['selected_type']


def test_reversing_the_enclosing_body_does_not_match_the_same_type():
    text = '구에 꼭 맞게 들어가는 원기둥의 부피를 구하시오.'
    value = dict(problem(), source_text=text, target_text=text)
    match = reconcile_classification(value, image_review(task='원기둥의 부피 구하기'),
                                     catalog(value), image_ids={'source'})
    assert not match['selected_type']


def test_explicit_candidate_must_agree_with_the_enclosing_body():
    value = dict(problem(), source_text=TEXT, target_text=TEXT)
    seen = image_review(candidate_topic_code=CODE)
    match = reconcile_classification(value, seen, catalog(value), image_ids={'source'})
    assert match['selected_type']['source_topic_name'] == NAME
    conflicting = image_review(candidate_topic_code='7207098')
    result = reconcile_classification(value, conflicting, catalog(value), image_ids={'source'})
    assert result['crosscheck']['status'] == 'conflict' and not result['selected_type']


def test_old_evidence_can_recover_on_next_turn_without_another_terra_request(monkeypatch):
    value = dict(problem(), source_text=TEXT, target_text=TEXT)
    state, updated = legacy_state(value), {}
    monkeypatch.setattr('app.tutor.inference.measured_classification', lambda *_: pytest.fail('model retry'))
    result = _prepare_terra_type(value, state, updated, {'visual_type_context': catalog(value)})
    assert result['type_match']['selected_type']['source_topic_code'] == CODE
    assert updated['_visual_type_review']['observation'] == state['_visual_type_review']['observation']
    assert not state['_visual_type_review']['type_match']['selected_type']


@pytest.mark.parametrize('case', ['ambiguous', 'new_input', 'invalid', 'unconfirmed', 'other_model',
                                  'conflict', 'review', 'missing_image', 'other_topic', 'no_fit', 'offline'])
def test_never_rebind_ambiguous_stale_or_incomplete_observations(case):
    text = TEXT.replace('꼭 맞게', '여유 있게') if case == 'no_fit' else TEXT
    value = dict(problem(), source_text=text, target_text=text)
    changes = {'missing_image': {'image_ids': ['ink-p1']}, 'other_topic': {'candidate_topic_code': CODE}}
    state = legacy_state(value, **changes.get(case, {}))
    saved = state['_visual_type_review']
    if case == 'new_input':
        value['input_version_number'] += 1
    if case == 'invalid':
        saved['observation'].pop('grade')
    if case == 'unconfirmed':
        value['target_confirmed'] = False
    if case == 'other_model':
        saved['model'] = 'different'
    if case == 'conflict':
        saved['type_match']['crosscheck']['status'] = 'conflict'
    if case == 'review':
        value['attempt_mode'] = 'review'
    current = with_saved_classification(value, state)
    choices = None if case == 'offline' else catalog(value, ambiguous=case == 'ambiguous')
    assert recover_unmapped_type(current, state, lambda *_: choices) is None


@pytest.fixture
def solid_bank(tmp_path, monkeypatch):
    path = tmp_path / 'solids.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('''CREATE TABLE questions(id TEXT, grade INTEGER, semester INTEGER, unit_code TEXT,
            source_topic_code TEXT, source_topic_name TEXT, question_text TEXT, question_filename TEXT)''')
        db.execute("INSERT INTO questions VALUES (?,1,2,'07',?,?,?,?)",
                   (IMAGE, CODE, NAME, '원기둥에 꼭 맞게 들어가는 구의 부피를 구하시오.', IMAGE))
        db.execute("""CREATE VIEW problem_topic_catalog AS SELECT grade, semester, unit_code,
                   '입체도형' AS unit_name, source_topic_code, source_topic_name FROM questions""")
    monkeypatch.setenv('DIDGO_TYPE_BANK_DATABASE', str(path))
    monkeypatch.setattr('app.tutor.bank_recommendations.question_asset', lambda _: ('archive', IMAGE))
    monkeypatch.setattr('app.tutor.bank_assets.question_image', lambda _: photo())
    monkeypatch.setattr('app.student_photo_r2.R2PhotoStore.from_env', staticmethod(lambda: None))
    return path


def test_legacy_review_detail_history_and_open_share_a_read_only_projection(solid_bank, tutor, monkeypatch):
    database, app, client, runner, owner = tutor

    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': {**ocr_result(), 'text': TEXT}}

    app.state.ocr_jobs.pipeline_factory = Pipeline
    monkeypatch.setattr('app.ocr_jobs.read_problem_visuals', lambda content, result, **kw: result)
    upload = client.post('/submissions/photo', files={'files': ('question.png', photo(), 'image/png')})
    url = f"/submissions/{upload.json()['id']}"
    assert client.post(url + '/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(url + '/confirm', json={'content_text': TEXT, 'expected_version_number': 1})
    started = client.post(url + '/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'], 'target_text': TEXT})
    assert started.status_code == 201, started.text
    sid = started.json()['id']
    endpoint = f'/tutor-sessions/{sid}'
    query = 'SELECT problem_json,state_json,revision FROM tutor_sessions WHERE id=?'
    with submission_connection(database, write=True) as db:
        row = db.execute(query, (sid,)).fetchone()
        value, state = map(json.loads, row[:2])
        state.update(legacy_state(value), last_work_fingerprint='work', goal_concept_source='unassigned',
                     visual_tutoring={'status': 'completed', 'input_key': input_key(value),
                                      'work_fingerprint': 'work', 'source': 'ai_review', 'verified': False})
        db.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), sid))
        original = tuple(db.execute(query, (sid,)).fetchone())

    detail = client.get(endpoint).json()
    assert detail['state']['goal_concept'] == NAME and not detail['state']['independent_verified']
    assert '_visual_type_review' not in detail['state']
    assert detail['type_match']['selected_type']['source_topic_code'] == CODE
    assert client.get('/tutor-sessions').json()[0]['type_match'] == detail['type_match']
    with submission_connection(database) as db:
        page = mobile_learning_records.page(db, owner_id=owner, bank_database=solid_bank, view='home')
        assert page['sessions'][0]['type_match'] == detail['type_match']
        assert tuple(db.execute(query, (sid,)).fetchone()) == original
    offer = client.get(endpoint + '/learning-availability').json()['bank_recommendations']
    assert offer['type_code'] == CODE and not offer['mastery_claim']
    assert client.post(endpoint + f'/bank-recommendations/{IMAGE}/open', json={}).status_code == 200
    assert runner.calls == []
    with sqlite3.connect(solid_bank) as bank:
        bank.execute('DROP VIEW problem_topic_catalog')
    assert not client.get(endpoint).json()['type_match']['selected_type']
