"""Portable text/image packages using saved OCR and the original uploaded photo.

Only metadata is stored alongside the OCR result. ZIP files are materialized from
that metadata on download, without running models or storing public photo paths.
"""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import math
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
        if detection.get("status") in {"detected", "not_detected"}:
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
        package = {"schema_version": SCHEMA, "id": str(package_id), "status": "ready" if layout else "source_only",
                "coordinate_space": {"name": "ocr_image", "image_size": list(source.size)},
                "uploaded_image_sha256": sha256(content).hexdigest(), "selected_region": selection,
                "rotation_ccw": rotation, "problem_text": text, "text_file": "problem.txt",
                "text_sha256": sha256(text.encode("utf-8")).hexdigest(), "assets": assets,
                "regions": regions, "visuals": visuals, "warnings": warnings,
                "review_status": "needs_review", "training_eligible": False,
                "vision_input_required": True}
        if "visual_readings" in result:
            package["visual_readings"] = result["visual_readings"]
        # Observations supplement the original visual pixels; they never replace them.
        if "visual_readings" in package:
            from .visual_pipeline import assemble_visual_package
            package = assemble_visual_package(package)
            conditions, extraction = visual_conditions(package)
            package.update(visual_conditions=conditions, visual_condition_extraction=extraction)
        return package


def with_latest_input(package, latest, review_status):
    updated = {**package, "problem_text": latest["content_text"],
            "text_sha256": sha256(latest["content_text"].encode("utf-8")).hexdigest(),
            "input_version_number": latest["version_number"],
            "source_ocr_result_id": latest["source_ocr_result_id"],
            "review_status": review_status, "training_eligible": False}
    if "visual_readings" in updated:
        from .visual_pipeline import assemble_visual_package
        updated = assemble_visual_package(updated)
        conditions, extraction = visual_conditions(updated)
        updated.update(visual_conditions=conditions, visual_condition_extraction=extraction)
    return updated


def package_visual_image(content, package, asset_id):
    if package.get("schema_version") != SCHEMA or sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    asset = next((a for a in package["assets"] if a["id"] == asset_id and a["kind"] in VISUAL_KINDS), None)
    if asset is None:
        raise ValueError("크롭 이미지가 없습니다.")
    with package_source(content, package["selected_region"], package["rotation_ccw"]) as source:
        if list(source.size) != package["coordinate_space"]["image_size"]:
            raise ValueError("크롭 이미지의 기준 크기가 다릅니다.")
        box = asset["bbox"]
        if (len(box) != 4 or any(type(v) is not int for v in box)
                or not 0 <= box[0] < box[2] <= source.width
                or not 0 <= box[1] < box[3] <= source.height):
            raise ValueError("크롭 이미지 좌표가 올바르지 않습니다.")
        with source.crop(box) as cropped:
            result = png_bytes(cropped)
    if sha256(result).hexdigest() != asset["sha256"]:
        raise ValueError("크롭 이미지가 저장 당시와 다릅니다.")
    return result


def solver_image_assets(package):
    """Original crops, or the retained problem image when no crop was found."""
    visuals = {item["asset_id"] for item in package.get("visuals", [])}
    assets = [item for item in package["assets"] if item["id"] in visuals and item["kind"] in VISUAL_KINDS]
    return assets or [item for item in package["assets"] if item["id"] == "source"]


def solver_images(content, package):
    """Resolve trusted metadata to bytes; never interpret paths supplied by clients."""
    if sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    images = []
    for asset in solver_image_assets(package):
        if asset["id"] == "source":
            with package_source(content, package["selected_region"], package["rotation_ccw"]) as source:
                if list(source.size) != package["coordinate_space"]["image_size"]:
                    raise ValueError("원본 사진 크기가 저장 당시와 다릅니다.")
                data = png_bytes(source)
            if sha256(data).hexdigest() != asset["sha256"]:
                raise ValueError("원본 사진이 저장 당시와 다릅니다.")
        else:
            data = package_visual_image(content, package, asset["id"])
        images.append({"id": asset["id"], "kind": asset["kind"], "source": "problem",
                       "mime_type": "image/png", "sha256": asset["sha256"], "data": data})
    return images


def problem_input(package):
    """Portable, model-independent JSON contract. Images sit beside the JSON."""
    assets = solver_image_assets(package)
    size = (package.get("coordinate_space") or {}).get("image_size")
    source = next((a for a in package["assets"] if a["id"] == "source"), None)
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or not all(type(v) is int and v > 0 for v in size) or source is None):
        raise ValueError("JSON 내보내기에는 기준 이미지와 픽셀 크기가 필요합니다.")
    for asset in assets:
        box = asset.get("bbox")
        if (not isinstance(box, (list, tuple)) or len(box) != 4
                or any(type(v) is not int for v in box)
                or not 0 <= box[0] < box[2] <= size[0] or not 0 <= box[1] < box[3] <= size[1]):
            raise ValueError("내보낼 크롭 좌표가 기준 이미지 범위를 벗어났습니다.")
    conditions, extraction = visual_conditions(package)
    return {"schema_version": "visual-problem-input-v1", "problem_id": str(package["id"]),
            "task": "solve", "problem_text": package["problem_text"],
            "input_version_number": package.get("input_version_number"),
            "review_status": package.get("review_status", "needs_review"),
            "source_image": {"id": "source", "coordinate_space": "ocr_image", "size_px": list(size),
                             "origin": "top_left", "bbox_format": "xyxy", "right_bottom_exclusive": True,
                             "sha256": source["sha256"],
                             "image_ref": next((f"figure-{i}.png" for i, a in enumerate(assets, 1)
                                                if a["id"] == "source"), None)},
            "visual_conditions": conditions, "visual_condition_extraction": extraction,
            "visuals": [{"id": asset["id"], "kind": asset["kind"], "source": "problem",
                         "image_ref": f"figure-{index}.png", "mime_type": "image/png",
                         "sha256": asset["sha256"], "source_image_id": "source",
                         "bbox_px": list(asset["bbox"]),
                         "size_px": [asset["bbox"][2] - asset["bbox"][0], asset["bbox"][3] - asset["bbox"][1]]}
                        for index, asset in enumerate(assets, 1)]}


