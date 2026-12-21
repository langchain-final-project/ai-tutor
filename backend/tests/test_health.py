# 개발 DB와 분리한 임시 SQLite에서 API 상태 확인

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.main import create_app



# 헬스 체크의 DB 연결 상태 보고 검증
def test_health_reports_database_connection(tmp_path: Path) -> None:
    with TestClient(create_app(f"sqlite:///{tmp_path / 'health.db'}")) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "sqlite"}

# DB 준비 실패 시 요청 수신 전 서버 시작 중단
def test_startup_rejects_unavailable_database(tmp_path: Path) -> None:
    with pytest.raises(SQLAlchemyError):
        with TestClient(create_app(f"sqlite:///{tmp_path / 'missing' / 'health.db'}")):
            pass
