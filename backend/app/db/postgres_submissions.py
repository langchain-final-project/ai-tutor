"""PostgreSQL에 사진 저장 경로와 문제 제출 기록을 저장한다."""

import hashlib

from sqlalchemy import text
from sqlalchemy.engine import Engine


def create_r2_photo_submission(
    engine: Engine,
    *,
    owner_id: str,
    original_filename: str,
    mime_type: str,
    image_content: bytes,
    r2_bucket: str,
    r2_key: str,
) -> dict[str, int]:
    """R2 업로드가 성공한 사진의 메타데이터와 제출 기록을 저장한다."""

    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    required_values = (
        owner_id,
        original_filename,
        r2_bucket,
        r2_key,
    )
    if any(not value.strip() for value in required_values):
        raise ValueError("학생 ID, 파일명, R2 버킷과 경로가 필요합니다.")

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/heic",
        "image/heif",
    }
    if mime_type not in allowed_types:
        raise ValueError("지원하지 않는 이미지 형식입니다.")

    if not isinstance(image_content, bytes):
        raise ValueError("이미지 내용은 bytes여야 합니다.")

    if not 0 < len(image_content) <= 30 * 1024 * 1024:
        raise ValueError("사진은 비어 있지 않은 30MB 이하 파일이어야 합니다.")

    parameters = {
        "owner_id": owner_id,
        "original_filename": original_filename,
        "mime_type": mime_type,
        "image_sha256": hashlib.sha256(image_content).hexdigest(),
        "r2_bucket": r2_bucket,
        "r2_key": r2_key,
        "r2_byte_count": len(image_content),
    }

    # 두 기록 모두 성공하면 저장하고, 하나라도 실패하면 함께 취소한다.
    with engine.begin() as connection:
        uploaded_problem_id = connection.execute(
            text("""
                INSERT INTO didgo_app.uploaded_problems (
                    original_filename,
                    mime_type,
                    image_sha256,
                    r2_bucket,
                    r2_key,
                    r2_byte_count
                )
                VALUES (
                    :original_filename,
                    :mime_type,
                    :image_sha256,
                    :r2_bucket,
                    :r2_key,
                    :r2_byte_count
                )
                RETURNING id
            """),
            parameters,
        ).scalar_one()

        submission_id = connection.execute(
            text("""
                INSERT INTO didgo_app.problem_submissions (
                    owner_id,
                    input_kind,
                    uploaded_problem_id
                )
                VALUES (
                    :owner_id,
                    'photo',
                    :uploaded_problem_id
                )
                RETURNING id
            """),
            {
                "owner_id": owner_id,
                "uploaded_problem_id": uploaded_problem_id,
            },
        ).scalar_one()

        connection.execute(
            text('''INSERT INTO didgo_app.problem_bank_candidates (submission_id, created_at)
                SELECT id, created_at FROM didgo_app.problem_submissions WHERE id = :id
                ON CONFLICT (submission_id) DO NOTHING'''),
            {'id': submission_id},
        )

    return {
        "submission_id": submission_id,
        "uploaded_problem_id": uploaded_problem_id,
    }
