"""Request replay and student-specific first-round supply."""

from fastapi.testclient import TestClient

from app.db import level_tests
from app.db.solution_records import solution_connection
from app.tutor import level_test as policy
from app.tutor import level_test_supply
from app.tutor.unit_type_matcher import DEFAULT_BANK
from test_level_tests import NUMBERS, begin
from test_tutor_api import login, tutor


COORDINATES = "m1-s1-coordinates"


def test_start_key_that_resumed_a_round_replays_after_submission(tutor):
    _, app, web, _, _ = tutor
    initial = begin(web)
    with TestClient(app) as mobile:
        login(mobile, register=False)
        assert begin(mobile, "resume-first-001")["id"] == initial["id"]
        assert mobile.post("/level-tests", json={
            "unit_id": COORDINATES, "request_id": "resume-first-001",
        }).status_code == 409
        endpoint = f"/level-tests/{initial['id']}"
        submitted = web.post(f"{endpoint}/submit", json={"request_id": "submit-first-001"})
        assert submitted.status_code == 200
        assert begin(mobile, "resume-first-001") == submitted.json()
        assert mobile.post(f"{endpoint}/next", json={"request_id": "resume-first-001"}).status_code == 409

    overview = web.get("/level-tests").json()
    assert overview["active_round"] is None
    assert [result["id"] for result in overview["results"]] == [initial["id"]]


def test_available_scopes_match_a_students_unseen_current_unit_items(tutor, monkeypatch):
    database, app, student, _, owner = tutor
    bank = level_test_supply.bank_candidates(DEFAULT_BANK)

    def available(client):
        return {option["id"] for option in client.get("/level-tests").json()["scope_options"] if option["available"]}

    assert available(student) == {NUMBERS, "m1-s1-expressions", COORDINATES}
    coordinates = begin(student, "coordinates-first-001", COORDINATES)
    with solution_connection(database) as connection:
        stored = level_tests._owned(connection, owner, coordinates["id"])
    assert any(item["unit"] == [1, 1, "04"] for item in stored["items"])
    assert student.post(f"/level-tests/{coordinates['id']}/submit", json={
        "request_id": "coordinates-submit-001",
    }).status_code == 200

    # The rest of the cumulative pool is ample, but this student has already
    # viewed all coordinate questions in level tests or remediation.
    seen = [item for item in bank if item["unit"] == [1, 1, "04"]]
    monkeypatch.setattr(level_tests, "_remediation_items",
                        lambda _connection, owner_id: seen if owner_id == owner else [])
    assert COORDINATES not in available(student)
    assert student.post("/level-tests", json={
        "unit_id": COORDINATES, "request_id": "coordinates-new-001",
    }).status_code == 503
    assert student.get("/level-tests").json()["active_round"] is None
    with TestClient(app) as new_student:
        login(new_student, "level-range-new@example.com")
        assert COORDINATES in available(new_student)
        assert len(begin(new_student, "coordinates-new-001", COORDINATES)["items"]) == 10


def test_first_round_availability_uses_unique_problem_content():
    bank = [
        {"id": str(index), "type_code": f"test-{index}", "target_text": "3+4",
         "unit": [1, 1, "01"], "difficulty": {"level": 2}, "concepts": []}
        for index in range(policy.SIZE)
    ]
    choice = next(option for option in policy.scope_options(bank) if option["id"] == NUMBERS)
    assert not choice["available"]
