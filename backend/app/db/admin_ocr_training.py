"""관리자의 본문·조건 검수본과 학습 대기 자료를 별도로 저장한다."""

import hashlib
import json

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.admin_ocr_sections import BODY_SCOPE, FULL_SCOPE, ReviewedSections

from app.db.ocr_training_reviews import (
    DEFAULT_MANIFEST,
    filename_alias,
    manifest_samples,
    reserved_shapes,
)
from app.tutor.unit_type_matcher import template


TARGET_SCOPE = BODY_SCOPE


class ReviewConflict(ValueError):
    """검수 중 원본 버전이 변경된 경우."""


class ReviewStorageUnavailable(RuntimeError):
    """The full-review migration has not been applied."""


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def add_training_sample(
    engine,
    *,
    submission_id,
    expected_version_number,
    reviewer_id,
    final_text=None,
    reviewed_sections=None,
    expected_review_sample_id=None,
    queue=True,
):
    if engine.dialect.name != "postgresql":
        raise ValueError("학습 자료 저장에는 Neon PostgreSQL이 필요합니다.")

    if (final_text is None) == (reviewed_sections is None):
        raise ValueError("본문 검수본 또는 전체 검수 항목 중 하나를 보내 주세요.")
    sections = ReviewedSections.model_validate(reviewed_sections) if reviewed_sections is not None else None
    scope = FULL_SCOPE if sections else BODY_SCOPE
    if sections:
        final_text = sections.transcription()
    if not queue and sections is None:
        raise ValueError("검수본 저장에는 전체 검수 항목이 필요합니다.")
    if not isinstance(final_text, str) or not final_text.strip():
        raise ValueError("최종 검수본을 입력해 주세요.")

    if len(final_text) > 24000:
        raise ValueError("최종 검수본은 24,000자 이내로 입력해 주세요.")

    # 기존 검증·시험용 문제와 같은 자료는 학습에서 제외한다.
    samples = manifest_samples(DEFAULT_MANIFEST) if queue or DEFAULT_MANIFEST.is_file() else []
    reserved = reserved_shapes(DEFAULT_MANIFEST) if queue else frozenset()
    body_text = sections.body if sections else final_text

    with engine.begin() as connection:
        connection.execute(text(
            "SELECT pg_advisory_xact_lock("
            "hashtext('didgo.student.write'))"
        ))

        role = connection.scalar(
            text("SELECT role FROM didgo_app.users WHERE id = :id"),
            {"id": reviewer_id},
        )
        if role != "admin":
            raise PermissionError("관리자 권한이 필요합니다.")

        if sections:
            try:
                connection.execute(text("SELECT reviewed_sections FROM didgo_app.ocr_training_samples LIMIT 0"))
            except SQLAlchemyError as error:
                raise ReviewStorageUnavailable(
                    "전체 검수본 저장 구조를 먼저 적용해 주세요. setup_admin_ocr_training.py --apply"
                ) from error

        parent = connection.scalar(
            text("""
                SELECT id
                FROM didgo_app.problem_submissions
                WHERE id = :id AND input_kind = 'photo'
                FOR UPDATE
            """),
            {"id": submission_id},
        )
        if parent is None:
            raise LookupError("사진 문제를 찾지 못했습니다.")

        source = connection.execute(
            text("""
                SELECT
                    v.id AS input_version_id,
                    v.version_number,
                    v.confirmed_at,
                    v.content_text,
                    v.source_ocr_result_id,
                    p.id AS uploaded_problem_id,
                    p.original_filename,
                    p.image_sha256,
                    o.status AS ocr_status,
                    o.raw_response_json
                FROM didgo_app.problem_submissions s
                JOIN didgo_app.uploaded_problems p
                    ON p.id = s.uploaded_problem_id
                JOIN didgo_app.problem_input_versions v
                    ON v.submission_id = s.id
                JOIN didgo_app.problem_ocr_results o
                    ON o.id = v.source_ocr_result_id
                    AND o.uploaded_problem_id = p.id
                WHERE s.id = :id
                ORDER BY v.version_number DESC
                LIMIT 1
            """),
            {"id": submission_id},
        ).mappings().first()

        if source is None:
            raise ValueError("사진과 연결된 OCR 결과가 필요합니다.")

        # OCR이 없는 최신 입력 버전도 놓치지 않고 확인한다.
        latest_version = connection.scalar(
            text("""
                SELECT MAX(version_number)
                FROM didgo_app.problem_input_versions
                WHERE submission_id = :id
            """),
            {"id": submission_id},
        )
        if (
            source["version_number"] != expected_version_number
            or latest_version != expected_version_number
        ):
            raise ReviewConflict(
                "문제 내용이 변경되었습니다. 최신 내용을 다시 검수해 주세요."
            )

        # A complete administrator review is authoritative even when the student
        # could not finish confirming the OCR text.
        if queue and sections is None and not source["confirmed_at"]:
            raise ValueError("학생의 문제 내용 확인 완료가 필요합니다.")

        if source["ocr_status"] != "completed":
            raise ValueError("완료된 OCR 결과가 필요합니다.")

        alias = filename_alias(source["original_filename"])
        matched = [
            sample
            for sample in samples
            if (
                sample.get("image_sha256") == source["image_sha256"]
                or filename_alias(sample["label"]) == alias
            )
        ]

        if queue and (
            any(sample["split"] != "train" for sample in matched)
            or template(source["content_text"]) in reserved
            or template(body_text) in reserved
        ):
            raise ValueError(
                "검증·시험·제외용 문제와 같은 자료는 학습에 추가할 수 없습니다."
            )

        known_groups = {sample["group_id"] for sample in matched}
        if queue and len(known_groups) > 1:
            raise ValueError("문제 그룹이 모호합니다. 원본 대응을 확인해 주세요.")
        if len(known_groups) > 1:
            known_groups = set()

        raw = json.loads(source["raw_response_json"] or "{}")
        if not isinstance(raw, dict):
            raise ValueError("OCR 실행 정보를 확인해 주세요.")

        region = raw.get("selected_region")
        rotation = raw.get("rotation_ccw", 0)
        if type(rotation) is not int or rotation not in (0, 90, 180, 270):
            raise ValueError("사진 방향 정보를 확인해 주세요.")

        # 전체 사진을 선택한 경우 동일 사진으로 묶는다.
        normalized_region = region
        if isinstance(region, dict) and region.get("image_size"):
            width, height = region["image_size"]
            if region.get("bbox") == [0, 0, width, height]:
                normalized_region = None

        image_context = digest(json.dumps({
            "image_sha256": source["image_sha256"],
            "selected_region": normalized_region,
            "rotation_ccw": rotation,
        }, sort_keys=True))

        latest = None
        if sections:
            latest = connection.execute(text("""
                SELECT id, final_text_sha256, image_context_sha256
                FROM didgo_app.ocr_training_samples
                WHERE source_input_version_id = :version AND target_scope = :scope
                ORDER BY reviewed_at DESC, id DESC LIMIT 1
            """), {"version": source["input_version_id"], "scope": scope}).mappings().first()
            current_id = str(latest["id"]) if latest else None
            same_content = latest and latest["final_text_sha256"] == digest(final_text) and latest["image_context_sha256"] == image_context
            if current_id != expected_review_sample_id and not same_content:
                raise ReviewConflict("관리자 검수본이 변경되었습니다. 최신 검수본을 다시 확인해 주세요.")

        existing_group = connection.scalar(
            text("""
                SELECT problem_group_key
                FROM didgo_app.ocr_training_samples
                WHERE image_context_sha256 = :context
                ORDER BY id
                LIMIT 1
            """),
            {"context": image_context},
        )
        known_group = next(iter(known_groups), None)
        if known_group and existing_group and known_group != existing_group:
            raise ValueError("기존 학습 자료의 문제 그룹과 일치하지 않습니다.")

        group_key = (
            known_group
            or existing_group
            or "body:" + digest(template(body_text))
        )

        parameters = {
            "submission_id": submission_id,
            "input_version_id": source["input_version_id"],
            "ocr_result_id": source["source_ocr_result_id"],
            "uploaded_problem_id": source["uploaded_problem_id"],
            "reviewer_id": reviewer_id,
            "scope": scope,
            "group_key": group_key,
            "final_text": final_text,
            "final_hash": digest(final_text),
            "context": image_context,
            "region": json.dumps(region) if region is not None else None,
            "rotation": rotation,
            "status": "queued" if queue else "draft",
            "sections": json.dumps(sections.model_dump(), ensure_ascii=False) if sections else None,
        }

        section_column = ", reviewed_sections" if sections else ""
        section_value = ", CAST(:sections AS JSONB)" if sections else ""
        saved = connection.execute(
            text(f"""
                INSERT INTO didgo_app.ocr_training_samples (
                    submission_id,
                    source_input_version_id,
                    source_ocr_result_id,
                    uploaded_problem_id,
                    reviewer_id,
                    target_scope,
                    problem_group_key,
                    final_text,
                    final_text_sha256,
                    image_context_sha256,
                    selected_region,
                    rotation_ccw, status{section_column}
                )
                VALUES (
                    :submission_id,
                    :input_version_id,
                    :ocr_result_id,
                    :uploaded_problem_id,
                    :reviewer_id,
                    :scope,
                    :group_key,
                    :final_text,
                    :final_hash,
                    :context,
                    CAST(:region AS JSONB),
                    :rotation, :status{section_value}
                )
                ON CONFLICT (
                    source_input_version_id,
                    target_scope,
                    final_text_sha256,
                    image_context_sha256
                ) DO NOTHING
                RETURNING id, status, used_in_training_at
            """),
            parameters,
        ).mappings().first()

        created = saved is not None

        if saved is None:
            saved = connection.execute(
                text("""
                    SELECT id, status, used_in_training_at
                    FROM didgo_app.ocr_training_samples
                    WHERE source_input_version_id = :input_version_id
                      AND target_scope = :scope
                      AND final_text_sha256 = :final_hash
                      AND image_context_sha256 = :context
                """),
                parameters,
            ).mappings().one()

        if sections:
            # A newer reviewed text supersedes older pending labels, preserving their contents.
            connection.execute(text("""
                UPDATE didgo_app.ocr_training_samples SET status = 'withdrawn'
                WHERE source_input_version_id = :version AND target_scope = :scope
                  AND id <> :id AND status IN ('draft', 'queued')
            """), {"version": source["input_version_id"], "scope": scope, "id": saved["id"]})
            desired = "trained" if saved["used_in_training_at"] is not None else (
                "queued" if queue or saved["status"] == "queued" else "draft")
            if saved["status"] != desired or (latest and latest["id"] != saved["id"]):
                connection.execute(text("""
                    UPDATE didgo_app.ocr_training_samples
                    SET status = :status, reviewer_id = :reviewer, reviewed_at = clock_timestamp()
                    WHERE id = :id
                """), {"status": desired, "reviewer": reviewer_id, "id": saved["id"]})
                saved = {**saved, "status": desired}

        result = {
            "sample_id": str(saved["id"]),
            "status": saved["status"],
            "created": created,
            "target_scope": scope,
            "training_started": False,
        }

    return result


def save_reviewed_sections(engine, **values):
    return add_training_sample(engine, queue=True, **values)
