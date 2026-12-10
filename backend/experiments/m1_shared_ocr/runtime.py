"""Model-specific QLoRA, supervised response masking, and OCR comparisons.

Only explicit smoke/train/compare/final commands call load_model().
"""

import contextlib
import copy
import csv
import hashlib
import html
import json
import os
import random
import re
import unicodedata
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter

from . import data


MODELS = {
    "qwen": {
        "id": "Qwen/Qwen3-VL-4B-Instruct", "folder": "Qwen3-VL-4B-Instruct",
        "revision": "ebb281ec70b05090aa6165b016eac8ec08e71b17",
        "model_type": "qwen3_vl", "class": "Qwen3VLForConditionalGeneration",
        "targets": r"model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)",
        "skip_quantization": ["visual", "lm_head"],
        "frozen_visual_and_embeddings_dtype": "bfloat16",
    },
    "omniedu": {
        "id": "lhpku20010120/Omni-Edu-4B", "folder": "Omni-Edu-4B",
        "revision": "bf842b196ea0f91fe98b5464878b78e0c690fdea",
        "model_type": "qwen3_5", "class": "Qwen3_5ForConditionalGeneration",
        "targets": r"model\.language_model\.layers\.\d+\.(self_attn\.(q_proj|v_proj)|linear_attn\.(in_proj_qkv|out_proj))",
        # Keep visual layers and the small recurrent gate projections unquantized.
        "skip_quantization": ["visual", "lm_head", "in_proj_a", "in_proj_b"],
        "frozen_visual_and_embeddings_dtype": "bfloat16",
    },
}
DEFAULT_OPTIONS = {
    "seed": 42, "epochs": 3, "learning_rate": 0.0001, "batch_size": 1,
    "lora_r": 4, "lora_alpha": 8, "lora_dropout": 0.0,
    "min_pixels": 65536, "max_pixels": 1048576,
    "max_target_tokens": 768, "max_total_tokens": 3072,
    "max_new_tokens": 768, "generation_seconds": 120,
    "save_every": 12,
}


def log(value):
    print(value, flush=True)


def write_result(path, value):
    """Update only files inside a newly created run directory."""
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def versions():
    result = {}
    for name in ("torch", "transformers", "peft", "accelerate", "bitsandbytes", "pillow"):
        try:
            result[name] = version(name)
        except PackageNotFoundError:
            result[name] = None
    return result


def model_directory(name):
    configured = os.getenv("DIDGO_" + name.upper() + "_MODEL_DIR", "").strip()
    if configured:
        directory = Path(configured).expanduser()
        return directory if directory.is_absolute() else data.ROOT / directory
    return data.ROOT / ".venv/finetune-models" / MODELS[name]["folder"]


def local_model_info(name):
    definition = MODELS[name]
    directory = model_directory(name)
    config = data.read_json(directory / "config.json")
    if config.get("model_type") != definition["model_type"]:
        raise ValueError(f"모델 구조가 예상과 다릅니다: {name}")
    weights = sorted(directory.glob("*.safetensors"))
    if not weights:
        raise FileNotFoundError(f"Hugging Face 모델 가중치가 없습니다: {directory}")
    index = directory / "model.safetensors.index.json"
    if index.exists():
        required = set(data.read_json(index)["weight_map"].values())
        if any(not (directory / filename).is_file() for filename in required):
            raise FileNotFoundError("모델 가중치 shard가 누락됐습니다.")
    metadata = directory / ".cache/huggingface/download/config.json.metadata"
    cached_revision = metadata.read_text().splitlines()[0] if metadata.exists() else None
    if cached_revision and cached_revision != definition["revision"]:
        raise ValueError("다운로드한 모델 revision이 실험 기준과 다릅니다.")
    return {
        "name": name, "model_id": definition["id"], "expected_revision": definition["revision"],
        "cached_revision": cached_revision, "config_sha256": data.digest(directory / "config.json"),
        "weight_files": {p.name: p.stat().st_size for p in weights},
        "weight_integrity_note": "Local file sizes and cached revision checked; full weight content hashes not computed.",
    }


def template_options(name):
    return {"enable_thinking": False} if name == "omniedu" else {}


def keep_frozen_modules_bf16(base):
    """Avoid keeping frozen vision/embedding/head copies in FP32 on an 8GB GPU.

    Text normalization and trainable LoRA parameters are not touched. This same
    preparation is applied before both baseline and adapter OCR generation.
    """
    import torch
    modules = (base.model.visual, base.get_input_embeddings(), base.get_output_embeddings())
    for module in modules:
        if module is None:
            continue
        if any(parameter.requires_grad for parameter in module.parameters()):
            raise ValueError("학습 대상 모듈을 고정 모듈로 변환할 수 없습니다.")
        module.to(dtype=torch.bfloat16)


