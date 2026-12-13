"""Student choices use stored model outputs, versioned independently of the OCR original."""

from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.db.submissions import create_photo_submission, record_ocr_attempt, create_initial_input_version, submission_connection
from app.ocr.hybrid import merge_transcriptions
from app.ocr.trained import parse_transcription
from app.submission_api import create_submission_app
from app.tutor.classification_input import classification_input
from app.tutor.visual_context import visual_context


HEADERS = {"Authorization": "Bearer visual-test"}
BODY = "오른쪽 그림에서 점 P의 위치를 확인하시오."
QWEN_VISUAL = "점 P는 직선 l 밖에 있다."
OMNI_VISUAL = "점 P, 직선 l, 각 x"
QWEN_TABLE = "| x | 1 |\n| y | 300 |"
OMNI_TABLE = "| x | 1 |\n| y | 30 |"


def model_result(body, table, visual):
    raw = f"[본문과 선택지]\n{body}\n\n[표]\n{table}\n\n[그림에 표시된 정보]\n{visual}\n\n[판독 불가]\n없음"
    sections, extraction, _ = parse_transcription(raw)
    return {"status": "needs_review", "text": body, "issues": [], "condition_extraction": extraction,
            "trained_transcription": {"raw_text": raw, "sections": sections, "format_valid": True}}


@pytest.fixture
def saved(tmp_path, monkeypatch):
    path = tmp_path / "choices.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for name in ["001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql",
                     "004_problem_submissions.sqlite.sql", "005_problem_ocr_jobs.sqlite.sql",
                     "006_problem_ocr_regions.sqlite.sql"]:
            connection.executescript((migrations / name).read_text(encoding="utf-8"))
    output = BytesIO()
    with Image.new("RGB", (120, 80), "gray") as image:
        image.save(output, "PNG")
    with submission_connection(path) as connection:
        sid = create_photo_submission(connection, owner_id="student", original_filename="figure.png",
                                      mime_type="image/png", image_content=output.getvalue())["submission_id"]
        result = merge_transcriptions(model_result(BODY, QWEN_TABLE, QWEN_VISUAL),
                                      model_result("OmniEdu 본문", OMNI_TABLE, OMNI_VISUAL),
                                      qwen_model="trained-qwen", omniedu_model="trained-omniedu")
        oid = record_ocr_attempt(connection, submission_id=sid, owner_id="student",
                                 model_name="qwen+omniedu", pipeline_version="test", result=result)
        create_initial_input_version(connection, submission_id=sid, owner_id="student", ocr_result_id=oid)
        original = connection.execute("SELECT raw_response_json FROM problem_ocr_results WHERE id=?", (oid,)).fetchone()[0]
    monkeypatch.setattr("app.submission_api.get_unit_matcher", lambda _: SimpleNamespace(data_version="test"))
    monkeypatch.setattr("app.submission_api.classify_for_tutoring", lambda *_args, **_kwargs: {
        "status": "needs_review", "method": "retrieval", "scope": {}, "candidates": [], "selected_type": None})
    return path, sid, oid, original


def client_for(path, owner="student"):
    return TestClient(create_submission_app(path, dev_token="visual-test", owner_id=owner,
                                          pipeline_factory=lambda: object()))


def payload(version=1, sources=None, body=BODY):
    result = {"content_text": body, "expected_version_number": version}
    if sources is not None:
        result["visual_sources"] = sources
    return result


def test_selection_only_creates_version_and_restores_without_overwriting_ocr(saved):
    path, sid, oid, original = saved
    with client_for(path) as client:
        response = client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(sources={"visual": "qwen"}))
        assert response.status_code == 200, response.text
        selected = response.json()
        assert selected["latest_input"]["version_number"] == 2
        assert selected["latest_input"]["content_text"] == BODY
        assert selected["visual_selection"]["choices"] == {"visual": "qwen"}
        assert selected["visual_selection"]["source_ocr_result_id"] == oid
        assert selected["hybrid_transcription"]["merged_sections"]["[그림에 표시된 정보]"] == QWEN_VISUAL
        assert selected["hybrid_transcription"]["merged_sections"]["[표]"] == OMNI_TABLE
        assert any(c["value"] == QWEN_VISUAL and "Qwen 선택" in c["label"] for c in selected["condition_extraction"]["conditions"])
        assert client.get(f"/submissions/{sid}", headers=HEADERS).json()["visual_selection"] == selected["visual_selection"]
    with submission_connection(path) as connection:
        assert connection.execute("SELECT raw_response_json FROM problem_ocr_results WHERE id=?", (oid,)).fetchone()[0] == original
        rows = connection.execute("SELECT version_number,content_text,origin FROM problem_input_versions ORDER BY version_number").fetchall()
        assert rows == [(1, BODY, "ocr"), (2, BODY, "student")]
        assert connection.execute("SELECT COUNT(*) FROM problem_input_visual_choices").fetchone()[0] == 1


