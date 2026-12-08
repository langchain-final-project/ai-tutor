"""Create a temporary download ticket without exposing R2 credentials."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.student_photo_r2 import R2PhotoStore

RELEASE = "hybrid-20261204-v1"
EXPIRES_SECONDS = 86400  # 24시간


def main():
    load_dotenv(ROOT / ".env")

    store = R2PhotoStore.from_env()
    if store is None:
        raise ValueError(".env의 R2 설정이 필요합니다.")

    folder = ROOT / ".venv" / "ocr-distribution" / RELEASE
    release = json.loads(
        (folder / "release.json").read_text(encoding="utf-8-sig")
    )

    prefix = f"model-releases/{RELEASE}/"

    with store.client() as client:
        # 원격 버전 정보가 로컬 배포본과 같은지 확인합니다.
        response = client.get_object(
            Bucket=store.bucket,
            Key=prefix + "release.json",
        )
        with response["Body"] as body:
            remote = json.loads(body.read().decode("utf-8-sig"))

        if remote != release:
            raise ValueError("R2와 로컬의 배포 버전 정보가 다릅니다.")

        head = client.head_object(
            Bucket=store.bucket,
            Key=prefix + release["archive"],
        )
        if head["ContentLength"] != release["archive_bytes"]:
            raise ValueError("R2 ZIP 파일 크기가 다릅니다.")

        # 이 ZIP 하나만 다운로드할 수 있는 링크입니다.
        url = client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": store.bucket,
                "Key": prefix + release["archive"],
            },
            ExpiresIn=EXPIRES_SECONDS,
        )

    now = datetime.now(timezone.utc)
    ticket = {
        "release": release,
        "archive_url": url,
        "expires_at": (
            now + timedelta(seconds=EXPIRES_SECONDS)
        ).isoformat(),
    }

    output = folder / (
        f"team-download-{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    )
    with output.open("x", encoding="utf-8") as file:
        json.dump(ticket, file, ensure_ascii=False, indent=2)
        file.write("\n")

    print(f"팀원용 다운로드 파일: {output}")
    print("다운로드 링크 유효기간: 24시간")
    print("이 파일은 Git에 올리지 말고 팀원에게만 전달하세요.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # 연결 오류에 포함될 수 있는 인증 정보는 출력하지 않습니다.
        print(f"생성 실패: {type(error).__name__}")
        sys.exit(1)