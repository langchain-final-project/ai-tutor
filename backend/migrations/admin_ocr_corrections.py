# 학생 입력 버전과 분리해 관리자 교정 이력을 추가 방식으로 저장

import hashlib
from pathlib import Path

from app.db.student_store import is_postgres
from app.db.submissions import submission_connection


def prepare(database):
    postgres = is_postgres(database)
    table = 'schema_migrations' if postgres else 'problem_schema_migrations'
    checksum = 'sha256' if postgres else 'schema_sha256'
    with submission_connection(database, write=True) as connection:
        # 적용된 v1 스키마와 체크섬 유지
        # 기존 교정본과 변경 이력을 보존하기 위해 구조화 문서 테이블만 별도로 추가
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
