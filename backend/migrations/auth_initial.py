# DATABASE_URL에 지정한 DB에 인증 테이블 초기 생성

import os

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.auth import metadata
# create_all 호출 전에 계정 설정 테이블을 공통 메타데이터에 등록
from app.db import account_settings  # noqa: F401
from app.db.connection import build_engine
from migrations.auth_roles import migrate as migrate_roles
from migrations.member_management import migrate as migrate_member_management


def initialize_database(engine: Engine) -> None:
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            # 여러 API 작업자가 동시에 스키마를 초기화하지 않도록 트랜잭션 잠금
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:name))"),
                {"name": "didgo.authentication.schema"},
            )
        metadata.create_all(connection)
        migrate_roles(connection)
        migrate_member_management(connection)


def main() -> None:
    engine = build_engine(os.environ["DATABASE_URL"])
    try:
        initialize_database(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
