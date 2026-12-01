"""Offline layout inspection must preserve pixels and expose review limitations."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pytest

from app.ocr.layout_conversion import convert_detections
from app.ocr.layout_review import inspect_image


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inspect_problem_layout.py"
spec = importlib.util.spec_from_file_location("inspect_problem_layout_cli", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def photo():
    with Image.new("RGB", (80, 60)) as image:
        image.putdata([(x * 3, y * 4, (x + y) % 256)
                       for y in range(60) for x in range(80)])
        stream = BytesIO()
        image.save(stream, "PNG")
    return stream.getvalue()


class Detector:
    def __init__(self, boxes):
        self.boxes = boxes
        self.calls = 0

    def detect(self, image):
        self.calls += 1
        raw = {"boxes": deepcopy(self.boxes)}
        layout, report = convert_detections(raw, image.size)
        self.result = {"model": "fixture", "status": "detected" if self.boxes else "not_detected",
                       "layout": layout.model_dump(mode="json"), "report": report}
        return self.result


def box(kind, bbox):
    return {"label": kind, "coordinate": bbox, "score": 0.9}


def test_crop_bytes_match_source_after_rotation(tmp_path):
    content = photo()
    detector = Detector([box("image", [2, 3, 40, 50]), box("table", [41, 3, 59, 50])])
    with patch("socket.socket", side_effect=AssertionError("Network must not be used")):
        result = inspect_image(content, detector, tmp_path / "out", rotation=90)
    assert result["image_size"] == [60, 80]
    assert result["status"] == "needs_review" and result["manual_review_required"]
    assert result["ocr_executed"] is False and result["training_eligible"] is False
    for visual in result["visuals"]:
        data = (tmp_path / "out" / visual["path"]).read_bytes()
        assert sha256(data).hexdigest() == visual["sha256"]
        with Image.open(BytesIO(content)) as source, source.rotate(90, expand=True) as rotated:
            with Image.open(BytesIO(data)) as crop, rotated.crop(visual["bbox"]) as expected:
                assert crop.tobytes() == expected.tobytes()
    assert content == photo()


def test_duplicate_candidates_are_preserved_and_reported(tmp_path):
    detector = Detector([box("image", [10, 10, 60, 40]), box("chart", [10, 10, 60, 40])])
    report = inspect_image(photo(), detector, tmp_path / "out")
    assert report["visual_count"] == 2
    assert report["warnings"][0]["code"] == "duplicate_visual"
    assert report["warnings"][0]["asset_ids"] == ["visual-001", "visual-002"]
    raw = json.loads((tmp_path / "out/detections.json").read_text(encoding="utf-8"))
    assert len(raw["boxes"]) == 2


def test_overlapping_candidates_warn_without_removing_pixels(tmp_path):
    detector = Detector([box("image", [10, 10, 60, 40]), box("chart", [11, 10, 61, 40])])
    report = inspect_image(photo(), detector, tmp_path / "out")
    assert report["visual_count"] == 2
    assert report["warnings"][0]["code"] == "overlapping_visuals"


def test_text_misclassification_is_not_silently_promoted_to_a_figure(tmp_path):
    report = inspect_image(photo(), Detector([box("text", [5, 5, 70, 50])]),
                           tmp_path / "out", expect_visual=True)
    assert report["visual_count"] == 0
    assert report["warnings"][0]["code"] == "expected_visual_missing"
    ordinary_text = inspect_image(photo(), Detector([]), tmp_path / "text")
    assert ordinary_text["layout_status"] == "not_detected"
    assert ordinary_text["warnings"] == []
    assert ordinary_text["manual_review_required"]


def test_unavailable_detector_never_counts_as_passed(tmp_path):
    class Unavailable:
        def detect(self, _):
            return {"status": "unavailable", "layout": None}
    with pytest.raises(ValueError, match="검출 불가"):
        inspect_image(photo(), Unavailable(), tmp_path / "out")
    assert not (tmp_path / "out/layout-review.json").exists()
    assert (tmp_path / "out/ocr-image.png").exists()


def test_invalid_coordinate_frame_is_rejected(tmp_path):
    class WrongSize(Detector):
        def detect(self, image):
            result = super().detect(image)
            result["layout"]["image_size"] = [81, 60]
            return result
    with pytest.raises(ValueError, match="이미지 크기"):
        inspect_image(photo(), WrongSize([box("image", [1, 1, 20, 20])]), tmp_path / "out")


def test_output_is_new_and_html_escapes_source_name(tmp_path):
    detector = Detector([box("image", [1, 1, 20, 20])])
    dest = tmp_path / "out"
    inspect_image(photo(), detector, dest, source_name="<script>alert(1)</script>.png")
    html = (dest / "review.html").read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    before = (dest / "ocr-image.png").read_bytes()
    with pytest.raises(FileExistsError):
        inspect_image(photo(), detector, dest)
    assert (dest / "ocr-image.png").read_bytes() == before


def test_cli_batch_reuses_model_continues_bad_images_and_keeps_input(tmp_path):
    photos = tmp_path / "photos"
    photos.mkdir()
    (photos / "a.png").write_bytes(photo())
    (photos / "b.png").write_bytes(b"invalid")
    (photos / "c.txt").write_text("unchanged", encoding="utf-8")
    nested = photos / "nested"
    nested.mkdir()
    (nested / "c.PNG").write_bytes(photo())
    model = tmp_path / "model"
    model.mkdir()
    for filename in ("inference.json", "inference.yml", "inference.pdiparams"):
        (model / filename).touch()
    instances = []
    def factory(_):
        instance = Detector([box("image", [1, 1, 20, 20])])
        instances.append(instance)
        return instance
    output = tmp_path / "out"
    args = [str(photos), str(photos / "a.png"), "--model-dir", str(model), "--output-dir", str(output)]
    with patch("socket.socket", side_effect=AssertionError("No network")):
        assert cli.main(args, detector_factory=factory) == 1
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert (summary["total"], summary["completed"], summary["structural_passed"], summary["failed"]) == (3, 3, 2, 1)
    assert len(instances) == 1 and instances[0].calls == 2
    assert (photos / "a.png").read_bytes() == photo()
    assert (photos / "c.txt").read_text(encoding="utf-8") == "unchanged"
    assert (output / "index.html").exists()
    with pytest.raises(SystemExit) as error:
        cli.main(args, detector_factory=factory)
    assert error.value.code == 2


def test_cli_strict_exposes_missing_visual_and_model_failures(tmp_path):
    image = tmp_path / "photo.png"
    image.write_bytes(photo())
    model = tmp_path / "model"
    model.mkdir()
    for filename in ("inference.json", "inference.yml", "inference.pdiparams"):
        (model / filename).touch()
    args = [str(image), "--model-dir", str(model), "--expect-visual"]
    assert cli.main(args + ["--output-dir", str(tmp_path / "normal")],
                    detector_factory=lambda _: Detector([])) == 0
    assert cli.main(args + ["--strict", "--output-dir", str(tmp_path / "strict")],
                    detector_factory=lambda _: Detector([])) == 1
    with pytest.raises(SystemExit) as error:
        cli.main([str(image), "--model-dir", str(tmp_path / "missing")],
                 detector_factory=lambda _: pytest.fail("Must not initialize a missing model"))
    assert error.value.code == 2
