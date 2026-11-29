"""Text-only OCR + unchanged visual assets, without real OCR/model calls."""

import base64
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/experiments"))
from middle1_ocr import core, models, text_images
import test_middle1_ocr_bundle as fixtures


class Matcher:
    def predict(self, text, *, has_visuals):
        self.text, self.has_visuals = text, has_visuals
        return {"candidates": [], "reasons": ["fixture"], "status": "needs_review"}


class TextImageTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ProblemBundleTests()
        self.fixture.setUp()
        self.row, self.dest = self.fixture.row, self.fixture.dest
        self.output, self.signature = self.fixture.output, self.fixture.signature
        self.settings = {"formula_check": False, "qwen_url": "http://127.0.0.1:8091/v1",
                         "qwen_model": "qwen3vl-4b-ocr-lora", "output_tokens": 1024}
        self.plan = core.read_json(self.dest / "layout.json")
        self.matcher = Matcher()
        self.reading = {"problem_id": self.row["id"], "asset_id": "source",
            "input_sha256": self.plan["assets"][0]["sha256"], "settings_fingerprint": self.signature,
            "text": "question x+2=3 and choices", "finished": True, "issues": []}

    def tearDown(self):
        self.fixture.tearDown()

    def build(self):
        path = self.dest / "readings/source_qwen_text.json"
        if not path.exists():
            core.write_json(path, self.reading)
        return text_images.assemble(self.output, self.row, self.settings, self.signature, self.matcher)

    def test_visuals_are_image_only_and_formula_candidate_never_replaces_body(self):
        result = self.build()
        self.assertEqual(result["problem_text"], self.reading["text"])
        self.assertEqual(len(result["visuals"]), 2)
        for region in result["regions"]:
            self.assertEqual(region["recognition"]["text"], "")
        self.assertTrue(self.matcher.has_visuals)
        self.assertEqual(self.matcher.text, self.reading["text"])
        self.assertFalse(result["training_eligible"])
        self.assertFalse(result["solver_called"])
        self.assertNotIn("region candidate", result["problem_text"])
        self.assertEqual(result["type_preview"]["problem_id"], self.row["id"])

    def test_layout_plan_does_not_route_visuals_to_omniedu(self):
        text_images.retain_visual_images(self.output, [self.row], self.signature)
        plan = core.read_json(self.dest / "layout.json")
        self.assertFalse(plan["visual_descriptions_generated"])
        self.assertTrue(all(r["route"] == "image_only" for r in plan["regions"] if r["kind"] in {"figure", "table"}))

    def test_formulanet_is_a_separate_comparison_without_overwriting_qwen(self):
        self.settings["formula_check"] = True
        result = self.build()
        formula = next(r for r in result["regions"] if r["kind"] == "formula")
        self.assertEqual(formula["route"], "formula_comparison")
        self.assertEqual(formula["recognition"]["text"], "region candidate")
        self.assertEqual(result["problem_text"], self.reading["text"])

    def test_export_contains_source_and_visuals_with_exact_original_bytes(self):
        bundle = self.build()
        messages = text_images.export_messages(self.dest)
        encoded = [x["image_url"]["url"].split(",", 1)[1] for x in messages[0]["content"] if x["type"] == "image_url"]
        assets = [a for a in bundle["assets"] if a["kind"] in {"source", "figure", "table"}]
        self.assertEqual(len(encoded), 3)
        self.assertEqual([base64.b64decode(x) for x in encoded], [(self.dest / a["path"]).read_bytes() for a in assets])
        with self.assertRaises(ValueError):
            text_images.export_messages(self.dest, max_images=2)

    def test_user_edits_preserved_in_package_type_preview_and_export(self):
        self.build()
        (self.dest / "problem.txt").write_text("human corrected x-2=3", encoding="utf-8")
        result = self.build()
        self.assertEqual(result["problem_text"], "human corrected x-2=3")
        self.assertEqual(self.matcher.text, "human corrected x-2=3")
        self.assertIn("human corrected x-2=3", text_images.export_messages(self.dest)[0]["content"][0]["text"])

    def test_visual_metadata_tampering_and_made_up_conditions_rejected(self):
        result = self.build()
        changed = deepcopy(result)
        changed["visuals"][0]["asset_id"] = "missing"
        with self.assertRaises(ValueError):
            text_images.validate_package(self.dest, changed)
        changed = deepcopy(result)
        next(r for r in changed["regions"] if r["kind"] == "figure")["recognition"]["text"] = "invented right angle"
        with self.assertRaises(ValueError):
            text_images.validate_package(self.dest, changed)

    def test_partial_output_cannot_be_packaged_or_classified(self):
        self.reading["issues"] = ["unfinished_output"]
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.dest / "problem.json").exists())

    def test_local_ocr_request_keeps_unreadable_body_and_drops_old_visual_sections(self):
        text = "[본문과 선택지]\nquestion [판독 불가] x=3\n[표]\nold table\n[그림에 표시된 정보]\ninvented angle\n[판독 불가]\nnone"
        raw = {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
        with patch.object(text_images.urllib.request, "build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value = BytesIO(json.dumps(raw).encode())
            result = text_images.read_qwen(self.dest, self.row, self.plan, self.settings, self.signature)
        self.assertEqual(result["text"], "question [판독 불가] x=3")
        self.assertNotIn("invented angle", result["text"])
        self.assertEqual(result["raw"], raw)
        self.assertEqual(build.return_value.open.call_count, 1)

    def test_external_urls_rejected(self):
        for value in ["https://example.com/v1", "http://example.com/v1", "http://user:pass@localhost/v1", "http://localhost/v1?token=abc"]:
            with self.assertRaises(ValueError):
                text_images.local_url(value)


if __name__ == "__main__":
    unittest.main()
