"""Run the integrated student web API with the existing local hybrid models."""

import argparse
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv
import uvicorn


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.getenv("API_PORT", "8000")))
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    defaults = {
        "DIDGO_QWEN_URL": "http://127.0.0.1:8091/v1",
        "DIDGO_QWEN_MODEL": "qwen3vl-4b-ocr-lora",
        "DIDGO_OMNIEDU_MODEL": "omniedu-4b-ocr-lora",
        "DIDGO_OCR_TIMEOUT": "300",
        "DIDGO_TUTOR_PROVIDER": "openai-compatible",
        "DIDGO_TUTOR_URL": "http://127.0.0.1:8091/v1",
        "DIDGO_TUTOR_MODEL": "qwen3vl-4b-base-tutor",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)

    from app.student_api import app
    from app.db.student_store import configured_student_database, is_postgres
    from app.ocr_jobs import configured_ocr_models
    from app.student_photo_r2 import R2PhotoStore

    if args.check_only:
        database = configured_student_database(str(ROOT / "data/local/solution-flow.sqlite3"))
        print(json.dumps({
            "status": "configuration_ok",
            "database": "postgresql" if is_postgres(database) else "sqlite",
            "photo_storage": "r2" if R2PhotoStore.from_env() else "database",
            "ocr_models": configured_ocr_models(),
            "tutor_provider": os.environ["DIDGO_TUTOR_PROVIDER"],
            "tutor_model": os.environ["DIDGO_TUTOR_MODEL"],
            "port": args.port,
            "external_requests": False,
            "ocr_started": False,
        }))
        return
    uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1)


if __name__ == "__main__":
    main()
