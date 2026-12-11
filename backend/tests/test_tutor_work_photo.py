"""Photo OCR must not return draft work for a session revision changed in flight."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event

from PIL import Image
import pytest

from app import submission_api
from app.tutor.work_photo import WorkPhotoLine
from test_tutor_api import problem, start, tutor, turn


@pytest.mark.parametrize("with_expected_revision", [True, False])
def test_work_photo_rechecks_session_after_recognition(tutor, monkeypatch, with_expected_revision):
    _, _, client, _, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    image = BytesIO()
    Image.new("RGB", (8, 8), "white").save(image, format="PNG")
    upload = {"file": ("work.png", image.getvalue(), "image/png")}
    params = {"expected_revision": session["revision"]} if with_expected_revision else None
    started = Event()
    release = Event()

    def recognize(_backend, _photo):
        started.set()
        assert release.wait(5)
        return [WorkPhotoLine(text="x=7", state="active")]

    monkeypatch.setattr(submission_api, "build_qwen_backend", lambda: object())
    monkeypatch.setattr(submission_api, "read_student_work", recognize)
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(client.post, endpoint + "/work-photo", files=upload, params=params)
        try:
            assert started.wait(5)
            changed = client.post(endpoint + "/turns", json=turn(revision=session["revision"], intent="submit"))
            assert changed.status_code == 200, changed.text
            assert changed.json()["revision"] == session["revision"] + 1
        finally:
            release.set()
        assert result.result(timeout=5).status_code == 409

    saved = client.get(endpoint).json()
    assert saved["revision"] == session["revision"] + 1
    assert len(saved["events"]) == 1
