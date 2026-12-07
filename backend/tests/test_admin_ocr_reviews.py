"""Exercise real admin/student sessions without calling OCR or production R2."""

from contextlib import closing
from io import BytesIO
import json
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import update

from app.db.auth import users
from app.db.submissions import (
    submission_connection, create_photo_submission, record_ocr_attempt,
    create_initial_input_version, save_student_input_version, confirm_input_version,
)
from app.student_photo_r2 import PhotoStorageError
from test_student_api import database, make_app, register_and_login


@pytest.fixture
def review_clients(database, monkeypatch):
    monkeypatch.setenv('ADMIN_PAGE_SIZE', '2')
    app = make_app(database)
    with TestClient(app) as admin, TestClient(app) as student:
        admin_id = register_and_login(admin, 'review-admin@example.com')
        owner_id = register_and_login(student, 'review-student@example.com')
        with app.state.auth_engine.begin() as connection:
            connection.execute(update(users).where(users.c.id == admin_id).values(role='admin'))
        yield admin, student, owner_id


def seed_photo(database, owner, *, modified=False, reverted=False, pending=False):
    output = BytesIO()
    Image.new('RGB', (32, 24), 'white').save(output, format='PNG')
    content = output.getvalue()
    with submission_connection(database) as connection:
        ids = create_photo_submission(connection, owner_id=owner, original_filename='문제.png',
                                      mime_type='image/png', image_content=content)
        sid = ids['submission_id']
        if pending:
            return sid, content
        # The first attempt is deliberately different from the selected result.
        for text in ('incorrect earlier attempt', '2x - 3 = 11'):
            ocr_id = record_ocr_attempt(connection, submission_id=sid, owner_id=owner,
                model_name='test', pipeline_version='test', result={'status': 'needs_review', 'text': text})
        create_initial_input_version(connection, submission_id=sid, owner_id=owner, ocr_result_id=ocr_id)
        version = 1
        if modified or reverted:
            save_student_input_version(connection, submission_id=sid, owner_id=owner,
                content_text='2x + 3 = 11', expected_version_number=version)
            version += 1
        if reverted:
            save_student_input_version(connection, submission_id=sid, owner_id=owner,
                content_text='2x - 3 = 11', expected_version_number=version)
            version += 1
        confirm_input_version(connection, submission_id=sid, owner_id=owner, expected_version_number=version)
    return sid, content


def test_admin_can_compare_other_students_without_mutating_records(database, review_clients):
    admin, _, owner = review_clients
    sid, content = seed_photo(database, owner, modified=True)
    with closing(sqlite3.connect(database)) as connection:
        before = list(connection.iterdump())
    detail = admin.get(f'/admin/ocr-reviews/{sid}')
    assert detail.status_code == 200, detail.text
    value = detail.json()
    assert value['recognized_equation'] == '2x - 3 = 11'
    assert value['confirmed_equation'] == '2x + 3 = 11'
    assert value['is_modified'] is True and value['has_student_edit'] is True
    assert 'owner_id' not in value and 'image_content' not in value
    assert detail.headers['cache-control'] == 'private, no-store'
    photo = admin.get(f'/admin/ocr-reviews/{sid}/photo')
    assert photo.status_code == 200 and photo.content == content
    assert photo.headers['cache-control'] == 'private, no-store'
    with closing(sqlite3.connect(database)) as connection:
        assert list(connection.iterdump()) == before


def test_detail_preserves_selected_hybrid_sections_and_unknown_legacy_fields(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner, modified=True)
    before = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert before['recognized_sections']['visual'] is None
    sections = {'[본문과 선택지]': '2x - 3 = 11', '[표]': '| 1 | 2 |',
                '[그림에 표시된 정보]': 'B, A, D 순서로 한 직선 위에 있음', '[판독 불가]': '없음'}
    with submission_connection(database) as connection:
        connection.execute('UPDATE problem_ocr_results SET raw_response_json = ? WHERE id = ('
            "SELECT source_ocr_result_id FROM problem_input_versions WHERE submission_id = ? AND version_number = 1)",
            (json.dumps({'hybrid_transcription': {'merged_sections': sections}}), sid))
    after = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert after['recognized_sections'] == {'body': '2x - 3 = 11', 'table': '| 1 | 2 |',
        'visual': sections['[그림에 표시된 정보]'], 'unreadable': '없음'}
    assert after['confirmed_equation'] == before['confirmed_equation'] == '2x + 3 = 11'


