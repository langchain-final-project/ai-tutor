"""CPU checks only. No learned-model training, backward, or optimizer updates."""

import copy
import importlib
import json
import math
import tempfile
from pathlib import Path

from common import (BASE, ROOT, DATA, Bundle, SPECS, check_environment, read_manifest,
                    tokenizer_for, encode_example, legacy_module, conversation_module,
                    forward_cached, write_json, tokenizer_fingerprint)


def must_reject(manifest, explanation):
    with tempfile.TemporaryDirectory(dir=DATA / "audits") as directory:
        path = Path(directory) / "invalid.json"
        write_json(path, manifest)
        try:
            read_manifest(path)
        except ValueError:
            return
        raise AssertionError(explanation)


def main():
    check_environment()
    manifest = read_manifest()
    bad = copy.deepcopy(manifest)
    next(r for r in bad["samples"] if r["id"] == "solid_15")["split"] = "validation"
    must_reject(bad, "Related cylinder group leaked into validation")
    bad = copy.deepcopy(manifest)
    next(r for r in bad["samples"] if r["id"] == "basic_01")["split"] = "train"
    must_reject(bad, "Unit 05 was accepted for training")
    bad = copy.deepcopy(manifest)
    bad["samples"][0]["label_sha256"] = "0" * 64
    must_reject(bad, "Changed target hash was accepted")
    for name in SPECS:
        tok = tokenizer_for(name)
        row = next(r for r in manifest["samples"] if r["id"] == "solid_07")
        code = (ROOT / row["label"]).read_text(encoding="utf-8")
        batch = encode_example(name, tok, code)
        assert int((batch["labels"] != -100).sum()) == batch["target_length"]
        try:
            encode_example(name, tok, code, max_length=4)
        except ValueError:
            pass
        else:
            raise AssertionError("Overlength target silently truncated")
        from transformers import AutoTokenizer
        with tempfile.TemporaryDirectory(dir=DATA / "audits") as directory:
            tok.save_pretrained(directory)
            restored = AutoTokenizer.from_pretrained(directory, local_files_only=True,
                         trust_remote_code=True, use_fast=(name == "detikzify"))
            assert tokenizer_fingerprint(restored) == tokenizer_fingerprint(tok)
    # Independently check the delicate angle/equal-side target's geometry.
    angle = math.radians(26)
    b = (0.0, 0.0)
    a = (3 * math.cos(angle), 3 * math.sin(angle))
    c = (6 * math.cos(angle), 0.0)
    t = 3 * (1 + 2 * math.cos(2 * angle))
    d = (t * math.cos(angle), t * math.sin(angle))
    assert abs(math.dist(a, b) - math.dist(a, c)) < 1e-9
    assert abs(math.dist(a, c) - math.dist(c, d)) < 1e-9
    assert abs(a[0] * d[1] - a[1] * d[0]) < 1e-9
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model, get_peft_model_state_dict
    from transformers import PretrainedConfig
    torch.set_num_threads(2)
    losses = {}
    for name in SPECS:
        if name == "detikzify":
            module = legacy_module()
            config = module.DetikzifyConfig(
                vocab_size=32256, hidden_size=32, intermediate_size=64,
                num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=4,
                use_mm_proj=False, num_patches=2, patch_token_id=32013,
                pad_token_id=32018, eos_token_id=32014, use_cache=False,
                attn_implementation="eager")
            base = module.DetikzifyForCausalLM(config)
            ids = torch.tensor([[32013, 32013, 9, 10, 32014]])
            target = torch.tensor([[-100, -100, 9, 10, 32014]])
        else:
            conversation_module()
            module = importlib.import_module("geometry_internvl.modeling_internlm2")
            conf = importlib.import_module("geometry_internvl.configuration_internlm2").InternLM2Config(
                vocab_size=128, hidden_size=32, intermediate_size=64,
                num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2,
                attn_implementation="eager", use_cache=False)
            base = torch.nn.Module()
            base.config = PretrainedConfig()
            base.vision_stub = torch.nn.Linear(1, 1, device="meta")
            base.language_model = module.InternLM2ForCausalLM(conf)
            base.img_context_token_id = 2
            ids = torch.tensor([[2, 2, 9, 10, 3]])
            target = torch.tensor([[-100, -100, 9, 10, 3]])
        base.requires_grad_(False)
        adapter = get_peft_model(base, LoraConfig(r=8, lora_alpha=16, target_modules=SPECS[name]["target_modules"], task_type=None))
        adapter.eval()
        before = {n: p.detach().clone() for n, p in adapter.named_parameters() if "lora_" in n}
        bundle = Bundle(name, base, None, adapter=adapter)
        encoded = {"input_ids": ids, "attention_mask": torch.ones_like(ids), "labels": target}
        with torch.no_grad():
            output = forward_cached(bundle, encoded, torch.zeros(1, 2, 32))
        assert torch.isfinite(output.loss)
        assert not output.loss.requires_grad
        assert all(torch.equal(before[n], p) for n, p in adapter.named_parameters() if n in before)
        losses[name] = float(output.loss)
        if name == "geotikzbridge":
            del base.vision_stub
        original_adapter = {k: v.detach().clone() for k, v in get_peft_model_state_dict(adapter).items()}
        with tempfile.TemporaryDirectory(dir=DATA / "audits") as directory:
            adapter.save_pretrained(directory, safe_serialization=True)
            unwrapped = adapter.unload()
            restored = PeftModel.from_pretrained(unwrapped, directory, is_trainable=False, torch_device="cpu")
            restored_state = get_peft_model_state_dict(restored)
            assert original_adapter.keys() == restored_state.keys()
            assert all(torch.equal(original_adapter[k], restored_state[k]) for k in original_adapter)
    import bitsandbytes as bnb
    lowbit = torch.nn.Module()
    lowbit.config = PretrainedConfig()
    lowbit.proj = bnb.nn.Linear4bit(32, 32, compute_dtype=torch.bfloat16, quant_type="nf4")
    lowbit.is_loaded_in_4bit = True
    quant_adapter = get_peft_model(lowbit, LoraConfig(r=8, target_modules=["proj"], task_type=None))
    assert type(quant_adapter.base_model.model.proj).__module__ == "peft.tuners.lora.bnb"
    report = {"status": "passed", "training_executed": False, "backward_executed": False,
              "optimizer_steps": 0, "learned_model_weights_loaded": False,
              "checks": ["split_group_leakage_rejected", "unit_05_training_rejected", "changed_label_hash_rejected",
                         "prompt_image_labels_masked", "overlength_target_rejected", "angle_target_geometry_checked",
                         "tiny_random_model_forward_both_architectures", "lora_parameters_unchanged",
                         "tokenizer_save_reload_fingerprints_match", "tiny_adapter_save_reload_weights_equal",
                         "bnb_4bit_adapter_dispatch_checked_without_gpu_forward",
                         "language_device_used_with_offloaded_visual_parameters"],
              "tiny_random_forward_loss_not_performance": losses}
    write_json(DATA / "audits/code_checks.json", report)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
