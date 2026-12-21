# 학생 자료와 분리한 고정 예시로 로컬 OCR 결과 대조

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image

from app.ocr.llama import LlamaClient
from app.ocr.trained import TRAINING_PROMPT, parse_transcription

FIXTURES = {
    'triangle-angles.jpg': ('45', '95', 'x'),
    'pentagon-interior.png': ('90', '105', '115', '125', 'x'),
    'solid-cylinder.png': ('7', '13'),
}
ROOT = Path(__file__).resolve().parents[1] / 'tests/fixtures/geometry_photos'


def compare(models):
    rows = []
    for name, markers in FIXTURES.items():
        buf = BytesIO()
        with Image.open(ROOT / name) as image:
            image.convert('RGB').save(buf, format='PNG')
        data = buf.getvalue()
        # 두 모델에 동일한 이미지 바이트를 전달해 입력 차이로 인한 오차 방지
        for port, model in models:
            client = LlamaClient(f'http://127.0.0.1:{port}', model_name=model, timeout=120)
            row = dict(fixture=name, sha256=sha256(data).hexdigest(), model=model, port=port,
                       expected=len(markers), missing=list(markers), structured=False)
            try:
                result = next(event for event in client.stream(data, TRAINING_PROMPT) if event['type'] == 'complete')
                text = result['text']
                row.update(seconds=result['seconds'], finish=result['finish_reason'], usage=result['usage'],
                           missing=[m for m in markers if not re.search(rf'(?<![a-z0-9]){m}(?![0-9])', text, re.I)])
                parse_transcription(text)
                row['structured'] = result['finish_reason'] == 'stop'
            except Exception as exc:
                row['error'] = type(exc).__name__
            rows.append(row)
    return rows


if __name__ == '__main__':
    parser = ArgumentParser(description="모델 전환과 DB 접근 없이 두 OCR 릴리스 비교")
    parser.add_argument('--baseline-port', type=int, default=18091)
    parser.add_argument('--baseline-model', default='qwen3vl-4b-ocr-lora')
    parser.add_argument('--candidate-port', type=int, default=8091)
    parser.add_argument('--candidate-model', default='qwen3vl-4b-ocr-lora')
    args = parser.parse_args()
    baseline = (args.baseline_port, args.baseline_model)
    candidate = (args.candidate_port, args.candidate_model)
    if baseline == candidate:
        parser.error('서로 다른 모델 또는 포트를 지정하세요.')
    results = compare([baseline, candidate])
    print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(int(any('error' in row or not row['structured'] or row['missing'] for row in results)))