def processor_for(name, options):
    from transformers import AutoProcessor
    processor = AutoProcessor.from_pretrained(model_directory(name), local_files_only=True)
    processor.image_processor.size = {
        "shortest_edge": options["min_pixels"], "longest_edge": options["max_pixels"]}
    return processor


def inspect_modules(name):
    """Meta tensors only: inspect module names without loading real weights/GPU."""
    import transformers
    from accelerate import init_empty_weights
    config = transformers.AutoConfig.from_pretrained(model_directory(name), local_files_only=True)
    with init_empty_weights(include_buffers=True):
        model = getattr(transformers, MODELS[name]["class"])(config)
    matched = [key for key, _ in model.named_modules() if re.fullmatch(MODELS[name]["targets"], key)]
    if not matched or any(not key.startswith("model.language_model.layers.") for key in matched):
        raise ValueError(f"LoRA 모듈 선택 오류: {name}")
    return {"target_module_count": len(matched), "examples": matched[:6],
            "linear_attention_modules": sum("linear_attn" in key for key in matched),
            "real_weights_loaded": False, "gpu_model_loaded": False}


def check(manifest_path, *, processors=False, modules=False):
    manifest = data.load_manifest(manifest_path)
    result = {"status": "passed", "counts": manifest["counts"],
              "manifest_sha256": data.digest(manifest_path), "models": {}, "training_executed": False}
    quality_path = Path(manifest_path).parent / "label_quality_flags.json"
    if quality_path.exists():
        quality = data.read_json(quality_path)
        result["label_quality_flag_count"] = len(quality.get("flags", []))
        result["label_content_accuracy_verified"] = False
        result["status_scope"] = "Technical file/split/processor/module checks, not label semantic accuracy."
    # Never decode or tokenize test answers during check.
    rows = data.selected_rows(manifest, "train") + data.selected_rows(manifest, "validation")
    for name in MODELS:
        info = local_model_info(name)
        if processors:
            processor = processor_for(name, DEFAULT_OPTIONS)
            lengths = [len(processor.tokenizer.encode(text, add_special_tokens=False))
                       for text in data.labels_for(rows).values()]
            info.update(processor=type(processor).__name__, max_answer_tokens=max(lengths),
                        max_pixels=DEFAULT_OPTIONS["max_pixels"])
            if max(lengths) + 16 > DEFAULT_OPTIONS["max_target_tokens"]:
                raise ValueError("정답 길이 설정을 늘려야 합니다. 정답을 잘라 학습하지 않습니다.")
        if modules:
            info.update(inspect_modules(name))
        result["models"][name] = info
    return result


