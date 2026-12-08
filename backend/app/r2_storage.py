"""원본 사진을 Cloudflare R2에 저장한다."""

from contextlib import closing
import hashlib
import os
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[2]


def create_r2_client():
    """프로젝트의 .env와 환경변수에서 R2 연결 정보를 읽는다."""
    settings = {
        **dotenv_values(ROOT / ".env"),
        **os.environ,
    }

    required_names = (
        "DIDGO_STUDENT_R2_ACCESS_KEY_ID",
        "DIDGO_STUDENT_R2_SECRET_ACCESS_KEY",
        "DIDGO_STUDENT_R2_ENDPOINT_URL",
        "DIDGO_STUDENT_R2_BUCKET",
    )

    missing = [
        name
        for name in required_names
        if not (settings.get(name) or "").strip()
    ]
    if missing:
        raise ValueError(
            "R2 설정이 필요합니다: " + ", ".join(missing)
        )

    client = boto3.client(
        "s3",
        endpoint_url=settings["DIDGO_STUDENT_R2_ENDPOINT_URL"],
        aws_access_key_id=settings["DIDGO_STUDENT_R2_ACCESS_KEY_ID"],
        aws_secret_access_key=settings["DIDGO_STUDENT_R2_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            connect_timeout=10,
            read_timeout=60,
            retries={
                "mode": "standard",
                "total_max_attempts": 3,
            },
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )

    return client, settings["DIDGO_STUDENT_R2_BUCKET"]


def upload_original_photo(
    *,
    image_content: bytes,
    mime_type: str,
) -> dict[str, str | int]:
    """사진을 업로드하고 Neon에 기록할 저장 정보를 반환한다."""
    extensions = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/heic": ".heic",
        "image/heif": ".heif",
    }

    if mime_type not in extensions:
        raise ValueError("지원하지 않는 이미지 형식입니다.")

    if not isinstance(image_content, bytes):
        raise ValueError("이미지 내용은 bytes여야 합니다.")

    if not 0 < len(image_content) <= 30 * 1024 * 1024:
        raise ValueError("사진은 비어 있지 않은 30MB 이하 파일이어야 합니다.")

    # 원래 파일명 대신 매번 새로운 식별자로 저장한다.
    key = (
        f"student-originals/{uuid4().hex}"
        f"{extensions[mime_type]}"
    )
    image_sha256 = hashlib.sha256(image_content).hexdigest()

    client, bucket = create_r2_client()

    with closing(client):
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=image_content,
            ContentLength=len(image_content),
            ContentType=mime_type,
            Metadata={"sha256": image_sha256},
        )

    return {
        "r2_bucket": bucket,
        "r2_key": key,
        "image_sha256": image_sha256,
        "r2_byte_count": len(image_content),
    }
