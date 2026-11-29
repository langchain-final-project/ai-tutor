"""Synthetic-file tests only: never load OCR models, use a GPU or call a solver."""

from copy import deepcopy
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"backend/experiments"))
from middle1_ocr import core, models, package
from middle1_ocr.cli import select_rows


class ProblemBundleTests(unittest.TestCase):
    def setUp(self):
        parent = ROOT/".venv/ocr-results"
        parent.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="bundle_test_", dir=parent)
        self.output = Path(self.temporary.name).resolve()
        self.assertTrue(self.output.is_relative_to(parent.resolve()))
        self.row = {"id": "m1_fixture", "name": "synthetic_problem", "grade": "중1",
                    "image": "synthetic.jpg", "image_sha256": "fixture-original-sha"}
        self.signature = "fixture-settings"
        self.dest = models.folder(self.output, self.row)
        image = Image.new("RGB", (120, 100), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 59, 44), fill="red")
        draw.rectangle((65, 0, 119, 44), fill="blue")
        draw.rectangle((0, 55, 119, 99), fill="green")
        boxes = [
            {"label": "text", "coordinate": [0, 0, 60, 45], "score": .9},
            {"label": "formula", "coordinate": [65, 0, 120, 45], "score": .9},
            {"label": "table", "coordinate": [0, 55, 60, 100], "score": .9},
            {"label": "image", "coordinate": [65, 55, 120, 100], "score": .9},
        ]
        regions, warnings = core.plan_regions({"boxes": boxes}, image.size, padding=0)
        models.png(self.dest/"images/source.png", image)
        models.png(self.dest/"images/layout_preview.png", image)
        assets = [{"id": "source", "problem_id": self.row["id"], "kind": "source",
                   "path": "images/source.png", "mime_type": "image/png", "bbox": [0, 0, 120, 100],
                   "crop_bbox": [0, 0, 120, 100], "sha256": core.sha(self.dest/"images/source.png")}]
        for node in regions:
            path = "images/regions/"+node["id"]+".png"
            with image.crop(node["crop_bbox"]) as cropped:
                models.png(self.dest/path, cropped)
            asset = {"id": node["asset_id"], "problem_id": self.row["id"], "kind": node["kind"],
                     "path": path, "mime_type": "image/png", "bbox": node["bbox"],
                     "crop_bbox": node["crop_bbox"], "sha256": core.sha(self.dest/path)}
            assets.append(asset)
            reader = "qwen" if node["route"] in {"qwen", "table"} else node["route"]
            reading = {"problem_id": self.row["id"], "asset_id": asset["id"], "input_sha256": asset["sha256"],
                       "settings_fingerprint": self.signature, "text": "region candidate", "finished": True, "issues": []}
            if node["kind"] == "table":
                reading["table"] = core.parse_table('{"rows":[["a","1"]],"merges":[]}')
            core.write_json(self.dest/"readings"/(node["id"]+"_"+reader+".json"), reading)
        image.close()
        core.write_json(self.dest/"layout.json", {"problem_id": self.row["id"], "source_sha256": self.row["image_sha256"],
            "settings_fingerprint": self.signature, "assets": assets, "regions": regions,
            "image_size": [120, 100], "warnings": warnings})
        core.write_json(self.dest/"readings/source_qwen.json", {"problem_id": self.row["id"],
            "asset_id": "source", "input_sha256": assets[0]["sha256"], "settings_fingerprint": self.signature,
            "text": "question and choices", "finished": True, "issues": []})

    def tearDown(self):
        # Verify the absolute recursive-cleanup target is inside the test workspace.
        self.assertTrue(self.output.resolve().is_relative_to((ROOT/".venv/ocr-results").resolve()))
        self.temporary.cleanup()

    def build(self):
        package.assemble(self.output, [self.row], {}, self.signature)
        return core.read_json(self.dest/"problem.json")

    def test_one_problem_contains_text_formula_table_and_figure_images(self):
        bundle = self.build()
        self.assertEqual(len(bundle["assets"]), 5)
        self.assertEqual({r["kind"] for r in bundle["regions"]}, {"text", "formula", "figure", "table"})
        self.assertFalse(bundle["training_eligible"])
        self.assertFalse(bundle["solver_called"])
        messages = core.solver_messages(self.dest)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(sum(p["type"] == "image_url" for p in messages[0]["content"]), 5)
        self.assertIn("region candidate", (self.dest/"problem.txt").read_text(encoding="utf-8"))

    def test_user_txt_edits_are_preserved_and_used_for_solver(self):
        self.build()
        (self.dest/"problem.txt").write_text("human corrected question", encoding="utf-8")
        self.build()
        self.assertEqual((self.dest/"problem.txt").read_text(encoding="utf-8"), "human corrected question")
        self.assertIn("human corrected question", core.solver_messages(self.dest)[0]["content"][0]["text"])

    def test_other_problem_asset_and_path_escape_are_rejected(self):
        bundle = self.build()
        mixed = deepcopy(bundle)
        mixed["assets"][1]["problem_id"] = "different-problem"
        with self.assertRaises(ValueError):
            core.validate_bundle(self.dest, mixed)
        escaped = deepcopy(bundle)
        escaped["assets"][1]["path"] = "../../outside.png"
        with self.assertRaises(ValueError):
            core.validate_bundle(self.dest, escaped)

    def test_wrong_pixels_cannot_be_attached_to_valid_coordinates(self):
        bundle = self.build()
        asset = bundle["assets"][1]
        path = self.dest/asset["path"]
        with Image.new("RGB", (60, 45), "yellow") as wrong:
            wrong.save(path)
        asset["sha256"] = core.sha(path)
        with self.assertRaises(ValueError):
            core.validate_bundle(self.dest, bundle)

    def test_image_limit_raises_without_silently_dropping_parts(self):
        self.build()
        with self.assertRaises(ValueError):
            core.solver_messages(self.dest, max_images=4)

    def test_table_merges_and_structural_errors(self):
        table = core.parse_table('{"rows":[["merged",null],["a","b"]],"merges":[{"row":0,"col":0,"rowspan":1,"colspan":2}]}')
        self.assertEqual((table["n_rows"], table["n_cols"]), (2, 2))
        for text in ['{"rows":[["a",null]],"merges":[]}', '{"rows":[["a","b"],["c"]],"merges":[]}']:
            with self.assertRaises(ValueError):
                core.parse_table(text)

    def test_topic_scope_then_full_scope_keeps_all_source_rows(self):
        rows = [{"name": "기본도형과작도_"+str(i)} for i in range(1, 21)]
        rows += [{"name": "정수와유리수_10"}, {"name": "좌표평면과그래프_1"}]
        scoped, chosen = select_rows(rows, topic="기본도형과작도", all_images=True)
        self.assertEqual(len(chosen), 20)
        self.assertTrue(all(row["name"].startswith("기본도형과작도_") for row in chosen))
        self.assertEqual(len(rows), 22)
        self.assertEqual(len(select_rows(rows, all_images=True)[1]), 22)
        self.assertEqual(len(select_rows(rows, topic="기본도형과작도", limit=2)[1]), 2)
        with self.assertRaises(ValueError):
            select_rows(rows, topic="없는유형", all_images=True)

    def test_no_text_masking_and_no_old_experiment_imports(self):
        self.build()
        with Image.open(self.dest/"images/source.png") as source:
            self.assertEqual(source.getpixel((1, 1)), (255, 0, 0))
        # Isolate imports from unrelated tests that may legitimately import torch.
        program = (
            "import sys; sys.path.insert(0, "+repr(str(ROOT/"backend/experiments"))+"); "
            "from middle1_ocr import core, models, package; "
            "assert 'torch' not in sys.modules; assert 'paddle' not in sys.modules; "
            "assert 'draft_omniedu_corpus' not in sys.modules"
        )
        result = subprocess.run([sys.executable, "-B", "-c", program], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