def load_model(name, options, checkpoint=None, *, trainable=True):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    import transformers
    from peft import LoraConfig, PeftModel, TaskType, get_peft_model, prepare_model_for_kbit_training
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("이 설정은 CUDA·BF16 지원 GPU가 필요합니다. 현재 장비에 맞는 설정을 확인하세요.")
    torch.manual_seed(options["seed"])
    torch.cuda.manual_seed_all(options["seed"])
    quantization = transformers.BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
        llm_int8_skip_modules=MODELS[name]["skip_quantization"])
    log(f"{name}: 4비트 기본 모델 로딩 시작")
    base = getattr(transformers, MODELS[name]["class"]).from_pretrained(
        model_directory(name), local_files_only=True, quantization_config=quantization,
        dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa")
    targets = [key for key, _ in base.named_modules() if re.fullmatch(MODELS[name]["targets"], key)]
    if not targets:
        raise RuntimeError("학습 대상 모듈을 찾지 못했습니다.")
    # Apply the same preparation before both base and adapter comparisons.
    base = prepare_model_for_kbit_training(
        base, use_gradient_checkpointing=trainable,
        activation_checkpointing_kwargs={"use_reentrant": False})
    keep_frozen_modules_bf16(base)
    if checkpoint:
        model = PeftModel.from_pretrained(base, checkpoint, is_trainable=trainable,
                                          local_files_only=True)
    else:
        config = LoraConfig(
            r=options["lora_r"], lora_alpha=options["lora_alpha"],
            lora_dropout=options["lora_dropout"], bias="none", task_type=TaskType.CAUSAL_LM,
            target_modules=MODELS[name]["targets"])
        model = get_peft_model(base, config)
    trainable_names = [key for key, parameter in model.named_parameters() if parameter.requires_grad]
    if trainable and (not trainable_names or any("lora_" not in key or "visual" in key for key in trainable_names)):
        raise RuntimeError("언어 모델 LoRA 이외의 학습 파라미터가 있습니다.")
    if not trainable:
        model.requires_grad_(False)
    log(f"{name}: 로딩 완료, LoRA 대상 {len(targets)}개 / GPU={torch.cuda.get_device_name(0)}")
    return model, processor_for(name, options), quantization.to_dict()


def messages_for(image, prompt):
    # No target/reference field is ever included in inference messages.
    return [{"role": "user", "content": [
        {"type": "image", "image": image}, {"type": "text", "text": prompt}]}]


def batch_for(processor, row, prompt, name, options, *, reference=None, device="cuda:0", image_token_id=None):
    import torch
    from PIL import Image, ImageOps
    path = data.resolve_asset(row["image"])
    if data.digest(path) != row["image_sha256"]:
        raise ValueError("실행 중 입력 이미지가 변경됐습니다.")
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    try:
        messages = messages_for(image, prompt)
        kwargs = dict(tokenize=True, return_dict=True, return_tensors="pt", **template_options(name))
        prefix = processor.apply_chat_template(messages, add_generation_prompt=True, **kwargs)
        prefix_length = prefix["input_ids"].shape[1]
        if reference is None:
            batch = prefix
        else:
            messages.append({"role": "assistant", "content": [{"type": "text", "text": reference}]})
            batch = processor.apply_chat_template(messages, add_generation_prompt=False, **kwargs)
            if not torch.equal(batch["input_ids"][:, :prefix_length], prefix["input_ids"]):
                raise RuntimeError("프롬프트와 정답 경계가 일치하지 않습니다.")
            count = batch["input_ids"].shape[1] - prefix_length
            if count <= 0 or count > options["max_target_tokens"]:
                raise RuntimeError(f"정답 토큰 {count}개: 길이 설정을 확인하세요. 정답은 자르지 않습니다.")
        if batch["input_ids"].shape[1] > options["max_total_tokens"]:
            raise RuntimeError("전체 입력 길이가 설정을 초과했습니다. 내용을 자르지 않고 중단합니다.")
        tokens = int((batch["input_ids"] == image_token_id).sum()) if image_token_id is not None else None
        batch.pop("token_type_ids", None)
        return batch.to(device), prefix_length, tokens
    finally:
        image.close()


def edit_distance(a, b):
    previous = list(range(len(b)+1))
    for index, ca in enumerate(a, 1):
        current = [index]
        for column, cb in enumerate(b, 1):
            current.append(min(current[-1]+1, previous[column]+1, previous[column-1]+(ca != cb)))
        previous = current
    return previous[-1]


def text_metrics(reference, prediction):
    def normalize(value):
        return re.sub(r"\s+", "", unicodedata.normalize("NFC", value))
    a, b = normalize(reference), normalize(prediction)
    ka, kb = "".join(re.findall("[가-힣]", reference)), "".join(re.findall("[가-힣]", prediction))
    number_pattern = r"[-+−]?\d+(?:\.\d+)?"
    na, nb = re.findall(number_pattern, reference), re.findall(number_pattern, prediction)
    sign_pattern = r"\\frac|\\sqrt|[+−\-×÷=<>≤≥^]"
    sa, sb = re.findall(sign_pattern, reference), re.findall(sign_pattern, prediction)
    headings = ("[본문과 선택지]", "[표]", "[그림에 표시된 정보]", "[판독 불가]")
    return {"character_errors": edit_distance(a, b), "reference_characters": len(a),
            "cer": edit_distance(a, b)/max(1, len(a)),
            "korean_errors": edit_distance(ka, kb), "reference_korean_characters": len(ka),
            "number_sequence_edit_distance": edit_distance(na, nb),
            "sign_sequence_edit_distance": edit_distance(sa, sb),
            "section_counts": {heading: prediction.count(heading) for heading in headings},
            "math_semantics_verified": False, "diagram_facts_verified": False}


def evaluate(model, processor, rows, references, manifest, name, options, run, phase):
    import torch
    from transformers import StoppingCriteria, StoppingCriteriaList
    model.eval()
    model.gradient_checkpointing_disable()
    records = []
    for index, row in enumerate(rows, 1):
        sid = row["sample_id"]
        log(f"{phase} {index}/{len(rows)}: {sid} 인식 시작")
        batch, prefix, image_tokens = batch_for(
            processor, row, manifest["prompt"], name, options, image_token_id=model.config.image_token_id)
        started = perf_counter()

        class DeadlineProgress(StoppingCriteria):
            def __init__(self):
                self.last_log = started
                self.deadline_hit = False

            def __call__(self, input_ids, scores, **kwargs):
                current = perf_counter()
                if current - self.last_log >= 10:
                    log(f"  {sid}: 생성 {input_ids.shape[1]-prefix}토큰 / {current-started:.0f}초")
                    self.last_log = current
                self.deadline_hit = current - started >= options["generation_seconds"]
                return self.deadline_hit

        stopping = DeadlineProgress()
        torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats(); torch.cuda.synchronize()
        manager = model.disable_adapter() if phase.startswith("base") else contextlib.nullcontext()
        with manager, torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            output = model.generate(
                **batch, max_new_tokens=options["max_new_tokens"], do_sample=False, use_cache=True,
                stopping_criteria=StoppingCriteriaList([stopping]))
        torch.cuda.synchronize()
        generated = output[:, prefix:]
        text = processor.batch_decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
        eos = model.generation_config.eos_token_id
        eos = [eos] if isinstance(eos, int) else eos or []
        finished = bool(generated.shape[1] and generated[0, -1].item() in eos)
        record = {"sample_id": sid, "image": row["image"], "split": row["split"],
                  "text": text, "reference": references[sid], "finished": finished,
                  "deadline_hit": stopping.deadline_hit, "image_tokens": image_tokens,
                  "output_tokens": generated.shape[1], "seconds": perf_counter()-started,
                  "gpu_peak_allocated_gib": torch.cuda.max_memory_allocated()/2**30,
                  **text_metrics(references[sid], text)}
        records.append(record)
        write_result(run / (phase + ".json"), {"model": name, "samples": records})
        log(f"  완료: {record['seconds']:.1f}초 / {record['output_tokens']}토큰 / finished={finished}")
        del batch, output, generated
    return records


def comparison_report(run, name, before, after, manifest_hash):
    if [r["sample_id"] for r in before] != [r["sample_id"] for r in after]:
        raise ValueError("전후 비교 문제 순서가 다릅니다.")
    summary = {}
    for phase, rows in (("base", before), ("adapter", after)):
        summary[phase] = {
            "count": len(rows), "unfinished": sum(not r["finished"] for r in rows),
            "cer": sum(r["character_errors"] for r in rows)/max(1, sum(r["reference_characters"] for r in rows)),
            "korean_cer": sum(r["korean_errors"] for r in rows)/max(1, sum(r["reference_korean_characters"] for r in rows)),
            "generation_seconds": sum(r["seconds"] for r in rows)}
    report = {"model": name, "manifest_sha256": manifest_hash, "summary": summary,
              "metrics_limitations": "CER includes representation differences. Number/sign sequences are diagnostic only. Math correctness and diagram omissions/hallucinations require original-image review.",
              "samples": [{"base": a, "adapter": b} for a, b in zip(before, after)]}
    write_result(run / "comparison.json", report)
    escape = html.escape
    body = ['<!doctype html><html lang="ko"><meta charset="utf-8"><title>OCR 학습 전후 비교</title>',
            '<style>body{font-family:system-ui;max-width:1500px;margin:auto;padding:24px}table{width:100%;table-layout:fixed;border-collapse:collapse}td,th{border:1px solid #ccc;padding:12px;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%;max-height:650px}section{margin:30px 0}</style>',
            f'<h1>{escape(name)} OCR 학습 전후 비교</h1>',
            '<p>문자 지표만으로 수식·그림 조건의 정확성을 확정할 수 없습니다. 원본과 누락·오인식·근거 없는 추가를 비교하세요.</p>',
            '<pre>'+escape(json.dumps(summary, ensure_ascii=False, indent=2))+'</pre>']
    review_rows = []
    for a, b in zip(before, after):
        source = os.path.relpath(data.resolve_asset(a["image"]), run).replace(os.sep, "/")
        body += [f'<section><h2>{escape(a["sample_id"])}</h2><details><summary>원본 보기</summary>',
                 f'<img src="{escape(source, quote=True)}"></details>',
                 '<table><tr><th>검수 TXT</th><th>학습 전</th><th>학습 후</th></tr><tr>']
        body += ['<td><pre>'+escape(text)+'</pre></td>' for text in (a["reference"], a["text"], b["text"])]
        body += ['</tr></table></section>']
        review_rows.append({"sample_id": a["sample_id"], "base_body_errors": "", "adapter_body_errors": "",
                            "base_formula_errors": "", "adapter_formula_errors": "", "base_number_sign_errors": "",
                            "adapter_number_sign_errors": "", "base_diagram_missing": "", "adapter_diagram_missing": "",
                            "base_diagram_wrong_added": "", "adapter_diagram_wrong_added": "", "notes": ""})
    (run / "comparison.html").write_text("".join(body)+"</html>", encoding="utf-8")
    with (run / "review.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(review_rows[0]))
        writer.writeheader(); writer.writerows(review_rows)
    return summary
