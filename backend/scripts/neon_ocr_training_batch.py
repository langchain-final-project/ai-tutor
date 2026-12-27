# 검수가 끝난 Neon 표본을 선점하고 해당 R2 이미지를 학습용으로 고정

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from dotenv import load_dotenv
from PIL import Image
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend/experiments"))

from app.db.student_store import build_student_engine, configured_student_database, is_postgres
from app.ocr.images import open_image
from app.ocr.selection import crop_photo_region
from app.ocr.trained import HEADINGS
from app.student_photo_r2 import read_photo_bytes
from app.tutor.unit_type_matcher import template
from m1_shared_ocr import data

RUN_ROOT = ROOT / ".venv/ocr-auto-training/neon-runs"
MANIFEST = ROOT / "data/finetune/experiments/m1_shared_v2/manifest.json"
COUNT = 20


def engine_for_training():
    load_dotenv(ROOT / ".env")
    database = configured_student_database("")
    if not is_postgres(database):
        return None
    return build_student_engine(database)


def eligible_rows(connection, excluded_ids=()):
    rows = connection.execute(text("""
        SELECT s.id, s.submission_id, s.problem_group_key, s.image_context_sha256,
               s.final_text, s.final_text_sha256, s.reviewed_sections, s.selected_region,
               s.rotation_ccw, p.image_sha256, p.image_content, p.r2_bucket,
               p.r2_key, p.r2_byte_count
        FROM didgo_app.ocr_training_samples s
        JOIN didgo_app.problem_input_versions v ON v.id = s.source_input_version_id
        JOIN didgo_app.uploaded_problems p ON p.id = s.uploaded_problem_id
        WHERE s.status = 'queued' AND s.used_in_training_at IS NULL
          AND s.target_scope = 'hybrid_full_transcription'
          AND v.version_number = (SELECT MAX(v2.version_number)
                                  FROM didgo_app.problem_input_versions v2
                                  WHERE v2.submission_id = s.submission_id)
          AND s.id = (SELECT MAX(s2.id) FROM didgo_app.ocr_training_samples s2
                      WHERE s2.submission_id = s.submission_id
                        AND s2.target_scope = 'hybrid_full_transcription'
                        AND s2.status IN ('queued', 'trained', 'withdrawn'))
        ORDER BY s.id
    """)).mappings().all()
    selected, groups, photos, shapes = [], set(), set(), set()
    for item in rows:
        if item["id"] in excluded_ids:
            continue
        group, photo = item["problem_group_key"], item["image_sha256"]
        shape = template(item["reviewed_sections"]["body"])
        if group in groups or photo in photos or shape in shapes:
            continue
        selected.append(dict(item))
        groups.add(group); photos.add(photo); shapes.add(shape)
        if len(selected) == COUNT:
            break
    return selected


