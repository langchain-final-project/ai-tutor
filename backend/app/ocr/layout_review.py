"""CPU layout inspection artifacts, without OCR text or a model API."""

from contextlib import contextmanager
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .layout import ProblemLayout
from .images import open_image


VISUAL_KINDS = {"figure", "graph", "table"}


@contextmanager
def layout_source(content, rotation):
    if type(rotation) is not int or rotation not in {0, 90, 180, 270}:
        raise ValueError("사진 회전은 0, 90, 180, 270 중 하나여야 합니다.")
    with open_image(content) as original, original.rotate(rotation, expand=True) as image:
        yield image


def png_bytes(image):
    with BytesIO() as output:
        image.save(output, "PNG")
        return output.getvalue()


COLORS = {
    "text": "#2563eb", "formula": "#dc2626", "figure": "#9333ea",
    "graph": "#c2410c", "table": "#15803d", "unknown": "#ca8a04",
    "group": "#64748b",
}


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def overlap_ratio(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return intersection / (area_a + area_b - intersection)


def review_html(report):
    """All images are local files; names from photographs are escaped."""
    warnings = "".join(
        f"<li>{escape(item['message'])}</li>" for item in report["warnings"]
    )
    cards = []
    for asset in report["visuals"]:
        cards.append(
            f"<article><h3>{escape(asset['id'])}: {escape(asset['kind'])}</h3>"
            f"<a href='{asset['path']}' target='_blank' rel='noopener'>"
            f"<img src='{asset['path']}' alt='잘라낸 {escape(asset['kind'])}'></a>"
            f"<p>좌표: {asset['bbox']} / 크기: {asset['image_size']}</p>"
            f"<p>원본 영역 픽셀 일치: 확인</p></article>"
        )
    if not cards:
        cards.append("<p>별도로 검출된 그림이 없습니다. 원본에 그림이 있는지 확인해 주세요.</p>")
    return (
        '<!doctype html><html lang="ko"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>CPU 레이아웃 검수</title>'
        '<style>body{max-width:1200px;margin:24px auto;padding:0 16px;'
        'font:16px/1.6 sans-serif;color:#172033}img{max-width:100%;height:auto}'
        '.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));'
        'gap:16px}article{border:1px solid #ccd3de;padding:12px;min-width:0}'
        '.note{background:#fff4dd;padding:12px}p{overflow-wrap:anywhere}'
        'a{color:#174fbe}</style>'
        f"<h1>{escape(report['source_name'])}</h1>"
        "<p>Qwen 없이 CPU 레이아웃 검출과 원본 픽셀 자르기만 실행했습니다. "
        "박스·잘린 그림을 원본과 비교해 주세요. 이미지 정합성 통과가 검출 정확도를 뜻하지는 않습니다.</p>"
        f"<p>회전: 반시계 방향 {report['rotation_ccw']}° · 그림 {len(report['visuals'])}개 · "
        "검수 상태: 사람이 확인해야 함</p>"
        '<div class="note"><b>확인 사항</b><ul>'
        f"{warnings or '<li>자동 점검 경고가 없습니다. 그림 누락·잘림은 직접 확인해 주세요.</li>'}"
        "</ul></div>"
        '<div class="grid"><article><h2>검출 박스</h2>'
        '<a href="layout-preview.png" target="_blank" rel="noopener">'
        '<img src="layout-preview.png" alt="영역별 검출 박스"></a>'
        '<p>파랑: 글자 · 빨강: 수식 · 보라: 그림 · 주황: 그래프 · 초록: 표</p></article>'
        '<article><h2>검출 기준 원본</h2><a href="ocr-image.png" target="_blank" rel="noopener">'
        '<img src="ocr-image.png" alt="EXIF와 지정 회전 적용 후 원본"></a></article></div>'
        f'<h2>잘라낸 그림·그래프·표</h2><div class="grid">{"".join(cards)}</div>'
        '<h2>검수 체크</h2><p><label><input type="checkbox">원본의 필요한 그림이 모두 있다</label></p>'
        '<p><label><input type="checkbox">점 이름·숫자·선·눈금이 잘리지 않았다</label></p>'
        '<p><label><input type="checkbox">중복 후보와 텍스트 상자를 확인했다</label></p>'
        '<p>체크 항목은 화면 확인용이며 저장되거나 학습 자료로 사용되지 않습니다.</p>'
        '<p><a href="layout-review.json">검사 결과 JSON</a> · '
        '<a href="layout.json">웹과 같은 형식의 레이아웃</a> · '
        '<a href="detections.json">검출기 원본 결과</a></p></html>'
    )


def inspect_image(content, detector, output_dir, *, source_name="", rotation=0,
                  expect_visual=False):
    """Reuse web image coordinates/cropping, preserving every detector candidate.

    Structural checks only: missing or incorrect semantic detections still need
    a human reviewer. This never synthesizes an OCR result or training label.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    with layout_source(content, rotation) as source:
        source.save(output_dir / "ocr-image.png")
        detection = detector.detect(source)
        write_json(output_dir / "layout-detection.json", detection)
        if detection.get("status") not in {"detected", "not_detected"}:
            raise ValueError("CPU 레이아웃 검출 불가: 로컬 모델 파일과 CPU 의존성을 확인해 주세요.")
        layout = ProblemLayout.model_validate(detection.get("layout"))
        if tuple(layout.image_size) != source.size:
            raise ValueError("검출 좌표의 이미지 크기가 원본과 다릅니다.")
        write_json(output_dir / "layout.json", layout.model_dump(mode="json"))
        write_json(output_dir / "layout-report.json", detection.get("report") or {})
        # Keep compatibility with convert_problem_layout.py.
        raw = (detection.get("report") or {}).get("raw_detections")
        if raw is not None:
            write_json(output_dir / "detections.json", raw)

        visuals = []
        (output_dir / "images").mkdir()
        for region in sorted(layout.regions, key=lambda r: (r.reading_order, r.id)):
            if region.kind not in VISUAL_KINDS:
                continue
            asset_id = f"visual-{len(visuals) + 1:03d}"
            relative = f"images/{asset_id}-{region.kind}.png"
            with source.crop(region.bbox) as crop:
                data = png_bytes(crop)
                (output_dir / relative).write_bytes(data)
                with Image.open(BytesIO((output_dir / relative).read_bytes())) as saved:
                    if saved.size != crop.size or saved.convert("RGB").tobytes() != crop.convert("RGB").tobytes():
                        raise ValueError("저장된 PNG와 원본 영역의 픽셀이 다릅니다.")
                visuals.append({
                    "id": asset_id, "region_id": region.id, "kind": region.kind,
                    "bbox": list(region.bbox), "path": relative,
                    "image_size": list(crop.size), "sha256": sha256(data).hexdigest(),
                    "pixel_check": "passed",
                })

        warnings = []
        if not visuals and expect_visual:
            warnings.append({
                "code": "expected_visual_missing",
                "message": "그림이 있을 것으로 지정했지만 검출된 그림이 없습니다. "
                           "선분 그림 등이 글자로 분류되지 않았는지 확인해 주세요.",
            })
        for index, asset in enumerate(visuals):
            for other in visuals[:index]:
                overlap = overlap_ratio(asset["bbox"], other["bbox"])
                if overlap >= 0.85:
                    exact = asset["bbox"] == other["bbox"]
                    warnings.append({
                        "code": "duplicate_visual" if exact else "overlapping_visuals",
                        "asset_ids": [other["id"], asset["id"]],
                        "iou": round(overlap, 4),
                        "message": f"{other['id']}와 {asset['id']}의 영역이 "
                                   + ("같습니다." if exact else "크게 겹칩니다.")
                                   + " 중복 여부를 확인해 주세요. 검출 후보는 모두 보존했습니다.",
                    })
        with source.copy() as preview:
            draw = ImageDraw.Draw(preview)
            width = max(2, round(source.width / 500))
            for region in layout.regions:
                if region.kind == "group":
                    continue
                color = COLORS[region.kind]
                left, top, right, bottom = region.bbox
                draw.rectangle((left, top, right - 1, bottom - 1), outline=color, width=width)
                draw.text((left + 2, top + 2), f"{region.id}: {region.kind}", fill=color)
            preview.save(output_dir / "layout-preview.png")

        result = {
            "schema_version": "cpu-layout-review-v1",
            "status": "needs_review", "structural_checks": "passed",
            "model": detection.get("model"), "device": "cpu",
            "source_name": source_name, "uploaded_image_sha256": sha256(content).hexdigest(),
            "image_size": list(source.size), "coordinate_space": "ocr_image",
            "rotation_ccw": rotation, "layout_status": detection["status"],
            "region_count": len(layout.regions), "visual_count": len(visuals),
            "visuals": visuals, "warnings": warnings,
            "ocr_executed": False, "training_eligible": False,
            "manual_review_required": True,
        }
        write_json(output_dir / "layout-review.json", result)
        (output_dir / "review.html").write_text(review_html(result), encoding="utf-8")
    return result