def _condition_region(fact, prepared, asset_id):
    """Map optional detail-view coordinates back to the one exported crop PNG."""
    region = fact.get("evidence_region")
    if not isinstance(region, dict):
        return None
    record = next((item for item in prepared.get("images", []) if item.get("image_id") == region.get("image_id")), None)
    bbox, size = region.get("bbox"), prepared.get("source_image_size")
    if (record is None or not isinstance(bbox, list) or len(bbox) != 4
            or any(type(value) not in (int, float) or not math.isfinite(value) for value in bbox)
            or not 0 <= bbox[0] < bbox[2] <= 1000 or not 0 <= bbox[1] < bbox[3] <= 1000
            or not isinstance(size, list) or len(size) != 2 or not all(type(value) is int and value > 0 for value in size)):
        return None
    left, top, right, bottom = record["source_bbox"]
    normalized = [(left + bbox[0] / 1000 * (right - left)) / size[0],
                  (top + bbox[1] / 1000 * (bottom - top)) / size[1],
                  (left + bbox[2] / 1000 * (right - left)) / size[0],
                  (top + bbox[3] / 1000 * (bottom - top)) / size[1]]
    pixels = [normalized[0] * size[0], normalized[1] * size[1],
              normalized[2] * size[0], normalized[3] * size[1]]
    return {"image_id": asset_id, "coordinate_space": "normalized_crop_0_1", "bbox": normalized,
            "bbox_px": pixels, "origin": "top_left", "bbox_format": "xyxy"}


def visual_conditions(package):
    """Portable candidate observations, bound to flat PNG names with no raw provider output."""
    from .visual_validation import parse_reading

    refs = {asset["id"]: f"figure-{index}.png" for index, asset in enumerate(solver_image_assets(package), 1)}
    historical = {r.get("asset_id") for r in package.get("visual_readings", [])}
    required = {item["asset_id"] for item in package.get("visuals", [])
                if item["kind"] in {"figure", "graph"} or item["asset_id"] in historical}
    conditions, completed, models = [], set(), set()
    for reading in package.get("visual_readings", []):
        asset_id = reading.get("asset_id")
        if asset_id not in required or asset_id not in refs or reading.get("status") != "completed":
            continue
        try:
            parsed = parse_reading(reading.get("raw_response", {}).get("text", ""))
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        facts = parsed.get("visual_facts")
        if not isinstance(facts, list):
            continue
        completed.add(asset_id)
        if isinstance(reading.get("model"), str):
            models.add(reading["model"])
        flagged = {issue.get("fact_index", issue.get("index"))
                   for issue in reading.get("validation", {}).get("issues", [])}
        for index, fact in enumerate(facts):
            if (not isinstance(fact, dict) or fact.get("asset_id") != "figure-1"
                    or fact.get("status") not in {"candidate", "uncertain"}
                    or any(not isinstance(fact.get(key), str) or not fact[key].strip() for key in ("kind", "target", "evidence"))
                    or any(fact.get(key) is not None and not isinstance(fact[key], str) for key in ("value", "unit"))):
                continue
            evidence_region = _condition_region(fact, reading.get("prepared_input", {}), asset_id)
            conditions.append({"id": f"condition-{len(conditions) + 1:03d}", "image_id": asset_id,
                               "image_ref": refs[asset_id], "kind": fact["kind"], "target": fact["target"],
                               "value": fact.get("value"), "unit": fact.get("unit"),
                               "status": "uncertain" if fact["status"] == "uncertain" or index in flagged else "candidate",
                               "evidence": fact["evidence"],
                               "evidence_region": evidence_region,
                                "evidence_region_status": "available" if evidence_region is not None else "needs_review",
                               "content_accuracy_verified": False})
    if not required:
        status = "unavailable" if package.get("status") == "source_only" else "not_applicable"
    elif "visual_readings" not in package:
        status = "not_extracted"
    else:
        status = "completed" if required <= completed else "partial" if completed else "failed"
    return conditions, {"schema_version": "visual-condition-extraction-v1", "status": status,
                        "models": sorted(models), "condition_count": len(conditions),
                        "review_status": "not_applicable" if status == "not_applicable" else "needs_review",
                        "issues": package.get("validation", {}).get("issues", []),
                        "content_accuracy_verified": False}


def package_archive(content, package):
    if package.get("schema_version") != SCHEMA or sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    text = package["problem_text"]
    if sha256(text.encode("utf-8")).hexdigest() != package["text_sha256"]:
        raise ValueError("문제 자료의 본문과 해시가 일치하지 않습니다.")
    # Validate historical paths even though exported names are generated locally.
    for index, asset in enumerate(package["assets"]):
        expected = "images/source.png" if index == 0 else f"images/regions/visual-{index:03d}-{asset['kind']}.png"
        if asset["path"] != expected:
            raise ValueError("문제 자료의 이미지 경로가 올바르지 않습니다.")
    portable = problem_input(package)
    images = solver_images(content, package)
    with BytesIO() as output:
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("problem.json", json.dumps(portable, ensure_ascii=False, indent=2).encode("utf-8"))
            for record, image in zip(portable["visuals"], images, strict=True):
                archive.writestr(record["image_ref"], image["data"])
        return output.getvalue()
