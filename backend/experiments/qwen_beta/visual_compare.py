"""Local inference only. Never changes student DB rows, labels, or checkpoints."""

import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import html
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

from m1_shared_ocr import data, runtime, training


ROOT = data.ROOT
BETA_BACKEND = ROOT / ".venv/checkouts/didgo-beta/backend"
COMPARISONS = ROOT / ".venv/beta-qwen/visual-comparisons"


def beta_imports():
    if not BETA_BACKEND.is_dir():
        raise FileNotFoundError(f"beta backend가 없습니다: {BETA_BACKEND}")
    if str(BETA_BACKEND) not in sys.path:
        sys.path.insert(0, str(BETA_BACKEND))


def write_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")


def new_directory(parent, prefix):
    stamp = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S")
    path = parent / f"{prefix}_{stamp}_{uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def latest_checkpoint():
    for folder in sorted((ROOT / ".venv/finetune-runs").glob("m1_shared_omniedu_train_*"), reverse=True):
        result_path = folder / "result.json"
        if result_path.exists():
            result = data.read_json(result_path)
            if result.get("purpose") == "train" and result.get("status") == "completed":
                checkpoint = folder / Path(result["last_checkpoint"]).name
                if checkpoint.is_dir():
                    return checkpoint
    raise FileNotFoundError("완료된 OmniEdu 본 학습 체크포인트가 없습니다.")


def prepare_bundle(database, submission_id=None):
    beta_imports()
    from app.ocr.figures import FIGURE_PROMPT
    from app.ocr.images import Region, open_image, prepare
    from app.ocr.selection import crop_photo_region

    database = Path(database).resolve()
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
        sql = """SELECT s.id, o.id, o.model_name, o.pipeline_version, o.raw_response_json,
                        u.original_filename, u.image_content, u.image_sha256
                 FROM problem_ocr_results o
                 JOIN uploaded_problems u ON u.id=o.uploaded_problem_id
                 JOIN problem_submissions s ON s.uploaded_problem_id=u.id
                 WHERE o.status='completed' AND o.model_name LIKE 'qwen%'"""
        args = ()
        if submission_id is not None:
            sql += " AND s.id=?"
            args = (submission_id,)
        row = connection.execute(sql + " ORDER BY o.id DESC LIMIT 1", args).fetchone()
    if row is None:
        raise ValueError("완료된 Qwen OCR 결과가 없습니다.")
    sid, oid, model, pipeline, raw, filename, content, original_hash = row
    if hashlib.sha256(content).hexdigest() != original_hash:
        raise ValueError("저장된 원본 사진의 해시가 일치하지 않습니다.")
    result = json.loads(raw)
    detection = result.get("layout_detection") or {}
    layout = detection.get("layout") or {}
    nodes = sorted((node for node in layout.get("regions", []) if node["kind"] == "figure"),
                   key=lambda node: node.get("reading_order", 0))
    if detection.get("status") != "detected" or not nodes:
        raise ValueError("이 사진에는 검출된 도형·그래프 영역이 없습니다. 표 구조 비교는 별도 실험입니다.")
    if result.get("selected_region"):
        content = crop_photo_region(content, result["selected_region"])
    source = open_image(content)
    try:
        image = source.rotate(result.get("rotation_ccw", 0), expand=True)
    finally:
        source.close()
    try:
        if layout.get("image_size") != list(image.size):
            raise ValueError("저장된 도형 좌표와 입력 이미지 크기가 다릅니다.")
        output = BytesIO()
        image.save(output, "PNG")
        problem_bytes = output.getvalue()
        crops = []
        prepared_crops = []
        for index, node in enumerate(nodes[:4], start=1):
            crop, _ = prepare(image, Region("figure-" + node["id"], "figure", tuple(node["bbox"])))
            name = f"figure_{index:02d}.png"
            crops.append({"region_id": node["id"], "bbox": node["bbox"], "image": name,
                          "sha256": hashlib.sha256(crop).hexdigest()})
            prepared_crops.append((name, crop))
    finally:
        image.close()
    bundle = new_directory(COMPARISONS, "comparison")
    (bundle / "problem.png").write_bytes(problem_bytes)
    for name, crop in prepared_crops:
        (bundle / name).write_bytes(crop)
    metadata = {
        "schema_version": "beta-visual-comparison-v1", "purpose": "development_diagnostic",
        "created_at": data.now(), "submission_id": sid, "ocr_result_id": oid,
        "original_filename": filename, "original_image_sha256": original_hash,
        "problem_image": "problem.png", "problem_sha256": hashlib.sha256(problem_bytes).hexdigest(),
        "crops": crops, "qwen_model": model, "qwen_pipeline": pipeline,
        "qwen_result": result, "visual_prompt": FIGURE_PROMPT,
        "qwen_prompt_recorded": False,
        "comparison_note": "저장된 Qwen 웹 OCR과 동일한 좌표·자르기 코드의 OmniEdu 판독 비교. 학습 효과나 최종 시험 성능 측정이 아닙니다.",
    }
    write_json(bundle / "bundle.json", metadata)
    return bundle