def snapshot_for(rows, run):
    manifest = data.read_json(MANIFEST)
    manifest_hash = data.digest(MANIFEST)
    if manifest["prompt"] != data.PROMPT:
        raise ValueError("공통 학습 지시문이 변경됐습니다.")
    validation = [r for r in manifest["samples"] if r["split"] == "validation"]
    if len(validation) < 12 or len({r["group_id"] for r in validation}) < 6:
        raise ValueError("고정 검증 자료가 부족합니다.")
    reserved = {r["group_id"] for r in manifest["samples"] if r["split"] != "train"}
    if any(r["problem_group_key"] in reserved for r in rows):
        raise ValueError("학습 대기 문제와 검증·시험 그룹이 겹칩니다.")
    run.mkdir(parents=True, exist_ok=False)
    (run / "images").mkdir(); (run / "labels").mkdir()
    output, checks = [], []

    def add(sid, image_bytes, label_text, split, unit, group):
        image_path, label_path = run / "images" / f"{sid}.png", run / "labels" / f"{sid}.txt"
        image_path.write_bytes(image_bytes)
        label_path.write_text(label_text, encoding="utf-8")
        output.append({"sample_id": sid, "image": data.relative(image_path),
            "image_sha256": data.digest(image_path), "label": data.relative(label_path),
            "label_sha256": data.digest(label_path), "split": split, "unit": unit,
            "group_id": group, "correction_only": False})

    for item in rows:
        photo = read_photo_bytes(item)
        if hashlib.sha256(photo).hexdigest() != item["image_sha256"]:
            raise ValueError("R2 원본 사진 해시가 다릅니다.")
        region = item["selected_region"]
        if isinstance(region, str):
            region = json.loads(region)
        if region:
            photo = crop_photo_region(photo, region)
        rotation = item["rotation_ccw"]
        if rotation not in (0, 90, 180, 270):
            raise ValueError("사진 회전 정보가 올바르지 않습니다.")
        with open_image(photo) as image:
            corrected = image.rotate(rotation, expand=True)
            with corrected, io.BytesIO() as buffer:
                corrected.convert("RGB").save(buffer, format="PNG")
                png = buffer.getvalue()
        if hashlib.sha256(item["final_text"].encode()).hexdigest() != item["final_text_sha256"]:
            raise ValueError("관리자 검수본 해시가 다릅니다.")
        add(f"admin-{item['id']}", png, item["final_text"], "train", "admin", item["problem_group_key"])

    selected_groups = {item["problem_group_key"] for item in rows}
    selected_photos = {item["image_sha256"] for item in rows}
    selected_shapes = {template(item["reviewed_sections"]["body"]) for item in rows}
    for item in manifest["samples"]:
        if item["split"] not in ("train", "validation") or item["group_id"] in selected_groups:
            continue
        image = data.resolve_asset(item["image"])
        label = data.resolve_asset(item["label"])
        reference = label.read_text(encoding="utf-8-sig").strip()
        body = reference.split(HEADINGS[1], 1)[0].replace(HEADINGS[0], "", 1).strip()
        overlaps = item["image_sha256"] in selected_photos or template(body) in selected_shapes
        if overlaps and item["split"] == "validation":
            raise ValueError("Reviewed training problem overlaps fixed validation")
        if overlaps:
            continue
        for path, expected in ((image, item["image_sha256"]), (label, item["label_sha256"])):
            if data.digest(path) != expected:
                raise ValueError("기존 검수 자료가 변경됐습니다.")
            checks.append({"path": data.relative(path), "sha256": expected})
        add(("validation-" if item["split"] == "validation" else "replay-") + item["sample_id"],
            image.read_bytes(), reference,
            item["split"], item["unit"], item["group_id"])
    train_groups = {r["group_id"] for r in output if r["split"] == "train"}
    if train_groups & {r["group_id"] for r in output if r["split"] == "validation"}:
        raise ValueError("학습·검증 그룹이 겹칩니다.")
    document = {"schema_version": "ocr-auto-snapshot-v1", "prompt": data.PROMPT,
        "shared_manifest_sha256": manifest_hash, "rows": output, "source_checks": checks,
        "review_ids": [item["id"] for item in rows], "new_problem_groups": COUNT,
        "full_review": True, "test_answers_loaded": False}
    data.write_new_json(run / "snapshot.json", document)
    return document


def claim(engine):
    with engine.begin() as connection:
        if connection.scalar(text("SELECT to_regclass('didgo_app.ocr_auto_training_runs')")) is None:
            return {"status": "migration_required", "migration": "admin-ocr-auto-training-v3"}
        # 여러 작업자가 같은 검수 자료로 동시에 학습을 시작하지 않도록 트랜잭션 잠금
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('didgo.ocr.auto-training'))"))
        connection.execute(text("""
            UPDATE didgo_app.ocr_auto_training_runs
            SET status='failed',error_message='worker_process_stopped',finished_at=now()
            WHERE status IN ('preparing','running')
              AND created_at < now() - interval '12 hours'
        """))
        active = connection.scalar(text("SELECT 1 FROM didgo_app.ocr_auto_training_runs WHERE status IN ('preparing','running') LIMIT 1"))
        if active:
            return {"status": "busy"}
        previous = connection.execute(text("""
            SELECT sample_ids FROM didgo_app.ocr_auto_training_runs
            WHERE status = 'completed'
        """)).scalars().all()
        exhausted = connection.execute(text("""
            SELECT sample_ids FROM didgo_app.ocr_auto_training_runs
            WHERE status = 'failed' AND attempt_number = 3
        """)).scalars().all()
        # 이미 완료했거나 세 번 실패한 자료는 자동 재시도 대상에서 제외
        attempted_ids = {sample_id for batch in previous + exhausted for sample_id in batch}
        rows = eligible_rows(connection, attempted_ids)
        if len(rows) < COUNT:
            return {"status": "collecting", "count": len(rows), "threshold": COUNT,
                    "failed_batches_needing_review": len(exhausted)}
        base = hashlib.sha256(json.dumps([(r["id"], r["final_text_sha256"]) for r in rows]).encode()).hexdigest()
        previous_attempts = connection.execute(text("""
            SELECT id,status,attempt_number,finished_at
            FROM didgo_app.ocr_auto_training_runs
            WHERE batch_base_sha256=:base ORDER BY attempt_number DESC
        """), {"base": base}).mappings().all()
        if previous_attempts:
            latest = previous_attempts[0]
            if latest["status"] == "completed":
                return {"status": "already_completed", "run_id": latest["id"]}
            if latest["attempt_number"] >= 3:
                return {"status": "needs_admin_attention", "run_id": latest["id"]}
            if latest["finished_at"] is None or connection.scalar(text("""
                SELECT now() < :finished + interval '1 hour'
            """), {"finished": latest["finished_at"]}):
                return {"status": "retry_wait", "run_id": latest["id"]}
        attempt = len(previous_attempts) + 1
        fingerprint = hashlib.sha256(f"{base}:{attempt}".encode()).hexdigest()
        run_id = uuid4().hex
        connection.execute(text("""INSERT INTO didgo_app.ocr_auto_training_runs
            (id,batch_sha256,batch_base_sha256,attempt_number,sample_ids,status)
            VALUES (:id,:hash,:base,:attempt,CAST(:ids AS JSONB),'preparing')"""),
            {"id": run_id, "hash": fingerprint, "base": base, "attempt": attempt,
             "ids": json.dumps([r["id"] for r in rows])})
    run = RUN_ROOT / run_id
    try:
        # 사진과 검수본 사본이 모두 준비된 뒤에만 실행 중 상태로 전환
        snapshot_for(rows, run)
        with engine.begin() as connection:
            connection.execute(text("UPDATE didgo_app.ocr_auto_training_runs SET status='running' WHERE id=:id"), {"id": run_id})
        return {"status": "ready", "run_id": run_id, "snapshot": str(run / "snapshot.json")}
    except Exception as error:
        with engine.begin() as connection:
            connection.execute(text("""UPDATE didgo_app.ocr_auto_training_runs
                SET status='failed',error_message=:error,finished_at=now() WHERE id=:id"""),
                {"id": run_id, "error": type(error).__name__})
        raise


