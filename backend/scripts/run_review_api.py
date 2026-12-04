from contextlib import closing
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

import uvicorn
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.submission_api import create_submission_app
from app.db.ocr_regions import ensure_ocr_region_schema

DATABASE = ROOT / "data/review-preview.sqlite3"

MIGRATIONS = (
    "001_problem_bank.sqlite.sql",
    "002_problem_classification.sqlite.sql",
    "004_problem_submissions.sqlite.sql",
    "005_problem_ocr_jobs.sqlite.sql",
)


def prepare_database():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DATABASE)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }

        if not tables:
            schema = "\n".join(
                (ROOT / "backend/migrations" / name).read_text(
                    encoding="utf-8"
                )
                for name in MIGRATIONS
            )

            connection.executescript(
                "BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;"
            )

        required = {
            "uploaded_problems",
            "problem_ocr_results",
            "problem_submissions",
            "problem_input_versions",
            "problem_ocr_jobs",
            "problem_ocr_job_events",
        }

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        if not required.issubset(tables):
            raise RuntimeError("화면 테스트용 DB 구조를 확인해 주세요.")

        ensure_ocr_region_schema(connection)


def main():
    parser = argparse.ArgumentParser(description="로컬 웹 OCR API 실행")
    parser.add_argument("--sqlite", action="store_true", help="기존 SQLite 미리보기 사용")
    parser.add_argument("--check-only", action="store_true", help="설정·파일만 확인하고 종료 (외부 요청 없음)")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")

    os.environ.setdefault(
        "DIDGO_QWEN_URL", "http://127.0.0.1:8081/v1" if args.sqlite else "http://127.0.0.1:8091/v1"
    )
    os.environ.setdefault("DIDGO_OCR_TIMEOUT", "300")

    if args.sqlite:
        if args.check_only:
            print(json.dumps({"status": "configuration_ok", "database": "sqlite", "database_exists": DATABASE.is_file(), "external_requests": False, "ocr_started": False}))
            return
        prepare_database()
        app = create_submission_app(DATABASE, dev_token="local-test-token", owner_id="local-student")
        print(f"화면 테스트 DB: {DATABASE}")
        uvicorn.run(app, host="127.0.0.1", port=8001, workers=1)
        return

    from app.db.connection import build_engine
    from app.postgres_submission_api import create_postgres_submission_app
    from app.r2_storage import create_r2_client
    from app.tutor.unit_type_matcher import DEFAULT_BANK

    database_url = os.getenv("DATABASE_URL", "")
    try:
        url = make_url(database_url)
    except Exception:
        raise RuntimeError(".env의 DATABASE_URL을 확인해 주세요.") from None
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("DATABASE_URL은 postgresql+psycopg:// 주소여야 합니다. SQLite는 --sqlite로 선택하세요.")
    if url.query.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise RuntimeError("Neon 연결의 sslmode 설정을 확인해 주세요.")

    os.environ.setdefault("DIDGO_QWEN_MODEL", "qwen3vl-4b-ocr-lora")
    os.environ.setdefault("DIDGO_QWEN_OCR_MODE", "text_images")
    if os.environ["DIDGO_QWEN_OCR_MODE"] not in ("text_images", "hybrid", "training", "legacy"):
        raise RuntimeError("DIDGO_QWEN_OCR_MODE 설정을 확인해 주세요.")
    type_bank = Path(os.getenv("DIDGO_TYPE_BANK_DATABASE", str(DEFAULT_BANK))).expanduser().resolve()
    if not type_bank.is_file():
        raise RuntimeError("유형 검색용 문제은행 파일을 찾지 못했습니다.")
    # 클라이언트 생성은 접속·업로드를 수행하지 않는다.
    client, _bucket = create_r2_client()
    client.close()
    if args.check_only:
        print(json.dumps({"status": "configuration_ok", "database": "postgresql", "photo_storage": "r2", "type_bank_exists": True, "external_requests": False, "ocr_started": False}))
        return

    engine = build_engine(database_url)
    try:
        app = create_postgres_submission_app(
            engine, dev_token="local-test-token", owner_id="local-student",
            type_bank_database=type_bank,
        )
        print("화면 테스트: PostgreSQL (Neon) / 사진: R2 / 로컬 테스트 계정")
        uvicorn.run(app, host="127.0.0.1", port=8001, workers=1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
