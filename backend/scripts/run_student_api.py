# 로컬과 Compose에서 같은 릴리스 사전 검사 적용

import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from dotenv import load_dotenv
import uvicorn


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def release_endpoint(url):
    # 실제 연결 전에 잘못된 URL이나 이전 Ollama 및 OmniEdu 기본 주소 탐지
    try:
        parsed = urlsplit(url)
        local = parsed.hostname in {"127.0.0.1", "::1", "localhost", "host.docker.internal"}
        return bool(parsed.hostname and parsed.scheme in {"http", "https"} and not parsed.username
                    and not parsed.query and not parsed.fragment and parsed.port != 0
                    and not (local and parsed.port in {11434, 18092}))
    except ValueError:
        return False


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="로컬 또는 Compose 환경에서 학생 API 실행")
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1",
                        help="Compose binds all container interfaces and only publishes to host loopback")
    parser.add_argument("--port", type=int, default=int(os.getenv("API_PORT", "8000")))
    parser.add_argument("--release", action="store_true", help="Use the pinned Qwen, SOL and Terra profile")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    defaults = {
        "DIDGO_QWEN_URL": "http://127.0.0.1:8091/v1",
        "DIDGO_QWEN_MODEL": "qwen3vl-4b-ocr-lora",
        "DIDGO_OCR_TIMEOUT": "120" if args.release else "300",
        "DIDGO_TUTOR_PROVIDER": "openai",
        "DIDGO_SOLVER_MODEL": "gpt-6.2-sol",
        "DIDGO_TUTOR_URL": "http://127.0.0.1:8091/v1",
        "DIDGO_TUTOR_MODEL": "qwen3vl-4b-base-tutor",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)

    if args.release:
        from scripts.check_release import configure_runtime
        configure_runtime(os.environ)

    from app.db.student_store import configured_student_database, is_postgres
    from app.ocr_jobs import configured_ocr_models, configured_ocr_pipeline, configured_pipeline_version
    from app.student_photo_r2 import R2PhotoStore
    from app.tutor.solver_config import solver_model

    if args.check_only or args.release:
        from app.ocr.terra import TerraVisionClient
        from app.ocr.terra_budget import NANOS_PER_USD
        from app.tutor.solver_config import solver_transport

        review_client = TerraVisionClient.from_env()
        solver = solver_transport()
        shared_limit_usd = review_client.budget_limit_nanos / NANOS_PER_USD
        type_ready = review_client.enabled and bool(review_client.api_key)
        solver_ready = solver.enabled and bool(solver.api_key)

    ocr_checks = None
    missing = []
    database = configured_student_database(str(ROOT / "data/local/solution-flow.sqlite3"))
    try:
        photo_store = R2PhotoStore.from_env()
    except ValueError as error:
        parser.error(str(error))
    if os.getenv("NEON_DATABASE_URL") and not is_postgres(database):
        missing.append("neon_postgresql_url")
    if photo_store is not None and not is_postgres(database):
        missing.append("r2_requires_postgresql")
    if args.release:
        from scripts.check_ocr_setup import report
        ocr_checks = report()["checks"]
        ocr_checks["qwen_url_configured"] = release_endpoint(os.environ["DIDGO_QWEN_URL"])
        required = {**ocr_checks, "type_review_configured": type_ready, "solver_configured": solver_ready}
        missing.extend(name for name, ok in required.items() if not ok)
    # 필수 설정 누락 시 서버 시작 중단. 점검 모드에서는 누락 항목을 포함한 결과 보고
    if missing and not args.check_only:
        parser.error("배포 설정을 확인하세요. " + ", ".join(missing))

    if args.check_only:
        from app.tutor.bank_assets import archive_status

        pipeline = configured_ocr_pipeline()
        terra = None
        if pipeline == "qwen-terra":
            from app.ocr.layout_detector import get_layout_detector

            model_dir = get_layout_detector().model_dir
            terra = {
                "doclayout_model_files_present": all(
                    (model_dir / filename).is_file()
                    for filename in ("inference.json", "inference.yml", "inference.pdiparams")
                ),
                "doclayout_runtime_present": all(find_spec(name) is not None for name in ("paddle", "paddleocr")),
                "api_key_present": any(os.getenv(name, "").strip() for name in (
                    "DIDGO_TERRA_API_KEY", "OPENAI_API_KEY"
                )),
            }
        incomplete = bool(missing) or (terra is not None and not all(terra.values()))
        print(json.dumps({
            "status": "configuration_incomplete" if incomplete else "configuration_ok",
            "database": "postgresql" if is_postgres(database) else "sqlite",
            "photo_storage": "r2" if photo_store is not None else "database",
            "question_archives": archive_status(),
            "configuration_errors": missing,
            "ocr_release": os.getenv("DIDGO_OCR_RELEASE") or "unverified",
            "ocr_checks": ocr_checks,
            "ocr_models": configured_ocr_models(),
            "ocr_pipeline": pipeline,
            "ocr_pipeline_version": configured_pipeline_version(),
            "terra": terra,
            "tutor_provider": os.environ["DIDGO_TUTOR_PROVIDER"],
            "tutor_model": (solver_model() if os.environ["DIDGO_TUTOR_PROVIDER"] == "openai"
                            else os.environ["DIDGO_TUTOR_MODEL"]),
            "solver_model": solver_model(),
            "type_review_model": review_client.model,
            "shared_model_budget_limit_usd": shared_limit_usd,
            "type_review_configured": type_ready,
            "solver_configured": solver_ready,
            "model_identity_verified": False,
            "port": args.port,
            "external_requests": False,
            "ocr_started": False,
        }))
        return int(incomplete)
    if args.release:
        print(f"SOL/Terra shared budget limit (USD) = {shared_limit_usd}", flush=True)
    from app.student_api import app
    uvicorn.run(app, host=args.host, port=args.port, workers=1)


if __name__ == "__main__":
    sys.exit(main())
