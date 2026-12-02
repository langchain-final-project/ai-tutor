"""Append-only administrator corrections, separate from student input versions."""

import hashlib
from pathlib import Path

from app.db.student_store import is_postgres
from app.db.submissions import submission_connection


def prepare(database):
    schema = Path(__file__).with_suffix('.sql').read_text(encoding='utf-8')
    digest = hashlib.sha256(schema.encode()).hexdigest()
    version = 'admin-ocr-corrections-v1'
    postgres = is_postgres(database)
    table = 'schema_migrations' if postgres else 'problem_schema_migrations'
    checksum = 'sha256' if postgres else 'schema_sha256'
    with submission_connection(database, write=True) as connection:
        row = connection.execute(f'SELECT {checksum} FROM {table} WHERE id = ?', (version,)).fetchone()
        if row:
            if row[0] != digest:
                raise RuntimeError('Administrator OCR schema changed; an explicit migration is required.')
            return
        connection.execute(schema)
        connection.execute(f'INSERT INTO {table}(id, {checksum}) VALUES (?, ?)', (version, digest))
