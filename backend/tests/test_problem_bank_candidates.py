"""Candidate collection and administrator review share the real submission records."""

from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.problem_bank_candidates import ensure_candidate_schema, register_photo_candidate
from app.db.submissions import create_photo_submission, save_student_input_version, submission_connection
from app.db.type_matches import save_type_match
from test_admin_ocr_reviews import correction_body, review_clients, seed_photo
from test_student_api import database


TYPE_MATCH = {
    'status': 'classified', 'method': 'retrieval', 'is_provisional': True,
    'scope': {'grade': 1, 'semester': 1, 'unit_code': '03', 'unit_name': '문자와 식'},
    'selected_type': {'source_topic_code': 'linear-equation', 'source_topic_name': '일차방정식의 풀이'},
    'matched_question_id': None, 'bank_question_count': 10, 'bank_type_count': 2,
    'reasons': ['자동 추정 유형'], 'candidates': [],
}


def store_type_match(database, sid, result=None):
    with submission_connection(database, write=True) as connection:
        row = connection.execute('''SELECT id, version_number, content_text FROM problem_input_versions
            WHERE submission_id=? ORDER BY version_number DESC LIMIT 1''', (sid,)).fetchone()
        return save_type_match(connection, {'id': row[0], 'version_number': row[1], 'content_text': row[2]},
            deepcopy(result or TYPE_MATCH))


def test_candidates_reuse_saved_type_in_list_and_detail(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    saved_match = store_type_match(database, sid)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert detail['type_match'] == saved_match
    assert detail['type_match']['is_provisional'] is True
    assert detail['candidate_status'] == 'unclassified'
    page = admin.get('/admin/ocr-reviews?candidate_status=unclassified').json()
    assert page['items'][0]['type_match'] == saved_match
    saved = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body())
    assert saved.status_code == 200, saved.text
    assert saved.json()['type_match'] == saved_match


