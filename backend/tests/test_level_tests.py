"""Regression coverage for real bank rounds plus web/app request replay."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from app.db import level_tests
from app.db.solution_records import solution_connection
from app.tutor import level_test as policy, level_test_supply as supply
from app.tutor.unit_type_matcher import DEFAULT_BANK
from test_tutor_api import login, tutor


NUMBERS = "m1-s1-numbers"


def begin(client, key="initial-round-001", unit_id=NUMBERS):
    response = client.post("/level-tests", json={"unit_id": unit_id, "request_id": key})
    assert response.status_code == 200, response.text
    return response.json()


def change(item, answer):
    return {"item_id": item["id"], "answer": answer, "expected_version": item["version"]}


def test_scope_keeps_major_units_and_preserves_selected_range():
    scope = policy.resolve_scope("m2-s2-similarity")
    assert [2, 2, "07"] in scope["units"] and [2, 2, "08"] in scope["units"]
    assert [2, 2, "09"] not in scope["units"]
    assert [1, 1, "01"] in scope["units"] and [2, 1, "04"] in scope["units"]
    selected = policy.resolve_scope("m2-s2-similarity", selected_unit_ids=[NUMBERS, "m2-s2-similarity"])
    assert selected["major_unit_ids"] == [NUMBERS, "m2-s2-similarity"]
    assert [2, 1, "04"] not in selected["units"]


def test_bank_math_lists_keep_visible_separators():
    text = r"수를 고르세요. $ -2.4   \frac{1}{2}   -4   -2   3 $"
    assert level_tests._display_question(text) == (
        r"수를 고르세요. $ -2.4\quad \frac{1}{2}\quad -4\quad -2\quad 3 $")


def test_real_bank_web_app_result_and_next_round(tutor):
    database, app, web, _, owner = tutor
    assert web.get("/level-tests").json()["current_unit_id"] is None
    initial = begin(web)
    url = f"/level-tests/{initial['id']}"
    assert initial["state"] == "in_progress" and initial["number"] == 1
    assert len(initial["items"]) == 10
    assert begin(web)["id"] == initial["id"]
    assert all("expected_answer" not in item and "solution_steps" not in item and "concepts" not in item
               for item in initial["items"])
    with solution_connection(database) as connection:
        stored = level_tests._owned(connection, owner, initial["id"])
    assert len({item["type_code"] for item in stored["items"]}) == 10
    assert all(item["source"] == "bank" and item["unit"][:2] == [1, 1] for item in stored["items"])
    first, second, third, fourth = initial["items"][:4]
    official = [item["expected_answer"] for item in stored["items"]]
    saved = web.patch(f"{url}/answers", json=change(first, official[0]))
    assert saved.status_code == 200, saved.text
    assert saved.json()["items"][0]["version"] == 1
    with TestClient(app) as mobile:
        assert mobile.get(url).status_code == 401
        login(mobile, register=False)
        loaded = mobile.get(url)
        assert loaded.headers["cache-control"] == "private, no-store"
        assert loaded.json()["items"][0]["answer"] == official[0]
        assert mobile.patch(f"{url}/answers", json=change(first, "다른 답")).status_code == 409
        assert mobile.patch(f"{url}/answers", json={**change(second, "9"), "correct": True}).status_code == 422
        payload = {"request_id": "finish-round-001", "answers": [
            change(second, official[1]), change(third, "판정할 수 없는 표현"), change(fourth, official[3]),
        ]}
        result = mobile.post(f"{url}/submit", json=payload)
        assert result.status_code == 200, result.text
        result = result.json()
        assert result["score"] == {"correct": 3, "incorrect": 6, "unanswered": 6, "pending": 1, "total": 10}
        assert all(item["expected_answer"] and item["solution_steps"] and item["concepts"] for item in result["items"])
        assert mobile.post(f"{url}/submit", json=payload).json() == result
        assert mobile.patch(f"{url}/answers", json=change(second, "0")).status_code == 409
    assert web.get(url).json() == result
    overview = web.get("/level-tests").json()
    assert overview["results"][0]["id"] == initial["id"] and overview["current_unit_id"] == NUMBERS

    def next_from_other_device():
        other_device = TestClient(app)
        try:
            login(other_device, register=False)
            return other_device.post(f"{url}/next", json={"request_id": "next-mobile-001"})
        finally:
            other_device.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        other_response = pool.submit(next_from_other_device)
        next_response = web.post(f"{url}/next", json={"request_id": "next-web-001"})
        duplicate = other_response.result()
    assert next_response.status_code == 200, next_response.text
    assert duplicate.status_code == 200, duplicate.text
    next_result = next_response.json()
    assert next_result["id"] == duplicate.json()["id"] and next_result["number"] == 2
    assert len(next_result["items"]) == 10
    assert {item["id"] for item in result["items"]}.isdisjoint(item["id"] for item in next_result["items"])
    with solution_connection(database) as connection:
        following = level_tests._owned(connection, owner, next_result["id"])
    assert {supply.item_key(item) for item in stored["items"]}.isdisjoint(supply.item_key(item) for item in following["items"])
    assert web.get("/level-tests").json()["active_round"]["id"] == next_result["id"]
    with TestClient(app) as stranger:
        login(stranger, "level-other@example.com")
        assert stranger.get(url).status_code == 404
        assert stranger.post(f"{url}/next", json={"request_id": "foreign-next-001"}).status_code == 404


@pytest.mark.parametrize(("answer", "judgement"), [
    ("0.5", "correct"), ("1/2", "correct"), ("1/3", "incorrect"), (" ", "unanswered"), ("?", "pending"),
])
def test_exact_equivalence_and_unresolved_are_distinct(answer, judgement):
    item = {"expected_answer": "1/2", "question_text": "다음을 계산하세요.", "target_text": "2/4"}
    assert supply.judge(item, answer) == judgement


def test_supply_exhaustion_does_not_create_partial_round(tutor, monkeypatch):
    _, _, client, _, _ = tutor
    initial = begin(client)
    url = f"/level-tests/{initial['id']}"
    assert client.post(f"{url}/submit", json={"request_id": "all-blank-001"}).json()["score"]["unanswered"] == 10
    monkeypatch.setattr(supply, "bank_candidates", lambda _database: ())
    monkeypatch.setattr(supply, "generate_candidate", lambda *_: None)
    response = client.post(f"{url}/next", json={"request_id": "exhausted-001"})
    assert response.status_code == 503
    dashboard = client.get("/level-tests").json()
    assert dashboard["active_round"] is None
    assert [result["id"] for result in dashboard["results"]] == [initial["id"]]


def test_first_missing_prerequisites_are_filled_with_core(monkeypatch):
    bank = supply.bank_candidates(DEFAULT_BANK)
    monkeypatch.setattr(policy, "_prerequisites", lambda _items: set())
    items = policy.first_items(bank, policy.resolve_scope(NUMBERS), [], "test")
    assert len(items) == 10
    assert sum(reason == "current" for _, reason in items) == 4
    assert sum(reason == "core" for _, reason in items) == 6
