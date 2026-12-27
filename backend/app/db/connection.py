# Compose에서 전달한 DATABASE_URL로 DB 엔진을 구성

import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url


def build_engine(database_url: str | URL) -> Engine:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        engine = create_engine(
            url,
            connect_args={"connect_timeout": 15},
            pool_pre_ping=True,
        )

        if url.get_backend_name() == "postgresql":
            @event.listens_for(engine, "begin")
            def configure_postgresql_schema(connection):
                connection.exec_driver_sql(
                    "SET LOCAL search_path TO didgo_app, public"
                )

        return engine

    engine = create_engine(url, connect_args={"autocommit": False})

    # 연결마다 필요한 SQLite 외래키 검사 활성화
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: sqlite3.Connection, _record: object) -> None:
        # 트랜잭션 밖에서만 PRAGMA 적용 후 원래 모드 복원
        previous = connection.autocommit
        connection.autocommit = True
        try:
            cursor = connection.execute("PRAGMA foreign_keys=ON")
            cursor.close()
        finally:
            connection.autocommit = previous

    return engine
