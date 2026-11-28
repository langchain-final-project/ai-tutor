"""Data isolation, deterministic grouped splits, and loss-boundary contracts."""

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
sys.path.insert(0, str(EXPERIMENTS))
from m1_shared_ocr import data, runtime, training


def sample_rows():
    rows = []
    for unit, count in data.EXPECTED.items():
        for number in range(1, count+1):
            sid = f"m1_u{unit}_q{number:02d}"
            rows.append({"sample_id": sid, "unit": unit, "group_id": sid,
                         "image": f"images/{sid}.bin", "label": f"labels/{sid}.txt"})
    return rows


class SharedDataTests(unittest.TestCase):
    def test_split_is_reproducible_and_preserves_family_groups(self):
        source = sample_rows()
        result = data.group_and_split(source)
        self.assertEqual(result, data.group_and_split(source))
        self.assertNotIn("split", source[0])
        by_id = {r["sample_id"]: r for r in result}
        for members in data.FAMILY_GROUPS.values():
            self.assertEqual(len({by_id[sid]["split"] for sid in members}), 1)
        for unit, target in zip(("01", "02", "03", "04"), data.VALIDATION_TARGET):
            self.assertEqual(sum(r["unit"] == unit and r["split"] == "validation" for r in result), target)
        self.assertTrue(all(r["split"] == "test" for r in result if r["unit"] == "05"))
        self.assertTrue(all(r["split"] == "excluded" for r in result if r["unit"] == "06"))

    def test_test_answers_require_explicit_final_role(self):
        manifest = {"samples": data.group_and_split(sample_rows())}
        with self.assertRaises(ValueError):
            data.selected_rows(manifest, "test")
        self.assertEqual(len(data.selected_rows(manifest, "test", final=True)), 20)
        self.assertEqual(len(data.selected_rows(manifest, "train")), 48)

    def test_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                data.resolve_asset("../outside.txt", Path(temporary))
            with self.assertRaises(ValueError):
                data.resolve_asset(Path(temporary).resolve(), Path(temporary))

    def test_modified_files_and_cross_split_leaks_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rows = data.group_and_split(sample_rows())
            for row in rows:
                for kind in ("image", "label"):
                    path = root / row[kind]
                    path.parent.mkdir(exist_ok=True)
                    content = (kind + row["sample_id"]).encode()
                    path.write_bytes(content)
                    row[kind+"_sha256"] = hashlib.sha256(content).hexdigest()
            self.assertEqual(data.validate_rows(rows, root)["train"], 48)
            # Excluded 06 is only metadata, not a required input on the home PC.
            for row in rows:
                if row["split"] == "excluded":
                    (root / row["image"]).unlink()
                    (root / row["label"]).unlink()
            self.assertEqual(data.validate_rows(rows, root)["excluded"], 10)
            (root / rows[0]["label"]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "파일 변경"):
                data.validate_rows(rows, root)
            (root / rows[0]["label"]).write_bytes(("label"+rows[0]["sample_id"]).encode())
            train = next(r for r in rows if r["split"] == "train")
            validation = next(r for r in rows if r["split"] == "validation")
            validation["group_id"] = train["group_id"]
            with self.assertRaisesRegex(ValueError, "누출"):
                data.validate_rows(rows, root)

    def test_inference_messages_do_not_contain_reference(self):
        messages = runtime.messages_for("IMAGE_SENTINEL", "TRANSCRIPTION_PROMPT")
        self.assertEqual(messages, [{"role": "user", "content": [
            {"type": "image", "image": "IMAGE_SENTINEL"},
            {"type": "text", "text": "TRANSCRIPTION_PROMPT"}]}])

    def test_math_and_diagram_metrics_do_not_claim_semantic_verification(self):
        same = runtime.text_metrics("x=-2", "x=-2")
        changed = runtime.text_metrics("x=-2", "x=+2")
        self.assertEqual(same["cer"], 0)
        self.assertGreater(changed["number_sequence_edit_distance"], 0)
        self.assertGreater(changed["sign_sequence_edit_distance"], 0)
        self.assertFalse(changed["math_semantics_verified"])
        self.assertFalse(changed["diagram_facts_verified"])

    def test_final_selection_detects_adapter_changes(self):
        with tempfile.TemporaryDirectory(dir=data.ROOT) as temporary:
            root = Path(temporary)
            manifest = root / "manifest.json"
            manifest.write_text("{}")
            manifest_hash = data.digest(manifest)
            checkpoints = {}
            for name in runtime.MODELS:
                run = root / name
                checkpoint = run / "checkpoint-000001"
                checkpoint.mkdir(parents=True)
                adapter = checkpoint / "adapter_model.safetensors"
                adapter.write_bytes(name.encode())
                config = {"model": name, "purpose": "train", "manifest_sha256": manifest_hash,
                          "local_model": {"name": name}, "model_definition": runtime.MODELS[name],
                          "options": runtime.DEFAULT_OPTIONS}
                (run / "run_config.json").write_text(json.dumps(config))
                info = {"model": name, "manifest_sha256": manifest_hash,
                        "adapter_sha256": data.digest(adapter),
                        "run_config_sha256": data.digest(run / "run_config.json")}
                (checkpoint / "checkpoint_info.json").write_text(json.dumps(info))
                checkpoints[name] = checkpoint
            output = root / "selection.json"
            with patch.object(data, "load_manifest", return_value={}), patch.object(
                    runtime, "local_model_info", side_effect=lambda name: {"name": name}):
                training.lock_final(manifest, checkpoints, output)
                self.assertEqual(training.validate_selection(output, manifest_hash)["schema_version"], "m1-final-selection-v1")
                (checkpoints["qwen"] / "adapter_model.safetensors").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "어댑터"):
                    training.validate_selection(output, manifest_hash)


