from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.auth import hash_password
from app.db.auth import users
from app.db.connection import build_engine
from app.main import create_app
from migrations import auth_initial


PASSWORD = "initialization-test-password"


def test_empty_database_supports_signup_login_and_restart(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'new.db'}"
    account = {"email": "student@example.test", "password": PASSWORD}
    with TestClient(create_app(url)) as client:
        registered = client.post("/auth/signup", json={
            **account, "name": "Student", "password_confirmation": PASSWORD,
        })
        assert registered.status_code == 201
        assert client.post("/auth/login", json=account).status_code == 200
        assert client.get("/me").json()["user_id"] == registered.json()["user_id"]
        inquiry = client.post("/me/inquiries", json={
            "category": "account", "title": "Question", "body": "Please help",
        })
        assert inquiry.status_code == 201
        cookies = dict(client.cookies)

    with TestClient(create_app(url)) as restarted:
        restarted.cookies.update(cookies)
        assert restarted.get("/me").json()["user_id"] == registered.json()["user_id"]
        assert restarted.get("/me/inquiries").json()["items"][0]["inquiry_id"] == inquiry.json()["inquiry_id"]
        assert restarted.post("/auth/logout").status_code == 204
        assert restarted.post("/auth/login", json=account).status_code == 200
        assert restarted.post("/auth/signup", json={
            **account, "name": "Student", "password_confirmation": PASSWORD,
        }).status_code == 409


def test_legacy_database_retains_member_and_adds_missing_columns(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    engine = build_engine(url)
    password_hash = hash_password(PASSWORD)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, name TEXT NOT NULL, "
            "email VARCHAR(254) UNIQUE NOT NULL, password_hash TEXT NOT NULL, "
            "created_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO users VALUES (?, ?, ?, ?, ?)",
            ("existing", "Existing student", "existing@example.test", password_hash, datetime.now(UTC).isoformat()),
        )
    engine.dispose()

    with TestClient(create_app(url)) as client:
        assert client.post("/auth/login", json={
            "email": "existing@example.test", "password": PASSWORD,
        }).status_code == 200
        assert client.get("/me").json()["name"] == "Existing student"
        assert client.get("/admin/session").status_code == 403

    with engine.connect() as connection:
        row = connection.execute(select(users)).one()
        assert row.id == "existing"
        assert row.password_hash == password_hash
        assert row.role == "student"
        assert row.version == 1
    engine.dispose()


def test_existing_role_and_version_survive_repeated_initialization(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    try:
        auth_initial.initialize_database(engine)
        with engine.begin() as connection:
            connection.execute(users.insert().values(
                id="administrator", name="Admin", email="admin@example.test",
                password_hash=hash_password(PASSWORD), created_at=datetime.now(UTC),
                role="admin", version=7,
            ))
        auth_initial.initialize_database(engine)
        auth_initial.initialize_database(engine)
        with engine.connect() as connection:
            row = connection.execute(select(users)).one()
            assert row.role == "admin"
            assert row.version == 7
    finally:
        engine.dispose()


def test_failed_initialization_rolls_back_and_can_retry(tmp_path: Path, monkeypatch) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'retry.db'}")
    original = auth_initial.migrate_member_management

    def fail_after_migration(connection):
        original(connection)
        raise RuntimeError("Simulated migration failure")

    try:
        monkeypatch.setattr(auth_initial, "migrate_member_management", fail_after_migration)
        with pytest.raises(RuntimeError, match="Simulated migration failure"):
            auth_initial.initialize_database(engine)
        with engine.connect() as connection:
            assert inspect(connection).get_table_names() == []

        monkeypatch.setattr(auth_initial, "migrate_member_management", original)
        auth_initial.initialize_database(engine)
        with engine.connect() as connection:
            assert {"users", "auth_sessions", "inquiries", "inquiry_replies"} <= set(inspect(connection).get_table_names())
    finally:
        engine.dispose()
