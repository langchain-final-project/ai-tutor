"""Run the same hybrid OCR factory as the student web API on one image."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ocr_jobs import build_qwen_pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    pipeline = build_qwen_pipeline()
    content = args.image.read_bytes()
    if args.stream:
        for event in pipeline.stream(content):
            print(json.dumps(event, ensure_ascii=False), flush=True)
    else:
        print(json.dumps(pipeline.recognize(content), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
