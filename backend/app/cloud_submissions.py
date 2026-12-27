# R2 사진 업로드와 Neon 문제 제출 저장 연동

import logging

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.postgres_submissions import create_r2_photo_submission
from app.r2_storage import upload_original_photo


logger = logging.getLogger(__name__)


def create_cloud_photo_submission(
    engine: Engine,
    *,
    owner_id: str,
    original_filename: str,
    mime_type: str,
    image_content: bytes,
) -> dict[str, int]:
    # R2 업로드 후 사진과 제출 기록 연결

    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not owner_id.strip() or not original_filename.strip():
        raise ValueError("학생 ID와 원본 파일명이 필요합니다.")

    # 업로드 전에 DB 연결과 대상 테이블 접근 가능 여부 확인
    with engine.connect() as connection:
        connection.execute(
            text("SELECT id FROM didgo_app.uploaded_problems LIMIT 0")
        )
        connection.execute(
            text("SELECT id FROM didgo_app.problem_submissions LIMIT 0")
        )

    stored = upload_original_photo(
        image_content=image_content,
        mime_type=mime_type,
    )

    # R2 저장 위치를 사진 및 제출 기록과 함께 Neon에 저장
    try:
        result = create_r2_photo_submission(
            engine,
            owner_id=owner_id,
            original_filename=original_filename,
            mime_type=mime_type,
            image_content=image_content,
            r2_bucket=stored["r2_bucket"],
            r2_key=stored["r2_key"],
        )
    except Exception:
        # DB 반영 여부가 불확실한 경우 이미 연결된 사진의 삭제 방지
        logger.error(
            "Neon 저장 확인 필요: R2 bucket=%s, key=%s",
            stored["r2_bucket"],
            stored["r2_key"],
        )
        raise RuntimeError(
            "사진 업로드 후 제출 기록 저장을 확인하지 못했습니다. "
            "재시도 전에 저장 상태를 확인해야 합니다."
        ) from None

    return result