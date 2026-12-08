"""Create the initial authentication tables using DATABASE_URL."""

import os

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.auth import metadata
from app.db import account_settings  # noqa: F401: register new tables before create_all
from app.db.connection import build_engine
from migrations.auth_roles import migrate as migrate_roles
from migrations.member_management import migrate as migrate_member_management


def initialize_database(engine: Engine) -> None:
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            # Serialize schema preparation across API workers.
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
