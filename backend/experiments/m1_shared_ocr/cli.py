"""Explicit separation of data preparation, CPU checks, and GPU execution."""

import argparse
import json
from pathlib import Path

from . import data, runtime, training


def main(argv=None):
    parser = argparse.ArgumentParser(description="중1 공통 정답 기반 Qwen/OmniEdu OCR QLoRA")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="컬러 이미지와 공통 분할 생성. 모델 실행 없음")
    prepare.add_argument("--pdf", type=Path, required=True)
    prepare.add_argument("--plan", type=Path, default=data.DEFAULT_DIRECTORY / "split_plan.csv")
    prepare.add_argument("--output", type=Path, default=data.DEFAULT_DIRECTORY)
    check = commands.add_parser("check", help="파일·해시·분할 검사. GPU 모델 실행 없음")
    check.add_argument("--processors", action="store_true", help="CPU에서 정답 토큰 길이도 검사")
    check.add_argument("--modules", action="store_true", help="실제 가중치 없이 meta 모델 모듈 검사")
    for kind in ("smoke", "train"):
        command = commands.add_parser(kind, help="GPU에서 3단계 시범 학습" if kind == "smoke" else "GPU 본 학습 및 검증 전후 비교")
        command.add_argument("--model", choices=runtime.MODELS, required=True)
        command.add_argument("--max-pixels", type=int)
        command.add_argument("--learning-rate", type=float)
        if kind == "train":
            command.add_argument("--epochs", type=int)
            command.add_argument("--resume", type=Path)
    compare = commands.add_parser("compare", help="검증용 12문제의 학습 전후 OCR 비교")
    compare.add_argument("--model", choices=runtime.MODELS, required=True)
    compare.add_argument("--checkpoint", type=Path, required=True)
    lock = commands.add_parser("lock-final", help="두 모델 체크포인트를 시험 평가 전에 고정")
    lock.add_argument("--qwen-checkpoint", type=Path, required=True)
    lock.add_argument("--omniedu-checkpoint", type=Path, required=True)
    lock.add_argument("--output", type=Path, default=data.DEFAULT_DIRECTORY / "final_selection.json")
    final = commands.add_parser("final", help="고정된 모델만 05 최종 시험 평가. 설정 조정용 아님")
    final.add_argument("--model", choices=runtime.MODELS, required=True)
    final.add_argument("--selection", type=Path, default=data.DEFAULT_DIRECTORY / "final_selection.json")
    for name, subparser in commands.choices.items():
        if name != "prepare":
            subparser.add_argument("--manifest", type=Path, default=data.DEFAULT_DIRECTORY / "manifest.json")
    args = parser.parse_args(argv)
    if args.command == "prepare":
        result = data.prepare(args.plan, args.output, args.pdf)
        runtime.log(json.dumps({"status": "prepared", "counts": result["counts"],
                               "manifest": str(args.output / "manifest.json"), "training_executed": False}, ensure_ascii=False, indent=2))
    elif args.command == "check":
        runtime.log(json.dumps(runtime.check(args.manifest, processors=args.processors, modules=args.modules), ensure_ascii=False, indent=2))
    elif args.command in ("smoke", "train"):
        overrides = {key: getattr(args, key) for key in ("epochs", "learning_rate", "max_pixels")
                     if getattr(args, key, None) is not None}
        training.train(args.manifest, args.model, smoke=args.command == "smoke",
                       resume=getattr(args, "resume", None), overrides=overrides)
    elif args.command == "compare":
        training.compare(args.manifest, args.model, args.checkpoint)
    elif args.command == "lock-final":
        result = training.lock_final(args.manifest, {"qwen": args.qwen_checkpoint,
                                                    "omniedu": args.omniedu_checkpoint}, args.output)
        runtime.log(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "final":
        training.compare(args.manifest, args.model, None, final_selection=args.selection)


if __name__ == "__main__":
    main()
