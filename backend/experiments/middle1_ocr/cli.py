"""User-controlled runner. --check-only never loads or executes OCR models."""

import argparse
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from . import core, models, package


PRIORITY = ("기본도형과작도_1", "정수와유리수_10", "좌표평면과그래프_1", "좌표평면과그래프_9")


def select_rows(rows, *, topic=None, limit=None, all_images=False):
    topics = {row["name"].rsplit("_", 1)[0] for row in rows}
    if topic is not None and topic not in topics:
        raise ValueError("없는 유형입니다. 선택 가능: "+", ".join(sorted(topics)))
    scoped = [row for row in rows if topic is None or row["name"].rsplit("_", 1)[0] == topic]
    priorities = {name: i for i, name in enumerate(PRIORITY)}
    ordered = sorted(scoped, key=lambda r: priorities.get(r["name"], len(priorities)))
    selected = ordered if all_images else ordered[:limit if limit is not None else 4]
    return scoped, selected


def preflight(rows, image_tokens, output_tokens):
    for python in core.PYTHONS.values():
        if not python.is_file():
            raise ValueError(f"Python 환경이 없습니다: {python}")
    definitions = {}
    for role, definition in core.MODELS.items():
        directory = definition["directory"]
        required = ["inference.json", "inference.yml", "inference.pdiparams"] if role in {"layout", "formula"} else ["config.json", "tokenizer_config.json"]
        for name in required:
            with (directory/name).open("rb") as source:
                source.read(1)
        if role in {"qwen", "omniedu"} and not list(directory.glob("*.safetensors")):
            raise ValueError(f"Hugging Face 모델 가중치가 없습니다: {directory}")
        definitions[role] = {k: str(v) if isinstance(v, Path) else v for k, v in definition.items()}
        definitions[role]["config_sha256"] = core.sha(directory/required[0])
    settings = {
        "pipeline": "middle1-problem-bundle-v1", "source": str(core.SOURCE), "grade": "중1",
        "models": definitions, "layout_threshold": .3, "crop_padding": 12,
        "processor_size": {"shortest_edge": 65536, "longest_edge": image_tokens*32*32},
        "generation": {"max_new_tokens": output_tokens, "max_time": 180, "do_sample": False, "use_cache": True},
        "quantization": {"type": "NF4", "double_quant": True, "compute_dtype": "bfloat16",
                         "skip_modules": ["visual", "lm_head", "in_proj_a", "in_proj_b"]},
        "prompts": {"text": core.TEXT_PROMPT, "table": core.TABLE_PROMPT, "figure": core.FIGURE_PROMPT},
        "code_sha256": {p.name: core.sha(p) for p in Path(__file__).parent.glob("*.py")},
        "pillow_version": version("Pillow"), "orientation": "EXIF_only",
    }
    return settings


