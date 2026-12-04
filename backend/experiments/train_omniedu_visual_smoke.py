"""User-run three-example visual OCR QLoRA smoke test.

--check-only tokenizes on CPU without loading model weights or creating a run.
Training performs one optimizer update per example and saves every step.
"""

import argparse
import hashlib
import json
import random
import traceback
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageOps

from m1_shared_ocr import data, runtime, training


DEFAULT_MANIFEST = data.ROOT / "data/finetune/experiments/omniedu_visual_v1/manifest.json"


def load_manifest(path):
    manifest = data.read_json(path)
    if manifest.get("schema_version") != "omniedu-visual-ocr-v1":
        raise ValueError("OmniEdu visual manifest가 필요합니다.")
    definition = runtime.MODELS["omniedu"]
    if (manifest["model"]["id"], manifest["model"]["revision"]) != (
        definition["id"], definition["revision"]
    ):
        raise ValueError("manifest와 로컬 모델 정의가 다릅니다.")
    if manifest.get("paths_relative_to") != "repository_root":
        raise ValueError("프로젝트 루트 기준 경로가 필요합니다.")
    if hashlib.sha256(manifest["prompt"].encode()).hexdigest() != manifest["prompt_sha256"]:
        raise ValueError("지시문 해시가 다릅니다.")
    rows = manifest["samples"]
    development = manifest.get("development_samples", [])
    if len(rows) != 3 or any(row["split"] != "train" for row in rows):
        raise ValueError("이 시범 학습에는 학습용 문제 3개가 필요합니다.")
    if any(row["split"] != "development" for row in development):
        raise ValueError("비교용 분할 표시가 다릅니다.")
    seen_ids, groups, images = set(), {}, {}
    references = {}
    for row in rows + development:
        sid, split = row["sample_id"], row["split"]
        if sid in seen_ids or not row["group_id"]:
            raise ValueError(f"문제 ID 중복 또는 그룹 누락: {sid}")
        seen_ids.add(sid)
        for seen, key in ((groups, row["group_id"]), (images, row["image_sha256"])):
            if key in seen and (seen[key] != split or split == "train"):
                raise ValueError(f"중복 이미지 또는 분할 간 그룹 중복: {sid}")
            seen[key] = split
        for kind in ("image", "label"):
            asset = (data.ROOT / row[kind]).resolve()
            if not asset.is_file() or data.digest(asset) != row[kind + "_sha256"]:
                raise ValueError(f"파일 변경·누락: {sid} / {kind}")
        if split == "train":
            if row["label_review_status"] != "user_verified":
                raise ValueError(f"검수 상태 확인 필요: {sid}")
            text = (data.ROOT / row["label"]).read_text(encoding="utf-8-sig").strip()
            headings = ("[그림에 표시된 정보]", "[판독 불가]")
            if not text.startswith(headings[0]) or any(text.count(h) != 1 for h in headings):
                raise ValueError(f"정답 두 항목 형식을 확인하세요: {sid}")
            references[sid] = text
    return manifest, references


def encode(processor, row, prompt, reference, options, image_token_id):
    import torch

    path = (data.ROOT / row["image"]).resolve()
    if data.digest(path) != row["image_sha256"]:
        raise ValueError("전처리 중 이미지가 변경됐습니다.")
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    try:
        if list(image.size) != row["image_size_exif_transposed"]:
            raise ValueError("방향 보정 후 이미지 크기가 manifest와 다릅니다.")
        messages = runtime.messages_for(image, prompt)
        kwargs = dict(tokenize=True, return_dict=True, return_tensors="pt", enable_thinking=False)
        prefix = processor.apply_chat_template(messages, add_generation_prompt=True, **kwargs)
        length = prefix["input_ids"].shape[1]
        messages.append({"role": "assistant", "content": [{"type": "text", "text": reference}]})
        batch = processor.apply_chat_template(messages, add_generation_prompt=False, **kwargs)
        if not torch.equal(batch["input_ids"][:, :length], prefix["input_ids"]):
            raise ValueError("지시문과 정답의 토큰 경계가 다릅니다.")
        target_length = batch["input_ids"].shape[1] - length
        if not 0 < target_length <= options["max_target_tokens"]:
            raise ValueError(f"정답 {target_length}토큰이 길이 설정을 초과합니다.")
        if batch["input_ids"].shape[1] > options["max_total_tokens"]:
            raise ValueError("입력과 정답의 전체 토큰 길이가 설정을 초과합니다.")
        count = int((prefix["input_ids"] == image_token_id).sum())
        batch.pop("token_type_ids", None)
        return batch, length, count
    finally:
        image.close()


