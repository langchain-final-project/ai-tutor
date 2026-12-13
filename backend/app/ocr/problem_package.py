"""Portable text/image packages using saved OCR and the original uploaded photo.

Only metadata is stored alongside the OCR result. ZIP files are materialized from
that metadata on download, without running models or storing public photo paths.
"""

from contextlib import contextmanager
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import math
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

        routing = result.get('visual_routing')
        detected_visuals = list(visuals)
        if routing is not None:
            from .visual_routing import validate_routing
            validate_routing(routing, image_size=source.size, source_sha256=assets[0]['sha256'])
            # Keep old detector assets readable, but use semantic containers for new requests.
            visuals = [v for v in visuals if v['kind'] == 'table']
            for group in routing['groups']:
                kind = 'graph' if group['kind'] == 'graph' else 'figure'
                asset_id = group['id']
                path = f'images/regions/visual-{len(assets):03d}-{kind}.png'
                entry = asset(asset_id, kind, group['bbox'], path)
                entry.update(routing_group=group['kind'], routing_content=group['content'], label=group['label'])
                assets.append(entry)
                visuals.append({'id': asset_id, 'asset_id': asset_id, 'kind': kind,
                                'bbox': group['bbox'], 'routing_group': group['kind'],
                                'description_generated': False})
            if len(routing['groups']) > 7:
                warnings.append({'code': 'routing_detail_limit',
                                 'message': '그림 묶음이 7개를 초과해 일부는 전체 원본에서 함께 확인합니다. 모든 크롭은 보존됩니다.'})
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

        if routing is not None:
            package.update(visual_routing=routing, detected_visuals=detected_visuals)
        if "visual_readings" in result:
            package["visual_readings"] = result["visual_readings"]
        from .text_structure import read_text_structure
        package['text_structure'] = result.get('text_structure') or read_text_structure(text)
        package['text_transcription_uncertain'] = bool(
            any(w.get('code') in {'trained_unreadable', 'body_unreadable', 'step_reference_unresolved', 'math_syntax'}
                for w in result.get('transcription_review_warnings', [])))
        # Observations supplement the original visual pixels; they never replace them.
        if "visual_readings" in package:
            from .visual_pipeline import assemble_visual_package
            package = assemble_visual_package(package)
            conditions, extraction = visual_conditions(package)
            package.update(visual_conditions=conditions, visual_condition_extraction=extraction)
        return package


def with_latest_input(package, latest, review_status):
    from .text_structure import read_text_structure
    updated = {**package, "problem_text": latest["content_text"],
            "text_sha256": sha256(latest["content_text"].encode("utf-8")).hexdigest(),
            "input_version_number": latest["version_number"],
            "source_ocr_result_id": latest["source_ocr_result_id"],
            "review_status": review_status, "training_eligible": False}
    updated['text_structure'] = read_text_structure(latest['content_text'], source='current_input')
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


def visual_image_assets(package):
    """All original detections, retained for OCR evidence and historical links."""
    visuals = {item["asset_id"] for item in package.get("visuals", [])}
    assets = [item for item in package["assets"] if item["id"] in visuals and item["kind"] in VISUAL_KINDS]
    return assets or [item for item in package["assets"] if item["id"] == "source"]


def _contains(outer, inner):
    return (outer[0] <= inner[0] < inner[2] <= outer[2]
            and outer[1] <= inner[1] < inner[3] <= outer[3])


def _area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def display_image_assets(package):
    """Keep the entire selected, upright problem, including body and choices.

    Containing all detected diagrams does not establish that a crop also contains
    the question, choice numbers, inline drawings or construction instructions.
    """
    return [asset for asset in package['assets'] if asset['id'] == 'source']


def solver_image_assets(package):
    """Overview first, with nonredundant details only for large original images.

    2048px is a size heuristic for possible downscaling, not a claim to detect
    unreadable characters. Keep native pixels; upscaling cannot recover detail.
    """
    overview, = display_image_assets(package)
    if package.get('visual_routing', {}).get('status') == 'ready':
        # Small choices and inline diagrams also need their numbered full containers.
        crops = [a for a in package['assets'] if a.get('routing_group')]
        return [overview, *crops[:7]]
    box = overview['bbox']
    edge = max(box[2] - box[0], box[3] - box[1])
    if edge <= 2048:
        return [overview]
    candidates = [asset for asset in visual_image_assets(package)
                  if asset['id'] != overview['id'] and _contains(box, asset['bbox'])
                  and max(asset['bbox'][2] - asset['bbox'][0],
                          asset['bbox'][3] - asset['bbox'][1]) <= edge * .75]
    details = []
    for asset in sorted(candidates, key=lambda asset: (-_area(asset['bbox']), asset['id'])):
        if not any(_contains(other['bbox'], asset['bbox']) for other in details):
            details.append(asset)
    # At most eight problem images, leaving room for five student notebook pages.
    return [overview, *details[:7]]


