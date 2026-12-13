"""실제 쿠키와 임시 DB로 튜터의 소유권·중복·응답 공개 경계를 검사한다."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
import importlib.util
import hashlib
import json
from pathlib import Path
import sqlite3
from threading import Event

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app import submission_api
from app.db import learning_paths
from app.db.auth import metadata
from app.db.connection import build_engine
from app.db.submissions import save_student_input_version, submission_connection
from app.student_api import create_student_app
from app.tutor import learning_catalog
from app.tutor.frequency_percentage import FREQUENCY_PERCENTAGE_TYPE, FrequencyTablePercentage
from app.tutor.frequency_problem import FREQUENCY_TOTAL_TYPE, FrequencyTableTotal
from app.tutor.linear_system import LINE_INTERSECTION
from app.tutor.m2_functions import FunctionTask
from app.tutor.problem_target import prepare_target
from app.tutor.reciprocal_problem import RECIPROCAL_POINT_TYPE, ReciprocalPointProblem
from app.tutor.session_service import run_turn
from app.tutor.unit_type_matcher import UnitTypeMatcher


PASSWORD = "tutor-api-test-password"
QUESTION = "2(x+2)=3(x-1)"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/setup_solution_flow.py"
spec = importlib.util.spec_from_file_location("tutor_api_solution_setup", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def no_pipeline():
    raise AssertionError("튜터 API 검사에서 실제 OCR 모델을 실행하면 안 됩니다.")


class Runner:
    """교육 정책 대신 저장 경계를 확인할 수 있는 작은 실행 대역이다."""

    def __init__(self):
        self.calls = []
        self.hook = None

    def __call__(self, problem, state, events, request):
        self.calls.append(deepcopy(request))
        if self.hook:
            self.hook(problem, state, events, request)
        updated = deepcopy(state)
        updated["attempts"] += int(request["intent"] == "submit")
        updated["last_student_text"] = request["student_text"]
        return {
            "state": updated,
            "response": {
                "action": "hint", "reason": "api_test", "policy_version": "test-policy",
                "message": "다음 한 단계를 확인해 보세요.", "verification": None,
                "model": "test-runner", "usage": {"input_tokens": 10, "output_tokens": 5},
            },
        }


def login(client, email="tutor-first@example.com", *, register=True):
    if register:
        response = client.post("/auth/signup", json={
            "name": "튜터 검사", "email": email, "password": PASSWORD,
            "password_confirmation": PASSWORD,
        })
        assert response.status_code == 201, response.text
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


@pytest.fixture
def tutor(tmp_path, monkeypatch):
    database = tmp_path / "tutor.sqlite3"
    setup.prepare(database, create_empty=True)
    engine = build_engine(f"sqlite:///{database}")
    try:
        metadata.create_all(engine)
    finally:
        engine.dispose()
    matcher = UnitTypeMatcher([{
        "id": "tutor-api-fixture", "question_text": QUESTION, "figure_text": None,
        "source_topic_code": "7103048", "source_topic_name": "괄호가 있는 일차방정식의 풀이",
    }])
    monkeypatch.setattr(submission_api, "get_unit_matcher", lambda _path: matcher)
    runner = Runner()
    app = create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)
    with TestClient(app) as client:
        owner = login(client)
        yield database, app, client, runner, owner


def problem(client, *, confirm=True):
    response = client.post("/submissions/text", json={"content_text": QUESTION})
    assert response.status_code == 201, response.text
    submission = response.json()
    if confirm:
        response = client.post(f"/submissions/{submission['id']}/confirm", json={
            "content_text": QUESTION, "expected_version_number": 1,
        })
        assert response.status_code == 200, response.text
    return submission["id"]


def start(client, submission_id):
    response = client.post(f"/submissions/{submission_id}/tutor-sessions", json={
        "expected_input_version_number": 1, "target_text": QUESTION,
        "subject": "mathematics",
    })
    assert response.status_code == 201, response.text
    return response.json()


def turn(request_id="tutor-request-001", *, revision=0, intent="hint"):
    return {"request_id": request_id, "expected_revision": revision,
            "intent": intent, "student_text": "다음 부분을 확인해 주세요." if intent == "submit" else "",
            "steps": []}


def test_type_picker_validates_catalog_and_keeps_each_independent_question_selection(tutor):
    _, app, client, _, _ = tutor
    with TestClient(app) as anonymous:
        assert anonymous.get('/tutor-types').status_code == 401
    rows = client.get('/tutor-types').json()
    assert len(rows) == len({row['source_topic_code'] for row in rows}) == 1165
    assert len({(row['grade'], row['semester'], row['unit_code']) for row in rows}) == 24
    assert {row['grade'] for row in rows if row['unit_code'] == '03'} == {1, 2, 3}
    assert all(set(row) == {'grade','semester','unit_code','unit_name','source_topic_code','source_topic_name'} for row in rows)

    text = '1\n다음 방정식을 풀어라. 2x=8\n2\n다음 방정식을 풀어라. 2x=8'
    submitted = client.post('/submissions/text', json={'content_text': text}).json()
    ident = submitted['id']
    confirmed = client.post(f'/submissions/{ident}/confirm', json={'expected_version_number': 1, 'content_text': text})
    assert confirmed.status_code == 200
    automatic = confirmed.json()['type_match']
    target_url = f'/submissions/{ident}/tutor-sessions'
    targets = client.get(f'/submissions/{ident}/tutor-targets').json()['choices']
    first_request = dict(expected_input_version_number=1, target_text=targets[0]['target_text'],
                         target_choice_id='subquestion-1', unit_code='03', topic_code='7103047')
    assert client.post(target_url, json=dict(first_request, unit_code='02')).status_code == 422
    assert client.post(target_url, json=dict(first_request, target_text='2x=9')).status_code == 422
    middle2 = dict(first_request, target_text=targets[1]['target_text'], grade=2, semester=1,
                   topic_code='8103016', target_choice_id='subquestion-2')
    assert client.post(target_url, json=dict(middle2, grade=1)).status_code == 422
    assert client.post(target_url, json=dict(middle2, semester=2)).status_code == 422
    assert client.post(target_url, json=dict(middle2, semester=None)).status_code == 422
    first = client.post(target_url, json=first_request)
    assert first.status_code == 201, first.text
    other = client.post(target_url, json=dict(first_request, target_text=targets[1]['target_text'],
        target_choice_id='subquestion-2', unit_code='02', topic_code='7102026'))
    assert other.status_code == 201, other.text
    assert first.json()['id'] != other.json()['id']
    for result, code in ((first, '7103047'), (other, '7102026')):
        snapshot = client.get(f"/tutor-sessions/{result.json()['id']}").json()
        assert snapshot['type_match']['method'] == 'manual'
        assert snapshot['type_match']['selected_type']['source_topic_code'] == code
        assert snapshot['can_submit']
        # 선택한 이름으로 수식의 실제 판정 프로필을 바꾸지 않는다.
        assert snapshot['target_selection']['status'] == 'single_equation'
    assert client.post(target_url, json=first_request).json()['id'] == first.json()['id']
    assert client.get(f'/submissions/{ident}').json()['type_match'] == automatic
    separate = '1\n다음 일차부등식을 풀어라. $2x>8$\n2\n다음 일차부등식을 풀어라. $\\frac{1}{2}x<1$'
    ident = client.post('/submissions/text', json={'content_text': separate}).json()['id']
    assert client.post(f'/submissions/{ident}/confirm', json={'content_text': separate, 'expected_version_number': 1}).status_code == 200
    choices = client.get(f'/submissions/{ident}/tutor-targets').json()
    assert choices['status'] == 'selection_required'
    middle2['target_text'] = choices['choices'][1]['target_text']
    result = client.post(f'/submissions/{ident}/tutor-sessions', json=middle2)
    assert result.status_code == 201, result.text
    assert result.json()['type_match']['scope']['grade'] == 2
    assert result.json()['type_match']['selected_type']['source_topic_code'] == '8103016'
    assert result.json()['target_selection']['status'] == 'linear_inequality'


def test_tutor_requires_cookie_and_keeps_other_students_out(tutor):
    _, app, client, runner, _ = tutor
    ident = problem(client)
    session = start(client, ident)
    endpoint = f"/tutor-sessions/{session['id']}"
    with closing(TestClient(app)) as anonymous:
        for headers in ({}, {"Authorization": "Bearer development-token"}):
            assert anonymous.get("/tutor-sessions", headers=headers).status_code == 401
            assert anonymous.get(endpoint, headers=headers).status_code == 401
            assert anonymous.post(endpoint + "/turns", json=turn(), headers=headers).status_code == 401
        login(anonymous, "tutor-second@example.com")
        assert anonymous.get("/tutor-sessions").json() == []
        assert anonymous.get(endpoint).status_code == 404
        assert anonymous.post(endpoint + "/turns", json=turn()).status_code == 404
        assert anonymous.post(f"/submissions/{ident}/tutor-sessions", json={
            "expected_input_version_number": 1, "target_text": QUESTION,
        }).status_code == 404
    assert runner.calls == []


def test_work_photo_keeps_ocr_draft_separate_from_student_submission(tutor, monkeypatch):
    _, app, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    image = BytesIO()
    Image.new("RGB", (8, 8), "white").save(image, format="PNG")
    upload = {"file": ("work.png", image.getvalue(), "image/png")}

    class PhotoReader:
        finish_reason = "stop"

        def connect(self):
            return nullcontext(self)

        def stream(self, image, prompt, _max_tokens, **options):
            assert image.startswith(b"\x89PNG") and "Preserve wrong calculations" in prompt
            assert options['repetition_check'] is None
            yield {"type": "complete", "finish_reason": self.finish_reason, "text": json.dumps({"lines": [
                {"text": "x=5", "state": "active"},
                {"text": "x=4", "state": "deleted"},
                {"text": "x=?", "state": "active"},
            ]})}

    reader = PhotoReader()
    monkeypatch.setattr(submission_api, "build_qwen_backend", lambda: reader)
    with closing(TestClient(app)) as other:
        assert other.post(endpoint + "/work-photo", files=upload).status_code == 401
        login(other, "photo-other@example.com")
        assert other.post(endpoint + "/work-photo", files=upload).status_code == 404
    assert client.post(endpoint + "/work-photo", files={"file": ("bad.png", b"not a picture")}).status_code == 400

    recognized = client.post(endpoint + "/work-photo", files=upload)
    assert recognized.status_code == 200, recognized.text
    assert recognized.json()["lines"] == [
        {"text": "x=5", "state": "active"},
        {"text": "x=4", "state": "deleted"},
        {"text": "x=?", "state": "uncertain"},
    ]
    assert recognized.json()["recognition_seconds"] >= 0
    reader.finish_reason = "length"
    assert client.post(endpoint + "/work-photo", files=upload).status_code == 503
    assert client.get(endpoint).json()["events"] == []
    assert len(client.get("/submissions").json()) == 1
    assert runner.calls == []

    reviewed = [{"id": "confirmed-line", "text": "x=7", "state": "active"}]
    response = client.post(endpoint + "/turns", json={**turn(intent="submit"), "steps": reviewed})
    assert response.status_code == 200, response.text
    assert client.get(endpoint).json()["events"][-1]["steps"] == reviewed


def test_start_needs_confirmed_current_input_and_is_idempotent(tutor):
    _, _, client, runner, _ = tutor
    ident = problem(client, confirm=False)
    endpoint = f"/submissions/{ident}/tutor-sessions"
    body = {"expected_input_version_number": 1, "target_text": QUESTION}
    assert client.post(endpoint, json=body).status_code == 409
    assert client.post(f"/submissions/{ident}/confirm", json={
        "content_text": QUESTION, "expected_version_number": 1,
    }).status_code == 200
    first = start(client, ident)
    assert start(client, ident)["id"] == first["id"]
    assert first["source_text"] == QUESTION
    assert first["type_match"]["selected_type"]["source_topic_code"] == "7103048"
    assert first["events"] == [] and first["revision"] == 0
    assert client.post(endpoint, json={**body, "expected_input_version_number": 2}).status_code == 409
    assert len(client.get("/tutor-sessions").json()) == 1
    assert runner.calls == []


class PhotoPipeline:
    def stream(self, image):
        assert image
        yield {"type": "result", "result": {
            "status": "needs_review", "text": QUESTION, "rotation_ccw": 0,
            "orientation": {"status": "corrected", "rotation_ccw": 0},
            "layout_detection": {"status": "unavailable", "layout": None, "report": None},
            "issues": [], "regions": [],
        }}


def test_confirmed_photo_can_start_without_creating_equation_submission(tutor):
    _, app, client, runner, _ = tutor
    image = BytesIO()
    Image.new("RGB", (8, 8), "white").save(image, format="PNG")
    response = client.post("/submissions/photo", files={
        "files": ("tutor-photo.png", image.getvalue(), "image/png"),
    })
    assert response.status_code == 201, response.text
    ident = response.json()["id"]
    app.state.ocr_jobs.pipeline_factory = PhotoPipeline
    assert client.post(f"/submissions/{ident}/ocr").status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f"/submissions/{ident}/confirm", json={
        "content_text": QUESTION, "expected_version_number": 1,
    })
    assert confirmed.status_code == 200, confirmed.text
    targets_url = f"/submissions/{ident}/tutor-targets"
    assert client.get(targets_url).json()["saved_sessions"] == []
    session = start(client, ident)
    assert session["submission_id"] == ident and session["input_kind"] == "photo"
    assert client.get(targets_url).json()["saved_sessions"] == [
        {"id": session["id"], "target_text": session["target_text"]},
    ]
    assert len(client.get("/submissions").json()) == 1
    updated = client.post(f"/submissions/{ident}/confirm", json={
        "content_text": "5x=10", "expected_version_number": 1,
    })
    assert updated.status_code == 200, updated.text
    targets = client.get(targets_url).json()
    assert targets["input_version_number"] == 2 and targets["saved_sessions"] == []
    assert client.get(f"/tutor-sessions/{session['id']}").json()["is_current"] is False
    assert runner.calls == []


def test_photo_visual_notes_reach_tutor_from_confirmed_version(tutor):
    _, app, client, runner, _ = tutor
    image = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
    uploaded = client.post('/submissions/photo', files={
        'files': ('graph.png', image.getvalue(), 'image/png'),
    })
    assert uploaded.status_code == 201
    ident = uploaded.json()['id']
    app.state.ocr_jobs.pipeline_factory = PhotoPipeline
    assert client.post(f'/submissions/{ident}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)

    target = '다음 그래프에서 점의 높이를 구하여라.'
    notes = '세로축의 눈금 한 칸은 2이고 점은 원점에서 위로 네 칸이에요.'
    confirmed = client.post(f'/submissions/{ident}/confirm', json={
        'content_text': f'{target}\n\n[사진에서 확인한 조건]\n{notes}',
        'expected_version_number': 1,
    })
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{ident}/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'],
        'target_text': target,
    })
    assert started.status_code == 201, started.text

    def check_conditions(problem, *_args):
        assert problem['visual_context'] == {'kind': '그래프', 'confirmed_conditions': notes}

    runner.hook = check_conditions
    response = client.post(f"/tutor-sessions/{started.json()['id']}/turns", json=turn())
    assert response.status_code == 200, response.text
    assert len(runner.calls) == 1


@pytest.mark.parametrize(
    ('target', 'notes', 'work', 'incorrect', 'correct', 'hint_term', 'scaffold_term', 'answer_term', 'type_code',
     'equivalent'),
    (
        (r'오른쪽 그림과 같이 일차함수 $y=\frac{1}{2}x$의 그래프가 선분 AB와 만나는 점을 P라 하자. '
         r'\( \overrightarrow{OA} = \overrightarrow{OB} \)이고, \( \triangle AOB \)의 넓이가 18일 때 점 P의 좌표는?',
         'O는 원점이고 A는 y축의 양의 부분, B는 x축의 양의 부분에 있다. '
         '선분 OA와 OB의 길이는 같아 OA=OB이다. 삼각형 AOB의 넓이는 18이다.',
         ('t²/2=18', 't^2=36', 't=6', 'A=(0,6)', 'B=(6,0)', 'AB:x+y=6'),
         'P=(6,3)', 'P=(4,2)', '공통 길이', 'x+y=6', 'P=(4, 2)', LINE_INTERSECTION,
         '두 일차방정식 2x+2y=12, x-2y=0의 그래프의 교점의 좌표를 구하여라.'),
        ('그림에서 직선 y=x/3과 선분 AB의 교점 P의 좌표를 구하여라. '
         'OA와 OB의 길이가 같고 삼각형 AOB의 넓이는 32이다.',
         'O=(0,0)이고 A와 B는 각각 양의 y축과 양의 x축에 있다. '
         '선분 OA의 길이와 선분 OB의 길이가 같다. 삼각형 AOB의 넓이는 32이다.',
         ('t²/2=32', 't^2=64', 't=8', 'A=(0,8)', 'B=(8,0)', 'AB:x+y=8'),
         'P=(9,3)', 'P=(6,2)', '공통 길이', 'x+y=8', 'P=(6, 2)', LINE_INTERSECTION,
         '두 일차방정식 2x+2y=16, x-3y=0의 그래프의 교점의 좌표를 구하여라.'),
        ('오른쪽 표는 100 m 달리기 기록을 조사하여 나타낸 도수분포표이다. '
         '16초 이상 18초 미만인 계급에 속하는 학생이 전체의 40%일 때, 전체 학생은 몇 명인지 구하시오.',
         '16초 이상 18초 미만인 계급의 도수는 12명',
         ('40%x=12',), '4.8명', '30명', '40%', '무엇으로 나눌까요', '전체는 30명', FREQUENCY_TOTAL_TYPE,
         '도수분포표에서 어떤 계급의 도수가 12이고 이 계급의 상대도수가 0.4일 때, 도수의 총합을 구하여라.'),
        ('다음은 어느 중학교 학생들의 몸무게를 조사하여 나타낸 도수분포표이다. '
         '몸무게가 50 kg 이상 70 kg 미만인 학생은 전체의 몇 %인가?',
         '30~40:14\n?~50:25\n50~60:A\n60~70:4\n70~80:1\n합계:50',
         ('구간=50~60,60~70', 'A=6', '구간도수=10'), '10/50*100=25%', '10/50=20%',
         '계급', '100', '20%', FREQUENCY_PERCENTAGE_TYPE,
         '다음 도수분포표를 보고 50kg 이상 70kg 미만인 학생은 전체의 몇 %인지 구하여라.\n'
         '30~40: 14\n40~50: 25\n50~60: A\n60~70: 4\n70~80: 1\n합계: 50'),
        (r'오른쪽 그림은 반비례 관계를 나타내는 식 \( y=\frac{a}{x} \)의 그래프이다. '
         r'이때 \(a-b\)의 값은? (단, \(a\)는 상수이다.)',
         '오른쪽 점은 (6,4)\n왼쪽 점은 (-8,b)',
         ('a=6*4', '-8b=24', 'b=-3'), 'a-b=21', 'a-b=24-(-3)=27',
         '좌표', '부호', 'a-b=27', RECIPROCAL_POINT_TYPE,
         '함수 y=a/x의 그래프가 두 점 A(6,4),B(-8,b)를 지날 때, a-b의 값을 구하여라.'),
    ),
)
def test_confirmed_photo_problem_reuses_verifier_through_student_api(
    tutor, monkeypatch, target, notes, work, incorrect, correct, hint_term, scaffold_term, answer_term, type_code,
    equivalent, approved_visual_type,
):
    _, app, client, _, _ = tutor
    approved_visual_type(type_code)

    class NoModel:
        def generate(self, *_args):
            pytest.fail('확인된 사진 문제에는 검증된 힌트와 해설을 사용해야 합니다.')

    def verified_runner(_runner, problem, state, events, request):
        return run_turn(problem, state, events, request, model_client=NoModel())

    monkeypatch.setattr(Runner, '__call__', verified_runner)
    image = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
    uploaded = client.post('/submissions/photo', files={
        'files': ('confirmed-photo.png', image.getvalue(), 'image/png'),
    })
    assert uploaded.status_code == 201
    ident = uploaded.json()['id']
    app.state.ocr_jobs.pipeline_factory = PhotoPipeline
    assert client.post(f'/submissions/{ident}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)

    def start_with_version(confirmed_text, expected_version):
        confirmed = client.post(f'/submissions/{ident}/confirm', json={
            'content_text': confirmed_text, 'expected_version_number': expected_version,
        })
        assert confirmed.status_code == 200, confirmed.text
        version = confirmed.json()['latest_input']['version_number']
        started = client.post(f'/submissions/{ident}/tutor-sessions', json={
            'expected_input_version_number': version, 'target_text': target,
        })
        assert started.status_code == 201, started.text
        assert started.json()['source_text'] == confirmed_text
        return started.json()['id'], version

    def take_turn(session_id, revision, intent, lines=()):
        request = turn(f'visual-request-{revision}', revision=revision, intent=intent)
        request['steps'] = [{'id': f's{index}', 'text': line} for index, line in enumerate(lines, 1)]
        response = client.post(f'/tutor-sessions/{session_id}/turns', json=request)
        assert response.status_code == 200, response.text
        saved = response.json()
        event = saved['events'][-1]['response']
        return event, saved['revision']

    initial, version = start_with_version(target, 1)
    blocked, _ = take_turn(initial, 0, 'answer')
    assert blocked['action'] == 'ask_confirmation'
    assert not blocked['tool_supported']
    assert answer_term not in blocked['message']
    assert client.get(f'/tutor-sessions/{initial}/learning-availability').json()['available'] is False

    if type_code == LINE_INTERSECTION:
        partial_notes = notes.partition('삼각형 AOB의 넓이')[0].rstrip()
        partial, version = start_with_version(target + '\n\n[사진에서 확인한 조건]\n' + partial_notes, version)
        missing, _ = take_turn(partial, 0, 'hint')
        assert missing['action'] == 'ask_confirmation'
        assert missing['message'] == '원본에서 삼각형 AOB의 넓이 확인해 주세요.'

    session, _ = start_with_version(target + '\n\n[사진에서 확인한 조건]\n' + notes, version)
    preview = client.get(f'/submissions/{ident}/tutor-targets').json()
    assert preview['work_instruction'] and not preview['choices']
    saved_session = client.get(f'/tutor-sessions/{session}').json()
    assert saved_session['target_text'] == target and saved_session['target_selection']['normalized_text'] is None
    assert client.post(f'/tutor-sessions/{initial}/learning-path', json={}).status_code == 409
    hint, revision = take_turn(session, 0, 'hint')
    assert hint['tool_supported'] and hint['source'] == 'verified_first_hint'
    assert hint_term in hint['message'] and answer_term not in hint['message']

    if type_code == FREQUENCY_PERCENTAGE_TYPE:
        wrong_range, revision = take_turn(session, revision, 'submit', ('구간=50~60,60~70,70~80',))
        assert wrong_range['verification']['first_error_step_id'] == 's1'
        assert wrong_range['verification']['steps'][0]['reason_code'] == 'frequency_range_mismatch'
        assert wrong_range['action'] == 'retry' and answer_term not in wrong_range['message']

    error, revision = take_turn(session, revision, 'submit', (*work, incorrect))
    assert error['action'] == 'retry'
    assert error['guidance']['kind'] == 'notice'
    assert error['verification']['first_error_step_id'] == f's{len(work) + 1}'
    assert all(row['judgement'] == 'correct' for row in error['verification']['steps'][:-1])
    if type_code == FREQUENCY_PERCENTAGE_TYPE:
        assert error['verification']['steps'][-1]['reason_code'] == 'frequency_percentage_mismatch'
    scaffold, revision = take_turn(session, revision, 'more_help', (*work, incorrect))
    assert scaffold['action'] == 'scaffold' and scaffold_term in scaffold['message']
    assert answer_term not in scaffold['message']
    fixed, revision = take_turn(session, revision, 'submit', (*work, correct))
    assert fixed['action'] == 'complete' and fixed['verification']['judgement'] == 'correct'
    answer, _ = take_turn(session, revision, 'answer')
    assert answer['source'] == 'verified_answer' and answer_term in answer['message']

    # 사진에서 세운 식을 표기만 바꾼 문항은 새 독립 풀이의 후보가 될 수 없다.
    items, catalog_error = learning_catalog.load_catalog()
    sample = next(item for item in items if item['type_code'] == type_code)
    duplicate = dict(sample, id='equivalent-photo', source_id='equivalent-photo',
                     source_question_id='equivalent-photo', question_text=equivalent,
                     source_question_text=equivalent, target_text=equivalent)
    monkeypatch.setattr(learning_catalog, 'load_catalog', lambda _bank: ([duplicate, *items], catalog_error))

    clock = datetime(2026, 12, 2, tzinfo=timezone.utc)
    monkeypatch.setattr(learning_paths, '_now', lambda now=None: now or clock)
    available = client.get(f'/tutor-sessions/{session}/learning-availability')
    assert available.status_code == 200 and available.json()['available'] is True
    response = client.post(f'/tutor-sessions/{session}/learning-path', json={})
    assert response.status_code == 200, response.text
    path = response.json()
    assert path['type']['code'] == type_code
    path_url = f'/learning-paths/{path["id"]}'
    families = set()
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled' and path['review_due_at']
            assert client.get(path_url).json()['review_due_at'] == path['review_due_at']
            clock += timedelta(days=2)
        following = client.post(path_url + '/next', json={'expected_revision': path['revision']})
        assert following.status_code == 200, following.text
        path = following.json()
        assert path['phase'] == mode
        activity = path['history'][-1]
        assert activity['catalog_item_id'] != 'equivalent-photo' and activity['is_new_question']
        families.add(activity['source_question_id'])
        attempt = client.get(f'/tutor-sessions/{path["active_session_id"]}').json()
        prepared = prepare_target(attempt['target_text'])
        assert prepared.learning_type_code == type_code
        assert attempt['target_selection']['normalized_text'] is None
        if isinstance(prepared.problem, FrequencyTableTotal):
            bare = str(prepared.problem.answer)
            lines = (f'{prepared.problem.count}÷({prepared.problem.ratio})={bare}',)
        elif isinstance(prepared.problem, FrequencyTablePercentage):
            bare = f'{prepared.problem.answer}%'
            lines = (f'{prepared.problem.subtotal}/{prepared.problem.total}={bare}',)
        elif isinstance(prepared.problem, ReciprocalPointProblem):
            problem = prepared.problem
            bare = str(problem.answer)
            product = f'a=({problem.x})*({problem.y})'
            lines = (product,) if problem.other_x is None else (
                product, f'({problem.other_x})*b={problem.variable_value}', bare,
            )
        elif isinstance(prepared.problem, FunctionTask):
            from app.tutor.adaptive_m1_proofs import checked_solution
            lines = checked_solution(attempt['target_text'], type_code)
            assert lines
            bare = lines[-1]
        else:
            x, y = prepared.problem.answers
            bare = f'({x},{y})'
            lines = (*prepared.problem.equations, bare)
        if mode == 'practice':
            waiting, revision = take_turn(attempt['id'], 0, 'hint', lines)
            assert waiting['action'] == 'request_attempt'
            assert client.get(path_url).json()['history'][-1]['status'] == 'active'
        else:
            partial, revision = take_turn(attempt['id'], 0, 'submit', (bare,))
            assert partial['action'] == 'continue'
            assert partial['verification']['judgement'] == 'correct'
            assert client.get(path_url).json()['history'][-1]['status'] == 'active'
        same_mode_result, _ = take_turn(attempt['id'], revision, 'submit', lines)
        assert same_mode_result['action'] == 'complete'
        assert same_mode_result['verification']['judgement'] == 'correct'
        path = client.get(path_url).json()
    assert len(families) == 3
    assert [activity['outcome']['code'] for activity in path['history']] == [
        'practice_complete', 'independent_pass', 'review_pass',
    ]


def test_turn_releases_database_lock_and_replay_does_not_call_model(tutor):
    database, _, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE tutor_write_probe(value INTEGER)")
        connection.commit()

    def write_during_model(*_args):
        # 모델 호출 중 별도 연결에서 즉시 커밋할 수 있어야 한다.
        with closing(sqlite3.connect(database, timeout=0.1)) as connection:
            connection.execute("INSERT INTO tutor_write_probe VALUES (1)")
            connection.commit()

    runner.hook = write_during_model
    body = turn()
    response = client.post(endpoint + "/turns", json=body)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["revision"] == 1 and len(saved["events"]) == 1
    assert client.post(endpoint + "/turns", json=body).json() == saved
    assert client.get(endpoint).json() == saved
    assert client.post(endpoint + "/turns", json={**body, "student_text": "다른 내용"}).status_code == 409
    assert client.post(endpoint + "/turns", json=turn("tutor-request-stale")).status_code == 409
    assert len(runner.calls) == 1
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM tutor_write_probe").fetchone() == (1,)
    assert client.post("/auth/logout").status_code == 204
    login(client, register=False)
    assert client.get(endpoint).json() == saved
    assert len(runner.calls) == 1


def test_pending_duplicate_is_observable_and_does_not_run_twice(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    entered, release = Event(), Event()

    def wait_for_release(*_args):
        entered.set()
        assert release.wait(timeout=10)

    runner.hook = wait_for_release
    body = turn()
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(client.post, endpoint + "/turns", json=body)
        try:
            assert entered.wait(timeout=10)
            duplicate = client.post(endpoint + "/turns", json=body)
            assert duplicate.status_code == 202, duplicate.text
            assert duplicate.json()["pending_request"]["request_id"] == body["request_id"]
            assert duplicate.json()["events"] == []
            assert client.post(endpoint + "/turns", json=turn("tutor-other-pending")).status_code == 409
            assert len(runner.calls) == 1
        finally:
            release.set()
        completed = first.result(timeout=10)
    assert completed.status_code == 200, completed.text
    assert len(completed.json()["events"]) == 1


def test_changed_source_during_model_does_not_publish_old_response(tutor):
    database, _, client, runner, owner = tutor
    ident = problem(client)
    session = start(client, ident)
    endpoint = f"/tutor-sessions/{session['id']}"

    def edit_during_model(*_args):
        with submission_connection(database, write=True) as connection:
            save_student_input_version(connection, submission_id=ident, owner_id=owner,
                                       content_text="x+1=8", expected_version_number=1)

    runner.hook = edit_during_model
    response = client.post(endpoint + "/turns", json=turn())
    assert response.status_code == 409, response.text
    saved = client.get(endpoint).json()
    assert saved["is_current"] is False
    assert saved["events"] == [] and saved["revision"] == 0
    assert saved["pending_request"]["status"] == "stale"
    assert client.post(endpoint + "/turns", json=turn()).status_code == 409
    assert len(runner.calls) == 1


def test_failed_request_preserves_input_and_same_key_retry_counts_once(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"

    def fail_once(*_args):
        if len(runner.calls) == 1:
            raise TimeoutError("검사용 시간 초과")

    runner.hook = fail_once
    body = turn(intent="submit")
    assert client.post(endpoint + "/turns", json=body).status_code == 503
    failed = client.get(endpoint).json()
    assert failed["revision"] == 0 and failed["state"]["attempts"] == 0
    assert failed["events"] == []
    assert failed["pending_request"]["status"] == "failed"
    assert failed["pending_request"]["student_text"] == body["student_text"]
    retried = client.post(endpoint + "/turns", json=body)
    assert retried.status_code == 200, retried.text
    assert retried.json()["revision"] == 1 and retried.json()["state"]["attempts"] == 1
    assert len(retried.json()["events"]) == 1 and len(runner.calls) == 2
    assert client.post(endpoint + "/turns", json=body).json() == retried.json()
    assert len(runner.calls) == 2


def test_running_retry_takes_priority_over_later_failed_request(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    first_body = turn("tutor-failed-first")
    later_body = turn("tutor-failed-later")

    def fail_request(*_args):
        raise TimeoutError("검사용 시간 초과")

    runner.hook = fail_request
    assert client.post(endpoint + "/turns", json=first_body).status_code == 503
    assert client.post(endpoint + "/turns", json=later_body).status_code == 503
    entered, release = Event(), Event()

    def wait_for_release(*_args):
        entered.set()
        assert release.wait(timeout=10)

    runner.hook = wait_for_release
    with ThreadPoolExecutor(max_workers=1) as executor:
        retry = executor.submit(client.post, endpoint + "/turns", json=first_body)
        try:
            assert entered.wait(timeout=10)
            # 생성 순서가 늦은 실패보다 실제 실행 중인 재시도를 보여야 한다.
            current = client.get(endpoint).json()
            assert current["pending_request"]["request_id"] == first_body["request_id"]
            assert current["pending_request"]["status"] == "running"
            duplicate = client.post(endpoint + "/turns", json=first_body)
            assert duplicate.status_code == 202, duplicate.text
            assert duplicate.json()["pending_request"]["request_id"] == first_body["request_id"]
            assert len(runner.calls) == 3
        finally:
            release.set()
        completed = retry.result(timeout=10)

    assert completed.status_code == 200, completed.text
    saved = client.get(endpoint).json()
    assert saved["revision"] == 1
    assert saved["pending_request"] is None
    assert [event["request_id"] for event in saved["events"]] == [first_body["request_id"]]
    assert len(runner.calls) == 3


MULTI_QUESTION = r'''다음 방정식을 풀어라.
(1) \(\frac{4}{3}x-3=x+6\)
(2) \(\frac{1}{4}x-\frac{1}{2}=-\frac{2}{5}x+2\)
(3) \(\frac{2}{3}x-\frac{1}{6}=\frac{3}{2}x\)'''


def confirmed_multi_problem(client, text=MULTI_QUESTION):
    response = client.post('/submissions/text', json={'content_text': text})
    assert response.status_code == 201
    ident = response.json()['id']
    assert client.post(f'/submissions/{ident}/confirm', json={
        'content_text': text, 'expected_version_number': 1}).status_code == 200
    return ident



def test_grouped_items_preserve_source_and_keep_cookie_ownership(tutor):
    _, app, client, runner, _ = tutor
    ident = confirmed_multi_problem(client)
    endpoint = f'/submissions/{ident}/tutor-targets'
    preview = client.get(endpoint)
    assert preview.status_code == 200, preview.text
    value = preview.json()
    assert value['submission_id'] == ident and value['input_version_number'] == 1
    assert value['status'] == 'open_problem' and value['choices'] == []
    assert len(value['question_items']) == 3
    body = {'expected_input_version_number': 1, 'target_text': MULTI_QUESTION}
    # Internal item IDs cannot be used to silently drop other required tasks.
    for number in (1, 2, 9):
        rejected = client.post(f'/submissions/{ident}/tutor-sessions',
            json={**body, 'target_choice_id': f'subquestion-{number}'})
        assert rejected.status_code == 422
    selected = client.post(f'/submissions/{ident}/tutor-sessions', json=body)
    assert selected.status_code == 201, selected.text
    session = selected.json()
    assert session['source_text'] == session['target_text'] == MULTI_QUESTION
    assert session['can_submit'] and len(session['target_selection']['question_items']) == 3
    assert client.post(f'/submissions/{ident}/tutor-sessions', json=body).json()['id'] == session['id']
    with TestClient(app) as other:
        assert other.get(endpoint).status_code == 401
        assert other.get(f"/tutor-sessions/{session['id']}").status_code == 401
        login(other, 'target-other@example.com')
        assert other.get(endpoint).status_code == 404
        assert other.get(f"/tutor-sessions/{session['id']}").status_code == 404
    assert runner.calls == []


@pytest.mark.parametrize('split_item', [False, True])
def test_legacy_whole_exercise_resumes_without_changing_its_history(tutor, split_item):
    database, _, client, runner, owner = tutor
    ident = confirmed_multi_problem(client)
    # 수정 전 저장 형식의 세션과 공개 이력을 임시 DB에 그대로 재현한다.
    from app.tutor.session_service import initial_state
    target = '(4/3)*x-3=x+6' if split_item else MULTI_QUESTION
    with submission_connection(database, write=True) as connection:
        version_id = connection.execute('SELECT id FROM problem_input_versions WHERE submission_id=?', (ident,)).fetchone()[0]
        problem_json = {'source_text': MULTI_QUESTION, 'target_text': target,
                        'input_version_number': 1, 'input_kind': 'text', 'subject': 'mathematics'}
        if split_item:
            problem_json.update(target_input_text=target, target_choice_id='subquestion-1')
        cursor = connection.execute('''INSERT INTO tutor_sessions(submission_id,input_version_id,
            subject,target_text,target_sha256,problem_json,state_json) VALUES(?,?,?,?,?,?,?)''',
            (ident, version_id, 'mathematics', target, hashlib.sha256(target.encode()).hexdigest(),
             json.dumps(problem_json), json.dumps(initial_state())))
        old_id = cursor.lastrowid
        request = turn('legacy-multi-001')
        response = {'action': 'guide', 'message': '양변에 3을 곱해 보세요.', 'verification': None}
        connection.execute('''INSERT INTO tutor_turns(session_id,request_id,request_sha256,
            expected_revision,request_json,status,lease_token,lease_expires_at,response_json,state_after_json)
            VALUES(?,?,?,?,?,'completed',?,0,?,?)''', (old_id, request['request_id'], 'legacy', 0,
            json.dumps(request), 'legacy', json.dumps(response), json.dumps(initial_state())))
    legacy = client.get(f'/tutor-sessions/{old_id}').json()
    assert legacy['is_current'] is True and legacy['can_submit'] is (not split_item)
    if split_item:
        assert client.post(f'/tutor-sessions/{old_id}/turns', json=turn()).status_code == 409
    else:
        assert legacy['target_selection']['status'] == 'open_problem'
        assert len(legacy['target_selection']['question_items']) == 3
    assert len(legacy['events']) == 1
    recovered = client.post(f'/submissions/{ident}/tutor-sessions', json={
        'expected_input_version_number': 1, 'target_text': MULTI_QUESTION})
    assert recovered.status_code == 201, recovered.text
    current = recovered.json()
    assert current['target_text'] == MULTI_QUESTION and current['can_submit']
    assert len(current['target_selection']['question_items']) == 3
    if split_item:
        assert current['id'] != old_id and current['events'] == []
    else:
        assert current['id'] == old_id and current['events'] == legacy['events']
    assert client.get(f'/tutor-sessions/{old_id}').json() == legacy
    assert runner.calls == []



def test_selected_independent_fraction_work_is_verified_without_calling_the_model(tutor):
    database, _, client, _, _ = tutor
    class NoModel:
        def generate(self, *_args):
            raise AssertionError('완성한 풀이 검산에서 모델을 호출하면 안 됩니다.')
    def exact_runner(problem, state, events, request):
        return run_turn(problem, state, events, request, model_client=NoModel())
    source = ('1\n다음 방정식을 풀어라. \\(\\frac{4}{3}x-3=x+6\\)\n'
              '2\n다음 방정식을 풀어라. \\(2x=8\\)')
    ident = confirmed_multi_problem(client, source)
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=exact_runner)) as checked:
        login(checked, register=False)
        targets = checked.get(f'/submissions/{ident}/tutor-targets').json()['choices']
        assert len(targets) == 2
        started = checked.post(f'/submissions/{ident}/tutor-sessions', json={
            'expected_input_version_number': 1, 'target_text': targets[0]['display_text'],
            'target_choice_id': targets[0]['id']})
        assert started.status_code == 201, started.text
        session = started.json()
        body = {**turn('fraction-complete-001', intent='submit'), 'student_text': '', 'steps': [
            {'id': 's1', 'text': '4x-9=3x+18', 'state': 'active'},
            {'id': 's2', 'text': 'x=27', 'state': 'active'}]}
        result = checked.post(f"/tutor-sessions/{session['id']}/turns", json=body)
        assert result.status_code == 200, result.text
        assert result.json()['state']['solved'] is True
        response = result.json()['events'][-1]['response']
        assert response['model'] is None and response['verification']['judgement'] == 'correct'
        assert result.json()['target_text'] == '(4/3)*x-3=x+6'
