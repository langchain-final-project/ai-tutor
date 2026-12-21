# 학생 웹 API와 동일한 하이브리드 OCR 구성 사용

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ocr_jobs import build_qwen_pipeline


def main():
    parser = argparse.ArgumentParser(description="문제 사진 한 장에 하이브리드 OCR 실행")
    parser.add_argument("image", type=Path)
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    # 학생 웹 API와 같은 설정으로 OCR 처리 경로 구성
    pipeline = build_qwen_pipeline()
    content = args.image.read_bytes()
    if args.stream:
        for event in pipeline.stream(content):
            print(json.dumps(event, ensure_ascii=False), flush=True)
    else:
        print(json.dumps(pipeline.recognize(content), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