def solver_images(content, package, *, asset_id=None):
    """Resolve trusted metadata to bytes; never interpret paths supplied by clients."""
    if sha256(content).hexdigest() != package.get("uploaded_image_sha256"):
        raise ValueError("문제 자료와 원본 사진이 일치하지 않습니다.")
    images = []
    selected = solver_image_assets(package)
    if asset_id is not None:
        # Owner-bound image endpoints also keep historical individual crops readable.
        selected = [asset for asset in package['assets'] if asset['id'] == asset_id
                    and asset['kind'] in VISUAL_KINDS | {'source'}]
    overview, = display_image_assets(package)
    for asset in selected:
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
                       "mime_type": "image/png", "sha256": asset["sha256"], "data": data,
                       "view_role": "overview" if asset['id'] == overview['id'] else "detail",
                       "overview_image_id": overview['id'],
                       "bbox_in_overview": _relative_box(asset['bbox'], overview['bbox'])})
    return images


def problem_input(package):
    """Portable, model-independent JSON contract. Images sit beside the JSON."""
    assets = solver_image_assets(package)
    size = (package.get("coordinate_space") or {}).get("image_size")
    source = next((a for a in package["assets"] if a["id"] == "source"), None)
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or not all(type(v) is int and v > 0 for v in size) or source is None):
        raise ValueError("JSON 내보내기에는 기준 이미지와 픽셀 크기가 필요합니다.")
    # Non-exported historical crops can still ground conditions; validate them too.
    for asset in package['assets']:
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
            "text_structure": package.get('text_structure'),
            "visual_content_assessment": package.get('visual_content_assessment'),
            "visuals": [{"id": asset["id"], "kind": asset["kind"], "source": "problem",
                         "view_role": "overview" if index == 1 else "detail",
                         "overview_image_id": assets[0]['id'],
                         "bbox_in_overview": _relative_box(asset['bbox'], assets[0]['bbox']),
                         "image_ref": f"figure-{index}.png", "mime_type": "image/png",
                         "sha256": asset["sha256"], "source_image_id": "source",
                         "bbox_px": list(asset["bbox"]),
                         **({'container_kind': asset['routing_group'], 'container_content': asset['routing_content'],
                             'label': asset['label']} if asset.get('routing_group') else {}),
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


def _relative_box(box, reference):
    left, top, right, bottom = reference
    return [(box[0] - left) / (right - left), (box[1] - top) / (bottom - top),
            (box[2] - left) / (right - left), (box[3] - top) / (bottom - top)]


def bind_visual_conditions(package, conditions):
    """Rebind old crop evidence to actual solver images without inventing pixels."""
    selected = solver_image_assets(package)
    assets = {asset['id']: asset for asset in package['assets']}
    refs = {asset['id']: f'figure-{index}.png' for index, asset in enumerate(selected, 1)}
    output = []
    for condition in conditions:
        original_id = condition['image_id']
        original = assets.get(original_id)
        if original is None:
            continue
        targets = [asset for asset in selected if _contains(asset['bbox'], original['bbox'])]
        if not targets:
            continue
        target = min(targets, key=lambda asset: (_area(asset['bbox']), asset['id']))
        item = {**condition, 'image_id': target['id'], 'image_ref': refs[target['id']]}
        if original_id != target['id']:
            item['source_visual_id'] = original_id
            region = condition.get('evidence_region')
            if region is not None:
                left, top, right, bottom = original['bbox']
                normalized = region['bbox']
                source_box = [left + normalized[0] * (right - left),
                              top + normalized[1] * (bottom - top),
                              left + normalized[2] * (right - left),
                              top + normalized[3] * (bottom - top)]
                bbox = _relative_box(source_box, target['bbox'])
                tl, tt, tr, tb = target['bbox']
                item['evidence_region'] = {**region, 'image_id': target['id'], 'bbox': bbox,
                                          'bbox_px': [bbox[0] * (tr-tl), bbox[1] * (tb-tt),
                                                      bbox[2] * (tr-tl), bbox[3] * (tb-tt)]}
        output.append(item)
    return output


def visual_conditions(package):
    """Portable candidate observations, bound to flat PNG names with no raw provider output."""
    from .visual_validation import parse_reading

    # Read all historical evidence before rebinding to the selected overview/details.
    refs = {asset["id"]: f"figure-{index}.png" for index, asset in enumerate(package['assets'], 1)}
    historical = {r.get("asset_id") for r in package.get("visual_readings", [])}
    required = {item["asset_id"] for item in package.get("visuals", [])
                if item["kind"] in {"figure", "graph"} or item["asset_id"] in historical}
    if any(r.get('scope') == 'problem_overview' for r in package.get('visual_readings', [])):
        # The single overview reading covers all nested/inline visual regions.
        required = {'source'}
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
    conditions = bind_visual_conditions(package, conditions)
    return conditions, {"schema_version": "visual-condition-extraction-v1", "status": status,
                        "models": sorted(models), "condition_count": len(conditions),
                        "review_status": "not_applicable" if status == "not_applicable" else "needs_review",
                        "issues": package.get("validation", {}).get("issues", []),
                        "content_accuracy_verified": False}


def package_archive(content, package):
    if package.get("ocr_pipeline") == "qwen-terra":
        return _legacy_package_archive(content, package)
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



def _legacy_package_archive(content, package):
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
