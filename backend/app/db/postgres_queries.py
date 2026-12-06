"""웹 화면에 필요한 문제 제출 정보를 PostgreSQL에서 조회한다."""

import json

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.ocr.conditions import ConditionExtraction
from app.ocr.problem_package import with_latest_input


def _json_object(value):
    if isinstance(value, str):
        value = json.loads(value)

    return value if isinstance(value, dict) else {}


def get_postgres_submission(
    engine: Engine,
    *,
    submission_id: int,
    owner_id: str,
) -> dict:
    """소유자의 문제 정보, 최신 입력, OCR 부가 정보를 반환한다."""
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("학생 ID가 필요합니다.")

    parameters = {
        "submission_id": submission_id,
        "owner_id": owner_id,
    }

    with engine.connect() as connection:
        submission = connection.execute(
            text("""
                SELECT s.*, p.original_filename, p.mime_type
                FROM didgo_app.problem_submissions s
                LEFT JOIN didgo_app.uploaded_problems p
                    ON p.id = s.uploaded_problem_id
                WHERE s.id = :submission_id
                  AND s.owner_id = :owner_id
            """),
            parameters,
        ).mappings().first()

        if submission is None:
            raise LookupError("문제가 없거나 접근 권한이 없습니다.")

        result = dict(submission)

        latest_row = connection.execute(
            text("""
                SELECT *
                FROM didgo_app.problem_input_versions
                WHERE submission_id = :submission_id
                ORDER BY version_number DESC
                LIMIT 1
            """),
            {"submission_id": submission_id},
        ).mappings().first()

        latest = dict(latest_row) if latest_row is not None else None
        raw = {}
        type_match = None

        if latest and latest["source_ocr_result_id"] is not None:
            raw = _json_object(
                connection.execute(
                    text("""
                        SELECT raw_response_json
                        FROM didgo_app.problem_ocr_results
                        WHERE id = :ocr_result_id
                          AND uploaded_problem_id = :photo_id
                    """),
                    {
                        "ocr_result_id": latest["source_ocr_result_id"],
                        "photo_id": result["uploaded_problem_id"],
                    },
                ).scalar_one()
            )

        if latest and latest["confirmed_at"] is not None:
            saved_match = connection.execute(
                text("""
                    SELECT result_json
                    FROM didgo_app.problem_input_type_matches
                    WHERE input_version_id = :version_id
                    ORDER BY id DESC
                    LIMIT 1
                """),
                {"version_id": latest["id"]},
            ).scalar_one_or_none()

            if saved_match is not None:
                type_match = _json_object(saved_match)

    result["latest_input"] = latest
    result["type_match"] = type_match
    result["review_status"] = (
        "awaiting_input" if latest is None
        else "confirmed" if latest["confirmed_at"] is not None
        else "needs_review"
    )

    rotation = raw.get("rotation_ccw", 0)
    result["image_rotation_ccw"] = (
        rotation
        if type(rotation) is int and rotation in (0, 90, 180, 270)
        else 0
    )

    fields = {
        "image_orientation": "orientation",
        "selected_region": "selected_region",
        "layout_detection": "layout_detection",
        "ocr_review": "retry_summary",
        "region_assembly": "region_assembly",
        "figure_extraction": "figure_extraction",
        "trained_transcription": "trained_transcription",
        "hybrid_transcription": "hybrid_transcription",
    }

    for target, source in fields.items():
        value = raw.get(source)
        result[target] = value if isinstance(value, dict) else None

    result["problem_package"] = None

    if latest and isinstance(raw.get("problem_package"), dict):
        result["problem_package"] = with_latest_input(
            raw["problem_package"],
            latest,
            result["review_status"],
        )

    try:
        conditions = ConditionExtraction.model_validate(
            raw.get("condition_extraction", {})
        )
        result["condition_extraction"] = conditions.model_dump(mode="json")
    except (ValueError, TypeError):
        result["condition_extraction"] = {
            "schema_version": "conditions-v1",
            "status": "failed",
            "conditions": [],
        }

    return result