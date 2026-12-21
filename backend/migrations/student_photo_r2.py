# 원본 마이그레이션의 체크섬을 유지하기 위한 별도 확장 버전

import hashlib
from pathlib import Path

from app.db.student_store import connect_postgres


def prepare(database):
    schema = Path(__file__).with_suffix('.sql').read_text(encoding='utf-8')
    digest = hashlib.sha256(schema.encode()).hexdigest()
    version = 'student-photo-r2-v1'
    with connect_postgres(database) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(hashtext('didgo.student.schema'))")
        row = connection.execute('SELECT sha256 FROM schema_migrations WHERE id=%s', (version,)).fetchone()
        # 이미 적용한 SQL이 변경되면 실행을 중단하고 별도 버전으로 이전
        if row:
            if row[0] != digest:
                raise RuntimeError('R2 schema changed; an explicit migration is required.')
            return
        connection.execute(schema)
        connection.execute('INSERT INTO schema_migrations(id,sha256) VALUES(%s,%s)', (version, digest))
