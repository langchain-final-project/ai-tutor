"""확인 완료한 입력 버전의 유형분류 결과를 PostgreSQL에 저장한다."""

import hashlib
import json
import logging
from pathlib import Path

from sqlalchemy import text

from app.db.postgres_inputs import _lock_submission, _latest_input
from app.db.postgres_queries import get_postgres_submission
from app.tutor.unit_type_matcher import (
    AUTOMATIC_POLICY_VERSION,
    DEFAULT_BANK,
    SEARCH_SCOPE,
    VERSION as TYPE_MATCH_VERSION,
    classify_for_tutoring,
    get_unit_matcher,
)

logger = logging.getLogger(__name__)


class InputVersionConflict(ValueError):
    """보고 있던 입력 버전과 현재 상태가 달라졌다."""


def _confirmed_version(latest, expected):
    if latest is None or latest["version_number"] != expected:
        raise InputVersionConflict(
            "문제 내용이 변경되었습니다. 다시 불러와 주세요."
        )

    if latest["confirmed_at"] is None:
        raise InputVersionConflict("문제 내용 확인 완료가 필요합니다.")

    return latest


def _reusable(value, data_version):
    return bool(
        value
        and value.get("method") != "manual"
        and value.get("classifier_version") == TYPE_MATCH_VERSION
        and value.get("selection_policy_version") == AUTOMATIC_POLICY_VERSION
        and value.get("data_version") is not None
        and (
            data_version is None
            or value.get("data_version") == data_version
        )
    )


def classify_postgres_submission(
    engine,
    *,
    submission_id,
    owner_id,
    expected_version_number,
    type_bank_database=DEFAULT_BANK,
):
    """기존 분류 알고리즘을 사용하고 결과를 같은 입력 버전에 연결한다."""
    if (
        type(expected_version_number) is not int
        or expected_version_number < 1
    ):
        raise ValueError("기준 버전은 1 이상의 정수여야 합니다.")

    current = get_postgres_submission(
        engine,
        submission_id=submission_id,
        owner_id=owner_id,
    )
    latest = _confirmed_version(
        current["latest_input"],
        expected_version_number,
    )
    cached = current.get("type_match")

    try:
        if cached and cached.get("method") == "manual":
            result = cached
        else:
            matcher = get_unit_matcher(Path(type_bank_database))

            if _reusable(cached, matcher.data_version):
                result = cached
            else:
                layout = (
                    (current.get("layout_detection") or {}).get("layout")
                    or {}
                )
                has_visuals = any(
                    region["kind"] in ("figure", "graph", "table")
                    for region in layout.get("regions", [])
                )
                result = classify_for_tutoring(
                    matcher,
                    latest["content_text"],
                    has_visuals=has_visuals,
                )

    except Exception:
        logger.exception(
            "유형분류 실패: submission_id=%s",
            submission_id,
        )
        result = {
            "classifier_version": TYPE_MATCH_VERSION,
            "data_version": None,
            "selection_policy_version": AUTOMATIC_POLICY_VERSION,
            "purpose": "tutoring_reference",
            "status": "needs_review",
            "method": "retrieval",
            "scope": dict(SEARCH_SCOPE),
            "bank_question_count": 0,
            "bank_type_count": 0,
            "selected_type": None,
            "matched_question_id": None,
            "is_provisional": False,
            "candidates": [],
            "reasons": ["내부 유형 분류를 완료하지 못했습니다."],
            "error_code": "internal_type_classification_failed",
        }

    # 분류 계산 중 사용자가 내용을 바꿨는지 다시 확인한다.
    with engine.begin() as connection:
        _lock_submission(connection, submission_id, owner_id)

        latest = _confirmed_version(
            _latest_input(connection, submission_id),
            expected_version_number,
        )

        saved = connection.execute(
            text("""
                SELECT result_json
                FROM didgo_app.problem_input_type_matches
                WHERE input_version_id = :version_id
                ORDER BY id DESC
                LIMIT 1
            """),
            {"version_id": latest["id"]},
        ).scalar_one_or_none()

        existing = (
            json.loads(saved) if isinstance(saved, str) else saved
        )

        # 관리자 확정값과 동일 설정의 기존 결과를 보존한다.
        if existing and (
            existing.get("method") == "manual"
            or _reusable(existing, result.get("data_version"))
        ):
            return existing

        result = {
            **result,
            "input_version_number": latest["version_number"],
        }

        scope = result.get("scope") or {}
        grade = scope.get("grade")
        semester = scope.get("semester")
        unit = scope.get("unit_code")

        scope_key = (
            f"middle{grade}-semester{semester}-unit{unit}"
            if grade in (1, 2, 3)
            and semester in (1, 2)
            and isinstance(unit, str)
            and unit.isdigit()
            else "problem-bank-all"
        )

        connection.execute(
            text("""
                INSERT INTO didgo_app.problem_input_type_matches (
                    input_version_id,
                    scope_key,
                    input_sha256,
                    result_json
                )
                VALUES (
                    :version_id,
                    :scope_key,
                    :input_sha256,
                    :result_json
                )
            """),
            {
                "version_id": latest["id"],
                "scope_key": scope_key,
                "input_sha256": hashlib.sha256(
                    latest["content_text"].encode("utf-8")
                ).hexdigest(),
                "result_json": json.dumps(
                    result,
                    ensure_ascii=False,
                    allow_nan=False,
                ),
            },
        )

    return result