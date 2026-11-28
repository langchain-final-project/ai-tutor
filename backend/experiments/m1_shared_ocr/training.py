"""Explicit user-run training and evaluation commands; never run on import."""

import json
import random
import traceback
from pathlib import Path

from . import data, runtime


def new_run(name, purpose):
    stamp = data.now().replace(":", "").replace("-", "").replace("+", "_").replace(".", "_")
    path = data.ROOT / ".venv/finetune-runs" / f"m1_shared_{name}_{purpose}_{stamp}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def checkpoint_info(checkpoint, name, manifest_hash, *, require_training=False):
    checkpoint = Path(checkpoint).resolve()
    info = data.read_json(checkpoint / "checkpoint_info.json")
    config = data.read_json(checkpoint.parent / "run_config.json")
    if info["model"] != name or info["manifest_sha256"] != manifest_hash:
        raise ValueError("체크포인트 모델 또는 공통 데이터가 다릅니다.")
    if config["model"] != name or config["manifest_sha256"] != manifest_hash:
        raise ValueError("실행 설정과 체크포인트가 다릅니다.")
    if data.digest(checkpoint.parent / "run_config.json") != info["run_config_sha256"]:
        raise ValueError("저장된 실행 설정이 변경됐습니다.")
    if config.get("model_definition") != runtime.MODELS[name]:
        raise ValueError("모델별 구조·양자화·LoRA 설정이 학습 당시와 다릅니다.")
    if require_training and config["purpose"] != "train":
        raise ValueError("본 학습 체크포인트가 필요합니다. smoke 결과는 사용할 수 없습니다.")
    if data.digest(checkpoint / "adapter_model.safetensors") != info["adapter_sha256"]:
        raise ValueError("저장된 어댑터가 변경됐습니다.")
    if runtime.local_model_info(name) != config["local_model"]:
        raise ValueError("학습 당시와 로컬 기본 모델 파일 정보가 다릅니다.")
    return info, config


def choose_smoke(rows, references):
    from PIL import Image
    areas = {}
    for row in rows:
        with Image.open(data.resolve_asset(row["image"])) as image:
            areas[row["sample_id"]] = image.width * image.height
    by_id = {row["sample_id"]: row for row in rows}
    longest = max(by_id, key=lambda sid: len(references[sid]))
    largest = max(by_id, key=lambda sid: areas[sid])
    choices = list(dict.fromkeys([longest, largest] + sorted(by_id)))[:3]
    return choices


def save_checkpoint(run, model, processor, optimizer, config, history, step):
    import torch
    path = run / f"checkpoint-{step:06d}"
    path.mkdir(exist_ok=False)
    model.save_pretrained(path, safe_serialization=True, save_embedding_layers=False)
    processor.save_pretrained(path)
    torch.save({"step": step, "optimizer": optimizer.state_dict(),
                "torch_rng_state": torch.get_rng_state(),
                "cuda_rng_states": torch.cuda.get_rng_state_all(),
                "python_rng_state": random.getstate(), "history": history},
               path / "training_state.pt")
    data.write_new_json(path / "checkpoint_info.json", {
        "model": config["model"], "purpose": config["purpose"], "step": step,
        "manifest_sha256": config["manifest_sha256"],
        "adapter_sha256": data.digest(path / "adapter_model.safetensors"),
        "run_config_sha256": data.digest(run / "run_config.json")})
    runtime.log(f"체크포인트 저장: {path}")
    return path


def reload_smoke(model, processor, checkpoint, row, reference, manifest, name, options):
    import torch
    import torch.nn.functional as functional
    from peft import get_peft_model_state_dict
    from safetensors.torch import load_file
    model.load_adapter(checkpoint, adapter_name="reload_check", is_trainable=False,
                       local_files_only=True)
    saved = load_file(str(checkpoint / "adapter_model.safetensors"), device="cpu")
    actual = get_peft_model_state_dict(model, adapter_name="reload_check", save_embedding_layers=False)
    equal = set(saved) == set(actual) and all(torch.equal(saved[key], actual[key].detach().cpu()) for key in saved)
    if not equal:
        raise RuntimeError("저장 후 재로딩한 어댑터 값이 다릅니다.")
    model.set_adapter("reload_check")
    model.requires_grad_(False); model.eval(); model.gradient_checkpointing_disable()
    batch, prefix, _ = runtime.batch_for(
        processor, row, manifest["prompt"], name, options, reference=reference,
        image_token_id=model.config.image_token_id)
    target = batch["input_ids"][:, prefix:]
    with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
        output = model(**batch, use_cache=False, logits_to_keep=target.shape[1]+1)
        logits = output.logits[:, :-1]
        loss = functional.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), target.reshape(-1))
    if not torch.isfinite(loss).item():
        raise RuntimeError("재로딩 후 forward 손실이 유한하지 않습니다.")
    return {"status": "passed", "adapter_tensor_count": len(saved), "all_weights_equal": equal,
            "forward_loss": loss.item(),
            "scope": "Adapter reloaded from disk onto the same base model; not a cold-process reload."}