def test_table_and_visual_are_selected_independently_and_carried_into_body_edit(saved):
    path, sid, _, _ = saved
    choices = {"table": "qwen", "visual": "omniedu"}
    with client_for(path) as client:
        result = client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(sources=choices)).json()
        assert result["visual_selection"]["choices"] == choices
        assert result["hybrid_transcription"]["merged_sections"]["[표]"] == QWEN_TABLE
        assert result["hybrid_transcription"]["merged_sections"]["[그림에 표시된 정보]"] == OMNI_VISUAL
        # Old clients that omit visual_sources preserve the saved choices.
        result = client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(2, body=BODY + " 수정")).json()
        assert result["latest_input"]["version_number"] == 3
        assert result["visual_selection"]["choices"] == choices


def test_repeated_choice_is_idempotent_and_stale_or_other_owner_is_rejected(saved):
    path, sid, _, _ = saved
    with client_for(path) as client:
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(sources={"visual": "qwen"})).status_code == 200
        repeated = client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(2, {"visual": "qwen"})).json()
        assert repeated["latest_input"]["version_number"] == 2
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(1, {"visual": "omniedu"})).status_code == 409
    with client_for(path, owner="other-student") as client:
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(2, {"visual": "qwen"})).status_code == 404


def test_confirmation_passes_selected_conditions_to_tutor_and_new_choice_unconfirms(saved):
    path, sid, _, _ = saved
    with client_for(path) as client:
        response = client.post(f"/submissions/{sid}/confirm", headers=HEADERS,
                               json=payload(sources={"visual": "qwen", "table": "qwen"}))
        assert response.status_code == 200, response.text
        selected = response.json()
        assert selected["review_status"] == "confirmed"
        assert selected["latest_input"]["version_number"] == 2
        context = visual_context(selected, selected["latest_input"]["content_text"])
        assert QWEN_VISUAL in context["confirmed_conditions"]
        assert QWEN_TABLE in context["confirmed_conditions"]
        result = client.patch(f"/submissions/{sid}/input", headers=HEADERS,
                              json=payload(2, {"visual": "omniedu", "table": "qwen"})).json()
        assert result["review_status"] == "needs_review"
        assert result["latest_input"]["version_number"] == 3


@pytest.mark.parametrize("choices", [{"visual": "unknown"}, {"body": "qwen"}, {"visual": 12}])
def test_invalid_sources_are_rejected_without_new_version(saved, choices):
    path, sid, _, _ = saved
    with client_for(path) as client:
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(sources=choices)).status_code == 422
        assert client.get(f"/submissions/{sid}", headers=HEADERS).json()["latest_input"]["version_number"] == 1


def test_confirmed_selected_table_and_figure_reach_type_matcher(saved, monkeypatch):
    path, sid, oid, original = saved
    captured = []

    def classify(_matcher, text, **kwargs):
        captured.append((text, kwargs))
        return {"status": "needs_review", "method": "retrieval", "scope": {},
                "candidates": [], "selected_type": None}

    monkeypatch.setattr("app.submission_api.classify_for_tutoring", classify)
    with client_for(path) as client:
        response = client.post(f"/submissions/{sid}/confirm", headers=HEADERS,
                               json=payload(sources={"table": "qwen", "visual": "omniedu"}))
        assert response.status_code == 200, response.text
        assert captured
        text, options = captured[-1]
        assert BODY in text and QWEN_TABLE in text and OMNI_VISUAL in text
        assert OMNI_TABLE not in text and QWEN_VISUAL not in text
        assert options["has_visuals"] is True
        assert response.json()["latest_input"]["content_text"] == BODY
    with submission_connection(path) as connection:
        assert connection.execute("SELECT raw_response_json FROM problem_ocr_results WHERE id=?", (oid,)).fetchone()[0] == original


def test_failed_omniedu_cannot_be_chosen(saved):
    path, sid, oid, original = saved
    # Simulate a stored partial OCR run before a student chooses anything.
    raw = json.loads(original)
    raw["hybrid_transcription"]["omniedu"]["status"] = "failed"
    with submission_connection(path) as connection:
        connection.execute("UPDATE problem_ocr_results SET raw_response_json=? WHERE id=?", (json.dumps(raw), oid))
    with client_for(path) as client:
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS,
                            json=payload(sources={"visual": "omniedu"})).status_code == 422
        assert client.get(f"/submissions/{sid}", headers=HEADERS).json()["latest_input"]["version_number"] == 1


def test_choice_can_be_reset_to_original_merge_with_a_new_version(saved):
    path, sid, _, _ = saved
    with client_for(path) as client:
        client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(sources={"visual": "qwen"}))
        result = client.patch(f"/submissions/{sid}/input", headers=HEADERS, json=payload(2, {})).json()
        assert result["latest_input"]["version_number"] == 3
        assert result["visual_selection"] is None
        assert result["hybrid_transcription"]["merged_sections"]["[그림에 표시된 정보]"] == OMNI_VISUAL


def test_failed_choice_storage_rolls_back_the_new_input_version(saved, monkeypatch):
    path, sid, _, _ = saved
    def fail(*_args):
        raise ValueError("fixture storage failure")
    monkeypatch.setattr("app.db.visual_choices.save_context", fail)
    with client_for(path) as client:
        assert client.patch(f"/submissions/{sid}/input", headers=HEADERS,
                            json=payload(sources={"visual": "qwen"})).status_code == 422
        assert client.get(f"/submissions/{sid}", headers=HEADERS).json()["latest_input"]["version_number"] == 1


