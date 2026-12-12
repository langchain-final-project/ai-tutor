"""Reuse reviewed problem-bank conditions for an exact copy of a known photo."""

from hashlib import sha256

from PIL import Image, ImageChops

from app.ocr.images import open_image
from app.tutor.learning_catalog import recommendation_index, reviewed_photo_hashes
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


def verified_photo_result(content, selected_region, bank_database):
    digest = sha256(content).hexdigest()
    if digest not in reviewed_photo_hashes():
        return None
    index, _ = recommendation_index(bank_database)
    if index is None:
        return None
    matches = index.by_image_sha.get(digest, ())
    if len(matches) != 1:
        return None
    item = matches[0].item
    diagram = item["geometry_image"]
    body, _, notes = item["target_text"].partition(VISUAL_CONDITIONS_HEADING)
    notes = notes.strip()
    if diagram.get("subquestion") is not None or not body.strip() or not notes:
        return None

    with open_image(content) as image:
        width, height = image.size
        if selected_region is not None:
            left, top, right, bottom = selected_region["bbox"]
            with Image.new("RGB", image.size, "white") as white:
                bounds = ImageChops.difference(image, white).getbbox()
            if bounds is None:
                return None
            x0, y0, x1, y1 = bounds
            if left > x0 or top > y0 or right < x1 or bottom < y1:
                return None
            width, height = right - left, bottom - top

    return {
        "status": "needs_review",
        "text": item["target_text"],
        "image_size": [width, height],
        "rotation_ccw": 0,
        "issues": [],
        "condition_extraction": {
            "status": "completed",
            "conditions": [{
                "id": "reviewed-bank-conditions",
                "kind": "note",
                "label": "문제은행에서 검수한 그림 조건",
                "value": notes,
                "value_format": "text",
                "source_text": notes,
            }],
        },
        "verified_reference": {"question_id": diagram["question_id"], "image_sha256": digest},
    }
