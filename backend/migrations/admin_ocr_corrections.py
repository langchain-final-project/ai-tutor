"""Append-only administrator corrections, separate from student input versions."""

import hashlib
from pathlib import Path

from app.db.student_store import is_postgres
from app.db.submissions import submission_connection


def prepare(database):
    postgres = is_postgres(database)
    table = 'schema_migrations' if postgres else 'problem_schema_migrations'
    checksum = 'sha256' if postgres else 'schema_sha256'
    with submission_connection(database, write=True) as connection:
        # Never edit the applied v1 schema/checksum. Add the structured document
        # table independently so existing corrections and revisions survive.
        for version, filename in (('admin-ocr-corrections-v1', 'admin_ocr_corrections.sql'),
                                  ('admin-ocr-documents-v1', 'admin_ocr_documents.sql')):
            schema = Path(__file__).with_name(filename).read_text(encoding='utf-8')
            digest = hashlib.sha256(schema.encode()).hexdigest()
            row = connection.execute(f'SELECT {checksum} FROM {table} WHERE id = ?', (version,)).fetchone()
            if row:
                if row[0] != digest:
                    raise RuntimeError('Administrator OCR schema changed; an explicit migration is required.')
                continue
            connection.execute(schema)
            connection.execute(f'INSERT INTO {table}(id, {checksum}) VALUES (?, ?)', (version, digest))