def load_bundle(folder):
    folder = Path(folder).resolve()
    value = data.read_json(folder / "bundle.json")
    if value.get("schema_version") != "beta-visual-comparison-v1":
        raise ValueError("지원하지 않는 비교 묶음입니다.")
    assets = [(value["problem_image"], value["problem_sha256"])]
    assets.extend((crop["image"], crop["sha256"]) for crop in value["crops"])
    for filename, expected in assets:
        asset = (folder / filename).resolve()
        if not asset.is_relative_to(folder) or not asset.is_file() or data.digest(asset) != expected:
            raise ValueError(f"비교 이미지 경로 또는 해시가 다릅니다: {filename}")
    return folder, value


def require_qwen_stopped():
    try:
        with urlopen("http://127.0.0.1:8091/health", timeout=5) as response:
            if response.status == 200:
                raise RuntimeError("Qwen 서버가 실행 중입니다. 첫 번째 터미널에서 Ctrl+C로 종료한 뒤 다시 실행하세요.")
    except URLError as error:
        if not isinstance(error.reason, ConnectionRefusedError):
            raise RuntimeError("Qwen 서버 종료 여부를 확인하지 못했습니다. 8091 포트를 확인하세요.") from error


class HFVisualBackend:
    """Use the model-specific OmniEdu processor and disable its thinking template."""

    def __init__(self, model, processor, options, prompt, crops):
        self.model, self.processor, self.options = model, processor, options
        self.prompt = prompt
        self.hashes = iter(crop["sha256"] for crop in crops)
        self.calls = []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, content, prompt, max_tokens=512):
        import torch
        from PIL import Image
        from transformers import StoppingCriteria, StoppingCriteriaList

        expected = next(self.hashes)
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("준비한 도형과 실제 모델 입력 이미지가 다릅니다.")
        # Preserve the snapshotted prompt even if beta is edited after preparation.
        with Image.open(BytesIO(content)) as original:
            image = original.convert("RGB")
        try:
            batch = self.processor.apply_chat_template(
                runtime.messages_for(image, self.prompt), tokenize=True, add_generation_prompt=True,
                return_dict=True, return_tensors="pt", **runtime.template_options("omniedu"))
        finally:
            image.close()
        batch.pop("token_type_ids", None)
        prefix = batch["input_ids"].shape[1]
        if prefix > self.options["max_total_tokens"]:
            raise ValueError("도형 입력이 토큰 제한을 초과했습니다. 이미지는 임의로 축소하지 않습니다.")
        batch = batch.to("cuda:0")
        torch.cuda.synchronize()
        started = time.monotonic()

        class Deadline(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                return time.monotonic() - started >= 90

        print("OmniEdu 도형 판독 시작", flush=True)
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            output = self.model.generate(
                **batch, max_new_tokens=max_tokens, do_sample=False, use_cache=True,
                stopping_criteria=StoppingCriteriaList([Deadline()]))
        torch.cuda.synchronize()
        seconds = time.monotonic() - started
        generated = output[0, prefix:]
        text = self.processor.tokenizer.decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)
        eos = self.model.generation_config.eos_token_id
        eos = [eos] if isinstance(eos, int) else eos or []
        stopped = bool(generated.numel() and generated[-1].item() in eos)
        finish = "stop" if stopped else "timeout" if seconds >= 90 else "length"
        self.calls.append({"image_sha256": expected, "prompt_tokens": prefix,
                           "generation_tokens": generated.numel(), "seconds": seconds,
                           "finish_reason": finish, "raw_text": text})
        print(f"OmniEdu 도형 판독 종료: {seconds:.1f}초, {finish}", flush=True)
        yield {"type": "complete", "text": text, "finish_reason": finish, "seconds": seconds}


