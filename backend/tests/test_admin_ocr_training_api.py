"""Approval HTTP contract with real local sessions and a fake storage function."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.db.admin_ocr_training import ReviewConflict, ReviewStorageUnavailable
from test_admin_ocr_reviews import review_clients
from test_student_api import database


PATH = "/admin/ocr-reviews/7/training-samples"
PAYLOAD = {"expected_version_number": 2, "final_text": "  2x + 3 = 11\n"}


def saved(*, created=True):
    return {
        "sample_id": "9007199254740993",
        "status": "queued",
        "created": created,
        "target_scope": "qwen_body_equations_choices",
        "training_started": False,
    }


def test_admin_identity_is_taken_from_session_and_duplicate_returns_existing(
    review_clients, monkeypatch,
):
    admin, _, _ = review_clients
    calls = []

    def store(engine, **values):
        calls.append(values)
        assert engine is admin.app.state.auth_engine
        return saved(created=len(calls) == 1)

    monkeypatch.setattr("app.admin_ocr_api.add_training_sample", store)
    first = admin.post(PATH, json=PAYLOAD)
    assert first.status_code == 201, first.text
    assert first.json() == saved()
    assert first.headers["cache-control"] == "private, no-store"
    assert calls == [{
        "submission_id": 7,
        "expected_version_number": 2,
        "reviewer_id": admin.get("/me").json()["user_id"],
        "final_text": PAYLOAD["final_text"],
    }]

    repeated = admin.post(PATH, json=PAYLOAD)
    assert repeated.status_code == 200
    assert repeated.json() == saved(created=False)


def test_students_and_anonymous_clients_cannot_approve(review_clients, monkeypatch):
    admin, student, _ = review_clients

    def forbidden_store(*_args, **_kwargs):
        pytest.fail("Unauthorized requests must never reach training storage")

    monkeypatch.setattr("app.admin_ocr_api.add_training_sample", forbidden_store)
    assert student.post(PATH, json=PAYLOAD).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.post(PATH, json=PAYLOAD).status_code == 401
        assert anonymous.post(
            PATH, json=PAYLOAD, headers={"Authorization": "Bearer local-test-token"},
        ).status_code == 401


@pytest.mark.parametrize("changes", [
    {"reviewer_id": "spoofed-admin"},
    {"expected_version_number": "2"},
    {"expected_version_number": True},
    {"expected_version_number": 0},
    {"final_text": ""},
    {"final_text": "x" * 24001},
])
def test_invalid_input_cannot_reach_storage(review_clients, monkeypatch, changes):
    admin, _, _ = review_clients

    def forbidden_store(*_args, **_kwargs):
        pytest.fail("Invalid request body must not reach training storage")

    monkeypatch.setattr("app.admin_ocr_api.add_training_sample", forbidden_store)
    assert admin.post(PATH, json={**PAYLOAD, **changes}).status_code == 422


@pytest.mark.parametrize(("error", "status"), [
    (ReviewConflict("stale input version"), 409),
    (PermissionError("admin role required"), 403),
    (LookupError("photo not found"), 404),
    (ValueError("reserved evaluation sample"), 422),
    (SQLAlchemyError("private database details"), 503),
    (ReviewStorageUnavailable("setup required"), 503),
])
def test_storage_failures_are_reported_without_success(review_clients, monkeypatch, error, status):
    admin, _, _ = review_clients

    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("app.admin_ocr_api.add_training_sample", fail)
    response = admin.post(PATH, json=PAYLOAD)
    assert response.status_code == status
    if status == 503:
        assert "private database details" not in response.text
    assert "sample_id" not in response.json()


SECTIONS = {"body": "본문 $x^2$\n① 26°", "table": "| x | y |\n| 1 | 2 |",
            "visual": "∠x의 꼭짓점은 C, 두 변은 CD·CE", "unreadable": "좌표의 끝 숫자는 판독 불가"}


@pytest.mark.parametrize(("action", "storage", "status"), [
    ("training-samples", "add_training_sample", "queued"),
    ("reviewed-sections", "save_reviewed_sections", "queued"),
])
def test_full_review_is_forwarded_without_changing_any_section(review_clients, monkeypatch, action, storage, status):
    admin, student, _ = review_clients
    calls = []
    def store(engine, **values):
        calls.append(values)
        return {**saved(), "target_scope": "hybrid_full_transcription", "status": status}
    monkeypatch.setattr("app.admin_ocr_api." + storage, store)
    body = {"expected_version_number": 2, "reviewed_sections": SECTIONS, "expected_review_sample_id": "19"}
    path = f"/admin/ocr-reviews/7/{action}"
    response = admin.post(path, json=body)
    assert response.status_code == 201, response.text
    assert response.json()["status"] == status
    assert calls[0] == {"submission_id": 7, "expected_version_number": 2,
        "reviewer_id": admin.get("/me").json()["user_id"], "reviewed_sections": SECTIONS,
        "expected_review_sample_id": "19"}
    assert student.post(path, json=body).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.post(path, json=body).status_code == 401
    assert len(calls) == 1


@pytest.mark.parametrize("sections", [
    {k: v for k, v in SECTIONS.items() if k != "visual"},
    {**SECTIONS, "table": "  "}, {**SECTIONS, "visual": None},
    {**SECTIONS, "unreadable": ["없음"]}, {**SECTIONS, "extra": "secret"},
    {**SECTIONS, "body": "없음"}, {**SECTIONS, "visual": "[표]\n없음"},
    {**SECTIONS, "visual": "x" * 23980},
])
def test_incomplete_full_labels_are_rejected(review_clients, monkeypatch, sections):
    admin, _, _ = review_clients
    def forbidden(*_args, **_kwargs):
        pytest.fail("Invalid four-section label reached storage")
    for storage in ("save_reviewed_sections", "add_training_sample"):
        monkeypatch.setattr("app.admin_ocr_api." + storage, forbidden)
    for action in ("training-samples", "reviewed-sections"):
        response = admin.post(f"/admin/ocr-reviews/7/{action}", json={
            "expected_version_number": 2, "reviewed_sections": sections})
        assert response.status_code == 422
