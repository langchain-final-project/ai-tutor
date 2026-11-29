"""Lazy model workers. Imported safely without loading Paddle, torch or a GPU."""

from collections import Counter
from importlib.metadata import version
from io import BytesIO
import json
import os
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw, ImageOps

from . import core


def folder(output, row):
    return output/"problems"/row["name"]


def png(path, image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    data = stream.getvalue()
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"기존 이미지가 다릅니다. 새 결과 폴더를 사용하세요: {path}")
    else:
        core.write(path, data)


def checked_plan(output, row, signature):
    dest = folder(output, row)
    plan = core.read_json(dest/"layout.json")
    if plan["problem_id"] != row["id"] or plan["source_sha256"] != row["image_sha256"] or plan["settings_fingerprint"] != signature:
        raise ValueError("영역 정보의 문제·원본·설정이 일치하지 않습니다.")
    for asset in plan["assets"]:
        core.asset_path(dest, asset)
    return plan


def cached(path, row, asset, signature):
    if not path.exists():
        return None
    data = core.read_json(path)
    if (data["problem_id"] != row["id"] or data["input_sha256"] != asset["sha256"]
            or data["settings_fingerprint"] != signature):
        raise ValueError(f"기존 판독의 입력 또는 설정이 다릅니다: {path}")
    return data


def activity(output, stage, row, region=None):
    core.write_json(output/"status.json", {"stage": stage, "problem": row["name"],
                    "region": region, "updated_at": core.now()}, replace=True)


def layout(output, rows, settings, signature):
    pending = [row for row in rows if not (folder(output, row)/"layout.json").exists()]
    for row in rows:
        if row not in pending:
            checked_plan(output, row, signature)
    print("영역 검출 미처리:", len(pending), flush=True)
    if not pending:
        return
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(core.ROOT/".venv/layout-model-cache")
    import numpy as np
    from paddleocr import LayoutDetection

    model = LayoutDetection(
        model_name=core.MODELS["layout"]["name"], model_dir=str(core.MODELS["layout"]["directory"]),
        device="cpu", enable_mkldnn=False, cpu_threads=2,
        threshold=settings["layout_threshold"], layout_merge_bboxes_mode="union",
    )
    for index, row in enumerate(pending, 1):
        activity(output, "layout", row)
        print(f"[영역 {index}/{len(pending)}] {row['name']}", flush=True)
        with Image.open(core.ROOT/row["image"]) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        started = perf_counter()
        raw = list(model.predict(input=np.asarray(image)[:, :, ::-1].copy(), batch_size=1))[0].json
        raw = json.loads(raw) if isinstance(raw, str) else raw
        nodes, warnings = core.plan_regions(raw, image.size, settings["crop_padding"])
        dest = folder(output, row)
        png(dest/"images/source.png", image)
        assets = [{"id": "source", "problem_id": row["id"], "kind": "source",
                   "path": "images/source.png", "mime_type": "image/png",
                   "bbox": [0, 0, *image.size], "crop_bbox": [0, 0, *image.size],
                   "sha256": core.sha(dest/"images/source.png")}]
        preview = image.copy()
        draw = ImageDraw.Draw(preview)
        for node in nodes:
            path = f"images/regions/{node['id']}_{node['kind']}.png"
            with image.crop(node["crop_bbox"]) as crop:
                png(dest/path, crop)
            assets.append({"id": node["asset_id"], "problem_id": row["id"], "kind": node["kind"],
                           "path": path, "mime_type": "image/png", "bbox": node["bbox"],
                           "crop_bbox": node["crop_bbox"], "sha256": core.sha(dest/path)})
            color = {"text": "blue", "formula": "red", "table": "green", "figure": "purple", "unknown": "orange"}[node["kind"]]
            draw.rectangle(node["bbox"], outline=color, width=3)
            draw.text(tuple(node["bbox"][:2]), node["id"]+" "+node["kind"], fill=color)
        png(dest/"images/layout_preview.png", preview)
        if not (dest/"raw/layout_model.json").exists():
            core.write_json(dest/"raw/layout_model.json", raw)
        core.write_json(dest/"layout.json", {
            "problem_id": row["id"], "source_sha256": row["image_sha256"],
            "settings_fingerprint": signature, "image_size": list(image.size),
            "coordinate_space": "exif_corrected_source_pixels", "regions": nodes,
            "assets": assets, "warnings": warnings, "seconds": perf_counter()-started,
            "versions": {n: version(n) for n in ("paddleocr", "paddlex", "paddlepaddle")},
        })
        image.close(); preview.close()
    model.close()


def tasks_for(output, rows, settings, signature, stage):
    tasks = []
    for row in rows:
        plan = checked_plan(output, row, signature)
        assets = {a["id"]: a for a in plan["assets"]}
        if stage == "qwen":
            tasks.append((row, assets["source"], "source", "text", core.TEXT_PROMPT))
        for node in plan["regions"]:
            route = node["route"]
            if (stage == "qwen" and route in {"qwen", "table"}) or route == stage:
                task = "table" if route == "table" else "text" if route == "qwen" else route
                prompt = core.TABLE_PROMPT if task == "table" else core.FIGURE_PROMPT if stage == "omniedu" else core.TEXT_PROMPT
                tasks.append((row, assets[node["asset_id"]], node["id"], task, prompt))
    pending = []
    for row, asset, region, task, prompt in tasks:
        path = folder(output, row)/"readings"/(region+"_"+stage+".json")
        if not cached(path, row, asset, signature):
            pending.append((row, asset, region, task, prompt, path))
    return pending