def reload_check(model, processor, checkpoint, row, reference, manifest, options):
    import torch
    import torch.nn.functional as functional
    from peft import get_peft_model_state_dict
    from safetensors.torch import load_file

    model.load_adapter(checkpoint, adapter_name="reload_check", is_trainable=False, local_files_only=True)
    saved = load_file(str(checkpoint / "adapter_model.safetensors"), device="cpu")
    actual = get_peft_model_state_dict(model, adapter_name="reload_check", save_embedding_layers=False)
    equal = set(saved) == set(actual) and all(
        torch.equal(saved[key], actual[key].detach().cpu()) for key in saved
    )
    if not equal:
        raise RuntimeError("저장한 어댑터와 재로딩한 값이 다릅니다.")
    model.set_adapter("reload_check")
    model.requires_grad_(False)
    model.eval()
    model.gradient_checkpointing_disable()
    batch, prefix, _ = encode(processor, row, manifest["prompt"], reference, options, model.config.image_token_id)
    batch = batch.to("cuda:0")
    target = batch["input_ids"][:, prefix:]
    with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
        output = model(**batch, use_cache=False, logits_to_keep=target.shape[1] + 1)
        logits = output.logits[:, :-1]
        loss = functional.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), target.reshape(-1))
    if not torch.isfinite(loss).item():
        raise RuntimeError("재로딩 후 forward가 실패했습니다.")
    return dict(status="passed", all_weights_equal=True, adapter_tensor_count=len(saved),
                forward_loss=loss.item(), scope="Same-process reload and forward; OCR accuracy not evaluated.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    manifest_path = args.manifest.resolve()
    manifest, references = load_manifest(manifest_path)
    manifest_hash = data.digest(manifest_path)
    model_info = runtime.local_model_info("omniedu")
    options = dict(runtime.DEFAULT_OPTIONS, epochs=1, save_every=1)
    order = [[1, row["sample_id"]] for row in manifest["samples"]]
    resume = args.resume.resolve() if args.resume else None
    if resume:
        info, previous = training.checkpoint_info(resume, "omniedu", manifest_hash)
        if previous["purpose"] != "visual_smoke" or previous["options"] != options or previous["training_order"] != order:
            raise ValueError("이 시범 학습의 체크포인트와 설정이 다릅니다.")
        if not 0 < info["step"] <= len(order):
            raise ValueError("체크포인트 단계가 올바르지 않습니다.")
    processor = runtime.processor_for("omniedu", options)
    image_token_id = data.read_json(runtime.model_directory("omniedu") / "config.json")["image_token_id"]
    for row in manifest["samples"]:
        batch, prefix, count = encode(processor, row, manifest["prompt"], references[row["sample_id"]], options, image_token_id)
        runtime.log(json.dumps(dict(sample_id=row["sample_id"], image_tokens=count,
                                   target_tokens=batch["input_ids"].shape[1] - prefix,
                                   total_tokens=batch["input_ids"].shape[1]), ensure_ascii=False))
        del batch
    if args.check_only:
        runtime.log("CPU 사전 검사 완료. 모델 가중치 로딩·학습은 실행하지 않았습니다.")
        return

    import torch
    import torch.nn.functional as functional

    run = training.new_run("omniedu", "visual_smoke")
    config = dict(model="omniedu", purpose="visual_smoke", manifest=data.relative(manifest_path),
                  manifest_sha256=manifest_hash, model_definition=runtime.MODELS["omniedu"],
                  local_model=model_info, options=options, training_order=order, versions=runtime.versions(),
                  resumed_from=str(resume) if resume else None,
                  loss_scope="Assistant target tokens and terminator only.")
    data.write_new_json(run / "run_config.json", config)
    data.write_new_json(run / "manifest_snapshot.json", manifest)
    data.write_new_json(run / "targets_snapshot.json", references)
    checkpoint = None
    try:
        random.seed(options["seed"])
        model, processor, quantization = runtime.load_model("omniedu", options, resume, trainable=True)
        data.write_new_json(run / "model_runtime.json", dict(quantization=quantization,
                            gpu=torch.cuda.get_device_name(0), processor_size=dict(processor.image_processor.size)))
        model.train()
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.get_base_model().model.visual.eval()
        parameters = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(parameters, lr=options["learning_rate"], weight_decay=0.0)
        start, history = 0, []
        if resume:
            state = torch.load(resume / "training_state.pt", map_location="cpu", weights_only=True)
            start, history = state["step"], state["history"]
            if start != info["step"] or len(history) != start:
                raise ValueError("체크포인트와 학습 상태의 단계가 다릅니다.")
            optimizer.load_state_dict(state["optimizer"])
            torch.set_rng_state(state["torch_rng_state"])
            torch.cuda.set_rng_state_all(state["cuda_rng_states"])
            random.setstate(state["python_rng_state"])
            checkpoint = resume
        probe_name, probe = next((n, p) for n, p in model.named_parameters() if p.requires_grad and "lora_B" in n)
        by_id = {row["sample_id"]: row for row in manifest["samples"]}
        for index in range(start, len(order)):
            step, sid = index + 1, order[index][1]
            runtime.log(f"학습 {step}/3: {sid}")
            optimizer.zero_grad(set_to_none=True)
            before = probe.detach().cpu().clone()
            batch, prefix, count = encode(processor, by_id[sid], manifest["prompt"], references[sid], options, image_token_id)
            batch = batch.to("cuda:0")
            target = batch["input_ids"][:, prefix:]
            torch.cuda.reset_peak_memory_stats()
            torch.cuda.synchronize()
            began = perf_counter()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                output = model(**batch, use_cache=False, logits_to_keep=target.shape[1] + 1)
                logits = output.logits[:, :-1]
                loss = functional.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), target.reshape(-1))
            if not torch.isfinite(loss).item():
                raise RuntimeError("학습 손실이 유한하지 않습니다.")
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(parameters, 1.0, error_if_nonfinite=True)
            if norm.item() <= 0:
                raise RuntimeError("유효한 기울기가 없습니다.")
            optimizer.step()
            torch.cuda.synchronize()
            changed = not torch.equal(before, probe.detach().cpu())
            if not changed:
                raise RuntimeError("LoRA 검사 파라미터가 갱신되지 않았습니다.")
            record = dict(step=step, sample_id=sid, loss=loss.item(), grad_norm=norm.item(),
                          adapter_changed=changed, tracked_parameter=probe_name, image_tokens=count,
                          target_tokens=target.shape[1], seconds=perf_counter() - began,
                          gpu_peak_allocated_gib=torch.cuda.max_memory_allocated() / 2**30)
            history.append(record)
            runtime.log(json.dumps(record, ensure_ascii=False))
            del batch, target, output, logits, loss, before
            checkpoint = training.save_checkpoint(run, model, processor, optimizer, config, history, step)
            runtime.write_result(run / "progress.json", history)
        optimizer.zero_grad(set_to_none=True)
        del optimizer
        last = by_id[order[-1][1]]
        check = reload_check(model, processor, checkpoint, last, references[last["sample_id"]], manifest, options)
        data.write_new_json(run / "reload_check.json", check)
        load_manifest(manifest_path)
        if data.digest(manifest_path) != manifest_hash:
            raise ValueError("실행 중 manifest가 변경됐습니다.")
        runtime.write_result(run / "result.json", dict(status="completed", completed_steps=len(history),
                             last_checkpoint=str(checkpoint), reload_check=check, accuracy_evaluated=False))
        runtime.log(f"3단계 학습 및 재로딩 검사 완료: {run}")
    except BaseException as error:
        runtime.write_result(run / "failure.json", dict(error=repr(error), traceback=traceback.format_exc(),
                             last_checkpoint=str(checkpoint) if checkpoint else None))
        raise


if __name__ == "__main__":
    main()
