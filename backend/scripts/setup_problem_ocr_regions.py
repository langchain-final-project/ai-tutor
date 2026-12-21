# 개인 작업용 DB에만 OCR 선택 영역 스키마 적용

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.ocr_regions import ensure_ocr_region_schema


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="개인 작업용 DB에 OCR 선택 영역 저장 구조 추가")
    parser.add_argument("--database", type=Path, default=ROOT / "data/problem_bank/didgo.sqlite3")
    args = parser.parse_args()
    # 잘못된 경로에 빈 DB가 생성되지 않도록 기존 파일만 쓰기 모드로 열기
    uri = args.database.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        ensure_ocr_region_schema(connection)
    print(f"OCR 영역 저장 구조 준비 완료: {args.database.resolve()}")
