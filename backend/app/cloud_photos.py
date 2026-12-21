# 소유권 확인 후 원본 문제 사진 조회

from contextlib import closing
import hashlib

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.r2_storage import create_r2_client


MAX_IMAGE_BYTES = 30 * 1024 * 1024


def get_cloud_photo(
    engine: Engine,
    *,
    submission_id: int,
    owner_id: str,
) -> dict:
    # 접근 권한이 있는 사진의 크기와 해시 검증
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("학생 ID가 필요합니다.")

    # 다른 학생의 사진 접근을 막기 위해 문제와 소유자를 함께 조회
    with engine.connect() as connection:
        photo = connection.execute(
            text("""
                SELECT
                    p.id,
                    p.original_filename,
                    p.mime_type,
                    p.image_sha256,
                    p.image_content,
                    p.r2_bucket,
                    p.r2_key,
                    p.r2_byte_count
                FROM didgo_app.problem_submissions s
                JOIN didgo_app.uploaded_problems p
                    ON p.id = s.uploaded_problem_id
                WHERE s.id = :submission_id
                  AND s.owner_id = :owner_id
            """),
            {
                "submission_id": submission_id,
                "owner_id": owner_id,
            },
        ).mappings().first()

    if photo is None:
        raise LookupError("사진이 없거나 접근 권한이 없습니다.")

    if photo["image_content"] is not None:
        # 원본 바이트를 DB에 직접 보관한 이전 기록 지원
        if not 0 < len(photo["image_content"]) <= MAX_IMAGE_BYTES:
            raise RuntimeError("저장된 사진 크기를 확인해 주세요.")

        content = bytes(photo["image_content"])

    else:
        expected_size = photo["r2_byte_count"]

        if (
            type(expected_size) is not int
            or not 0 < expected_size <= MAX_IMAGE_BYTES
            or not photo["r2_key"]
        ):
            raise RuntimeError("사진 저장 정보를 확인해 주세요.")

        client, configured_bucket = create_r2_client()

        with closing(client):
            if photo["r2_bucket"] != configured_bucket:
                raise RuntimeError("사진 버킷과 서버 설정이 다릅니다.")

            response = client.get_object(
                Bucket=configured_bucket,
                Key=photo["r2_key"],
            )

            with closing(response["Body"]) as body:
                if response["ContentLength"] != expected_size:
                    raise RuntimeError("사진 크기가 저장 기록과 다릅니다.")

                content = body.read(MAX_IMAGE_BYTES + 1)

        if len(content) != expected_size:
            raise RuntimeError("사진 다운로드가 완전하지 않습니다.")

    if hashlib.sha256(content).hexdigest() != photo["image_sha256"]:
        raise RuntimeError("사진 내용이 저장 기록과 다릅니다.")

    return {
        "id": photo["id"],
        "original_filename": photo["original_filename"],
        "mime_type": photo["mime_type"],
        "image_sha256": photo["image_sha256"],
        "image_content": content,
    }