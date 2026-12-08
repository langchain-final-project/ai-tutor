"""Existing cloud settings must survive the main/hybrid web integration."""

from sqlalchemy.engine import make_url

from app.db.student_store import configured_student_database
from app.student_api import create_student_app
from app.student_photo_r2 import R2PhotoStore


def clear_database_settings(monkeypatch):
    for key in ("NEON_DATABASE_URL", "DATABASE_URL", "DIDGO_DATABASE"):
        monkeypatch.delenv(key, raising=False)


def test_existing_cloud_settings_configure_the_integrated_student_api(monkeypatch):
    clear_database_settings(monkeypatch)
    url = "postgresql+psycopg://test:test@127.0.0.1:1/didgo_neon_test"
    endpoint = "https://" + "a" * 32 + ".r2.cloudflarestorage.com"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("DIDGO_STUDENT_R2_ENDPOINT", raising=False)
    monkeypatch.setenv("DIDGO_STUDENT_R2_ENDPOINT_URL", endpoint)
    monkeypatch.setenv("DIDGO_STUDENT_R2_BUCKET", "test-photos")
    monkeypatch.setenv("DIDGO_STUDENT_R2_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("DIDGO_STUDENT_R2_SECRET_ACCESS_KEY", "test-secret")

    app = create_student_app()
    try:
        assert app.state.auth_engine.url == make_url(url)
        assert R2PhotoStore.from_env().endpoint == endpoint
        routes = {route.path for route in app.routes}
        assert {
            "/auth/login", "/submissions/photo", "/submissions/{submission_id}/confirm",
            "/submissions/{submission_id}/package", "/submissions/{submission_id}/work",
            "/submissions/{submission_id}/tutor-sessions", "/tutor-types",
        } <= routes
        assert not any("training-review" in path for path in routes)
    finally:
        app.state.auth_engine.dispose()


def test_explicit_student_database_overrides_shared_database(monkeypatch):
    clear_database_settings(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@127.0.0.1/shared")
    monkeypatch.setenv("DIDGO_DATABASE", "explicit.sqlite3")
    assert configured_student_database("default.sqlite3") == "explicit.sqlite3"
    monkeypatch.setenv("NEON_DATABASE_URL", "postgresql://test:test@127.0.0.1/student")
    assert configured_student_database("default.sqlite3").endswith("/student")


def test_shared_sqlite_auth_setting_does_not_replace_student_database(monkeypatch):
    clear_database_settings(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///auth-only.sqlite3")
    assert configured_student_database("student.sqlite3") == "student.sqlite3"