def train(manifest_path, name, *, smoke=False, resume=None, overrides=None):
    import torch
    import torch.nn.functional as functional
    manifest_path = Path(manifest_path).resolve()
    manifest = data.load_manifest(manifest_path)
    manifest_hash = data.digest(manifest_path)
    rows = data.selected_rows(manifest, "train")
    validation = data.selected_rows(manifest, "validation")
    references = data.labels_for(rows + validation)
    purpose = "smoke" if smoke else "train"
    options = dict(runtime.DEFAULT_OPTIONS)
    options.update(overrides or {})
    if any(options[key] <= 0 for key in ("epochs", "learning_rate", "max_pixels", "max_target_tokens", "max_total_tokens", "max_new_tokens", "generation_seconds", "save_every")):
        raise ValueError("실행 설정은 양수여야 합니다.")
    if options["max_pixels"] < options["min_pixels"]:
        raise ValueError("최대 이미지 크기가 최소 크기보다 작습니다.")
    resumed_config = None
    if resume:
        if smoke:
            raise ValueError("smoke는 항상 새 어댑터로 시작합니다.")
        resume = Path(resume).resolve()
        _, resumed_config = checkpoint_info(resume, name, manifest_hash, require_training=True)
        if overrides and any(resumed_config["options"][key] != value for key, value in overrides.items()):
            raise ValueError("재개 시 학습 설정을 바꿀 수 없습니다. 새 실험으로 시작하세요.")
        options = resumed_config["options"]
        order = resumed_config["training_order"]
    elif smoke:
        order = [[1, sid] for sid in choose_smoke(rows, references)]
    else:
        rng = random.Random(options["seed"])
        order = []
        for epoch in range(1, options["epochs"]+1):
            epoch_ids = sorted(row["sample_id"] for row in rows)
            rng.shuffle(epoch_ids)
            order.extend([epoch, sid] for sid in epoch_ids)
    run = new_run(name, purpose + ("_resume" if resume else ""))
    config = {"model": name, "purpose": purpose, "created_at": data.now(),
              "manifest": data.relative(manifest_path), "manifest_sha256": manifest_hash,
              "model_definition": runtime.MODELS[name],
              "local_model": runtime.local_model_info(name), "options": options,
              "training_order": order, "versions": runtime.versions(),
              "initialization": "fresh base model and new adapter" if not resume else "explicit checkpoint resume",
              "resumed_from": str(resume) if resume else None,
              "test_answers_loaded": False,
              "loss_scope": "Only assistant response tokens including terminator; no image or user prompt loss."}
    quality_path = manifest_path.parent / "label_quality_flags.json"
    if quality_path.exists():
        config["label_quality_flags"] = data.read_json(quality_path)
        count = len(config["label_quality_flags"].get("flags", []))
        if count:
            runtime.log(f"주의: PDF와 검수 TXT 차이 {count}개가 기록되어 있습니다: {quality_path}")
            runtime.log("정답은 자동 교정하지 않습니다. 이 상태의 본 학습·정확도 평가는 라벨 오류의 영향을 받습니다.")
    data.write_new_json(run / "run_config.json", config)
    data.write_new_json(run / "manifest_snapshot.json", manifest)
    with (run / "dataset_snapshot.jsonl").open("x", encoding="utf-8") as file:
        for row in rows + validation:
            file.write(json.dumps({**row, "reference": references[row["sample_id"]]}, ensure_ascii=False)+"\n")
    runtime.log(f"실행 폴더: {run}")
    checkpoint = None
    try:
        model, processor, quantization = runtime.load_model(name, options, resume, trainable=True)
        data.write_new_json(run / "model_runtime.json", {
            "quantization": quantization, "gpu": torch.cuda.get_device_name(0),
            "processor_size": dict(processor.image_processor.size),
            "target_modules": runtime.MODELS[name]["targets"],
            "trainable_parameters": sum(p.numel() for p in model.parameters() if p.requires_grad)})
        if smoke:
            baseline = None
        elif resume:
            baseline_document = data.read_json(resume.parent / "base_validation.json")
            baseline = baseline_document["samples"]
            if [r["sample_id"] for r in baseline] != [r["sample_id"] for r in validation]:
                raise ValueError("재개할 실행의 기본 모델 평가 문제 목록이 다릅니다.")
            data.write_new_json(run / "base_validation.json", baseline_document)
        else:
            baseline = runtime.evaluate(model, processor, validation, references, manifest,
                                        name, options, run, "base_validation")
        model.train()
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.get_base_model().model.visual.eval()
        parameters = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(parameters, lr=options["learning_rate"], weight_decay=0.0)
        history, start = [], 0
        if resume:
            state = torch.load(resume / "training_state.pt", map_location="cpu", weights_only=True)
            start, history = state["step"], state["history"]
            optimizer.load_state_dict(state["optimizer"])
            torch.set_rng_state(state["torch_rng_state"])
            torch.cuda.set_rng_state_all(state["cuda_rng_states"])
            random.setstate(state["python_rng_state"])
        by_id = {row["sample_id"]: row for row in rows}
        probe_name, probe = next((key, p) for key, p in model.named_parameters() if p.requires_grad and "lora_B" in key)
        for index in range(start, len(order)):
            step = index+1
            epoch, sid = order[index]
            if sid not in by_id:
                raise ValueError("학습 순서에 학습 분할 밖의 문제가 있습니다.")
            runtime.log(f"학습 {step}/{len(order)} epoch={epoch}: {sid}")
            optimizer.zero_grad(set_to_none=True)
            before = probe.detach().cpu().clone()
            batch, prefix, image_tokens = runtime.batch_for(
                processor, by_id[sid], manifest["prompt"], name, options,
                reference=references[sid], image_token_id=model.config.image_token_id)
            target = batch["input_ids"][:, prefix:]
            torch.cuda.reset_peak_memory_stats(); torch.cuda.synchronize()
            started = runtime.perf_counter()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                output = model(**batch, use_cache=False, logits_to_keep=target.shape[1]+1)
                logits = output.logits[:, :-1]
                loss = functional.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), target.reshape(-1))
            if not torch.isfinite(loss).item():
                raise RuntimeError("학습 손실이 유한하지 않습니다.")
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(parameters, max_norm=1.0, error_if_nonfinite=True)
            if norm.item() <= 0:
                raise RuntimeError("유효한 기울기가 없습니다.")
            optimizer.step(); torch.cuda.synchronize()
            changed = not torch.equal(before, probe.detach().cpu())
            if not changed:
                raise RuntimeError("검사 대상 LoRA 파라미터가 갱신되지 않았습니다.")
            record = {"step": step, "epoch": epoch, "sample_id": sid, "loss": loss.item(),
                      "grad_norm": norm.item(), "adapter_changed": changed, "tracked_parameter": probe_name,
                      "image_tokens": image_tokens, "target_tokens": target.shape[1],
                      "seconds": runtime.perf_counter()-started,
                      "gpu_peak_allocated_gib": torch.cuda.max_memory_allocated()/2**30}
            history.append(record)
            runtime.write_result(run / "progress.json", history)
            runtime.log(json.dumps(record, ensure_ascii=False))
            del batch, target, output, logits, loss, before
            if step == 1 or step == len(order) or step % options["save_every"] == 0 or step % len(rows) == 0:
                checkpoint = save_checkpoint(run, model, processor, optimizer, config, history, step)
        if checkpoint is None:
            raise ValueError("재개 체크포인트는 이미 전체 학습을 완료했습니다. compare 명령을 사용하세요.")
        optimizer.zero_grad(set_to_none=True)
        del optimizer
        if smoke:
            sid = order[-1][1]
            check = reload_smoke(model, processor, checkpoint, by_id[sid], references[sid], manifest, name, options)
            data.write_new_json(run / "reload_check.json", check)
            summary = {"smoke_reload": check}
        else:
            after = runtime.evaluate(model, processor, validation, references, manifest,
                                     name, options, run, "adapter_validation")
            summary = runtime.comparison_report(run, name, baseline, after, manifest_hash)
        data.validate_rows(manifest["samples"])
        runtime.write_result(run / "result.json", {"status": "completed", "purpose": purpose,
                             "completed_steps": len(history), "last_checkpoint": str(checkpoint),
                             "summary": summary, "final_test_executed": False})
        runtime.log(f"완료: {run}")
        runtime.log(f"체크포인트: {checkpoint}")
        return run
    except BaseException as error:
        runtime.write_result(run / "failure.json", {"status": "interrupted" if isinstance(error, KeyboardInterrupt) else "failed",
                             "error": repr(error), "traceback": traceback.format_exc(),
                             "last_checkpoint": str(checkpoint) if checkpoint else None,
                             "oom_note": "Do not silently truncate labels or shrink images. Check readability and memory before choosing a new resolution."})
        raise