def formula(output, rows, settings, signature):
    pending = tasks_for(output, rows, settings, signature, "formula")
    print("FormulaNet 미처리 영역:", len(pending), flush=True)
    if not pending:
        return
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(core.ROOT/".venv/formula-model-cache")
    import numpy as np
    from paddleocr import FormulaRecognition

    model = FormulaRecognition(model_name=core.MODELS["formula"]["name"],
        model_dir=str(core.MODELS["formula"]["directory"]), device="cpu", enable_mkldnn=False, cpu_threads=2)
    for index, (row, asset, region, task, _, path) in enumerate(pending, 1):
        activity(output, "formula", row, region)
        print(f"[수식 {index}/{len(pending)}] {row['name']} / {region}", flush=True)
        with Image.open(core.asset_path(folder(output, row), asset)) as image:
            array = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
        started = perf_counter()
        raw = list(model.predict(input=array, batch_size=1))[0].json
        raw = json.loads(raw) if isinstance(raw, str) else raw
        text = raw.get("res", raw).get("rec_formula", "")
        core.write_json(path, {"problem_id": row["id"], "asset_id": asset["id"], "region_id": region,
            "input_sha256": asset["sha256"], "settings_fingerprint": signature,
            "model": core.MODELS["formula"]["name"], "task": task, "text": text,
            "finished": bool(text.strip()), "issues": [] if text.strip() else ["empty_output"],
            "raw": raw, "seconds": perf_counter()-started,
            "versions": {n: version(n) for n in ("paddleocr", "paddlex", "paddlepaddle")}})
    model.close()


def vlm(stage, output, rows, settings, signature):
    pending = tasks_for(output, rows, settings, signature, stage)
    print(stage, "미처리 영역:", len(pending), flush=True)
    if not pending:
        return
    import torch
    from transformers import (AutoProcessor, BitsAndBytesConfig,
        Qwen3VLForConditionalGeneration, Qwen3_5ForConditionalGeneration)

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("이 로컬 설정은 CUDA·BF16 연산을 지원하는 GPU가 필요합니다.")
    definition = core.MODELS[stage]
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16,
        llm_int8_skip_modules=["visual", "lm_head", "in_proj_a", "in_proj_b"])
    print(stage, "로딩 시작", flush=True)
    processor = AutoProcessor.from_pretrained(definition["directory"], local_files_only=True)
    processor.image_processor.size = settings["processor_size"]
    klass = Qwen3VLForConditionalGeneration if stage == "qwen" else Qwen3_5ForConditionalGeneration
    model = klass.from_pretrained(definition["directory"], local_files_only=True,
        quantization_config=quant, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa").eval()
    model.config.use_cache = True
    model.config.text_config.use_cache = True
    for index, (row, asset, region, task, prompt, target) in enumerate(pending, 1):
        activity(output, stage, row, region)
        print(f"[{stage} {index}/{len(pending)}] {row['name']} / {region} / {task}", flush=True)
        with Image.open(core.asset_path(folder(output, row), asset)) as original:
            image = original.convert("RGB")
        try:
            options = {"enable_thinking": False} if stage == "omniedu" else {}
            inputs = processor.apply_chat_template(
                [{"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": prompt}]}],
                tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt", **options)
        finally:
            image.close()
        inputs.pop("token_type_ids", None)
        inputs = inputs.to("cuda:0")
        prefix = inputs["input_ids"].shape[1]
        image_tokens = int((inputs["input_ids"] == model.config.image_token_id).sum().item())
        torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
        started = perf_counter()
        with torch.inference_mode():
            output_ids = model.generate(**inputs, **settings["generation"])
        torch.cuda.synchronize()
        seconds = perf_counter()-started
        generated = output_ids[:, prefix:]
        text = processor.batch_decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
        eos = model.generation_config.eos_token_id
        eos = [eos] if isinstance(eos, int) else eos
        ended = bool(generated.shape[1] and eos and generated[0, -1].item() in eos)
        issues = [] if ended else ["generation_incomplete"]
        if not text.strip():
            issues.append("empty_output")
        if any(len(line.strip()) >= 8 and count >= 3 for line, count in Counter(text.splitlines()).items()):
            issues.append("repeated_lines")
        record = {"problem_id": row["id"], "asset_id": asset["id"], "region_id": region,
            "input_sha256": asset["sha256"], "settings_fingerprint": signature,
            "model": definition["name"], "revision": definition["revision"], "task": task,
            "text": text, "finished": ended, "issues": issues, "seconds": seconds,
            "image_tokens": image_tokens, "output_tokens": generated.shape[1],
            "gpu_peak_allocated_gib": torch.cuda.max_memory_allocated()/2**30,
            "versions": {n: version(n) for n in ("torch", "transformers", "bitsandbytes")}}
        if task == "table":
            try:
                record["table"] = core.parse_table(text)
            except (ValueError, TypeError, KeyError) as error:
                record["issues"].append("invalid_table_structure")
                record["table_error"] = str(error)
        core.write_json(target, record)
        print(f"저장 완료 {seconds:.1f}초 / {generated.shape[1]}토큰 / 확인 항목 {issues}", flush=True)
        del inputs, output_ids, generated
        torch.cuda.empty_cache()
