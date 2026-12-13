"""Opt-in real PostgreSQL tests. All records and DDL use temporary tables and rollback.

Set DIDGO_TEST_POSTGRES=1 explicitly to use the configured Neon connection.
No production user/submission/training records are read or written.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path

import pytest
from sqlalchemy import text

from app.admin_ocr_sections import FULL_SCOPE, ReviewedSections
from app.db.admin_ocr_reviews import get_ocr_review_detail
from app.db.admin_ocr_training import add_training_sample, save_reviewed_sections, ReviewConflict
from app.db.student_store import PostgresStore, build_student_engine, configured_student_database


ROOT = Path(__file__).resolve().parents[2]
SECTIONS = {'body': '원본 문제 본문: 각 x를 구하여라.', 'table': '없음',
            'visual': '각 x: 꼭짓점 C, 두 변 CD·CE', 'unreadable': '없음'}


class TemporaryConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, parameters=None):
        # Only the schema is replaced; PostgreSQL syntax/locks/constraints run unchanged.
        return self.connection.execute(text(str(statement).replace('didgo_app.', 'pg_temp.')), parameters or {})

    def scalar(self, statement, parameters=None):
        return self.execute(statement, parameters).scalar()


class TemporaryEngine:
    def __init__(self, connection):
        self.connection = connection
        self.dialect = connection.dialect

    @contextmanager
    def begin(self):
        with self.connection.begin_nested():
            yield TemporaryConnection(self.connection)


class TemporaryReader(PostgresStore):
    def __init__(self, connection):
        self.raw = connection.connection.driver_connection
        self.row_factory = None

    def execute(self, statement, parameters=()):
        if 'information_schema.columns' in statement:
            statement = "SELECT 1 FROM pg_attribute WHERE attrelid='pg_temp.ocr_training_samples'::regclass AND attname='reviewed_sections'"
        return super().execute(statement, parameters)


@pytest.fixture
def store(monkeypatch):
    if os.getenv('DIDGO_TEST_POSTGRES') != '1':
        pytest.skip('Real PostgreSQL temporary-table tests require DIDGO_TEST_POSTGRES=1')
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    engine = build_student_engine(configured_student_database(''))
    monkeypatch.setattr('app.db.admin_ocr_training.manifest_samples', lambda _: [])
    monkeypatch.setattr('app.db.admin_ocr_training.reserved_shapes', lambda _: frozenset())
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(text("SET LOCAL lock_timeout='5s'"))
                connection.execute(text('SET LOCAL search_path TO pg_temp,didgo_app,public'))
                connection.execute(text('''
                    CREATE TEMP TABLE users(id VARCHAR(36) PRIMARY KEY, role TEXT, name TEXT);
                    CREATE TEMP TABLE uploaded_problems(id BIGINT PRIMARY KEY, original_filename TEXT, image_sha256 TEXT);
                    CREATE TEMP TABLE problem_submissions(id BIGINT PRIMARY KEY, owner_id TEXT, input_kind TEXT,
                        uploaded_problem_id BIGINT, created_at TEXT);
                    CREATE TEMP TABLE problem_ocr_results(id BIGINT PRIMARY KEY, uploaded_problem_id BIGINT,
                        status TEXT, raw_response_json TEXT, model_name TEXT, model_version TEXT,
                        pipeline_version TEXT, ocr_text TEXT, equation_latex TEXT, figure_text TEXT,
                        error_message TEXT, created_at TEXT);
                    CREATE TEMP TABLE admin_ocr_corrections(submission_id BIGINT, revision INTEGER,
                        source_input_version_id BIGINT, content_text TEXT, reviewer_id TEXT, corrected_at TEXT);
                    CREATE TEMP TABLE admin_ocr_documents(submission_id BIGINT, revision INTEGER,
                        source_ocr_result_id BIGINT, document_json TEXT);
                    CREATE TEMP TABLE problem_input_versions(id BIGINT PRIMARY KEY, submission_id BIGINT,
                        version_number INTEGER, confirmed_at TEXT, content_text TEXT, source_ocr_result_id BIGINT, origin TEXT);
                '''))
                candidate_schema = (ROOT / 'backend/migrations/013_problem_bank_candidates.sql').read_text(encoding='utf-8')
                connection.execute(text(candidate_schema.replace('CREATE TABLE IF NOT EXISTS', 'CREATE TEMP TABLE')))
                connection.execute(text('''CREATE TEMP TABLE problem_input_type_matches (
                    id BIGINT PRIMARY KEY, input_version_id BIGINT REFERENCES problem_input_versions(id),
                    result_json TEXT NOT NULL)'''))
                v1 = (ROOT / 'backend/migrations/admin_ocr_training.sql').read_text(encoding='utf-8')
                v2 = (ROOT / 'backend/migrations/admin_ocr_training_sections.sql').read_text(encoding='utf-8')
                v1 = v1.replace('CREATE TABLE IF NOT EXISTS didgo_app.', 'CREATE TEMP TABLE pg_temp.').replace('didgo_app.', 'pg_temp.')
                connection.execute(text(v1))
                connection.execute(text(v2.replace('didgo_app.', 'pg_temp.')))
                connection.execute(text("INSERT INTO pg_temp.users VALUES ('admin', 'admin', '검수자'), ('student', 'student', '학생')"))
                connection.execute(text("INSERT INTO pg_temp.uploaded_problems VALUES (1, '새문제.jpg', :hash)"), {'hash': 'a' * 64})
                connection.execute(text("INSERT INTO pg_temp.problem_submissions VALUES (1, 'student', 'photo', 1, '2026-12-04T00:00:00Z')"))
                connection.execute(text("INSERT INTO pg_temp.problem_bank_candidates (submission_id, created_at) VALUES (1, '2026-12-04T00:00:00Z')"))
                raw = json.dumps({'rotation_ccw': 90, 'selected_region': {'bbox': [10, 20, 200, 300], 'image_size': [500, 500]},
                    'hybrid_transcription': {'merged_sections': {'[표]': '없음', '[그림에 표시된 정보]': '원래 OCR 조건', '[판독 불가]': '없음'}}})
                connection.execute(text("""INSERT INTO pg_temp.problem_ocr_results
                    (id, uploaded_problem_id, status, raw_response_json) VALUES (1, 1, 'completed', :raw)"""), {'raw': raw})
                connection.execute(text("INSERT INTO pg_temp.problem_input_versions VALUES (1, 1, 1, 'confirmed', '학생 확정 본문', 1, 'ocr')"))
                yield TemporaryEngine(connection), connection
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def save(engine, sections=None, **extra):
    return save_reviewed_sections(engine, submission_id=1, expected_version_number=1,
        reviewer_id='admin', reviewed_sections=sections or SECTIONS, **extra)


def approve(engine, sections=None, **extra):
    return add_training_sample(engine, submission_id=1, expected_version_number=1,
        reviewer_id='admin', reviewed_sections=sections or SECTIONS, **extra)


def test_full_review_roundtrip_and_immutable_originals(store):
    engine, connection = store
    before = connection.execute(text('SELECT raw_response_json FROM pg_temp.problem_ocr_results')).scalar_one()
    result = save(engine)
    assert result['status'] == 'queued' and result['training_started'] is False
    snapshot = connection.execute(text('SELECT * FROM pg_temp.ocr_training_samples')).mappings().one()
    assert snapshot['reviewed_sections'] == SECTIONS
    assert snapshot['final_text'] == ReviewedSections(**SECTIONS).transcription()
    assert snapshot['selected_region']['bbox'] == [10, 20, 200, 300] and snapshot['rotation_ccw'] == 90
    detail = get_ocr_review_detail(TemporaryReader(connection), 1)
    assert detail['reviewed_sections'] == SECTIONS
    assert detail['reviewed_sample']['sample_id'] == result['sample_id']
    assert detail['candidate_status'] == 'unclassified'
    assert detail['recognized_sections']['visual'] == '원래 OCR 조건'
    assert detail['confirmed_equation'] == '학생 확정 본문'
    assert connection.execute(text('SELECT raw_response_json FROM pg_temp.problem_ocr_results')).scalar_one() == before


def test_duplicate_save_and_queue_do_not_duplicate_rows(store):
    engine, connection = store
    first = save(engine)
    assert save(engine)['created'] is False  # Idempotent retry after a lost response.
    queued = approve(engine, expected_review_sample_id=first['sample_id'])
    assert queued['sample_id'] == first['sample_id'] and queued['status'] == 'queued'
    assert save(engine, expected_review_sample_id=first['sample_id'])['status'] == 'queued'
    assert connection.execute(text('SELECT count(*) FROM pg_temp.ocr_training_samples')).scalar_one() == 1


def test_visual_only_edit_supersedes_old_queue_and_stale_admin_is_rejected(store):
    engine, connection = store
    old = approve(engine)
    corrected = {**SECTIONS, 'visual': '각 x: 꼭짓점 C, 두 변 CA·CD'}
    fresh = save(engine, corrected, expected_review_sample_id=old['sample_id'])
    rows = connection.execute(text('SELECT id, status FROM pg_temp.ocr_training_samples ORDER BY id')).all()
    assert [row.status for row in rows] == ['withdrawn', 'queued']
    with pytest.raises(ReviewConflict):
        save(engine, {**SECTIONS, 'table': '1행 2열'}, expected_review_sample_id=old['sample_id'])
    assert get_ocr_review_detail(TemporaryReader(connection), 1)['reviewed_sections'] == corrected
    reverted = save(engine, expected_review_sample_id=fresh['sample_id'])
    assert reverted['sample_id'] == old['sample_id'] and reverted['status'] == 'queued'
    assert get_ocr_review_detail(TemporaryReader(connection), 1)['reviewed_sections'] == SECTIONS


def test_reserved_evaluation_can_be_reviewed_but_never_queued(store, monkeypatch):
    engine, connection = store
    monkeypatch.setattr('app.db.admin_ocr_training.manifest_samples', lambda _: [
        {'image_sha256': 'a' * 64, 'label': 'eval.txt', 'split': 'test', 'group_id': 'eval-1'}])
    with pytest.raises(ValueError):
        save(engine)
    assert connection.execute(text('SELECT count(*) FROM pg_temp.ocr_training_samples')).scalar_one() == 0


def test_unconfirmed_student_can_have_admin_full_review_queued(store):
    engine, connection = store
    connection.execute(text('UPDATE pg_temp.problem_input_versions SET confirmed_at=NULL'))
    queued = save(engine)
    assert queued['status'] == 'queued'
    assert approve(engine, expected_review_sample_id=queued['sample_id'])['created'] is False


def test_stale_student_version_and_non_admin_cannot_save(store):
    engine, connection = store
    connection.execute(text("INSERT INTO pg_temp.problem_input_versions VALUES (2,1,2,NULL,'새 수정본',NULL,'student')"))
    with pytest.raises(ReviewConflict):
        save(engine)
    with pytest.raises(PermissionError):
        save_reviewed_sections(engine, submission_id=1, expected_version_number=2,
            reviewer_id='student', reviewed_sections=SECTIONS)
    assert connection.execute(text('SELECT count(*) FROM pg_temp.ocr_training_samples')).scalar_one() == 0


def test_legacy_body_record_is_not_promoted_to_full_review(store):
    engine, connection = store
    legacy = add_training_sample(engine, submission_id=1, expected_version_number=1,
        reviewer_id='admin', final_text='본문만 검수됨')
    assert legacy['target_scope'] != FULL_SCOPE
    detail = get_ocr_review_detail(TemporaryReader(connection), 1)
    assert detail['reviewed_sections'] is None and detail['reviewed_body'] == '본문만 검수됨'
    full = save(engine)
    assert full['sample_id'] != legacy['sample_id']
    assert get_ocr_review_detail(TemporaryReader(connection), 1)['reviewed_sections'] == SECTIONS