def test_authentication_is_required_for_every_admin_resource(database, review_clients):
    admin, student, owner = review_clients
    sid, _ = seed_photo(database, owner)
    for path in ('/admin/ocr-reviews', f'/admin/ocr-reviews/{sid}', f'/admin/ocr-reviews/{sid}/photo'):
        assert student.get(path).status_code == 403
        with TestClient(admin.app) as anonymous:
            assert anonymous.get(path, headers={'Authorization': 'Bearer development-token'}).status_code == 401


def test_filters_pagination_reverted_and_unrecognized_photos(database, review_clients):
    admin, _, owner = review_clients
    unchanged, _ = seed_photo(database, owner)
    modified, _ = seed_photo(database, owner, modified=True)
    reverted, _ = seed_photo(database, owner, reverted=True)
    pending, _ = seed_photo(database, owner, pending=True)
    first = admin.get('/admin/ocr-reviews').json()
    assert [v['review_id'] for v in first['items']] == [str(pending), str(reverted)]
    second = admin.get('/admin/ocr-reviews', params={'cursor': first['next_cursor']}).json()
    assert [v['review_id'] for v in second['items']] == [str(modified), str(unchanged)]
    assert second['next_cursor'] is None
    assert first['items'][0]['is_modified'] is None
    assert first['items'][1]['is_modified'] is False and first['items'][1]['has_student_edit'] is True
    changed = admin.get('/admin/ocr-reviews?modified=true').json()['items']
    assert [v['review_id'] for v in changed] == [str(modified)]
    same = admin.get('/admin/ocr-reviews?modified=false').json()['items']
    assert [v['review_id'] for v in same] == [str(reverted), str(unchanged)]


@pytest.mark.parametrize('suffix', ['?cursor=-1', '?cursor=abc', '?modified=invalid', '?status=reviewed', '/0', '/999999999999999999999999999999'])
def test_invalid_filters_and_ids(review_clients, suffix):
    admin, _, _ = review_clients
    assert admin.get('/admin/ocr-reviews' + suffix).status_code == 422


def test_missing_photo_and_storage_failure(database, review_clients, monkeypatch):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    assert admin.get('/admin/ocr-reviews/999999').status_code == 404
    assert admin.get('/admin/ocr-reviews/999999/photo').status_code == 404

    def fail(_):
        raise PhotoStorageError('사진 저장소에서 원본을 읽지 못했습니다.')
    monkeypatch.setattr('app.admin_ocr_api.read_photo_bytes', fail)
    assert admin.get(f'/admin/ocr-reviews/{sid}/photo').status_code == 503
    assert admin.get(f'/admin/ocr-reviews/{sid}').status_code == 200


def test_failed_ocr_is_listed_with_diagnostics_without_a_student_input_version(database, review_clients):
    admin, _, owner = review_clients
    sid, content = seed_photo(database, owner, pending=True)
    partial = "직선으로 " * 60
    with submission_connection(database) as connection:
        record_ocr_attempt(connection, submission_id=sid, owner_id=owner, model_name='qwen', pipeline_version='test',
            result={'status': 'failed', 'text': '', 'raw_text': '', 'issues': ['반복 출력 감지'],
                    'regions': [{'text': partial, 'finish_reason': 'repetition', 'issues': ['반복 출력 감지']}]})
        before = list(connection.iterdump())
    response = admin.get(f'/admin/ocr-reviews/{sid}')
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail['status'] == 'failed' and detail['failure_code'] == 'repetition'
    assert detail['recognized_equation'] is None and detail['version_number'] is None
    assert detail['ocr_model_attempts'][0]['text'] == partial
    assert detail['ocr_model_attempts'][0]['finish_reasons'] == ['repetition']
    assert str(detail['ocr_model_attempts'][0]['ocr_result_id']) == detail['ocr_attempts'][0]['id']
    assert admin.get(f'/admin/ocr-reviews/{sid}/photo').content == content
    failed = admin.get('/admin/ocr-reviews?status=failed').json()['items']
    assert [item['review_id'] for item in failed] == [str(sid)]
    assert admin.get('/admin/ocr-reviews?status=pending').json()['items'] == []
    with submission_connection(database) as connection:
        assert list(connection.iterdump()) == before


