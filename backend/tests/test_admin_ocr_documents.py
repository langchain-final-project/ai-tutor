"""Full OCR payload retention and independent, versioned admin documents."""

from contextlib import closing
import copy
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.admin_ocr_document import editing_document
from app.db.submissions import (submission_connection, create_photo_submission, record_ocr_attempt,
                                create_initial_input_version, save_student_input_version)
from test_admin_ocr_reviews import review_clients, seed_photo
from test_student_api import database, make_app


def full_result():
    body = r'함수 \(y=2x+1\)과 삼각형의 조건을 확인하시오.'
    return {
        'status': 'needs_review', 'text': body,
        'trained_transcription': {'raw_text': 'Qwen 원문 전체', 'sections': {'[본문과 선택지]': body}},
        'hybrid_transcription': {
            'qwen': {'transcription': {'raw_text': 'Qwen 원문 전체'}},
            'omniedu': {'transcription': {'raw_text': 'OmniEdu 원문 전체'}},
            'merged_sections': {'[본문과 선택지]': body, '[표]': '| x | 1 | 2 |\n| y | 3 | 5 |',
                                '[그림에 표시된 정보]': 'AB=3, AC=4, ∠BAC=90°', '[판독 불가]': '점 D 이름 판독 불가'},
        },
        'condition_extraction': {'schema_version': 'conditions-v1', 'status': 'completed', 'conditions': [
            {'id': 'graph', 'kind': 'note', 'label': '그래프 조건', 'value': 'x축 눈금 1, A(1,3)', 'value_format': 'text', 'source_text': 'A(1,3)'},
        ]},
        'regions': [{'id': 'formula-1', 'kind': 'formula', 'text': r'\frac{1}{2}'},
                    {'id': 'table-1', 'kind': 'table', 'text': '표 전사', 'table': {'rows': [['x', '1', '2'], ['y', '', '5']], 'cells': [{'rowspan': 1}]}}],
        'transcription_review_warnings': [{'code': 'difference', 'message': '두 모델의 값이 달라요.'}],
        'future_provider': {'unknown_symbol': '🙂', 'not_to_be_truncated': '새 필드' * 12000},
    }


def rich_source(database, owner):
    sid, _ = seed_photo(database, owner, pending=True)
    result = full_result()
    with submission_connection(database) as connection:
        record_ocr_attempt(connection, submission_id=sid, owner_id=owner, model_name='early', pipeline_version='test',
                           result={'status': 'failed', 'text': '', 'issues': ['앞선 실패']})
        source = record_ocr_attempt(connection, submission_id=sid, owner_id=owner,
            model_name='qwen+omniedu', pipeline_version='hybrid', result=result)
        # The later attempt is made before the student editing stage begins.
        record_ocr_attempt(connection, submission_id=sid, owner_id=owner, model_name='later', pipeline_version='test',
                           result={'status': 'needs_review', 'text': '다른 최신 결과'})
        create_initial_input_version(connection, submission_id=sid, owner_id=owner, ocr_result_id=source)
        save_student_input_version(connection, submission_id=sid, owner_id=owner,
            content_text='학생이 고친 본문만', expected_version_number=1)
    return sid, str(source), result


def request_body(detail):
    return {'content_text': detail['ocr_document']['body'], 'expected_version_number': detail['version_number'],
            'expected_admin_revision': detail['admin_revision'], 'expected_ocr_result_id': detail['ocr_source']['id'] if detail['ocr_source'] else None,
            'correction_document': copy.deepcopy(detail['ocr_document'])}


def test_all_raw_model_fields_and_attempts_are_returned_without_truncation(database, review_clients):
    admin, _, owner = review_clients
    sid, source, raw = rich_source(database, owner)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert detail['ocr_source']['id'] == source
    assert detail['ocr_source_is_student_basis'] is True
    assert len(detail['ocr_raw_attempts']) == 3
    assert detail['confirmed_equation'] == '학생이 고친 본문만'
    assert detail['ocr_document']['body'] == raw['text']
    assert json.loads(detail['ocr_source']['raw_response_json']) == raw
    assert {block['kind'] for block in detail['ocr_document']['blocks']} >= {'formula', 'table', 'figure', 'graph', 'unreadable'}
    assert any(block['rows'] == [['x', '1', '2'], ['y', '', '5']] for block in detail['ocr_document']['blocks'])
    # Lists remain lightweight; original JSON is detail-only.
    assert 'ocr_source' not in admin.get('/admin/ocr-reviews').json()['items'][0]


def test_full_document_roundtrip_preserves_student_and_all_original_ocr_rows(database, review_clients):
    admin, _, owner = review_clients
    sid, source, _ = rich_source(database, owner)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    with closing(sqlite3.connect(database)) as connection:
        student_before = connection.execute('SELECT * FROM problem_input_versions').fetchall()
        ocr_before = connection.execute('SELECT * FROM problem_ocr_results').fetchall()
    body = request_body(detail)
    body['content_text'] = body['correction_document']['body'] = '관리자가 고친 AI 본문'
    for block in body['correction_document']['blocks']:
        if block['kind'] == 'graph':
            block.update(conditions=['A(1,3)', '축 눈금 1'], formulas=['y=2x+1'])
        if block['kind'] == 'table' and block['rows']:
            block['rows'][1][1] = '3'
    saved = admin.patch(f'/admin/ocr-reviews/{sid}', json=body)
    assert saved.status_code == 200, saved.text
    value = saved.json()
    assert value['admin_correction_document'] == body['correction_document']
    assert value['admin_corrected_text'] == '관리자가 고친 AI 본문'
    assert value['confirmed_equation'] == '학생이 고친 본문만'
    assert value['admin_correction_history'][0]['source_ocr_result_id'] == source
    body['expected_admin_revision'] = 1
    body['content_text'] = body['correction_document']['body'] = '교정 두 번째'
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 200
    with TestClient(make_app(database)) as restarted:
        restarted.cookies.update(admin.cookies)
        restored = restarted.get(f'/admin/ocr-reviews/{sid}').json()
        assert restored['admin_correction_document']['body'] == '교정 두 번째'
        assert [item['revision'] for item in restored['admin_correction_history']] == [2, 1]
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute('SELECT * FROM problem_input_versions').fetchall() == student_before
        assert connection.execute('SELECT * FROM problem_ocr_results').fetchall() == ocr_before