def compare(manifest_path, name, checkpoint, *, final_selection=None):
    manifest = data.load_manifest(manifest_path)
    manifest_hash = data.digest(manifest_path)
    final = final_selection is not None
    if final:
        selection = validate_selection(final_selection, manifest_hash)
        checkpoint = data.resolve_asset(selection["checkpoints"][name]["path"])
    checkpoint = Path(checkpoint).resolve()
    _, config = checkpoint_info(checkpoint, name, manifest_hash, require_training=True)
    rows = data.selected_rows(manifest, "test" if final else "validation", final=final)
    references = data.labels_for(rows)
    run = new_run(name, "final" if final else "validation")
    data.write_new_json(run / "evaluation_config.json", {
        "model": name, "checkpoint": str(checkpoint), "manifest_sha256": manifest_hash,
        "split": "test" if final else "validation", "options": config["options"],
        "selection_sha256": data.digest(final_selection) if final else None})
    try:
        model, processor, _ = runtime.load_model(name, config["options"], checkpoint, trainable=False)
        before = runtime.evaluate(model, processor, rows, references, manifest, name,
                                  config["options"], run, "base_test" if final else "base_validation")
        after = runtime.evaluate(model, processor, rows, references, manifest, name,
                                 config["options"], run, "adapter_test" if final else "adapter_validation")
        summary = runtime.comparison_report(run, name, before, after, manifest_hash)
        runtime.write_result(run / "result.json", {"status": "completed", "summary": summary})
        runtime.log(f"비교 결과: {run / 'comparison.html'}")
    except BaseException as error:
        runtime.write_result(run / "failure.json", {"error": repr(error), "traceback": traceback.format_exc()})
        raise
    return run


