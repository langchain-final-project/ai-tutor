"""Automatically retrain both local OCR adapters from administrator Neon reviews."""

import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from m1_shared_ocr import data, runtime, training

ROOT = data.ROOT
API_PYTHON = ROOT / ".venv/api312/Scripts/python.exe"
BATCH_SCRIPT = ROOT / "backend/scripts/neon_ocr_training_batch.py"
WORKER_SCRIPT = ROOT / "backend/experiments/run_ocr_auto_training.py"
POINTER_ROOT = ROOT / ".venv/ocr-auto-training"


def active_checkpoint(name):
    path = POINTER_ROOT / f"active-{name}.json"
    if not path.is_file():
        return None
    record = data.read_json(path)
    checkpoint = data.resolve_asset(record["checkpoint"])
    config = data.read_json(checkpoint.parent / "run_config.json")
    info, _ = training.checkpoint_info(checkpoint, name, config["manifest_sha256"], require_training=True)
    if not record.get("gate_passed") or record["adapter_sha256"] != info["adapter_sha256"]:
        raise ValueError("자동 학습 체크포인트 검증 정보가 맞지 않습니다.")
    return checkpoint


def unload(inference):
    import torch
    inference.model = inference.processor = None
    inference.active_name = None
    gc.collect()
    torch.cuda.empty_cache()
    torch.cuda.synchronize()


def api_action(action, result=None, *, run_id=None, error_type=None):
    command = [str(API_PYTHON), "-B", "-X", "utf8", str(BATCH_SCRIPT), action]
    if result:
        command += ["--result", str(result)]
    if run_id:
        command += ["--run-id", run_id]
    if error_type:
        command += ["--error-type", error_type]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", timeout=300, check=True)
    return json.loads(completed.stdout.strip().splitlines()[-1])


def train_one(inference, name, snapshot_path, run, run_id):
    old_checkpoint = inference.checkpoints[name]
    old_config = inference.configs[name]
    model_run = run / name
    model_run.mkdir()
    snapshot = data.read_json(snapshot_path)
    data.write_new_json(model_run / "snapshot.json", snapshot)
    unload(inference)
    command = [sys.executable, "-B", "-X", "utf8", "-u", str(WORKER_SCRIPT),
               "--snapshot", str(model_run / "snapshot.json"),
               "--checkpoint", str(old_checkpoint), "--model", name]
    try:
        with (model_run / "worker.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                           timeout=7200, check=True)
        result = data.read_json(model_run / "worker_result.json")
        decision = result["decision"]
        if not decision["promote"]:
            return {"status": "rejected", "decision": decision}
        api_action("verify", run_id=run_id)
        candidate = data.resolve_asset(result["checkpoint"])
        config = data.read_json(candidate.parent / "run_config.json")
        info, _ = training.checkpoint_info(candidate, name, config["manifest_sha256"], require_training=True)
        inference.checkpoints[name], inference.configs[name] = candidate, config
        inference.activate(name)  # Only publish a pointer after the new adapter loads.
        POINTER_ROOT.mkdir(parents=True, exist_ok=True)
        pointer = POINTER_ROOT / f"active-{name}.json"
        temporary = pointer.with_suffix(".new")
        temporary.write_text(json.dumps({"checkpoint": data.relative(candidate),
            "adapter_sha256": info["adapter_sha256"], "gate_passed": True}, ensure_ascii=False), encoding="utf-8")
        temporary.replace(pointer)
        return {"status": "promoted", "decision": decision, "checkpoint": str(candidate)}
    except Exception as error:
        inference.checkpoints[name], inference.configs[name] = old_checkpoint, old_config
        unload(inference)
        return {"status": "failed", "error": type(error).__name__}


class NeonAutoTrainer:
    def __init__(self, inference):
        self.inference = inference
        self.stop_event = threading.Event()
        self.last_request = time.monotonic()
        self.last_status = None
        self.thread = threading.Thread(target=self.run, name="neon-ocr-auto-training", daemon=True)

    def start(self):
        if API_PYTHON.is_file():
            self.thread.start()
        else:
            print("AUTO_TRAIN_DISABLED: api312 Python is unavailable", flush=True)

    def stop(self):
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=3)

    def run(self):
        while not self.stop_event.wait(30):
            if time.monotonic() - self.last_request < 120:
                continue
            if not self.inference.lock.acquire(blocking=False):
                continue
            run_id = None
            original_checkpoints = dict(self.inference.checkpoints)
            original_configs = dict(self.inference.configs)
            original_identity = dict(self.inference.identity)
            original_pointers = {}
            try:
                claim = api_action("claim")
                if claim.get("status") != "ready":
                    status = (claim.get("status"), claim.get("count"))
                    if status != self.last_status:
                        print("AUTO_TRAIN_WAITING", claim, flush=True)
                        self.last_status = status
                    continue
                self.last_status = None
                run_id = claim["run_id"]
                for name in ("qwen", "omniedu"):
                    pointer = POINTER_ROOT / f"active-{name}.json"
                    original_pointers[name] = pointer.read_bytes() if pointer.exists() else None
                run = Path(claim["snapshot"]).parent
                outcomes = {}
                self.inference.identity["status"] = "training"
                for name in ("qwen", "omniedu"):
                    outcomes[name] = train_one(self.inference, name, Path(claim["snapshot"]), run, run_id)
                api_action("verify", run_id=run_id)
                unload(self.inference)
                self.inference.activate("qwen")
                result_path = run / "results.json"
                result_path.write_text(json.dumps({"run_id": claim["run_id"], "models": outcomes}, ensure_ascii=False), encoding="utf-8")
                for name in ("qwen", "omniedu"):
                    checkpoint = self.inference.checkpoints[name]
                    config = self.inference.configs[name]
                    info, _ = training.checkpoint_info(checkpoint, name, config["manifest_sha256"], require_training=True)
                    if name == "qwen":
                        self.inference.identity.update(checkpoint=str(checkpoint), adapter_sha256=info["adapter_sha256"])
                    else:
                        self.inference.identity["omniedu"] = {"model": "omniedu-4b-ocr-lora",
                            "checkpoint": str(checkpoint), "adapter_sha256": info["adapter_sha256"]}
                completion = api_action("finish", result_path)
                run_id = None
                print("AUTO_TRAIN_" + completion["status"].upper(), claim["run_id"],
                      {name: value["status"] for name, value in outcomes.items()}, flush=True)
            except Exception as error:
                print("AUTO_TRAIN_BLOCKED", type(error).__name__, str(error), flush=True)
                if run_id:
                    self.inference.checkpoints = original_checkpoints
                    self.inference.configs = original_configs
                    for name, content in original_pointers.items():
                        pointer = POINTER_ROOT / f"active-{name}.json"
                        if content is None:
                            pointer.unlink(missing_ok=True)
                        else:
                            temporary = pointer.with_suffix(".rollback")
                            temporary.write_bytes(content)
                            temporary.replace(pointer)
                    try:
                        api_action("fail", run_id=run_id, error_type=type(error).__name__)
                    except Exception as record_error:
                        print("AUTO_TRAIN_FAILURE_RECORD_FAILED", type(record_error).__name__, flush=True)
                try:
                    unload(self.inference)
                    self.inference.activate("qwen")
                    self.inference.identity.update(checkpoint=original_identity["checkpoint"],
                        adapter_sha256=original_identity["adapter_sha256"],
                        omniedu=original_identity["omniedu"])
                except Exception as load_error:
                    print("AUTO_TRAIN_RELOAD_FAILED", type(load_error).__name__, flush=True)
            finally:
                self.last_request = time.monotonic()
                self.inference.lock.release()