def test_name_and_korean_calendar_date_filters_combine(database, review_clients):
    admin, _, owner = review_clients
    ids = [seed_photo(database, owner, modified=index != 2)[0] for index in range(4)]
    dates = ['2026-12-01T14:59:59.999Z', '2026-12-01T15:00:00.000Z',
             '2026-12-02T14:59:59.999Z', '2026-12-02T15:00:00.000Z']
    with submission_connection(database) as connection:
        connection.execute('UPDATE users SET name = ? WHERE id = ?', ('김민수', owner))
        for sid, timestamp in zip(ids, dates):
            connection.execute('UPDATE problem_submissions SET created_at = ? WHERE id = ?', (timestamp, sid))
    params = {'q': '  민수  ', 'date_from': '2026-12-02', 'date_to': '2026-12-02'}
    response = admin.get('/admin/ocr-reviews', params=params)
    assert response.status_code == 200, response.text
    items = response.json()['items']
    assert [item['review_id'] for item in items] == [str(ids[2]), str(ids[1])]
    assert all(item['student_name'] == '김민수' for item in items)
    changed = admin.get('/admin/ocr-reviews', params={**params, 'modified': 'true'}).json()['items']
    assert [item['review_id'] for item in changed] == [str(ids[1])]
    assert admin.get('/admin/ocr-reviews?q=없는이름').json()['items'] == []
    # LIKE wildcards are not allowed to turn a name search into "match all".
    assert admin.get('/admin/ocr-reviews', params={'q': '%'}).json()['items'] == []
    with submission_connection(database) as connection:
        connection.execute('UPDATE users SET name = ? WHERE id = ?', ('김%민_수', owner))
    assert len(admin.get('/admin/ocr-reviews', params={'q': '%민_'}).json()['items']) == 2


@pytest.mark.parametrize('sort', ['newest', 'oldest'])
def test_sort_by_submission_time_and_page_ties(database, review_clients, sort):
    admin, _, owner = review_clients
    ids = [seed_photo(database, owner)[0] for _ in range(4)]
    dates = ['2026-12-02T02:00:00.000Z', '2026-12-01T02:00:00.000Z',
             '2026-12-02T02:00:00.000Z', '2026-12-03T02:00:00.000Z']
    with submission_connection(database) as connection:
        for sid, timestamp in zip(ids, dates):
            connection.execute('UPDATE problem_submissions SET created_at = ? WHERE id = ?', (timestamp, sid))
    first = admin.get('/admin/ocr-reviews', params={'sort': sort}).json()
    second = admin.get('/admin/ocr-reviews', params={'sort': sort, 'cursor': first['next_cursor']}).json()
    expected = [ids[1], ids[0], ids[2], ids[3]]
    if sort == 'newest':
        expected.reverse()
    assert [item['review_id'] for item in first['items'] + second['items']] == [str(sid) for sid in expected]
    assert second['next_cursor'] is None


@pytest.mark.parametrize('query', [
    'sort=invalid', 'date_from=not-a-date', 'date_to=2026-02-30',
    'date_from=2026-12-03&date_to=2026-12-02', 'date_to=9999-12-31',
    'cursor=999999',
])
def test_invalid_search_requests(review_clients, query):
    admin, _, _ = review_clients
    assert admin.get('/admin/ocr-reviews?' + query).status_code == 422


def correction_body(*, text='2x + 3 = 11', version=1, revision=0):
    return {'content_text': text, 'expected_version_number': version, 'expected_admin_revision': revision}


