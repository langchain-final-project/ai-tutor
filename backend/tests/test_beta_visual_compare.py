"""비교 입력 보존과 모델 동시 실행 방지를 GPU·네트워크 없이 검사한다."""

import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch
from urllib.error import URLError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from qwen_beta.visual_compare import load_bundle, require_qwen_stopped, render_report


def test_refuses_to_load_another_model_when_qwen_is_alive():
    response = MagicMock()
    response.__enter__.return_value.status = 200
    with patch("qwen_beta.visual_compare.urlopen", return_value=response):
        with pytest.raises(RuntimeError, match="Qwen"):
            require_qwen_stopped()


def test_refused_port_is_stopped_but_timeout_is_not_proof():
    with patch("qwen_beta.visual_compare.urlopen", side_effect=URLError(ConnectionRefusedError())):
        require_qwen_stopped()
    with patch("qwen_beta.visual_compare.urlopen", side_effect=URLError(TimeoutError())):
        with pytest.raises(RuntimeError):
            require_qwen_stopped()


def test_rejects_changed_images_and_paths_outside_bundle(tmp_path):
    image = tmp_path / "problem.png"
    image.write_bytes(b"test image")
    value = {"schema_version": "beta-visual-comparison-v1", "problem_image": image.name,
             "problem_sha256": hashlib.sha256(image.read_bytes()).hexdigest(), "crops": []}
    manifest = tmp_path / "bundle.json"
    manifest.write_text(json.dumps(value), encoding="utf-8")
    assert load_bundle(tmp_path)[1] == value
    image.write_bytes(b"changed")
    with pytest.raises(ValueError):
        load_bundle(tmp_path)
    value["problem_image"] = "../outside.png"
    manifest.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError):
        load_bundle(tmp_path)


def test_report_escapes_ocr_and_model_text(tmp_path):
    bundle = {"qwen_result": {"text": "<script>bad()</script>", "figure_extraction": None},
              "crops": [{"region_id": "one", "bbox": [0, 0, 10, 10], "image": "figure_01.png"}]}
    result = {"figure_extraction": {"regions": [{"region_id": "one", "bbox": [0, 0, 10, 10],
                                                "observations": ["<img onerror=bad()>"]}]}, "warnings": []}
    path = tmp_path / "comparison.html"
    render_report(path, bundle, result)
    text = path.read_text(encoding="utf-8")
    assert "<script>bad()" not in text
    assert "<img onerror" not in text
    assert "&lt;script&gt;" in text
