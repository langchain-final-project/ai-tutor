# 본문과 표는 Qwen, 도형과 그래프는 Terra로 처리

import argparse
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.ocr import OCRError
from app.ocr_jobs import build_qwen_pipeline
from app.ocr.visual_pipeline import read_problem_visuals
from app.ocr.problem_package import build_problem_package, package_archive


def main() -> int:
    parser = argparse.ArgumentParser(description="Qwen과 Terra로 문제 사진 한 장 인식")
    parser.add_argument("image", type=Path)
    parser.add_argument("--release", action="store_true", help="학생 API와 같은 고정 OCR 설정 사용")
    parser.add_argument("--package-output", type=Path, help="Write the JSON+PNG ZIP without overwriting an existing file")
    parser.add_argument("--stream", action="store_true", help="진행·토큰·최종 결과를 JSON Lines로 출력")
    parser.add_argument("--qwen-url", help="Qwen 모델 서버 주소")
    parser.add_argument("--omniedu-url", help="OmniEdu 모델 서버 주소; 기본은 Qwen과 같은 서버")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout은 양수여야 합니다.")
    load_dotenv(ROOT / ".env")
    if args.release:
        from scripts.check_release import configure_runtime
        configure_runtime(os.environ)
    for key, value in (("DIDGO_QWEN_URL", args.qwen_url), ("DIDGO_OMNIEDU_URL", args.omniedu_url)):
        if value is not None:
            os.environ[key] = value
    os.environ["DIDGO_OCR_TIMEOUT"] = str(args.timeout)
    os.environ["DIDGO_OMNIEDU_TIMEOUT"] = str(args.timeout)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        pipeline = build_qwen_pipeline()
        pipeline.rotation = args.rotate
        result = None
        content = args.image.read_bytes()
        for event in pipeline.stream(content):
            if args.stream and event["type"] != "result":
                print(json.dumps(event, ensure_ascii=False), flush=True)
            if event["type"] == "result":
                result = event["result"]
        # 본문 판독을 마친 경우에만 그림 정보를 읽고 원본을 포함한 문제 묶음 생성
        if result and result["status"] == "needs_review":
            result = read_problem_visuals(content, result, package_id=args.image.stem)
            result["problem_package"] = build_problem_package(content, result, package_id=args.image.stem)
            if args.package_output:
                data = package_archive(content, result["problem_package"])
                args.package_output.parent.mkdir(parents=True, exist_ok=True)
                with args.package_output.open("xb") as output:
                    output.write(data)
        if args.stream:
            print(json.dumps({"type": "result", "result": result}, ensure_ascii=False), flush=True)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result and result["status"] == "needs_review" else 1
    except (OCRError, OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
