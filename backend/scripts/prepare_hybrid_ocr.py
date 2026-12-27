# 학습 없이 지정된 버전의 하이브리드 OCR 모델 준비

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/experiments"))

from m1_shared_ocr import runtime

RELEASE = "hybrid-20261204-v1"
ZIP_SHA256 = (
    "9622ad675bbfa1f81d30eff5f985872c02"
    "eaee1aabbda85e6317d1af147a6f98"
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_target(root, name):
    path = PurePosixPath(name)

    if (
        "\\" in name
        or ":" in name
        or path.is_absolute()
        or ".." in path.parts
        or not path.parts
        or path.parts[0] not in {"qwen", "omniedu"}
    ):
        raise ValueError("허용하지 않는 배포 파일 경로입니다.")

    # 경로를 해석한 뒤에도 배포 폴더 안에 있는 파일만 허용
    target = root.joinpath(*path.parts).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("배포 폴더 밖의 경로입니다.")

    return target


def verify_files(folder, release):
    for name, expected in release["files"].items():
        path = safe_target(folder, name)
        if not path.is_file() or sha256(path) != expected:
            raise ValueError("배포 파일 검증 실패: " + name)


def prepare_adapters(ticket):
    release = ticket["release"]

    if (
        release["release"] != RELEASE
        or release["archive_sha256"] != ZIP_SHA256
        or release["archive"] != "adapters.zip"
        or set(release["models"]) != {"qwen", "omniedu"}
    ):
        raise ValueError("이 코드와 다른 배포 버전입니다.")

    for name, item in release["models"].items():
        definition = runtime.MODELS[name]
        fields = [
            ("model_id", "id"),
            ("revision", "revision"),
            ("folder", "folder"),
        ]
        for field, key in fields:
            if item[field] != definition[key]:
                raise ValueError("기본 모델 버전이 코드와 다릅니다.")

    deployed = ROOT / ".venv/ocr-deploy" / RELEASE
    # 기존 배포본도 파일별 해시가 일치할 때만 재사용
    if deployed.exists():
        verify_files(deployed, release)
        print("체크포인트: 기존 검증된 파일 재사용", flush=True)
        return deployed

    cache = ROOT / ".venv/ocr-downloads" / RELEASE
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / "adapters.zip"

    if not archive.is_file() or sha256(archive) != ZIP_SHA256:
        expires = datetime.fromisoformat(ticket["expires_at"])
        if expires <= datetime.now(timezone.utc):
            raise ValueError(
                "다운로드 링크가 만료됐습니다. 새 링크 파일이 필요합니다."
            )

        url = urlsplit(ticket["archive_url"])
        if (
            url.scheme != "https"
            or url.username
            or url.password
            or not (url.hostname or "").endswith(
                ".r2.cloudflarestorage.com"
            )
        ):
            raise ValueError("R2 다운로드 주소를 확인하세요.")

        partial = cache / "adapters.zip.part"
        count = 0
        print("R2 체크포인트 다운로드 시작", flush=True)

        with urlopen(ticket["archive_url"], timeout=60) as response:
            with partial.open("wb") as output:
                for chunk in iter(
                    lambda: response.read(1024 * 1024), b""
                ):
                    count += len(chunk)
                    if count > release["archive_bytes"]:
                        raise ValueError("예상 파일 크기를 초과했습니다.")
                    output.write(chunk)

        # 다운로드가 중단된 파일의 재사용을 막기 위해 크기와 해시 검증 후에만 이름 변경
        if (
            count != release["archive_bytes"]
            or sha256(partial) != ZIP_SHA256
        ):
            raise ValueError("다운로드 크기 또는 SHA-256 검증 실패")

        partial.replace(archive)

    deployed.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="hybrid-", dir=deployed.parent
    ) as temporary:
        staging = Path(temporary) / "content"
        staging.mkdir()

        with zipfile.ZipFile(archive) as bundle:
            names = bundle.namelist()

            if (
                len(names) != len(release["files"])
                or set(names) != set(release["files"])
            ):
                raise ValueError("ZIP 파일 목록이 배포 정보와 다릅니다.")

            size = sum(info.file_size for info in bundle.infolist())
            if size > 128 * 1024 * 1024:
                raise ValueError("압축 해제 크기가 예상 범위를 초과합니다.")

            for name in names:
                target = safe_target(staging, name)
                target.parent.mkdir(parents=True, exist_ok=True)

                with bundle.open(name) as source:
                    with target.open("xb") as output:
                        for chunk in iter(
                            lambda: source.read(1024 * 1024), b""
                        ):
                            output.write(chunk)

        verify_files(staging, release)
        staging.rename(deployed)

    print("체크포인트 다운로드·검증 완료", flush=True)
    return deployed


def prepare_base(name, checkpoint):
    config = read_json(checkpoint.parent / "run_config.json")
    definition = runtime.MODELS[name]

    if config["model_definition"] != definition:
        raise ValueError("학습 당시 모델 정의가 현재 코드와 다릅니다.")

    destination = runtime.model_directory(name)

    if destination.exists():
        if runtime.local_model_info(name) != config["local_model"]:
            raise ValueError(
                name + ": 기존 기본 모델이 다릅니다. 덮어쓰지 않습니다."
            )
        print(name + ": 기존 기본 모델 재사용", flush=True)
        return

    from huggingface_hub import snapshot_download

    staging = (
        destination.parent
        / ".downloads"
        / (definition["folder"] + "-" + definition["revision"])
    )

    print(name + ": 고정 버전 기본 모델 다운로드 시작", flush=True)

    snapshot_download(
        repo_id=definition["id"],
        revision=definition["revision"],
        local_dir=staging,
    )

    expected = config["local_model"]
    metadata = (
        staging / ".cache/huggingface/download/config.json.metadata"
    )
    weights = {
        path.name: path.stat().st_size
        for path in staging.glob("*.safetensors")
    }

    if (
        sha256(staging / "config.json") != expected["config_sha256"]
        or weights != expected["weight_files"]
        or not metadata.is_file()
        or metadata.read_text().splitlines()[0]
        != expected["cached_revision"]
    ):
        raise ValueError(
            name + ": 다운로드 결과가 학습 당시 기록과 다릅니다."
        )

    staging.rename(destination)

    if runtime.local_model_info(name) != expected:
        raise ValueError(name + ": 기본 모델 정보 검증 실패")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ticket", type=Path)
    parser.add_argument("--serve", action="store_true")
    args = parser.parse_args()

    ticket = read_json(args.ticket)
    folder = prepare_adapters(ticket)

    checkpoints = {}
    for name in ("qwen", "omniedu"):
        checkpoints[name] = safe_target(
            folder, ticket["release"]["models"][name]["checkpoint"]
        )
        prepare_base(name, checkpoints[name])

    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        "-u",
        str(ROOT / "backend/experiments/serve_qwen_beta.py"),
        "--checkpoint",
        str(checkpoints["qwen"]),
        "--omniedu-checkpoint",
        str(checkpoints["omniedu"]),
    ]

    subprocess.run(
        command + ["--check-only"], check=True, cwd=ROOT
    )
    print("준비 완료. 학습은 실행하지 않았습니다.", flush=True)

    if args.serve:
        subprocess.run(command, check=True, cwd=ROOT)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("중단했습니다.")
    except Exception as error:
        print("준비 실패 유형:", type(error).__name__)
        if isinstance(error, (ValueError, FileNotFoundError)):
            print(str(error))
        sys.exit(1)