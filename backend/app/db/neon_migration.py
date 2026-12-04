"""Explicit, all-or-nothing import of an existing student SQLite snapshot."""

from datetime import datetime, timezone
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3

import psycopg
from psycopg import sql

from app.db.student_store import connect_postgres
from migrations.student_postgres import prepare


AUTH_TABLES = ('users', 'auth_sessions', 'login_attempts', 'inquiries', 'inquiry_replies')
RECORD_TABLES = (
    'uploaded_problems', 'problem_ocr_results', 'problem_classifications',
    'problem_classification_candidates', 'problem_submissions', 'problem_input_versions',
    'problem_ocr_jobs', 'problem_ocr_job_events', 'student_work_versions',
    'solution_verifications', 'feedback_view_events', 'photo_equation_sources',
    'problem_input_type_matches', 'tutor_sessions', 'tutor_turns', 'learning_paths', 'learning_activities',
)
TABLES = AUTH_TABLES + RECORD_TABLES


def source_report(source):
    path = Path(source).resolve()
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as connection:
        if connection.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or connection.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Source SQLite integrity check failed.')
        counts = {table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in TABLES}
        missing = connection.execute('''SELECT COUNT(*) FROM problem_submissions s
            LEFT JOIN users u ON u.id=s.owner_id WHERE u.id IS NULL''').fetchone()[0]
        if missing:
            raise ValueError('Some submissions have no matching source account; resolve ownership before migration.')
    return {'source_sha256': digest, 'counts': counts}


def _value(value, data_type):
    if value is not None and data_type.startswith('timestamp'):
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return bytes(value) if isinstance(value, memoryview) else value


def migrate(source, database, *, apply=False, bank_seed=None):
    report = source_report(source)
    if not apply:
        return {'action': 'preview', **report}
    prepare(database)
    marker = 'sqlite-import:' + report['source_sha256']
    source_connection = sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        source_connection.execute('BEGIN')
        with connect_postgres(database) as destination:
            with destination.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtext('didgo.student.write'))")
                cursor.execute('SELECT 1 FROM schema_migrations WHERE id=%s', (marker,))
                if cursor.fetchone():
                    return {'action': 'already_imported', **report}
                for table in TABLES:
                    cursor.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(sql.Identifier(table)))
                    if cursor.fetchone()[0]:
                        raise ValueError('Destination student tables are not empty; refusing to overwrite or merge account IDs.')
                cursor.execute('SET CONSTRAINTS ALL DEFERRED')
                # Historical immutable records and cyclic learning references are
                # imported together; constraints are checked before commit.
                for table in RECORD_TABLES:
                    cursor.execute(sql.SQL('ALTER TABLE {} DISABLE TRIGGER USER').format(sql.Identifier(table)))
                for table in TABLES:
                    source_cursor = source_connection.execute(f'SELECT * FROM "{table}"')
                    columns = [c[0] for c in source_cursor.description]
                    cursor.execute('''SELECT column_name,data_type FROM information_schema.columns
                        WHERE table_schema='didgo_app' AND table_name=%s''', (table,))
                    types = dict(cursor.fetchall())
                    if not set(columns) <= set(types):
                        raise ValueError('Source and destination column sets do not match.')
                    with cursor.copy(sql.SQL('COPY {} ({}) FROM STDIN').format(
                            sql.Identifier(table), sql.SQL(',').join(map(sql.Identifier, columns)))) as copy:
                        for row in source_cursor:
                            copy.write_row(tuple(_value(v, types[c]) for c, v in zip(columns, row)))
                    # Compare every imported column, including password hashes,
                    # cookies, photo bytes, JSON history and existing IDs.
                    cursor.execute(sql.SQL('SELECT {} FROM {}').format(
                        sql.SQL(',').join(map(sql.Identifier, columns)), sql.Identifier(table)))
                    actual = set(tuple(_value(v, types[c]) for c, v in zip(columns, row)) for row in cursor)
                    expected = set(tuple(_value(v, types[c]) for c, v in zip(columns, row))
                                   for row in source_connection.execute(f'SELECT * FROM "{table}"'))
                    if actual != expected or len(actual) != report['counts'][table]:
                        raise ValueError('Imported record content differs from source snapshot.')
                    for column in columns:
                        cursor.execute('SELECT pg_get_serial_sequence(%s,%s)', ('didgo_app.' + table, column))
                        sequence = cursor.fetchone()[0]
                        if sequence:
                            cursor.execute(sql.SQL('SELECT MAX({}),COUNT(*)>0 FROM {}').format(sql.Identifier(column), sql.Identifier(table)))
                            maximum, populated = cursor.fetchone()
                            cursor.execute('SELECT setval(%s,%s,%s)', (sequence, maximum if populated else 1, populated))
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                for table in RECORD_TABLES:
                    cursor.execute(sql.SQL('ALTER TABLE {} ENABLE TRIGGER USER').format(sql.Identifier(table)))
                if bank_seed:
                    with closing(sqlite3.connect(Path(bank_seed).resolve().as_uri() + '?mode=ro', uri=True)) as bank:
                        ids = [r[0] for r in bank.execute('SELECT question_id FROM benchmark_items')]
                    for question_id in ids:
                        cursor.execute('INSERT INTO public.benchmark_exclusions(question_id) VALUES(%s) ON CONFLICT DO NOTHING', (question_id,))
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                cursor.execute('INSERT INTO schema_migrations(id,sha256) VALUES(%s,%s)', (marker, report['source_sha256']))
        return {'action': 'imported_and_verified', **report}
    finally:
        source_connection.close()
