"""Qwen 없이 CPU로 사진의 레이아웃·그림 자르기를 검사하고 HTML을 만든다."""

import argparse
from datetime import datetime
from html import escape
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.ocr.layout_detector import DocumentLayoutDetector, MODEL_NAME
from app.ocr.layout_review import inspect_image, write_json


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def collect_images(inputs):
    images = set()
    for path in inputs:
        path = path.resolve()
        if path.is_dir():
            found = {p.resolve() for p in path.rglob("*")
                     if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES}
            if not found:
                raise ValueError(f"사진이 없는 폴더입니다: {path}")
            images.update(found)
        elif path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            images.add(path)
        else:
            raise ValueError(f"사진 파일 또는 폴더를 확인해 주세요: {path}")
    return sorted(images)


def index_html(results):
    entries = []
    for result in results:
        path = result["path"]
        if result["status"] == "failed":
            text = f"실패: {escape(result['error'])}"
        else:
            text = (
                f"<a href='{path}/review.html'>원본·박스·잘라낸 그림 비교</a> · "
                f"그림 {result['visual_count']}개 · 경고 {len(result['warnings'])}개"
            )
        entries.append(f"<li><b>{escape(result['source_name'])}</b><p>{text}</p></li>")
    return (
        '<!doctype html><html lang="ko"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>CPU 레이아웃 검사 목록</title>'
        '<style>body{max-width:1000px;margin:24px auto;padding:0 16px;'
        'font:16px/1.7 sans-serif}li{margin:20px 0;overflow-wrap:anywhere}</style>'
        "<h1>CPU 레이아웃 검사</h1><p>Qwen·OCR 전사·학습을 실행하지 않았습니다. "
        "그림 검출과 잘린 범위는 원본과 직접 비교해 주세요.</p>"
        '<p><a href="summary.json">전체 검사 결과 JSON</a></p>'
        f"<ol>{''.join(entries)}</ol></html>"
    )


def main(argv=None, *, detector_factory=DocumentLayoutDetector):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path, help="사진 파일 또는 폴더. 폴더는 하위 폴더까지 검사")
    parser.add_argument("--model-dir", type=Path, help="로컬 PP-DocLayout_plus-L 폴더 (환경 변수 DIDGO_LAYOUT_MODEL_DIR 지원)")
    parser.add_argument("--output-dir", type=Path, help="새 결과 폴더. 이미 있는 폴더는 덮어쓰지 않음")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 180, 270), default=0,
                        help="EXIF 처리 후 반시계 방향 회전. 기본 0, 자동 방향 모델은 실행하지 않음")
    parser.add_argument("--expect-visual", action="store_true",
                        help="검사할 모든 사진에 그림이 있다고 지정. 그림 0개이면 경고")
    parser.add_argument("--strict", action="store_true", help="검출 경고가 있어도 종료 코드 1 반환")
    args = parser.parse_args(argv)
    model_dir = args.model_dir or Path(os.getenv(
        "DIDGO_LAYOUT_MODEL_DIR",
        str(ROOT / ".venv/layout-model-cache/official_models" / MODEL_NAME),
    ))
    required = ("inference.json", "inference.yml", "inference.pdiparams")
    if any(not (model_dir / name).is_file() for name in required):
        parser.error("로컬 레이아웃 모델 파일이 없습니다. --model-dir에 PP-DocLayout_plus-L 폴더를 지정해 주세요.")
    try:
        images = collect_images(args.images)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    output = args.output_dir or (
        ROOT / ".venv/layout-check" / datetime.now().strftime("cpu-%Y%m%d-%H%M%S-%f")
    )
    output = output.resolve()
    if output.exists():
        parser.error("결과 폴더가 이미 있습니다. 이전 결과 보존을 위해 새 경로를 사용해 주세요.")
    if any(path.is_dir() and output.is_relative_to(path.resolve()) for path in args.images):
        parser.error("결과 폴더는 입력 사진 폴더 밖에 지정해 주세요.")
    output.mkdir(parents=True, exist_ok=False)
    # Load one CPU model for the whole batch. Never download or contact a Qwen server.
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(ROOT / ".venv/layout-model-cache"))
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    detector = detector_factory(model_dir)
    results = []
    for index, image_path in enumerate(images, start=1):
        relative = f"image-{index:04d}"
        destination = output / relative
        try:
            result = inspect_image(
                image_path.read_bytes(), detector, destination,
                source_name=image_path.name, rotation=args.rotation,
                expect_visual=args.expect_visual,
            )
        except Exception as error:
            # Keep the rest of a batch useful, but never count unavailable detection as success.
            result = {"status": "failed", "structural_checks": "failed",
                      "source_name": image_path.name,
                      "error": f"{type(error).__name__}: {error}"}
            destination.mkdir(exist_ok=True)
            write_json(destination / "error.json", result)
        result = {**result, "source_path": str(image_path), "path": relative}
        results.append(result)
        summary = {
            "schema_version": "cpu-layout-review-batch-v1",
            "device": "cpu", "ocr_executed": False, "model_dir": str(model_dir.resolve()),
            "rotation_ccw": args.rotation, "total": len(images), "completed": len(results),
            "structural_passed": sum(r["status"] != "failed" for r in results),
            "failed": sum(r["status"] == "failed" for r in results),
            "warning_images": sum(bool(r.get("warnings")) for r in results),
            "manual_review_required": True, "results": results,
        }
        write_json(output / "summary.json", summary)
        (output / "index.html").write_text(index_html(results), encoding="utf-8")
        print(f"[{index}/{len(images)}] {image_path.name}: {result['status']} "
              f"visuals={result.get('visual_count', 0)} warnings={len(result.get('warnings', []))}",
              flush=True)
    print("Output:", output, flush=True)
    return int(bool(summary["failed"] or (args.strict and summary["warning_images"])))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
