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
from .trained import ABSENT, HEADINGS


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
    hybrid = result.get("hybrid_transcription") or {}
    terra = hybrid.get("terra") or {}
    terra_regions = {record["id"]: record for record in terra.get("regions", [])}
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
                if region.kind not in VISUAL_KINDS or (
                    hybrid.get("pipeline") == "qwen-terra"
                    and region.kind != "table" and region.id not in terra_regions
                ):
                    continue
                # File names are generated here; detector IDs never become ZIP paths.
                asset_id = f"visual-{len(visuals) + 1:03d}"
                path = f"images/regions/{asset_id}-{region.kind}.png"
                recognition = terra_regions.get(region.id)
                bbox = recognition["bbox"] if recognition is not None else list(region.bbox)
                image_asset = asset(asset_id, region.kind, bbox, path)
                visual = {"id": region.id, "asset_id": asset_id, "kind": region.kind,
                          "bbox": bbox, "description_generated": bool(recognition and recognition["observations"])}
                if recognition is not None:
                    if recognition["crop_sha256"] and recognition["crop_sha256"] != image_asset["sha256"]:
                        raise ValueError("Terra 판독에 사용한 그림과 패키지 이미지가 일치하지 않습니다.")
                    visual["recognition"] = {key: value for key, value in recognition.items()
                                             if key not in {"id", "kind", "bbox"}}
                assets.append(image_asset)
                visuals.append(visual)
        text = result["text"]
        package = {"schema_version": SCHEMA, "id": str(package_id), "status": "ready" if layout else "source_only",
                "coordinate_space": {"name": "ocr_image", "image_size": list(source.size)},
                "uploaded_image_sha256": sha256(content).hexdigest(), "selected_region": selection,
                "rotation_ccw": rotation, "problem_text": text, "text_file": "problem.txt",
                "text_sha256": sha256(text.encode("utf-8")).hexdigest(), "assets": assets,
                "regions": regions, "visuals": visuals, "warnings": warnings,
                "review_status": "needs_review", "training_eligible": False,
                "vision_input_required": True}
        if hybrid.get("pipeline") == "qwen-terra":
            package.update(ocr_pipeline="qwen-terra", body_model_id=(hybrid.get("qwen") or {}).get("model"),
                           qwen_table_text=(hybrid.get("merged_sections") or {}).get(HEADINGS[1], ""))
        return package


def with_latest_input(package, latest, review_status):
    return {**package, "problem_text": latest["content_text"],
            "text_sha256": sha256(latest["content_text"].encode("utf-8")).hexdigest(),
            "input_version_number": latest["version_number"],
            "source_ocr_result_id": latest["source_ocr_result_id"],
            "review_status": review_status, "training_eligible": False}


@contextmanager
def _verified_source(content, package):
    if package.get("schema_version") != SCHEMA or sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    if sha256(package["problem_text"].encode("utf-8")).hexdigest() != package["text_sha256"]:
        raise ValueError("문제 자료의 본문과 해시가 일치하지 않습니다.")
    with package_source(content, package["selected_region"], package["rotation_ccw"]) as source:
        if list(source.size) != package["coordinate_space"]["image_size"]:
            raise ValueError("문제 자료와 원본 사진의 크기가 다릅니다.")
        yield source


def package_archive(content, package):
    text = package["problem_text"]
    with BytesIO() as output, _verified_source(content, package) as source:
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


def two_file_package_archive(content, package):
    """Export the portable source.png + problem.json contract from a Terra run."""
    if package.get("ocr_pipeline") != "qwen-terra" or not package.get("input_version_number"):
        raise ValueError("Terra 판독과 입력 버전이 있는 문제 자료가 필요합니다.")
    with _verified_source(content, package) as source:
        data = png_bytes(source)
        digest = sha256(data).hexdigest()
        if digest != package["assets"][0]["sha256"]:
            raise ValueError("문제 자료의 원본 이미지가 저장 당시와 다릅니다.")
        visuals = []
        for item in package["visuals"]:
            if item["kind"] not in {"figure", "graph"}:
                continue
            bbox, recognition = item["bbox"], item["recognition"]
            left, top, right, bottom = bbox
            if (any(type(v) is not int for v in bbox)
                    or not 0 <= left < right <= source.width or not 0 <= top < bottom <= source.height):
                raise ValueError("문제 자료의 이미지 좌표가 올바르지 않습니다.")
            if recognition["crop_sha256"]:
                with source.crop(tuple(bbox)) as crop:
                    if sha256(png_bytes(crop)).hexdigest() != recognition["crop_sha256"]:
                        raise ValueError("Terra 판독 이미지가 저장 당시와 다릅니다.")
            visuals.append({
                "id": item["id"], "kind": item["kind"], "source": "problem", "bbox_px": bbox,
                "recognition": {key: value for key, value in recognition.items() if key != "usage"},
            })

        body = package["problem_text"]
        confirmed = package.get("review_status") == "confirmed"
        visual_selection = package.get("visual_selection") or {}
        table = (visual_selection.get("sections") or {}).get(HEADINGS[1], "") if confirmed else package["qwen_table_text"]
        if table and table not in ABSENT and table.strip() not in body and (
            not confirmed or (visual_selection.get("choices") or {}).get("table") == "qwen"
        ):
            body += "\n\n" + HEADINGS[1] + "\n" + table

        metadata = {
            "schema_version": "didgo-ocr-package-v1", "problem_id": package["id"],
            "input_version_number": package["input_version_number"], "task": "solve",
            "problem_text": body, "body_model_id": package.get("body_model_id"),
            "body_review_status": "confirmed" if confirmed else "needs_review",
            "source_image": {"image_ref": "source.png", "mime_type": "image/png",
                             "width_px": source.width, "height_px": source.height, "sha256": digest},
            "visuals": visuals,
        }
        with BytesIO() as output:
            with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("source.png", data)
                archive.writestr("problem.json", json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"))
            return output.getvalue()
