"""Unclassified photo submissions; photos and OCR reviews keep their own storage."""

from pathlib import Path

from sqlalchemy import text

from app.db.student_store import PostgresStore


SCHEMA = Path(__file__).resolve().parents[2] / 'migrations/013_problem_bank_candidates.sql'
BACKFILL = '''INSERT INTO problem_bank_candidates (submission_id, created_at)
    SELECT id, created_at FROM problem_submissions WHERE input_kind = 'photo'
    ON CONFLICT (submission_id) DO NOTHING'''


def ensure_candidate_schema(connection):
    connection.execute(SCHEMA.read_text(encoding='utf-8')).close()
    connection.execute(BACKFILL).close()


def register_photo_candidate(connection, submission_id):
    # Direct callers can still use a database prepared before this migration.
    if isinstance(connection, PostgresStore):
        ready = connection.execute("SELECT to_regclass('didgo_app.problem_bank_candidates')").fetchone()[0]
    else:
        ready = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='problem_bank_candidates'"
        ).fetchone()
    if not ready:
        ensure_candidate_schema(connection)
    connection.execute('''INSERT INTO problem_bank_candidates (submission_id, created_at)
        SELECT id, created_at FROM problem_submissions WHERE id = ? AND input_kind = 'photo'
        ON CONFLICT (submission_id) DO NOTHING''', (submission_id,)).close()


def prepare_engine_candidates(engine):
    """Prepare the standalone PostgreSQL/R2 API using its existing engine."""
    schema = SCHEMA.read_text(encoding='utf-8').replace(
        'problem_bank_candidates', 'didgo_app.problem_bank_candidates'
    ).replace('REFERENCES problem_submissions', 'REFERENCES didgo_app.problem_submissions')
    backfill = BACKFILL.replace('problem_bank_candidates', 'didgo_app.problem_bank_candidates').replace(
        'FROM problem_submissions', 'FROM didgo_app.problem_submissions'
    )
    with engine.begin() as connection:
        connection.execute(text(schema))
        connection.execute(text(backfill))