def test_forged_or_changed_source_cannot_be_saved(database, review_clients):
    admin, _, owner = review_clients
    sid, _, _ = rich_source(database, owner)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    body['expected_ocr_result_id'] = '99999'
    response = admin.patch(f'/admin/ocr-reviews/{sid}', json=body)
    assert response.status_code == 409
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['admin_revision'] == 0


@pytest.mark.parametrize('change', ['unknown_field', 'uneven_rows', 'body_mismatch', 'missing_source', 'duplicate_id', 'too_large'])
def test_invalid_document_is_not_written(database, review_clients, change):
    admin, _, owner = review_clients
    sid, _, _ = rich_source(database, owner)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    doc = body['correction_document']
    if change == 'unknown_field': doc['unexpected'] = 'not silently ignored'
    if change == 'uneven_rows': doc['blocks'].append({'id': 'bad-table', 'kind': 'table', 'label': '표', 'rows': [['1'], ['2', '3']]})
    if change == 'body_mismatch': doc['body'] = '다른 본문'
    if change == 'missing_source': body.pop('expected_ocr_result_id')
    if change == 'duplicate_id': doc['blocks'].append(copy.deepcopy(doc['blocks'][0]))
    if change == 'too_large': doc['blocks'][0]['text'] = 'x' * 24001
    response = admin.patch(f'/admin/ocr-reviews/{sid}', json=body)
    assert response.status_code == 422, response.text
    assert admin.get(f'/admin/ocr-reviews/{sid}').json()['admin_revision'] == 0


def test_new_document_write_remains_admin_only(database, review_clients):
    admin, student, owner = review_clients
    sid, _, _ = rich_source(database, owner)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    assert student.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.get(f'/admin/ocr-reviews/{sid}').status_code == 401
        assert anonymous.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 401


def test_ocr_can_change_before_student_input_and_invalidates_the_document_base(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner, pending=True)
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    body = request_body(detail)
    body['content_text'] = body['correction_document']['body'] = '사진에서 직접 확인한 본문'
    with submission_connection(database) as connection:
        record_ocr_attempt(connection, submission_id=sid, owner_id=owner, model_name='test', pipeline_version='test', result=full_result())
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 409


def test_malformed_or_unknown_payload_is_not_lost_or_treated_as_a_valid_known_schema():
    for raw in ['{broken json', json.dumps({'hybrid_transcription': [], 'trained_transcription': 'unknown', 'condition_extraction': {'conditions': 'unknown'}, 'regions': None}), '[]']:
        record = {'ocr_text': '원문', 'raw_response_json': raw}
        assert editing_document(record)['body'] == '원문'
        assert record['raw_response_json'] == raw


def test_large_sections_can_be_saved_together_without_dropping_blocks(database, review_clients):
    admin, _, owner = review_clients
    sid, _, _ = rich_source(database, owner)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    for index in range(2):
        body['correction_document']['blocks'].append({'id': f'long-{index}', 'kind': 'other',
            'label': '긴 조건', 'text': 'a' * 13000, 'rows': [], 'conditions': [], 'formulas': [], 'body_match': None})
    response = admin.patch(f'/admin/ocr-reviews/{sid}', json=body)
    assert response.status_code == 200, response.text
    assert response.json()['admin_correction_document'] == body['correction_document']


def test_originally_unknown_source_becomes_stale_after_ocr_arrives(database, review_clients):
    admin, _, owner = review_clients
    sid, _ = seed_photo(database, owner, pending=True)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    body['content_text'] = body['correction_document']['body'] = '사진에서 관리자가 확인한 본문'
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 200
    with submission_connection(database) as connection:
        record_ocr_attempt(connection, submission_id=sid, owner_id=owner, model_name='test', pipeline_version='test', result=full_result())
    detail = admin.get(f'/admin/ocr-reviews/{sid}').json()
    assert detail['admin_ocr_source_stale'] is True
    assert detail['admin_correction_document']['body'] == '사진에서 관리자가 확인한 본문'


def test_legacy_text_only_client_cannot_erase_structured_visual_corrections(database, review_clients):
    admin, _, owner = review_clients
    sid, _, _ = rich_source(database, owner)
    body = request_body(admin.get(f'/admin/ocr-reviews/{sid}').json())
    assert admin.patch(f'/admin/ocr-reviews/{sid}', json=body).status_code == 200
    saved = admin.patch(f'/admin/ocr-reviews/{sid}', json={
        'content_text': '이전 클라이언트의 본문 교정', 'expected_version_number': 2, 'expected_admin_revision': 1,
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()['admin_correction_document']['body'] == '이전 클라이언트의 본문 교정'
    assert saved.json()['admin_correction_document']['blocks'] == body['correction_document']['blocks']
