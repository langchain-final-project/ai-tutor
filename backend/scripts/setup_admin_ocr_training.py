# 기본 실행은 스키마 확인으로 제한하고 --apply로 요청한 경우에만 테이블 생성·확장

import argparse
import hashlib
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.student_store import configured_student_database, connect_postgres, is_postgres

MIGRATIONS = (
    ("admin-ocr-training-v1", "admin_ocr_training.sql"),
    ("admin-ocr-training-sections-v2", "admin_ocr_training_sections.sql"),
    ("admin-ocr-auto-training-v3", "admin_ocr_auto_training.sql"),
)


def main():
    parser = argparse.ArgumentParser(description="관리자 OCR 검수 테이블 점검 또는 마이그레이션 적용")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    database = configured_student_database("")
    if not is_postgres(database):
        parser.error("A PostgreSQL student database is required.")
    report = []
    with connect_postgres(database, connect_timeout=10) as connection:
        # 실제 변경을 요청한 경우에만 쓰기 잠금 획득
        if args.apply:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('didgo.student.schema'))")
        else:
            connection.execute("SET TRANSACTION READ ONLY")
        for version, filename in MIGRATIONS:
            schema = (ROOT / "backend/migrations" / filename).read_text(encoding="utf-8")
            checksum = hashlib.sha256(schema.encode("utf-8")).hexdigest()
            row = connection.execute(
                "SELECT sha256 FROM schema_migrations WHERE id=%s", (version,),
            ).fetchone()
            if row:
                # 같은 이름으로 적용한 SQL이 달라진 경우 덮어쓰기 방지
                if row[0] != checksum:
                    raise RuntimeError("Applied migration differs from file: " + version)
                status = "already_applied"
            elif args.apply:
                if version == "admin-ocr-training-v1" and connection.execute(
                    "SELECT to_regclass('didgo_app.ocr_training_samples') IS NOT NULL"
                ).fetchone()[0]:
                    raise RuntimeError("An unregistered training table exists; refusing to replace it.")
                connection.execute(schema)
                connection.execute("INSERT INTO schema_migrations(id,sha256) VALUES(%s,%s)", (version, checksum))
                status = "applied"
            else:
                status = "pending"
            report.append({"migration": version, "status": status})
    print(json.dumps({"migrations": report, "training_started": False}, indent=2))


if __name__ == "__main__":
    main()
