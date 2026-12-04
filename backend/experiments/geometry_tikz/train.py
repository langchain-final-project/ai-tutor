"""LoRA/QLoRA training entrypoint. --check-only never performs a forward/backward."""

import argparse
import hashlib
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

from common import (
    ROOT, DATA, SPECS, check_environment, read_manifest, write_json, sha256,
    load_base, attach_lora, encode_example, visual_features,
    offload_frozen_visual_modules, forward_cached,
    tokenizer_for, tokenizer_fingerprint,
)


def dataset_digest(manifest):
    rows = [{k: r[k] for k in ("id", "group_id", "split", "image_sha256", "label_sha256")}
            for r in manifest["samples"]]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def save_checkpoint(bundle, optimizer, run, step, recipe):
    import torch
    path = run / f"checkpoint-{step:06d}"
    temp = run / f"checkpoint-{step:06d}.incomplete"
    if path.exists() or temp.exists():
        raise FileExistsError(f"Refusing to overwrite checkpoint: {path}")
    temp.mkdir()
    bundle.adapter.save_pretrained(str(temp), safe_serialization=True)
    bundle.tokenizer.save_pretrained(str(temp / "tokenizer"))
    state = {
        "step": step, "optimizer": optimizer.state_dict(), "python_random": random.getstate(),
        "torch_random": torch.random.get_rng_state(), "cuda_random": torch.cuda.get_rng_state_all(),
        "recipe_hash": recipe["recipe_hash"],
    }
    torch.save(state, temp / "training_state.pt")
    write_json(temp / "geometry_recipe.json", recipe)
    write_json(temp / "checkpoint.json", {"step": step, "complete": True,
               "adapter_sha256": sha256(temp / "adapter_model.safetensors")})
    temp.rename(path)
    print("CHECKPOINT", path, flush=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=list(SPECS), required=True)
    parser.add_argument("--stage", choices=["smoke", "pilot"], default="smoke")
    parser.add_argument("--steps", type=int, help="Total optimizer steps, including resumed steps")
    parser.add_argument("--check-only", action="store_true", help="CPU/meta configuration and target checks only")
    parser.add_argument("--resume", type=Path, help="A complete checkpoint produced by this exact entrypoint")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    versions = check_environment()
    manifest = read_manifest()
    training_rows = [r for r in manifest["samples"] if r["split"] == "train"]
    if args.stage == "smoke":
        lookup = {r["id"]: r for r in training_rows}
        training_rows = [lookup[sid] for sid in manifest["smoke_ids"]]
    if not training_rows:
        raise ValueError("No training examples")
    for row in training_rows:
        if row["review_status"] != "assistant_render_reviewed":
            raise ValueError("Targets have not been reviewed after rendering. Run preparation/review first.")
    import torch
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if args.check_only:
        bundle = load_base(args.model, meta=True)
        targets = attach_lora(bundle, meta=True)
        for row in manifest["samples"]:
            encode_example(args.model, bundle.tokenizer, (ROOT / row["label"]).read_text(encoding="utf-8"))
        report = {"status": "passed", "model": args.model, "stage": args.stage, "training_executed": False,
                  "gpu_weights_loaded": False, "forward_executed": False, "backward_executed": False,
                  "versions": versions, "training_ids": [r["id"] for r in training_rows], **targets}
        write_json(DATA / "audits" / (args.model + "_preflight.json"), report)
        print(json.dumps(report, indent=2), flush=True)
        return
    steps = args.steps if args.steps is not None else 3 if args.stage == "smoke" else 30
    if steps <= 0:
        raise ValueError("--steps must be positive")
    recipe = {
        "model": args.model, "model_spec": SPECS[args.model], "stage": args.stage,
        "dataset_digest": dataset_digest(manifest), "training_ids": [r["id"] for r in training_rows],
        "tokenizer_sha256": tokenizer_fingerprint(tokenizer_for(args.model)),
        "seed": args.seed, "learning_rate": args.learning_rate, "batch_size": 1,
        "lora_rank": 8, "lora_alpha": 16, "lora_dropout": 0.05,
        "max_sequence_length": 2048, "preprocessing": "aspect_preserving_white_square_padding",
        "vision_encoder_frozen": True, "projector_frozen": True, "cached_projected_visual_features": True,
        "gradient_checkpointing": True, "gradient_clip": 1.0, "versions": versions,
    }
    recipe["recipe_hash"] = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()
    if args.resume:
        args.resume = args.resume.resolve()
        if not (args.resume / "checkpoint.json").is_file():
            raise ValueError("Not a complete checkpoint from this experiment")
        old = json.loads((args.resume / "geometry_recipe.json").read_text(encoding="utf-8"))
        if old != recipe:
            raise ValueError("Model/data/stage/recipe changed. Start a new run instead of resuming.")
        run = args.resume.parent
        if args.run_dir and args.run_dir.resolve() != run:
            raise ValueError("--run-dir must match the resumed run")
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        run = args.run_dir or ROOT / ".venv/geometry-tikz-runs" / f"{args.model}_{args.stage}_{stamp}"
        run = run.resolve()
        if run.exists():
            raise FileExistsError(f"Use a new run folder: {run}")
        run.mkdir(parents=True)
        write_json(run / "recipe.json", recipe)
        write_json(run / "manifest.snapshot.json", manifest)
    write_json(run / "execution.json", {"requested_total_steps": steps, "status": "loading", "training_started": False})
    print("RUN", run, flush=True)
    bundle = load_base(args.model)
    # Precompute with the exact frozen visual encoder/projector, then release their GPU memory.
    cache = {}
    for row in training_rows:
        print("CACHE FROZEN FEATURES", row["id"], flush=True)
        cache[row["id"]] = visual_features(bundle, ROOT / row["image"])
    offload_frozen_visual_modules(bundle)
    lora_report = attach_lora(bundle, checkpoint=args.resume, trainable=True)
    write_json(run / "lora_targets.json", lora_report)
    lm = bundle.base if args.model == "detikzify" else bundle.base.language_model
    lm.config.use_cache = False
    lm.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    bundle.adapter.train()
    if bundle.vision is not None:
        bundle.vision.eval()
    params = [p for p in bundle.adapter.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=args.learning_rate, weight_decay=0)
    start_step = 0
    if args.resume:
        # Only load trusted checkpoints created locally by this entrypoint.
        state = torch.load(args.resume / "training_state.pt", map_location="cpu", weights_only=False)
        if state["recipe_hash"] != recipe["recipe_hash"]:
            raise ValueError("Optimizer recipe mismatch")
        optimizer.load_state_dict(state["optimizer"])
        start_step = state["step"]
        random.setstate(state["python_random"])
        torch.random.set_rng_state(state["torch_random"])
        torch.cuda.set_rng_state_all(state["cuda_random"])
        if steps <= start_step:
            raise ValueError("--steps must exceed the checkpoint's completed step")
    else:
        save_checkpoint(bundle, optimizer, run, 0, recipe)
    encoded = {r["id"]: encode_example(args.model, bundle.tokenizer, (ROOT / r["label"]).read_text(encoding="utf-8"))
               for r in training_rows}
    tracked_name, tracked = next((n, p) for n, p in bundle.adapter.named_parameters()
                                if p.requires_grad and "lora_B" in n)
    completed = start_step
    try:
        for step in range(start_step + 1, steps + 1):
            row = training_rows[(step - 1) % len(training_rows)]
            before = tracked.detach().cpu().clone()
            optimizer.zero_grad(set_to_none=True)
            torch.cuda.reset_peak_memory_stats()
            t = time.perf_counter()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                output = forward_cached(bundle, encoded[row["id"]], cache[row["id"]])
                loss = output.loss
            if not torch.isfinite(loss):
                raise FloatingPointError("Non-finite loss")
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(params, 1.0)
            if not torch.isfinite(norm) or float(norm) == 0:
                raise FloatingPointError("Non-finite or zero LoRA gradients")
            optimizer.step()
            completed = step
            torch.cuda.synchronize()
            changed = not torch.equal(before, tracked.detach().cpu())
            metric = {"step": step, "sample_id": row["id"], "loss": float(loss.detach()),
                      "grad_norm": float(norm), "adapter_changed": changed, "tracked_parameter": tracked_name,
                      "seconds": time.perf_counter() - t, "target_tokens": encoded[row["id"]]["target_length"],
                      "gpu_peak_allocated_gib": torch.cuda.max_memory_allocated() / 1024**3}
            with (run / "train_metrics.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(metric) + "\n")
            print(json.dumps(metric), flush=True)
            del output, loss
            if step == steps or step % (1 if args.stage == "smoke" else 5) == 0:
                save_checkpoint(bundle, optimizer, run, step, recipe)
        write_json(run / "execution.json", {"status": "completed", "training_started": True, "completed_steps": completed})
        print("TRAINING COMPLETE", run, flush=True)
    except BaseException as exc:
        write_json(run / "execution.json", {"status": "failed_or_interrupted", "training_started": True,
                   "completed_steps": completed, "error_type": type(exc).__name__, "error": str(exc)})
        raise


if __name__ == "__main__":
    main()
