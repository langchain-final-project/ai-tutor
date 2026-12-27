# 문제은행을 유지하면서 PostgreSQL 스키마를 버전별로 준비

import hashlib
from pathlib import Path

import psycopg
from sqlalchemy import text

from app.db.student_store import driver_dsn, build_student_engine
from migrations.auth_initial import initialize_database


SCHEMA_FILE = Path(__file__).with_suffix('.sql')
VERSION = 'student-postgres-v1'


def prepare(database):
    # SQLAlchemy가 기본 스키마를 조회하기 전에 대상 네임스페이스 생성
    with psycopg.connect(driver_dsn(database)) as connection:
        connection.execute('CREATE SCHEMA IF NOT EXISTS didgo_app')
    engine = build_student_engine(database)
    try:
        initialize_database(engine)
        schema = SCHEMA_FILE.read_text(encoding='utf-8')
        digest = hashlib.sha256(schema.encode()).hexdigest()
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('didgo.student.schema'))"))
            connection.exec_driver_sql('''CREATE TABLE IF NOT EXISTS didgo_app.schema_migrations (
                id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
            applied = connection.scalar(text('SELECT sha256 FROM didgo_app.schema_migrations WHERE id=:id'), {'id': VERSION})
            if applied:
                if applied != digest:
                    raise RuntimeError('Student PostgreSQL schema changed; an explicit migration is required.')
            else:
                connection.exec_driver_sql(schema)
                connection.execute(text('INSERT INTO didgo_app.schema_migrations(id,sha256) VALUES(:id,:sha256)'),
                                   {'id': VERSION, 'sha256': digest})
    finally:
        engine.dispose()
    from migrations.student_photo_r2 import prepare as prepare_r2
    prepare_r2(database)