def output_path(value):
    result = value.resolve()
    allowed = (core.ROOT/".venv/ocr-results").resolve()
    if result == allowed or not result.is_relative_to(allowed):
        raise ValueError("결과는 .venv/ocr-results 아래의 별도 폴더를 사용하세요.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=core.OUTPUT)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--limit", type=int)
    scope.add_argument("--all", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--layout-only", action="store_true")
    parser.add_argument("--topic", help="파일 이름의 유형 접두사로 선택. 예: 기본도형과작도")
    parser.add_argument("--image-tokens", type=int, default=2048)
    parser.add_argument("--output-tokens", type=int, default=1024)
    parser.add_argument("--export", type=Path, help="완료된 문제 폴더를 멀티모달 messages.json으로 변환 (전송 없음)")
    parser.add_argument("--max-images", type=int, default=128)
    parser.add_argument("--worker", choices=("layout", "formula", "qwen", "omniedu"), help=argparse.SUPPRESS)
    parser.add_argument("--job", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.export:
        if args.worker or args.layout_only or args.check_only or args.all or args.limit or args.topic:
            parser.error("--export는 OCR 실행 옵션과 함께 사용하지 마세요.")
        dest = args.export.resolve()
        messages = core.solver_messages(dest, max_images=args.max_images)
        core.write_json(dest/"solver_messages.json", {"messages": messages}, replace=True)
        print("풀이 모델 입력 메시지 저장:", dest/"solver_messages.json")
        print("모델·서버에 전송하지 않았습니다. 이미지 입력을 지원하는 모델용입니다.")
        return
    output = output_path(args.output_dir)
    if args.worker:
        job_path = args.job.resolve()
        if not job_path.is_relative_to(output):
            raise ValueError("작업 목록이 결과 폴더 밖에 있습니다.")
        job = core.read_json(job_path)
        settings, rows, signature = job["settings"], job["rows"], job["signature"]
        if core.fingerprint(settings) != signature:
            raise ValueError("작업 설정 지문이 맞지 않습니다.")
        for name, expected in settings["code_sha256"].items():
            if core.sha(Path(__file__).parent/name) != expected:
                raise ValueError("실행 도중 코드가 변경됐습니다. 새 결과 폴더에서 다시 실행하세요.")
        for row in rows:
            source = (core.ROOT/row["image"]).resolve()
            if row["grade"] != "중1" or source.parent != core.SOURCE.resolve() or core.sha(source) != row["image_sha256"]:
                raise ValueError("중1 이외의 사진 또는 변경된 입력입니다.")
        if args.worker == "layout":
            models.layout(output, rows, settings, signature)
        elif args.worker == "formula":
            models.formula(output, rows, settings, signature)
        else:
            models.vlm(args.worker, output, rows, settings, signature)
        return
    if args.limit is not None and args.limit < 1 or args.image_tokens < 64 or args.output_tokens < 1:
        parser.error("처리 수와 이미지·출력 토큰 설정을 확인하세요.")
    rows = core.scan_source()
    scoped, selected = select_rows(rows, topic=args.topic, limit=args.limit, all_images=args.all)
    settings = preflight(rows, args.image_tokens, args.output_tokens)
    signature = core.fingerprint(settings)
    settings_path = output/"settings.json"
    if settings_path.exists() and core.read_json(settings_path) != settings:
        raise ValueError("코드·모델·프롬프트 설정이 바뀌었습니다. --output-dir로 새 폴더를 지정하세요.")
    print(f"중1 원본 {len(rows)}장 / 유형 범위 {args.topic or '전체'} {len(scoped)}장 / 이번 선택 {len(selected)}장", flush=True)
    print("새 결과 폴더:", output, flush=True)
    if args.check_only:
        print("입력 파일·모델 경로 검사 완료. 영역 검출·OCR·학습·풀이 모델 호출은 실행하지 않았습니다.")
        return
    if not settings_path.exists():
        core.write_json(settings_path, settings)
    manifest_path = output/"source_manifest.json"
    manifest = {"grade": "중1", "images": rows}
    if manifest_path.exists() and core.read_json(manifest_path) != manifest:
        raise ValueError("원본 사진 목록이 변경됐습니다. 새 결과 폴더를 사용하세요.")
    if not manifest_path.exists():
        core.write_json(manifest_path, manifest)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    job_path = output/"logs"/(stamp+"_job.json")
    core.write_json(job_path, {"rows": selected, "settings": settings, "signature": signature})
    run_path = output/"logs"/(stamp+"_run.json")
    run = {"status": "running", "created_at": core.now(), "source_count": len(rows),
           "selected_count": len(selected), "layout_only": args.layout_only,
           "topic": args.topic, "scope_count": len(scoped),
           "training_executed": False, "solver_called": False, "stages": []}
    core.write_json(run_path, run)
    entry = Path(__file__).resolve().parents[1]/"run_middle1_ocr.py"
    stages = ("layout",) if args.layout_only else ("layout", "formula", "qwen", "omniedu")
    active_stage = None
    try:
        for stage in stages:
            active_stage = stage
            started = perf_counter()
            python = core.PYTHONS["cpu" if stage in {"layout", "formula"} else "gpu"]
            print("\n단계:", stage, flush=True)
            subprocess.run([str(python), "-B", "-X", "utf8", "-u", str(entry),
                "--output-dir", str(output), "--worker", stage, "--job", str(job_path)], cwd=core.ROOT, check=True)
            run["stages"].append({"stage": stage, "seconds": perf_counter()-started})
            core.write_json(run_path, run, replace=True)
        active_stage = "package"
        if not args.layout_only:
            package.assemble(output, selected, settings, signature)
        package.index(output, rows)
    except (Exception, KeyboardInterrupt) as error:
        run.update(status="interrupted" if isinstance(error, KeyboardInterrupt) else "failed",
                   error=str(error), stage=active_stage, finished_at=core.now())
        core.write_json(run_path, run, replace=True)
        raise
    run.update(status="completed", finished_at=core.now())
    core.write_json(run_path, run, replace=True)
    core.write_json(output/"status.json", run, replace=True)
    print("\n저장 완료:", output/"index.html", flush=True)
    print("원본과 영역 이미지가 연결된 문제 패키지입니다. 모델 판독은 검수 전 후보입니다.")


if __name__ == "__main__":
    main()
