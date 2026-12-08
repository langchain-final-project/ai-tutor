"""R2 사진 업로드와 Neon 문제 제출 저장을 연결한다."""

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
    """사진을 R2에 올리고 해당 사진의 문제 제출 기록을 저장한다."""

    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not owner_id.strip() or not original_filename.strip():
        raise ValueError("학생 ID와 원본 파일명이 필요합니다.")

    # 업로드 전에 DB 연결과 필요한 테이블의 접근 가능 여부를 확인한다.
    with engine.connect() as connection:
        connection.execute(
            text("SELECT id FROM didgo_app.uploaded_problems LIMIT 0")
        )
        connection.execute(
            text("SELECT id FROM didgo_app.problem_submissions LIMIT 0")
        )

    # 사진을 업로드하고 저장 위치를 받는다.
    stored = upload_original_photo(
        image_content=image_content,
        mime_type=mime_type,
    )

    # 받은 저장 위치를 사진·제출 기록과 함께 Neon에 저장한다.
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
        # DB 저장 여부가 불확실할 수 있으므로 사진을 바로 삭제하지 않는다.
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