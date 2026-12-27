# 모델을 메모리에 올리거나 학습하지 않고 설정만 확인

import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
MODEL_FILES = ("inference.json", "inference.yml", "inference.pdiparams")


def report(*, root=ROOT, local_qwen=False):
    local = dotenv_values(root / ".env")

    def setting(name, default=""):
        return (os.getenv(name) or local.get(name) or default).strip()

    def folder(name, default):
        path = Path(setting(name, default)).expanduser()
        return path if path.is_absolute() else root / path

    layout = folder("DIDGO_LAYOUT_MODEL_DIR", ".venv/layout-model-cache/official_models/PP-DocLayout_plus-L")
    orientation = folder("DIDGO_ORIENTATION_MODEL_DIR", ".venv/ocr-models/PP-LCNet_x1_0_doc_ori")
    # 실제 모델을 불러오지 않고 파일과 패키지의 설치 여부만 확인
    checks = {
        "qwen_url_configured": bool(setting("DIDGO_QWEN_URL", "http://127.0.0.1:8091/v1")),
        "terra_key_present": bool(setting("DIDGO_TERRA_API_KEY") or setting("OPENAI_API_KEY")),
        "layout_model_files_present": all((layout / f).is_file() for f in MODEL_FILES),
        "orientation_model_files_present": all((orientation / f).is_file() for f in MODEL_FILES),
        "api_dependencies_present": all(find_spec(n) is not None for n in ("PIL", "paddle", "paddleocr", "fastapi")),
    }
    if local_qwen:
        base = folder("DIDGO_QWEN_MODEL_DIR", ".venv/finetune-models/Qwen3-VL-4B-Instruct")
        checkpoint = setting("DIDGO_QWEN_CHECKPOINT")
        adapter = folder("DIDGO_QWEN_CHECKPOINT", checkpoint) if checkpoint else None
        checks.update(qwen_base_present=(base / "config.json").is_file(),
                      qwen_adapter_present=bool(adapter and (adapter / "adapter_config.json").is_file()
                                                and (adapter / "adapter_model.safetensors").is_file()
                                                and (adapter.parent / "run_config.json").is_file()))
    required = [value for key, value in checks.items()
                if key != "terra_key_present" or setting("DIDGO_TERRA_ENABLED", "1") == "1"]
    return {"status": "configuration_ok" if all(required) else "needs_setup", "checks": checks,
            "qwen_model": setting("DIDGO_QWEN_MODEL", "qwen3vl-4b-ocr-lora"),
            "terra_model": "gpt-6.1-terra", "external_requests": False,
            "models_loaded": False, "training_started": False}


def main():
    parser = argparse.ArgumentParser(description="네트워크 호출 없이 로컬 OCR 설정 점검")
    parser.add_argument("--local-qwen", action="store_true", help="Also check configured existing Qwen/adapter files")
    args = parser.parse_args()
    result = report(local_qwen=args.local_qwen)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "configuration_ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