def render_report(path, bundle, result):
    def escaped(value):
        return html.escape(str(value))

    def reading(record):
        if not record:
            return "<p>저장된 판독 결과가 없습니다.</p>"
        sections = []
        for key, title in (("observations", "관찰 후보"), ("targets", "미지수 위치"), ("unreadable", "판독 불가")):
            sections.append(f"<h4>{title}</h4><ul>" + "".join(f"<li>{escaped(item)}</li>" for item in record.get(key, [])) + "</ul>")
        sections.append("<details><summary>원시 응답·실행 상태</summary><pre>" + escaped(json.dumps(record, ensure_ascii=False, indent=2)) + "</pre></details>")
        return "".join(sections)

    qwen_regions = (bundle["qwen_result"].get("figure_extraction") or {}).get("regions", [])
    omni_regions = result["figure_extraction"]["regions"]
    rows = []
    for crop in bundle["crops"]:
        matches = lambda records: next((record for record in records if record["region_id"] == crop["region_id"] and record["bbox"] == crop["bbox"]), None)
        rows.append(f'<section><h2>{escaped(crop["region_id"])}</h2><img src="../{crop["image"]}" alt="동일한 도형 입력"><div class="columns"><article><h3>저장된 Qwen</h3>{reading(matches(qwen_regions))}</article><article><h3>학습한 OmniEdu</h3>{reading(matches(omni_regions))}</article></div></section>')
    page = '''<!doctype html><html lang="ko"><meta charset="utf-8"><title>Qwen · OmniEdu 그림 판독 비교</title>
<style>body{font-family:system-ui,sans-serif;max-width:1200px;margin:32px auto;padding:0 20px;line-height:1.7}.columns{display:grid;grid-template-columns:1fr 1fr;gap:24px}section,article{border:1px solid #ddd;padding:16px;margin:16px 0;border-radius:12px}img{max-width:100%;max-height:450px}pre{white-space:pre-wrap;overflow-wrap:anywhere}aside{background:#fff4d6;padding:16px}@media(max-width:700px){.columns{grid-template-columns:1fr}}</style>
<h1>같은 그림의 Qwen · OmniEdu 판독 비교</h1><aside>모델 설명은 검수되지 않은 후보입니다. 원본의 수치·연결·미지수 위치와 비교하세요. 기존 Qwen 결과와 새 OmniEdu 결과의 기능 진단이며, 학습 전후 최종 평가가 아닙니다.</aside>'''
    page += "<h2>Qwen이 읽은 본문</h2><pre>" + escaped(bundle["qwen_result"]["text"]) + "</pre>"
    page += "".join(rows)
    page += "<h2>OmniEdu 검토 경고</h2><ul>" + "".join("<li>" + escaped(warning["message"]) + "</li>" for warning in result["warnings"]) + '</ul><p><a href="comparison.json">전체 실행 기록 JSON</a></p></html>'
    path.write_text(page, encoding="utf-8")


def run_omniedu(bundle_path, checkpoint=None, *, check_only=False):
    folder, bundle = load_bundle(bundle_path)
    checkpoint = Path(checkpoint).resolve() if checkpoint else latest_checkpoint()
    config = data.read_json(checkpoint.parent / "run_config.json")
    info, config = training.checkpoint_info(checkpoint, "omniedu", config["manifest_sha256"], require_training=True)
    if check_only:
        return {"status": "passed", "bundle": str(folder), "checkpoint": str(checkpoint),
                "crop_count": len(bundle["crops"]), "adapter_sha256": info["adapter_sha256"], "model_loaded": False}
    require_qwen_stopped()
    beta_imports()
    from app.ocr.figures import extract_figures
    from app.ocr.images import open_image
    import torch

    print("OmniEdu 기본 모델 + 학습 어댑터 로딩. 추가 학습은 하지 않습니다.", flush=True)
    model, processor, _ = runtime.load_model("omniedu", config["options"], checkpoint, trainable=False)
    model.eval()
    model.gradient_checkpointing_disable()
    torch.cuda.reset_peak_memory_stats()
    backend = HFVisualBackend(model, processor, config["options"], bundle["visual_prompt"], bundle["crops"])
    with open_image((folder / bundle["problem_image"]).read_bytes()) as image:
        report, conditions, warnings = extract_figures(
            image, bundle["qwen_result"]["layout_detection"], backend, bundle["qwen_result"]["text"])
    result = {"purpose": "development_diagnostic", "created_at": data.now(),
              "bundle_sha256": data.digest(folder / "bundle.json"),
              "model": runtime.MODELS["omniedu"], "checkpoint": str(checkpoint),
              "adapter_sha256": info["adapter_sha256"], "processor_max_pixels": config["options"]["max_pixels"],
              "figure_extraction": report, "conditions": conditions, "warnings": warnings,
              "generation_calls": backend.calls, "gpu_peak_allocated_gib": torch.cuda.max_memory_allocated()/1024**3,
              "human_accuracy_reviewed": False}
    destination = new_directory(folder, "omniedu")
    write_json(destination / "comparison.json", result)
    render_report(destination / "comparison.html", bundle, result)
    return {"status": report["status"], "comparison_json": str(destination / "comparison.json"),
            "comparison_html": str(destination / "comparison.html"), "model_loaded": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="기존 DB를 읽기 전용으로 열고 Qwen 결과와 도형을 복사")
    prepare.add_argument("--database", type=Path, default=ROOT / ".venv/beta-qwen/student.sqlite3")
    prepare.add_argument("--submission-id", type=int)
    omni = sub.add_parser("omniedu", help="Qwen 종료 후 OmniEdu 어댑터 추론만 실행")
    omni.add_argument("--bundle", type=Path, required=True)
    omni.add_argument("--checkpoint", type=Path)
    omni.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = {"bundle": str(prepare_bundle(args.database, args.submission_id)), "model_loaded": False}
        else:
            result = run_omniedu(args.bundle, args.checkpoint, check_only=args.check_only)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        return 0 if result.get("status") in {None, "passed", "completed"} else 2
    except Exception as error:
        print(f"비교 실행 실패: {error}", file=sys.stderr)
        return 1