def test_candidate_uses_latest_result_for_its_own_input_version(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    other, _ = seed_photo(database, owner)
    store_type_match(database, sid)
    manual = {**TYPE_MATCH, 'method': 'manual', 'is_provisional': False,
        'selected_type': {'source_topic_code': 'manual-topic', 'source_topic_name': '직접 선택한 유형'}}
    saved = store_type_match(database, sid, manual)
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['type_match'] == saved
    assert admin.get(f'/admin/ocr-reviews/{other}').json()['type_match'] is None
    page = admin.get('/admin/ocr-reviews?candidate_status=unclassified').json()
    assert len(page['items']) == 2


def test_previous_classification_is_not_attached_to_edited_problem(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    store_type_match(database, sid)
    with submission_connection(database, write=True) as connection:
        save_student_input_version(connection, submission_id=sid, owner_id=owner,
            content_text='조건이 바뀐 새 입력', expected_version_number=1)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert detail['version_number'] == 2
    assert detail['type_match'] is None
    assert admin.get('/admin/ocr-reviews?candidate_status=unclassified').json()['items'][0]['type_match'] is None


def test_existing_database_can_register_a_photo_before_first_app_startup(database):
    with submission_connection(database, write=True) as connection:
        sid = create_photo_submission(connection, owner_id='student', original_filename='new.png',
            mime_type='image/png', image_content=b'photo')['submission_id']
        assert connection.execute('SELECT submission_id, classification_status FROM problem_bank_candidates').fetchall() == [(sid, 'unclassified')]


def test_text_submissions_are_not_added_to_photo_candidates(database, review_clients):
    admin, student, _ = review_clients
    response = student.post('/submissions/text', json={'content_text': 'x + 2 = 5'})
    assert response.status_code == 201, response.text
    assert admin.get('/admin/ocr-reviews?candidate_status=unclassified').json()['items'] == []
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute('SELECT COUNT(*) FROM problem_bank_candidates').fetchone()[0] == 0


def test_photo_upload_registers_candidate_before_ocr_or_classification(database, review_clients, monkeypatch):
    admin, student, owner = review_clients
    _, content = seed_photo(database, owner)
    monkeypatch.setattr('app.submission_api.check_photo_quality', lambda _: {
        'status': 'no_warning', 'warnings': [],
    })
    response = student.post('/submissions/photo', files={'files': ('new.png', content, 'image/png')})
    assert response.status_code == 201, response.text
    sid = response.json()['id']
    with closing(sqlite3.connect(database)) as connection:
        row = connection.execute('''SELECT c.classification_status, c.created_at = s.created_at
            FROM problem_bank_candidates c JOIN problem_submissions s ON s.id = c.submission_id
            WHERE s.id = ?''', (sid,)).fetchone()
        assert row == ('unclassified', 1)
        assert connection.execute('SELECT COUNT(*) FROM questions').fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM problem_input_versions WHERE submission_id=?', (sid,)).fetchone()[0] == 0
    result = admin.get('/admin/ocr-reviews', params={'candidate_status': 'unclassified'})
    assert result.status_code == 200, result.text
    assert result.json()['items'][0]['review_id'] == str(sid)
    assert result.json()['items'][0]['candidate_status'] == 'unclassified'
    assert admin.get(f'/admin/ocr-reviews/{sid}/photo').content == content


def test_review_reopens_without_promoting_candidate_or_changing_student_data(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    with closing(sqlite3.connect(database)) as connection:
        versions = connection.execute('SELECT * FROM problem_input_versions').fetchall()
        ocr = connection.execute('SELECT * FROM problem_ocr_results').fetchall()
    saved = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(text='검수한 문제 본문'))
    assert saved.status_code == 200, saved.text
    reopened = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert reopened['candidate_status'] == 'unclassified'
    assert reopened['admin_corrected_text'] == '검수한 문제 본문'
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute('SELECT * FROM problem_input_versions').fetchall() == versions
        assert connection.execute('SELECT * FROM problem_ocr_results').fetchall() == ocr
        assert connection.execute('SELECT COUNT(*) FROM questions').fetchone()[0] == 0


def test_candidate_filter_pagination_and_admin_permissions(database, review_clients):
    admin, student, owner = review_clients
    ids = [seed_photo(database, owner)[0] for _ in range(4)]
    with submission_connection(database, write=True) as connection:
        connection.execute("UPDATE problem_bank_candidates SET classification_status='classified' WHERE submission_id=?", (ids[1],))
    params = {'candidate_status': 'unclassified'}
    first = admin.get('/admin/ocr-reviews', params=params).json()
    assert [item['review_id'] for item in first['items']] == [str(ids[3]), str(ids[2])]
    second = admin.get('/admin/ocr-reviews', params={**params, 'cursor': first['next_cursor']}).json()
    assert [item['review_id'] for item in second['items']] == [str(ids[0])]
    assert second['next_cursor'] is None
    assert admin.get('/admin/ocr-reviews?candidate_status=unknown').status_code == 422
    assert student.get('/admin/ocr-reviews', params=params).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.get('/admin/ocr-reviews', params=params).status_code == 401


def test_backfill_preserves_existing_classification_and_review(database, review_clients):
    admin, _, owner = review_clients
    first, _ = seed_photo(database, owner)
    second, _ = seed_photo(database, owner)
    assert admin.patch(f'/admin/ocr-reviews/{second}', json=correction_body()).status_code == 200
    with submission_connection(database, write=True) as connection:
        connection.execute("UPDATE problem_bank_candidates SET classification_status='classified' WHERE submission_id=?", (first,))
        connection.execute('DELETE FROM problem_bank_candidates WHERE submission_id=?', (second,))
        ensure_candidate_schema(connection)
        ensure_candidate_schema(connection)
        register_photo_candidate(connection, second)
        assert connection.execute('SELECT submission_id, classification_status FROM problem_bank_candidates ORDER BY submission_id').fetchall() == [
            (first, 'classified'), (second, 'unclassified'),
        ]
    assert admin.get(f'/admin/ocr-reviews/{second}').json()['admin_revision'] == 1


def test_candidate_failure_rolls_back_photo_and_submission(database, review_clients):
    _, _, owner = review_clients
    with submission_connection(database, write=True) as connection:
        connection.execute('''CREATE TRIGGER reject_candidate BEFORE INSERT ON problem_bank_candidates
            BEGIN SELECT RAISE(ABORT, 'candidate storage unavailable'); END''')
        with pytest.raises(sqlite3.IntegrityError, match='candidate storage unavailable'):
            create_photo_submission(connection, owner_id=owner, original_filename='new.png',
                mime_type='image/png', image_content=b'photo')
        for table in ('uploaded_problems', 'problem_submissions', 'problem_bank_candidates'):
            assert connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0