@unittest.skipUnless(importlib.util.find_spec("torch") is not None, "CPU torch required")
class BatchMaskTests(unittest.TestCase):
    def test_frozen_cast_preserves_text_norm_precision_and_rejects_trainable(self):
        import torch
        from types import SimpleNamespace
        class Base:
            def __init__(self):
                self.model = SimpleNamespace(visual=torch.nn.Linear(2, 2))
                self.embedding = torch.nn.Embedding(4, 2)
                self.head = torch.nn.Linear(2, 4)
                self.text_norm = torch.nn.LayerNorm(2)
            def get_input_embeddings(self):
                return self.embedding
            def get_output_embeddings(self):
                return self.head
        base = Base()
        with self.assertRaises(ValueError):
            runtime.keep_frozen_modules_bf16(base)
        for module in (base.model.visual, base.embedding, base.head):
            module.requires_grad_(False)
        runtime.keep_frozen_modules_bf16(base)
        self.assertEqual(base.embedding.weight.dtype, torch.bfloat16)
        self.assertEqual(base.model.visual.weight.dtype, torch.bfloat16)
        self.assertEqual(base.text_norm.weight.dtype, torch.float32)

    def test_response_boundary_and_no_silent_truncation(self):
        import torch
        from PIL import Image
        class Processor:
            def apply_chat_template(self, messages, add_generation_prompt, **kwargs):
                self.messages = messages
                values = [1, 2, 3] if add_generation_prompt else [1, 2, 3, 7, 8]
                return Batch({"input_ids": torch.tensor([values])})
        class Batch(dict):
            def to(self, device):
                self.device = device
                return self
        with tempfile.TemporaryDirectory(dir=data.ROOT) as temporary:
            path = Path(temporary) / "input.png"
            Image.new("RGB", (32, 32), "white").save(path)
            row = {"image": data.relative(path), "image_sha256": data.digest(path)}
            processor = Processor()
            batch, prefix, tokens = runtime.batch_for(
                processor, row, "prompt", "qwen", runtime.DEFAULT_OPTIONS,
                reference="REFERENCE", device="cpu", image_token_id=2)
            self.assertEqual(prefix, 3)
            self.assertEqual(batch["input_ids"][:, prefix:].tolist(), [[7, 8]])
            self.assertEqual(tokens, 1)
            options = {**runtime.DEFAULT_OPTIONS, "max_target_tokens": 1}
            with self.assertRaisesRegex(RuntimeError, "정답은 자르지"):
                runtime.batch_for(processor, row, "prompt", "qwen", options,
                                  reference="REFERENCE", device="cpu", image_token_id=2)


if __name__ == "__main__":
    unittest.main()