def finish(engine, result_path):
    result = json.loads(result_path.read_text(encoding="utf-8"))
    run_id, outcomes = result["run_id"], result["models"]
    completed = all(outcomes.get(name, {}).get("status") in ("promoted", "rejected") for name in ("qwen", "omniedu"))
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('didgo.ocr.auto-training'))"))
        row = connection.execute(text("SELECT status,sample_ids FROM didgo_app.ocr_auto_training_runs WHERE id=:id FOR UPDATE"), {"id": run_id}).mappings().one()
        if row["status"] != "running":
            raise ValueError("학습 실행 상태가 변경됐습니다.")
        connection.execute(text("""UPDATE didgo_app.ocr_auto_training_runs
            SET status=:status,qwen_result=CAST(:qwen AS JSONB),omniedu_result=CAST(:omni AS JSONB),
                error_message=:error,finished_at=now() WHERE id=:id"""), {
            "id": run_id, "status": "completed" if completed else "failed",
            "qwen": json.dumps(outcomes.get("qwen", {})), "omni": json.dumps(outcomes.get("omniedu", {})),
            "error": None if completed else "모델별 학습·평가 결과를 확인해 주세요."})
        if completed:
            connection.execute(text("""UPDATE didgo_app.ocr_training_samples SET status='trained',used_in_training_at=now()
                WHERE id = ANY(:ids) AND status='queued'"""), {"ids": row["sample_ids"]})
    return {"status": "completed" if completed else "failed", "run_id": run_id}


def verify(engine, run_id):
    with engine.begin() as connection:
        row = connection.execute(text("""
            SELECT status,sample_ids FROM didgo_app.ocr_auto_training_runs
            WHERE id=:id
        """), {"id": run_id}).mappings().one()
        if row["status"] != "running":
            raise ValueError("Training run is no longer active")
        current = {item["id"] for item in eligible_rows(connection)}
        # 학습 도중 검수 자료가 바뀌면 이전 자료를 사용한 결과의 적용 차단
        if not set(row["sample_ids"]).issubset(current):
            raise ValueError("Administrator review changed during training")
    return {"status": "current", "run_id": run_id}


def fail(engine, run_id, error_type):
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('didgo.ocr.auto-training'))"))
        connection.execute(text("""
            UPDATE didgo_app.ocr_auto_training_runs
            SET status='failed',error_message=:error,finished_at=now()
            WHERE id=:id AND status IN ('preparing','running')
        """), {"id": run_id, "error": error_type[:200]})
    return {"status": "failed", "run_id": run_id}


def main():
    parser = argparse.ArgumentParser(description="로컬 GPU 학습에 사용할 OCR 검수 데이터와 이미지 준비")
    parser.add_argument("action", choices=("claim", "finish", "verify", "fail"))
    parser.add_argument("--result", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--error-type", default="worker_failed")
    args = parser.parse_args()
    engine = engine_for_training()
    if engine is None:
        print(json.dumps({"status": "neon_not_configured"})); return
    try:
        if args.action == "claim":
            result = claim(engine)
        elif args.action == "finish":
            result = finish(engine, args.result)
        elif args.action == "verify":
            result = verify(engine, args.run_id)
        else:
            result = fail(engine, args.run_id, args.error_type)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
