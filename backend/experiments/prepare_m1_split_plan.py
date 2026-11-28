"""Prepare a shared OCR data inventory without loading or training models."""

import argparse
import csv
import hashlib
import re
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "data/finetune/labels/중1"
OUTPUT = ROOT / "data/finetune/experiments/m1_shared_v1/split_plan.csv"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(
        description="중1 공통 데이터 목록 검사 및 분할 계획 CSV 생성"
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="검사를 통과하면 새 CSV를 생성합니다. 기존 CSV는 덮어쓰지 않습니다.",
    )
    args = parser.parse_args()

    rows = []

    for label in sorted(LABELS.glob("*.txt")):
        match = re.fullmatch(r"(0[1-6])(.+)_(\d+)\.txt", label.name)
        if match is None:
            raise ValueError(f"파일명 확인 필요: {label.name}")

        unit, topic, number = match.groups()
        number = int(number)

        # 준비된 컬러 PNG가 있으면 우선 연결합니다.
        # 경로가 대응한다는 이유만으로 이미지 검수를 완료 처리하지 않습니다.
        color = ROOT / "data/finetune/images/중1" / f"{label.stem}.png"
        original = ROOT / "파인튜닝 작업/중1" / f"{topic}_{number}.jpg"
        image = color if color.is_file() else original

        if not image.is_file():
            raise FileNotFoundError(f"이미지 없음: {image}")

        split = (
            "test" if unit == "05"
            else "excluded" if unit == "06"
            else "unassigned"
        )

        rows.append({
            "sample_id": f"m1_u{unit}_q{number:02d}",
            "unit": unit,
            "image": image.relative_to(ROOT).as_posix(),
            "label": label.relative_to(ROOT).as_posix(),
            "image_sha256": sha256(image),
            "label_sha256": sha256(label),
            # 그룹 검수 전 임시 ID입니다. 숫자 변형 문제는 함께 묶어야 합니다.
            "group_id": f"m1_u{unit}_q{number:02d}",
            "group_review_status": "pending",
            "image_pair_review_status": "pending",
            "split": split,
        })

    expected = {
        "01": 10,
        "02": 15,
        "03": 20,
        "04": 15,
        "05": 20,
        "06": 10,
    }
    counts = dict(Counter(row["unit"] for row in rows))

    if counts != expected:
        raise ValueError(f"예상 수량과 다릅니다: {counts}")

    print("단원별 수량:", counts)
    print("용도별 수량:", dict(Counter(row["split"] for row in rows)))

    if not args.write:
        print("읽기 전용 검사 완료. 파일을 생성하지 않았습니다.")
        return

    if OUTPUT.exists():
        raise FileExistsError(f"기존 파일을 보존합니다: {OUTPUT}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print("목록 저장:", OUTPUT)
    print("그룹·이미지 대응 확인 전이므로 아직 학습용으로 사용하지 마세요.")


if __name__ == "__main__":
    main()