def test_admin_corrections_persist_with_audit_and_preserve_student_history(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    with closing(sqlite3.connect(database)) as connection:
        original_versions = connection.execute('SELECT * FROM problem_input_versions').fetchall()
        original_ocr = connection.execute('SELECT * FROM problem_ocr_results').fetchall()
    first = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body())
    assert first.status_code == 200, first.text
    assert first.headers['cache-control'] == 'private, no-store'
    assert first.json()['admin_corrected_text'] == '2x + 3 = 11'
    assert first.json()['admin_revision'] == 1
    assert first.json()['confirmed_equation'] == '2x - 3 = 11'
    assert first.json()['recognized_equation'] == '2x - 3 = 11'
    assert first.json()['admin_correction_stale'] is False
    assert first.json()['admin_corrected_at'] is not None
    second = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(text='2x + 4 = 12', revision=1))
    assert second.status_code == 200 and second.json()['admin_revision'] == 2
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute('SELECT * FROM problem_input_versions').fetchall() == original_versions
        assert connection.execute('SELECT * FROM problem_ocr_results').fetchall() == original_ocr
        audit = connection.execute('SELECT revision, content_text, reviewer_id FROM admin_ocr_corrections ORDER BY revision').fetchall()
        assert audit == [(1, '2x + 3 = 11', admin.get('/me').json()['user_id']),
                         (2, '2x + 4 = 12', admin.get('/me').json()['user_id'])]
    # A new app startup reruns the schema preparation safely and restores edits.
    with TestClient(make_app(database)) as restarted:
        restarted.cookies.update(admin.cookies)
        restored = restarted.get(f'/admin/ocr-reviews/{sid}').json()
        assert restored['admin_corrected_text'] == '2x + 4 = 12' and restored['admin_revision'] == 2
        assert restarted.get('/admin/ocr-reviews').json()['items'][0]['admin_revision'] == 2


def test_correction_write_permissions_and_missing_photo(database, review_clients):
    admin, student, owner = review_clients
    sid, _ = seed_photo(database, owner)
    assert student.patch(f'/admin/ocr-reviews/{sid}', json=correction_body()).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.patch(f'/admin/ocr-reviews/{sid}', json=correction_body()).status_code == 401
    assert admin.patch('/admin/ocr-reviews/999999', json=correction_body()).status_code == 404
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['admin_revision'] == 0


@pytest.mark.parametrize('changes', [
    {'content_text': ''}, {'content_text': '   \n'}, {'content_text': 'x' * 24001},
    {'content_text': 123}, {'expected_admin_revision': -1}, {'expected_version_number': 0},
    {'reviewer_id': 'forged-admin'},
])
def test_invalid_corrections_do_not_write(database, review_clients, changes):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json={**correction_body(), **changes}).status_code == 422
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['admin_revision'] == 0


def test_concurrent_admin_revision_and_student_version_conflicts(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner)
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body()).status_code == 200
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(text='stale admin edit')).status_code == 409
    with submission_connection(database) as connection:
        save_student_input_version(connection, submission_id=sid, owner_id=owner,
            content_text='student updated input', expected_version_number=1)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert detail['admin_correction_stale'] is True
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(revision=1)).status_code == 409
    updated = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(version=2, revision=1))
    assert updated.status_code == 200 and updated.json()['admin_correction_stale'] is False


def test_manual_correction_is_possible_before_ocr_exists(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner, pending=True)
    result = admin.patch(f'/admin/ocr-reviews/{sid}', json=correction_body(version=None))
    assert result.status_code == 200, result.text
    assert result.json()['admin_corrected_text'] == '2x + 3 = 11'
    assert result.json()['confirmed_equation'] is None and result.json()['recognized_equation'] is None
    with submission_connection(database) as connection:
        ocr_id = record_ocr_attempt(connection, submission_id=sid, owner_id=owner,
            model_name='test', pipeline_version='test', result={'status': 'needs_review', 'text': 'later OCR'})
        create_initial_input_version(connection, submission_id=sid, owner_id=owner, ocr_result_id=ocr_id)
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['admin_correction_stale'] is True