def test_terra_selection_is_confirmed_before_classification(saved, monkeypatch):
    path, sid, oid, original = saved
    raw = json.loads(original)
    hybrid = raw["hybrid_transcription"]
    hybrid["pipeline"] = "qwen-terra"
    hybrid["terra"] = hybrid.pop("omniedu")
    with submission_connection(path) as connection:
        connection.execute("UPDATE problem_ocr_results SET raw_response_json=? WHERE id=?",
                           (json.dumps(raw), oid))
    inputs = []

    def classify(_matcher, text, *, has_visuals):
        inputs.append((text, has_visuals))
        return {"status": "needs_review", "method": "retrieval", "scope": {}, "candidates": [], "selected_type": None}

    monkeypatch.setattr("app.submission_api.classify_for_tutoring", classify)
    with client_for(path) as client:
        denied = client.patch(f"/submissions/{sid}/input", headers=HEADERS,
                              json=payload(sources={"visual": "qwen"}))
        assert denied.status_code == 422
        response = client.post(f"/submissions/{sid}/confirm", headers=HEADERS,
                               json=payload(sources={"visual": "terra", "table": "qwen"}))
        assert response.status_code == 200, response.text
        assert response.json()["visual_selection"]["choices"] == {"visual": "terra", "table": "qwen"}
        assert OMNI_VISUAL in inputs[0][0] and QWEN_TABLE in inputs[0][0] and inputs[0][1]
        assert QWEN_VISUAL not in inputs[0][0] and OMNI_TABLE not in inputs[0][0]


def test_classification_excludes_filtered_formula_box_and_unselected_observations():
    submission = {
        "input_kind": "photo", "latest_input": {"content_text": "x+1=2를 풀어라.", "confirmed_at": "now"},
        "layout_detection": {"layout": {"regions": [{"kind": "figure"}]}},
        "hybrid_transcription": {"pipeline": "qwen-terra", "terra": {"regions": []}},
    }
    assert classification_input(submission) == ("x+1=2를 풀어라.", False)
    submission["hybrid_transcription"]["terra"]["regions"] = [
        {"kind": "graph", "observations": [{"text": "자동 확정 금지"}]}
    ]
    assert classification_input(submission) == ("x+1=2를 풀어라.", True)


@pytest.mark.skipif(os.getenv("DIDGO_TEST_POSTGRES") != "1", reason="Opt-in PostgreSQL temporary-table check")
def test_postgresql_temporary_choice_storage_and_foreign_keys():
    """All records/DDL are temporary and rolled back; no production tables are used."""
    import psycopg
    from dotenv import load_dotenv
    from app.db.student_store import PostgresStore, configured_student_database, driver_dsn
    from app.db.visual_choices import ensure_schema, build_context, save_context, load_context

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    database = configured_student_database("")

    class TemporaryStore(PostgresStore):
        def __init__(self, raw):
            self.raw, self.row_factory = raw, None

        def execute(self, statement, parameters=()):
            statement = statement.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE IF NOT EXISTS")
            return super().execute(statement, parameters)

    with psycopg.connect(driver_dsn(database), connect_timeout=8) as raw:
        try:
            raw.execute("CREATE TEMP TABLE problem_ocr_results(id BIGINT PRIMARY KEY, raw_response_json TEXT)")
            raw.execute("CREATE TEMP TABLE problem_input_versions(id BIGINT PRIMARY KEY)")
            raw.execute("""CREATE TEMP VIEW sqlite_master AS
                SELECT relname::text AS name, 'table'::text AS type
                FROM pg_class WHERE relnamespace=pg_my_temp_schema()""")
            raw.execute("SET LOCAL search_path TO pg_temp")
            store = TemporaryStore(raw)
            ensure_schema(store)
            original = merge_transcriptions(model_result(BODY, QWEN_TABLE, QWEN_VISUAL),
                                            model_result(BODY, OMNI_TABLE, OMNI_VISUAL))
            encoded = json.dumps(original, ensure_ascii=False)
            raw.execute("INSERT INTO problem_ocr_results VALUES (101,%s)", (encoded,))
            raw.execute("INSERT INTO problem_input_versions VALUES (201)")
            context = build_context(store, {"source_ocr_result_id": 101}, {"table": "qwen", "visual": "omniedu"})
            save_context(store, 201, context)
            assert load_context(store, 201) == context
            assert context["sections"]["[표]"] == QWEN_TABLE
            assert context["sections"]["[그림에 표시된 정보]"] == OMNI_VISUAL
            assert raw.execute("SELECT raw_response_json FROM problem_ocr_results WHERE id=101").fetchone()[0] == encoded
            with raw.transaction():
                with pytest.raises(sqlite3.IntegrityError):
                    save_context(store, 999, context)
                # Roll back the failed INSERT before releasing the savepoint.
                raise psycopg.Rollback()
        finally:
            raw.rollback()
