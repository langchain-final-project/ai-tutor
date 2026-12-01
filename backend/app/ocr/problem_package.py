"""Portable text/image packages using saved OCR and the original uploaded photo.

Only metadata is stored alongside the OCR result. ZIP files are materialized from
that metadata on download, without running models or storing public photo paths.
"""

from contextlib import contextmanager
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED

from .images import open_image
from .layout import ProblemLayout
from .selection import crop_photo_region


SCHEMA = "web-problem-package-v1"
VISUAL_KINDS = {"figure", "graph", "table"}


@contextmanager
def package_source(content, selection, rotation):
    if type(rotation) is not int or rotation not in {0, 90, 180, 270}:
        raise ValueError("패키지의 사진 방향을 확인해 주세요.")
    if selection is not None:
        content = crop_photo_region(content, selection)
    with open_image(content) as image, image.rotate(rotation, expand=True) as upright:
        yield upright


def png_bytes(image):
    with BytesIO() as output:
        image.save(output, "PNG")
        return output.getvalue()


def build_problem_package(content, result, *, package_id):
    if result.get("status") != "needs_review" or not result.get("text", "").strip():
        raise ValueError("완료된 OCR 본문이 있어야 문제 자료를 만들 수 있습니다.")
    selection, rotation = result.get("selected_region"), result.get("rotation_ccw", 0)
    warnings = []
    assets, visuals, regions = [], [], []
    detection = result.get("layout_detection") or {}
    with package_source(content, selection, rotation) as source:
        def asset(asset_id, kind, bbox, path):
            with source.crop(bbox) as cropped:
                digest = sha256(png_bytes(cropped)).hexdigest()
            return {"id": asset_id, "kind": kind, "path": path, "mime_type": "image/png",
                    "bbox": list(bbox), "sha256": digest}

        assets.append(asset("source", "source", (0, 0, *source.size), "images/source.png"))
        layout = None
        if detection.get("status") == "detected":
            try:
                layout = ProblemLayout.model_validate(detection.get("layout"))
                if tuple(layout.image_size) != source.size:
                    raise ValueError("검출 좌표와 패키지 원본의 크기가 다릅니다.")
            except (ValueError, TypeError):
                layout = None
        if layout is None:
            warnings.append({"code": "source_only", "message": "별도 그림 영역을 확보하지 못했습니다. 전체 원본 사진에서 그림·표의 누락 여부를 확인하세요."})
        else:
            regions = [r.model_dump(mode="json") for r in layout.regions]
            for region in sorted(layout.regions, key=lambda r: (r.reading_order, r.id)):
                if region.kind not in VISUAL_KINDS:
                    continue
                # File names are generated here; detector IDs never become ZIP paths.
                asset_id = f"visual-{len(visuals) + 1:03d}"
                path = f"images/regions/{asset_id}-{region.kind}.png"
                assets.append(asset(asset_id, region.kind, region.bbox, path))
                visuals.append({"id": region.id, "asset_id": asset_id, "kind": region.kind,
                                "bbox": list(region.bbox), "description_generated": False})
        text = result["text"]
        return {"schema_version": SCHEMA, "id": str(package_id), "status": "ready" if layout else "source_only",
                "coordinate_space": {"name": "ocr_image", "image_size": list(source.size)},
                "uploaded_image_sha256": sha256(content).hexdigest(), "selected_region": selection,
                "rotation_ccw": rotation, "problem_text": text, "text_file": "problem.txt",
                "text_sha256": sha256(text.encode("utf-8")).hexdigest(), "assets": assets,
                "regions": regions, "visuals": visuals, "warnings": warnings,
                "review_status": "needs_review", "training_eligible": False,
                "vision_input_required": True}


def with_latest_input(package, latest, review_status):
    return {**package, "problem_text": latest["content_text"],
            "text_sha256": sha256(latest["content_text"].encode("utf-8")).hexdigest(),
            "input_version_number": latest["version_number"],
            "source_ocr_result_id": latest["source_ocr_result_id"],
            "review_status": review_status, "training_eligible": False}


def package_archive(content, package):
    if package.get("schema_version") != SCHEMA or sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    text = package["problem_text"]
    if sha256(text.encode("utf-8")).hexdigest() != package["text_sha256"]:
        raise ValueError("문제 자료의 본문과 해시가 일치하지 않습니다.")
    with BytesIO() as output, package_source(content, package["selected_region"], package["rotation_ccw"]) as source:
        if list(source.size) != package["coordinate_space"]["image_size"]:
            raise ValueError("문제 자료와 원본 사진의 크기가 다릅니다.")
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            for index, asset in enumerate(package["assets"]):
                expected_path = ("images/source.png" if index == 0 else
                                 f"images/regions/visual-{index:03d}-{asset['kind']}.png")
                if asset["path"] != expected_path or (index and asset["kind"] not in VISUAL_KINDS):
                    raise ValueError("문제 자료의 이미지 경로가 올바르지 않습니다.")
                bbox = asset["bbox"]
                if (len(bbox) != 4 or any(type(v) is not int for v in bbox)
                        or not 0 <= bbox[0] < bbox[2] <= source.width
                        or not 0 <= bbox[1] < bbox[3] <= source.height):
                    raise ValueError("문제 자료의 이미지 좌표가 올바르지 않습니다.")
                with source.crop(bbox) as cropped:
                    data = png_bytes(cropped)
                if sha256(data).hexdigest() != asset["sha256"]:
                    raise ValueError("문제 자료의 이미지가 저장 당시와 다릅니다.")
                archive.writestr(asset["path"], data)
            archive.writestr("problem.txt", text.encode("utf-8"))
            archive.writestr("problem.json", json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8"))
            pictures = "".join(f'<figure><img src="{escape(a["path"], quote=True)}"><figcaption>{escape(a["kind"])}</figcaption></figure>' for a in package["assets"])
            warnings = "".join(f'<li>{escape(w["message"])}</li>' for w in package["warnings"])
            page = ('<!doctype html><html lang="ko"><meta charset="utf-8"><title>문제 자료</title>'
                    '<style>body{max-width:1000px;margin:24px auto;padding:16px;font-family:sans-serif}'
                    'img{max-width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
                    '<h1>문제 자료</h1><p>본문·수식은 원본 사진과 비교해 확인해 주세요.</p>'
                    f'<ul>{warnings}</ul><h2>본문·선택지·수식</h2><pre>{escape(text)}</pre>'
                    f'<h2>원본과 그림·표</h2>{pictures}</html>')
            archive.writestr("review.html", page.encode("utf-8"))
        return output.getvalue()
