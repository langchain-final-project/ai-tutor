"""Package the two trained OCR adapters without loading models or training."""

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = "hybrid-20261204-v1"

RUNS = {
    "qwen": "m1_shared_qwen_train_20261128T233601_233008_0900",
    "omniedu": "m1_shared_omniedu_train_20261128T235026_357313_0900",
}

CHECKPOINT = "checkpoint-000144"

CHECKPOINT_FILES = [
    "adapter_config.json",
    "adapter_model.safetensors",
    "chat_template.jinja",
    "checkpoint_info.json",
    "processor_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    assets = []
    models = {}
    manifest_hashes = set()

    # 먼저 모든 원본 파일을 검사합니다.
    for name, folder in RUNS.items():
        run = ROOT / ".venv" / "finetune-runs" / folder
        checkpoint = run / CHECKPOINT

        config_path = run / "run_config.json"
        config = read_json(config_path)
        info = read_json(checkpoint / "checkpoint_info.json")

        if config["model"] != name or info["model"] != name:
            raise ValueError(f"{name}: 모델 정보가 다릅니다.")

        if config["purpose"] != "train":
            raise ValueError(f"{name}: 본 학습 결과가 아닙니다.")

        if info["manifest_sha256"] != config["manifest_sha256"]:
            raise ValueError(f"{name}: 학습 데이터 기록이 다릅니다.")

        if sha256(config_path) != info["run_config_sha256"]:
            raise ValueError(f"{name}: 실행 설정 검증 실패")

        adapter = checkpoint / "adapter_model.safetensors"
        if sha256(adapter) != info["adapter_sha256"]:
            raise ValueError(f"{name}: 체크포인트 검증 실패")

        manifest_hashes.add(config["manifest_sha256"])
        assets.append((config_path, f"{name}/run_config.json"))

        for filename in CHECKPOINT_FILES:
            source = checkpoint / filename
            if not source.is_file():
                raise FileNotFoundError(source)
            assets.append((source, f"{name}/{CHECKPOINT}/{filename}"))

        definition = config["model_definition"]
        models[name] = {
            "model_id": definition["id"],
            "revision": definition["revision"],
            "folder": definition["folder"],
            "checkpoint": f"{name}/{CHECKPOINT}",
            "adapter_sha256": info["adapter_sha256"],
        }

    if len(manifest_hashes) != 1:
        raise ValueError("두 모델의 공통 학습 데이터 기록이 다릅니다.")

    # 기존 배포 파일을 덮어쓰지 않습니다.
    output = ROOT / ".venv" / "ocr-distribution" / RELEASE
    output.mkdir(parents=True, exist_ok=False)

    archive = output / "adapters.zip"
    with zipfile.ZipFile(
        archive, mode="x", compression=zipfile.ZIP_DEFLATED
    ) as bundle:
        for source, destination in assets:
            bundle.write(source, arcname=destination)

    release = {
        "release": RELEASE,
        "archive": archive.name,
        "archive_sha256": sha256(archive),
        "archive_bytes": archive.stat().st_size,
        "models": models,
        "files": {
            destination: sha256(source)
            for source, destination in assets
        },
    }

    release_path = output / "release.json"
    with release_path.open("x", encoding="utf-8") as file:
        json.dump(release, file, ensure_ascii=False, indent=2)
        file.write("\n")

    print("배포 파일 준비 완료")
    print(f"체크포인트 ZIP: {archive}")
    print(f"버전·검증 정보: {release_path}")
    print("학습 및 R2 업로드는 실행하지 않았습니다.")


if __name__ == "__main__":
    main()
    