def lock_final(manifest_path, checkpoints, output):
    """Both choices are frozen before either model sees test answers."""
    data.load_manifest(manifest_path)
    manifest_hash = data.digest(manifest_path)
    entries = {}
    for name in runtime.MODELS:
        checkpoint = Path(checkpoints[name]).resolve()
        info, config = checkpoint_info(checkpoint, name, manifest_hash, require_training=True)
        entries[name] = {"path": data.relative(checkpoint), "adapter_sha256": info["adapter_sha256"],
                         "run_config_sha256": data.digest(checkpoint.parent / "run_config.json"),
                         "options": config["options"]}
    selection = {"schema_version": "m1-final-selection-v1", "created_at": data.now(),
                 "manifest_sha256": manifest_hash, "checkpoints": entries,
                 "policy": "Frozen checkpoint choices before final test. This does not prove absence of all historical test exposure."}
    data.write_new_json(output, selection)
    return selection


def validate_selection(path, manifest_hash):
    selection = data.read_json(path)
    if selection.get("schema_version") != "m1-final-selection-v1" or selection["manifest_sha256"] != manifest_hash:
        raise ValueError("최종 평가 선택 파일의 데이터가 다릅니다.")
    for name in runtime.MODELS:
        entry = selection["checkpoints"][name]
        checkpoint = data.resolve_asset(entry["path"])
        info, config = checkpoint_info(checkpoint, name, manifest_hash, require_training=True)
        if (entry["adapter_sha256"] != info["adapter_sha256"] or
            entry["run_config_sha256"] != data.digest(checkpoint.parent / "run_config.json") or
            entry["options"] != config["options"]):
            raise ValueError("최종 평가 선택 이후 모델 또는 설정이 변경됐습니다.")
    return selection
