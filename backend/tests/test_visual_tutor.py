from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.db import tutor_sessions
from app.db.submissions import submission_connection
from app.ocr.problem_package import build_problem_package, package_archive, solver_images
from app.ocr.layout_conversion import convert_detections
from app.ocr.terra import MODEL, TerraVisionClient, TerraVisionError
from app.ocr.trained import TextImageOCRPipeline
from app.tutor.session_model import TutorModelError
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_input import attach_visual_package
from app.tutor.visual_solver import SCHEMA, TerraVisualSolver, input_key
from app.tutor.visual_service import public_state
from app.tutor.visual_policy import numeric_checks
from test_tutor_api import login, tutor  # Reuse the real cookie/database fixture.


TEXT = "오른쪽 그림의 직사각형 ABCD에서 선분 AB의 길이를 구하여라."


def photo():
    image = Image.new("RGB", (200, 160), "red")
    image.paste("blue", (100, 0, 200, 160))
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def ocr_result():
    return {"status": "needs_review", "text": TEXT, "rotation_ccw": 0, "issues": [],
            "layout_detection": {"status": "detected", "layout": {
                "image_size": [200, 160], "regions": [
                    {"id": "drawing", "kind": "figure", "bbox": [0, 0, 100, 160], "reading_order": 0},
                    {"id": "number-line", "kind": "graph", "bbox": [100, 0, 200, 160], "reading_order": 1},
                ]}}}


def problem():
    pack = build_problem_package(photo(), ocr_result(), package_id="test")
    pack["input_version_number"] = 1
    value = {"target_text": TEXT, "source_text": TEXT, "input_kind": "photo",
             "input_version_number": 1, "target_confirmed": True, "subject": "mathematics"}
    attach_visual_package(value, {"input_kind": "photo", "problem_package": pack})
    value["_visual_images"] = solver_images(photo(), pack)
    return value


def result(context, *, message="그림의 직각 표시와 주어진 길이를 먼저 찾아볼까요?"):
    active = [step for step in context["steps"] if step["state"] == "active" and step["text"].strip()]
    return {
        "solution": {"status": "ready", "problem_summary": "직사각형의 변 길이 문제",
                     "solution_summary": "주어진 길이와 직사각형의 성질로 AB=12를 얻습니다.",
                     "conditions": [{"id": "c1", "statement": "CD = 6", "source": "image", "image_id": "source",
                                     "evidence": "CD 전체에 붙은 치수선의 6", "bbox": [0.1, 0.1, 0.9, 0.9], "uncertain": False},
                                    {"id": "c2", "statement": "M은 CD의 중점", "source": "text", "image_id": None,
                                     "evidence": "본문의 중점 조건", "bbox": None, "uncertain": False}],
                     "derived_conditions": [{"id": "d1", "statement": "DM = 3", "depends_on": ["c1", "c2"]}],
                     "final_answer": "AB=12", "uncertain": [], "goals": [
                         {"id": "g1", "goal": "주어진 길이 확인", "hint": "같은 길이 표시를 찾아보세요.",
                          "explanation": "AB의 길이는 12입니다.", "image_ids": ["source"], "condition_ids": ["c1"]},
                         {"id": "g2", "goal": "관계 적용", "hint": "변 사이의 관계를 식으로 써 보세요.",
                          "explanation": "직사각형의 마주 보는 변을 비교합니다.", "image_ids": ["source"], "condition_ids": ["d1"]},
                     ]},
        "review": {"judgement": "correct" if context["has_work"] else "undetermined",
                   "completion": "incomplete" if context["has_work"] else "no_work",
                   "current_goal_id": "g1", "next_goal_id": "g2", "first_error_step_id": None,
                   "steps": [{"step_id": step["id"], "judgement": "correct", "reason": "그림 조건과 비교한 AI 의견입니다.",
                              "image_ids": ["source"], "condition_ids": ["c1"],
                              "role": "work", "superseded_by_step_id": None} for step in active]},
        "diagnosis": {"error_kind": "none", "step_id": None, "condition_ids": [], "student_interpretation": None,
                      "concept_id": None, "concept_name": None, "reason": "개념 이해를 단정할 근거가 없습니다.",
                      "check_question": None, "check_id": None, "check_judgement": "not_answered"},
        "guidance": {action: message for action in ("first_hint", "guide", "error_hint", "scaffold", "next_step")},
        "message": message,
    }


class Solver:
    def __init__(self, message=None):
        self.contexts, self.problems, self.message = [], [], message

    def generate(self, problem, context):
        self.problems.append(deepcopy(problem))
        self.contexts.append(deepcopy(context))
        value = result(context, **({"message": self.message} if self.message else {}))
        return {"result": value, "model": MODEL, "usage": {"input_tokens": 100, "output_tokens": 50}}


def request(intent="hint", steps=(), text=""):
    return {"intent": intent, "steps": list(steps), "student_text": text}


def test_flat_package_preserves_text_and_actual_crop_pixels_without_visual_transcription():
    package = build_problem_package(photo(), ocr_result(), package_id="test")
    assert "visual_facts" not in package and "visual_readings" not in package
    with ZipFile(BytesIO(package_archive(photo(), package))) as archive:
        assert set(archive.namelist()) == {"problem.json", "figure-1.png"}
        contract = json.loads(archive.read("problem.json"))
        assert contract["problem_text"] == TEXT
        assert [item["image_ref"] for item in contract["visuals"]] == ["figure-1.png"]
        with Image.open(BytesIO(archive.read('figure-1.png'))) as crop:
            assert crop.size == (200, 160)
            assert crop.getpixel((20, 20)) == (255, 0, 0)
            assert crop.getpixel((120, 20)) == (0, 0, 255)


@pytest.mark.parametrize("label", ["number_line", "construction"])
def test_number_lines_and_constructions_are_preserved_as_visual_crops(label):
    layout, _ = convert_detections({"boxes": [
        {"label": label, "coordinate": [20, 20, 180, 120], "score": .99},
    ]}, (200, 160))
    assert any(region.kind == "figure" for region in layout.regions)


def test_uncertain_input_and_provider_failure_do_not_publish_an_answer_or_mutate_state():
    class Uncertain(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["solution"].update(status="needs_confirmation", uncertain=["정답은 12입니다."])
            return generated

    state = initial_state()
    unclear = run_turn(problem(), state, [], request(), visual_client=Uncertain())
    assert unclear["response"]["action"] == "ask_confirmation"
    assert "12" not in unclear["response"]["message"]
    assert not unclear["state"]["answer_revealed"]

    class Failed(Solver):
        def generate(self, *_):
            raise TutorModelError("provider unavailable")

    with pytest.raises(TutorModelError):
        run_turn(problem(), state, [], request(), visual_client=Failed())
    assert state == initial_state()


def test_visual_request_contains_confirmed_text_all_images_and_structured_result():
    captured = []
    context = {"steps": [], "has_work": False, "selected_action": "first_hint"}

    class Transport:
        def generate_response(self, payload):
            captured.append(payload)
            return {"status": "completed", "model": MODEL,
                    "text": json.dumps(result(context)), "usage": {"input_tokens": 100}}

    problem_value = problem()
    problem_value["visual_problem_package"]["visual_conditions"] = [{
        "id": "condition-001", "image_id": "source", "image_ref": "figure-1.png",
        "kind": "segment_length", "target": "CD", "value": "6", "status": "candidate", "content_accuracy_verified": False}]
    generated = TerraVisualSolver(Transport()).generate(problem_value, context)
    assert generated["result"]["solution"]["final_answer"] == "AB=12"
    payload, = captured
    parts = payload["input"][0]["content"]
    assert TEXT in parts[0]["text"]
    assert len([part for part in parts if part["type"] == "input_image"]) == 1
    overview = json.loads(parts[1]['text'])
    assert overview['view_role'] == 'overview' and overview['bbox_in_overview'] == [0, 0, 1, 1]
    assert payload["text"]["format"]["strict"] is True and payload["store"] is False
    assert "visual_facts" not in parts[0]["text"]
    metadata = json.loads(parts[0]["text"])
    assert metadata["ocr_visual_conditions"][0]["target"] == "CD"
    assert metadata["ocr_visual_conditions"][0]["content_accuracy_verified"] is False


@pytest.mark.parametrize("update", [False, True])
def test_followup_reuses_solution_and_accepts_explicit_plan_corrections(update):
    value = problem()
    context = {"steps": [{"id": "s1", "state": "active", "text": "DM=3"}],
               "has_work": True, "selected_action": "guide"}
    base = result(context)
    context["previous_solution"] = deepcopy(base["solution"])
    replacement = deepcopy(base["solution"])
    replacement["solution_summary"] = "원본과 대조해 바로잡은 풀이 계획입니다."
    captured = []

    class Transport:
        def generate_response(self, payload):
            captured.append(payload)
            answer = {key: item for key, item in base.items() if key != "solution"}
            answer["solution_update"] = replacement if update else None
            return {"status": "completed", "model": MODEL, "text": json.dumps(answer), "usage": {"output_tokens": 250}}

    generated = TerraVisualSolver(Transport()).generate(value, context)
    assert generated["result"]["solution"] == (replacement if update else base["solution"])
    payload, = captured
    assert payload["text"]["format"]["name"] == "visual_tutor_followup"
    assert payload["text"]["verbosity"] == "low"
    assert payload["reasoning"]["effort"] == "medium"
    assert len([part for part in payload["input"][0]["content"] if part["type"] == "input_image"]) == 1
    assert context["previous_solution"] == base["solution"]


def test_unchanged_work_uses_saved_guidance_without_model_calls_and_edits_invalidate_it():
    class DistinctGuidance(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            if not context['has_work']:
                generated['result']['guidance']['scaffold'] = '중점에서 양 끝까지의 길이를 각각 표시해 보세요.'
            return generated

    solver = DistinctGuidance()
    value = problem()
    first = run_turn(value, initial_state(), [], request(), visual_client=solver)
    second = run_turn(value, first["state"], [], request(), visual_client=solver)
    assert len(solver.contexts) == 1
    assert second["response"]["action"] == "scaffold"
    assert second["response"]["message"] != first["response"]["message"]
    assert second["state"]["help_level"] == 2
    assert second["response"]["source"] == "saved_visual_turn"
    assert second["response"]["usage"]["total_tokens"] == 0
    assert second["response"]["usage"]["cache_hit"] is True
    assert "visual_solution" not in public_state(second["state"])
    third = run_turn(value, second["state"], [], request(), visual_client=solver)
    assert third["response"]["action"] == "request_attempt" and len(solver.contexts) == 1
    revealed = run_turn(value, second["state"], [], request("answer"), visual_client=solver)
    assert revealed["response"]["action"] == "answer" and revealed["state"]["answer_revealed"]
    assert len(solver.contexts) == 1

    edited = run_turn(value, second["state"], [], request("submit", [{"id": "s1", "state": "active", "text": "DM=3"}]), visual_client=solver)
    assert len(solver.contexts) == 2 and not edited["response"]["usage"].get("cache_hit")
    solver.message = "중점에서 양 끝점까지의 거리에는 어떤 관계가 있을까요?"
    followup = run_turn(value, edited["state"], [], request("more_help", [{"id": "s1", "state": "active", "text": "DM=3"}], text="이유가 궁금합니다"), visual_client=solver)
    assert len(solver.contexts) == 3
    assert followup["response"]["message"] == solver.message


@pytest.mark.parametrize("failure, expected", [
    ("quota", "insufficient_quota"), ("incomplete", "출력 토큰"), ("schema", "diagnosis:missing"),
    ("hint_schema", "guidance:missing"), ("reference", "알 수 없는 조건"),
])
def test_visual_failure_reports_safe_specific_reason(failure, expected):
    context = {"steps": [], "has_work": False, "selected_action": "first_hint"}
    if failure == "schema":
        # Only the review contract asks the provider to supply a diagnosis.
        context.update(has_work=True, selected_action="guide", steps=[{"id": "s1", "text": "DM=3", "state": "active"}])

    class Transport:
        def generate_response(self, payload):
            if failure == "quota":
                raise TerraVisionError("Terra API 요청에 실패했습니다. (HTTP 429, code=insufficient_quota)")
            if failure == "incomplete":
                return {"status": "incomplete", "model": MODEL, "incomplete_details": {"reason": "max_output_tokens"}}
            value = result(context)
            if failure == "schema":
                del value["diagnosis"]
            elif failure == "hint_schema":
                del value["guidance"]
            else:
                value["solution"]["goals"][0]["condition_ids"] = ["unknown-private-value"]
            return {"status": "completed", "model": MODEL, "text": json.dumps(value)}

    with pytest.raises(TutorModelError) as captured:
        TerraVisualSolver(Transport()).generate(problem(), context)
    assert expected in str(captured.value)
    assert "unknown-private-value" not in str(captured.value)


@pytest.mark.parametrize("failure", ["missing", "conflicting"])
def test_partial_or_conflicting_ai_line_reviews_are_saved_as_unknown_instead_of_503(failure):
    class Partial(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            review = generated["result"]["review"]
            review.update(judgement="correct", completion="complete")
            if failure == "missing":
                review["steps"].pop()
            else:
                review["steps"][-1]["judgement"] = "incorrect"
            generated["result"]["diagnosis"].update(error_kind="concept_application", concept_id="midpoint",
                                                    concept_name="중점", check_question="중점의 의미는 무엇인가요?")
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", [
        {"id": "s1", "text": "CD=6", "state": "active"},
        {"id": "s2", "text": "DM=3", "state": "active"},
    ]), visual_client=Partial())
    assert checked["response"]["action"] == "undetermined"
    assert checked["response"]["reason"] == "visual_partial_review"
    review = checked["response"]["visual_review"]
    assert review["judgement"] == "undetermined" and review["completion"] == "unknown"
    assert {step["step_id"] for step in review["steps"]} == {"s1", "s2"}
    assert checked["state"]["visual_learning"]["concepts"] == {}
    assert not checked["state"]["solved"] and not checked["state"]["independent_verified"]


def test_hint_cache_review_and_answer_use_existing_help_state_without_false_tool_proof():
    solver, original = Solver(), initial_state()
    hinted = run_turn(problem(), original, [], request(), visual_client=solver)
    assert original == initial_state()
    assert hinted["state"]["hint_count"] == 1
    assert hinted["state"]["visual_solution"]["schema_version"] == SCHEMA
    assert "AB=12" not in hinted["response"]["message"]
    reviewed = run_turn(problem(), hinted["state"], [], request("submit", [
        {"id": "s1", "text": "마주 보는 변의 길이는 같다.", "state": "active"},
        {"id": "old", "text": "잘못 쓴 줄", "state": "deleted"},
    ]), visual_client=solver)
    assert solver.contexts[-1]["previous_solution"] is not None
    assert reviewed["response"]["action"] == "work_confirmation"
    assert reviewed["response"]["visual_review"]["steps"][0]["step_id"] == "s1"
    assert reviewed["response"]["verification"]["judgement"] == "undetermined"
    assert not reviewed["state"]["solved"] and not reviewed["state"]["independent_verified"]
    answer = run_turn(problem(), reviewed["state"], [], request("answer"), visual_client=solver)
    assert answer["response"]["message"].startswith("AB=12")
    assert answer["state"]["answer_revealed"] is True


def test_changed_target_invalidates_cached_solution_and_final_answer_leaks_are_blocked():
    solver = Solver()
    first = run_turn(problem(), initial_state(), [], request(), visual_client=solver)
    changed = problem()
    changed["target_input_text"] = "다음 소문항의 넓이를 구하여라."
    assert input_key(changed) != input_key(problem())
    run_turn(changed, first["state"], [], request(), visual_client=solver)
    assert solver.contexts[-1]["previous_solution"] is None
    leaking = run_turn(problem(), initial_state(), [], request(), visual_client=Solver("정답은 12입니다."))
    assert leaking["response"]["action"] == "request_attempt"
    assert "12" not in leaking["response"]["message"]
    assert not leaking["state"]["answer_revealed"] and leaking["state"]["hint_count"] == 0


def test_wrong_image_and_unknown_step_reference_are_rejected():
    value = problem()
    value["_visual_images"][0]["data"] = b"different"
    with pytest.raises(TutorModelError):
        TerraVisualSolver(object()).generate(value, {"steps": [], "has_work": False})

    class Bad(Solver):
        def generate(self, problem, context):
            answer = super().generate(problem, context)
            answer["result"]["review"]["first_error_step_id"] = "missing-step"
            return answer

    with pytest.raises(TutorModelError):
        run_turn(problem(), initial_state(), [], request("submit", [
            {"id": "s1", "text": "DM=3", "state": "active"},
        ]), visual_client=Bad())


def test_assessment_ai_review_cannot_complete_independent_learning():
    value = problem()
    value["attempt_mode"] = "independent"
    reviewed = run_turn(value, initial_state(), [], request("submit", text="답은 12"), visual_client=Solver())
    assert reviewed["response"]["action"] == "undetermined"
    assert reviewed["response"]["visual_review"]["steps"] == []
    assert reviewed["state"]["hint_count"] == 0 and not reviewed["state"]["independent_verified"]


class DiagnosingSolver(Solver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        value = generated["result"]
        pending = context.get("pending_check")
        if pending and ("DM = 3" in str(context["steps"]) or "절반" in context.get("student_text", "")):
            value["diagnosis"].update(check_id=pending["id"], check_judgement="correct")
        elif context["has_work"]:
            value["review"].update(judgement="incorrect", first_error_step_id=context["steps"][0]["id"] if context["steps"] else None)
            for step in value["review"]["steps"]:
                step["judgement"] = "incorrect"
            value["diagnosis"].update(error_kind="visual_reading", step_id=value["review"]["first_error_step_id"],
                                      condition_ids=["c1", "c2"], student_interpretation="DM = 6",
                                      concept_id="midpoint", concept_name="중점의 의미",
                                      reason="전체 길이와 부분 길이의 해석 또는 중점 적용을 확인해야 합니다.",
                                      check_question="M이 CD의 중점일 때 DM은 CD의 몇 배인지 설명해 볼까요?")
        return generated


RECTANGLE_STEPS = [
    {"id": "s1", "text": "a는 기울기", "state": "active"},
    {"id": "s2", "text": "최소는 C, 최대는 A를 지나는 경우", "state": "active"},
    {"id": "s3", "text": "C(4,3)를 지날 때 기울기는 5", "state": "active"},
    {"id": "s4", "text": "C를 지날 때 a=1/2", "state": "active"},
    {"id": "s5", "text": "A를 지날 때 a=5/2", "state": "active"},
    {"id": "s6", "text": "1/2 < a < 5/2", "state": "active"},
    {"id": "s7", "text": "꼭짓점에서 만나는 경우도 포함할까?", "state": "active"},
    {"id": "s8", "text": "정답은 1/2 ≤ a ≤ 5/2", "state": "active"},
]


class RepairSolver(Solver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        review = generated["result"]["review"]
        review.update(judgement="incorrect", completion="complete", first_error_step_id="s3")
        by_id = {step["step_id"]: step for step in review["steps"]}
        for old, new in (("s3", "s4"), ("s6", "s8")):
            by_id[old].update(judgement="incorrect", superseded_by_step_id=new)
        by_id["s7"].update(role="question", judgement="undetermined")
        by_id["s8"]["role"] = "final_answer"
        generated["result"]["diagnosis"].update(error_kind="calculation", step_id="s3", reason="수정 전 계산의 오류입니다.")
        return generated


def test_repaired_errors_and_questions_do_not_block_tutoring_completion_or_trigger_more_hints():
    solver = RepairSolver()
    value = problem()
    original = deepcopy(RECTANGLE_STEPS)
    completed = run_turn(value, initial_state(), [], request("submit", original), visual_client=solver)
    response, state = completed["response"], completed["state"]
    assert response["action"] == "tutor_complete"
    assert response["visual_review"]["judgement"] == "incorrect"  # Literal historical work is retained.
    assert response["visual_review"]["current_judgement"] == "correct"
    assert response["visual_review"]["current_completion"] == "complete"
    assert response["visual_review"]["steps"][2]["superseded_by_step_id"] == "s4"
    assert response["visual_review"]["steps"][5]["superseded_by_step_id"] == "s8"
    assert response["visual_answer_review"]["judgement"] == "correct"
    assert response["visual_diagnosis"]["error_kind"] == "none"
    assert state["visual_tutoring"]["status"] == "completed"
    assert state["learning_status"] == "tutoring_complete_ai_review"
    assert not state["solved"] and not state["independent_verified"]
    assert len([item for item in state["visual_learning"]["evidence"] if item["kind"] == "corrected_error"]) == 2
    assert original == RECTANGLE_STEPS and state["last_steps"] == RECTANGLE_STEPS
    for intent in ("hint", "more_help", "submit"):
        again = run_turn(value, state, [], request(intent, RECTANGLE_STEPS), visual_client=solver)
        assert again["response"]["action"] == "tutor_complete"
        assert again["state"]["hint_count"] == state["hint_count"]
    assert len(solver.contexts) == 1

    changed = deepcopy(RECTANGLE_STEPS)
    changed[-1]["text"] = "정답을 다시 생각해 보겠습니다."
    reopened = run_turn(value, state, [], request("submit", changed), visual_client=Solver())
    assert reopened["state"]["visual_tutoring"]["status"] == "in_progress"
    unconfirmed = {**value, "target_confirmed": False}
    blocked = run_turn(unconfirmed, state, [], request("submit", RECTANGLE_STEPS), visual_client=solver)
    assert blocked["response"]["action"] == "ask_confirmation"
    assert blocked["state"]["visual_tutoring"]["status"] == "in_progress"


def test_a_correct_final_answer_does_not_erase_unrepaired_process_errors():
    class Unrepaired(RepairSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            for step in generated["result"]["review"]["steps"]:
                step["superseded_by_step_id"] = None
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", RECTANGLE_STEPS), visual_client=Unrepaired())
    assert checked["response"]["action"] == "retry"
    assert checked["state"]["hint_count"] == 0 and not checked["state"]["assisted"]
    assert "마지막 답에 이르는 과정" in checked["response"]["message"]
    assert "맞아요" not in checked["response"]["message"]
    assert checked["response"]["visual_answer_review"]["judgement"] == "correct"
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"


@pytest.mark.parametrize("target", ["missing", "s1", "s7", "s6"])
def test_invalid_correction_links_cannot_erase_current_errors(target):
    class BadLink(RepairSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["review"]["steps"][2]["superseded_by_step_id"] = target
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", RECTANGLE_STEPS), visual_client=BadLink())
    assert checked["response"]["visual_review"]["steps"][2]["superseded_by_step_id"] is None
    assert checked["response"]["visual_review"]["current_first_error_step_id"] == "s3"
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"


def test_answer_display_and_assessment_ai_review_are_not_tutoring_completion():
    for intent, mode in (("answer", "practice"), ("submit", "independent"), ("submit", "review")):
        value = problem()
        value["attempt_mode"] = mode
        checked = run_turn(value, initial_state(), [], request(intent, RECTANGLE_STEPS), visual_client=RepairSolver())
        assert checked["state"]["visual_tutoring"]["status"] != "completed"
        assert not checked["state"]["independent_verified"]


def test_only_a_correct_final_answer_without_work_is_not_tutoring_completion():
    class AnswerOnly(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["review"]["completion"] = "complete"
            generated["result"]["review"]["steps"][0]["role"] = "final_answer"
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "답: AB=12", "state": "active"}]), visual_client=AnswerOnly())
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"
    assert checked["response"]["action"] == "work_confirmation"


@pytest.mark.parametrize("fixed, completed", [("6/2=3", True), ("6/2=4", False)])
def test_numeric_correction_must_pass_existing_calculation_check(fixed, completed):
    class NumericRepair(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            review = generated["result"]["review"]
            review.update(judgement="incorrect", completion="complete", first_error_step_id="s1")
            review["steps"][0].update(judgement="incorrect", superseded_by_step_id="s2")
            review["steps"][-1]["role"] = "final_answer"
            generated["result"]["diagnosis"].update(error_kind="calculation", step_id="s1")
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", [
        {"id": "s1", "text": "6/2=6", "state": "active"},
        {"id": "s2", "text": fixed, "state": "active"},
        {"id": "s3", "text": "답: DM=3", "state": "active"},
    ]), visual_client=NumericRepair())
    assert (checked["state"]["visual_tutoring"]["status"] == "completed") == completed
    assert bool(checked["response"]["visual_review"]["steps"][0]["superseded_by_step_id"]) == completed
    assert not checked["state"]["independent_verified"]


def test_correction_of_previous_concept_error_updates_provisional_progress_without_mastery():
    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}]), visual_client=DiagnosingSolver())

    class Corrected(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            review = generated["result"]["review"]
            review.update(judgement="incorrect", completion="complete", first_error_step_id="s1")
            review["steps"][0].update(judgement="incorrect", superseded_by_step_id="s2")
            review["steps"][1]["role"] = "final_answer"
            generated["result"]["diagnosis"].update(error_kind="concept_application", step_id="s1",
                                                    concept_id="midpoint", concept_name="중점의 의미")
            return generated

    second = run_turn(problem(), first["state"], [], request("submit", [
        {"id": "s1", "text": "DM=6", "state": "active"}, {"id": "s2", "text": "DM=3", "state": "active"},
    ]), visual_client=Corrected())
    concept = second["state"]["visual_learning"]["concepts"]["midpoint"]
    assert concept["status"] == "provisional_progress" and concept["correction_count"] == 1
    assert not concept["verified"] and not second["state"]["independent_verified"]
    assert second["state"]["visual_learning"]["pending_check"] is None


def test_visual_conditions_error_candidate_closes_on_correct_work_without_optional_check_credit():
    solver = DiagnosingSolver()
    first = run_turn(problem(), initial_state(), [], request("submit", [
        {"id": "s1", "text": "DM = 6", "state": "active"},
    ], text="힌트가 필요해요"), visual_client=solver)
    assert first["response"]["action"] == "check_understanding"
    assert first["state"]["hint_count"] == 1 and first["state"]["assisted"]
    learning = first["state"]["visual_learning"]
    assert learning["concepts"]["midpoint"]["status"] == "needs_check"
    assert first["state"]["goal_concept_is_provisional"]
    assert first["response"]["visual_diagnosis"]["conditions"][0]["statement"] == "CD = 6"
    assert first["response"]["visual_diagnosis"]["student_interpretation"] == "DM = 6"
    assert first["state"]["visual_solution"]["solution"]["derived_conditions"][0]["statement"] == "DM = 3"
    assert not ({"visual_learning", "visual_diagnosis", "visual_solution"} & public_state(first["state"]).keys())

    corrected = request("submit", [{"id": "s1", "text": "DM = 6", "state": "active"}], text="DM = 3, CD의 절반입니다.")
    second = run_turn(problem(), first["state"], [], corrected, visual_client=solver)
    assert solver.contexts[-1]["pending_check"]["id"] == learning["pending_check"]["id"]
    assert second["response"]["action"] == "work_confirmation"
    concept = second["state"]["visual_learning"]["concepts"]["midpoint"]
    assert concept["status"] == "provisional_progress" and concept["check_count"] == 0
    assert not concept["verified"] and not second["state"]["solved"] and not second["state"]["independent_verified"]
    assert second["state"]["visual_learning"]["pending_check"] is None
    assert second["response"]["visual_understanding"][0]["status"] == "provisional_progress"
    repeated = run_turn(problem(), second["state"], [], corrected, visual_client=solver)
    assert repeated["state"]["visual_learning"]["concepts"]["midpoint"]["check_count"] == 0


def test_repeated_visual_error_uses_common_scaffold_policy_and_assessment_never_asks_a_hint():
    solver = DiagnosingSolver()
    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM = 6", "state": "active"}], text="힌트가 필요해요"), visual_client=solver)
    second = run_turn(problem(), first["state"], [], request("submit", [{"id": "s1", "text": "DM = 6입니다", "state": "active"}], text="힌트를 더 알려 주세요"), visual_client=solver)
    assert second["response"]["action"] == "scaffold" and second["state"]["help_level"] == 2
    value = problem()
    value["attempt_mode"] = "independent"
    assessment = run_turn(value, initial_state(), [], request("submit", [{"id": "s1", "text": "DM = 6", "state": "active"}]), visual_client=solver)
    assert assessment["response"]["action"] == "undetermined"
    assert "visual_diagnosis" not in assessment["response"] and assessment["state"]["hint_count"] == 0
    assert assessment["state"]["visual_learning"]["pending_check"] is None


def test_numeric_verifier_overrides_ai_opinion_without_certifying_geometry_or_concept():
    checked = run_turn(problem(), initial_state(), [], request("submit", [
        {"id": "s1", "text": "6/2=6", "state": "active"},
        {"id": "gone", "text": "2+2=5", "state": "deleted"},
    ]), visual_client=Solver())
    assert checked["response"]["action"] == "retry"
    assert checked["state"]["hint_count"] == 0 and not checked["state"]["assisted"]
    assert checked["response"]["reason"] == "numeric_calculation_error"
    assert checked["response"]["numeric_checks"] == [{"step_id": "s1", "judgement": "incorrect", "scope": "numeric_equality_only", "verified": True}]
    assert checked["response"]["visual_diagnosis"]["error_kind"] == "calculation"
    assert not checked["state"]["visual_learning"]["concepts"]
    assert checked["response"]["verification"]["judgement"] == "undetermined"
    assert numeric_checks([], r"\(6 \div 2 = 3\)")[0]["judgement"] == "correct"
    assert numeric_checks([{ "id": "x", "text": "DM=6", "state": "active"}]) == []
    assert numeric_checks([], "1/0=3") == []


def test_uncertain_visual_reading_does_not_blame_student_or_update_understanding():
    class Uncertain(DiagnosingSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["solution"]["conditions"][0]["uncertain"] = True
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}]), visual_client=Uncertain())
    assert checked["response"]["action"] == "ask_confirmation"
    assert checked["state"]["visual_learning"]["concepts"] == {}
    assert checked["state"]["visual_learning"]["pending_check"] is None


def test_leaking_check_question_is_not_issued_or_kept_as_pending():
    class Leaking(DiagnosingSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["diagnosis"]["check_question"] = "정답은 12입니다. 이해했나요?"
            return generated

    checked = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="힌트가 필요해요"), visual_client=Leaking())
    assert checked["response"]["action"] == "request_attempt"
    assert "12" not in checked["response"]["message"]
    assert checked["state"]["visual_learning"]["pending_check"] is None


def test_ambiguous_error_asks_a_diagnostic_question_without_inventing_a_concept_deficit():
    class Ambiguous(DiagnosingSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["diagnosis"].update(error_kind="insufficient_evidence", concept_id=None, concept_name=None,
                                                    check_question="그림의 6은 어느 두 점 사이의 길이인가요?")
            return generated

    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="힌트가 필요해요"), visual_client=Ambiguous())
    assert first["response"]["action"] == "check_understanding"
    assert first["state"]["visual_learning"]["pending_check"]["concept_id"] is None
    assert first["state"]["visual_learning"]["concepts"] == {}
    second = run_turn(problem(), first["state"], [], request("submit", text="CD의 길이이고 DM은 절반입니다"), visual_client=DiagnosingSolver())
    assert second["state"]["visual_learning"]["pending_check"] is None
    assert second["state"]["visual_learning"]["evidence"][-1]["kind"] == "check_response"
    assert second["response"]["visual_check"] == {"judgement": "correct", "verified": False}
    assert second["state"]["visual_learning"]["concepts"] == {}


def test_unrelated_or_forged_check_response_does_not_increase_understanding():
    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="힌트가 필요해요"), visual_client=DiagnosingSolver())

    class Forged(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["diagnosis"].update(check_id="unissued-check", check_judgement="correct")
            return generated

    second = run_turn(problem(), first["state"], [], request("submit", text="다른 내용"), visual_client=Forged())
    learning = second["state"]["visual_learning"]
    assert learning["concepts"]["midpoint"]["check_count"] == 0
    assert learning["pending_check"]["id"] == first["state"]["visual_learning"]["pending_check"]["id"]


def test_incorrect_check_response_records_recheck_without_claiming_a_concept_deficit():
    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="힌트가 필요해요"), visual_client=DiagnosingSolver())

    class WrongAnswer(DiagnosingSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["diagnosis"].update(check_id=context["pending_check"]["id"], check_judgement="incorrect")
            return generated

    second = run_turn(problem(), first["state"], [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="CD의 두 배입니다."), visual_client=WrongAnswer())
    concept = second["state"]["visual_learning"]["concepts"]["midpoint"]
    assert concept["status"] == "recheck_needed" and concept["check_count"] == 1
    assert not concept["verified"] and not second["state"]["solved"]


def test_changed_target_discards_previous_pending_check_and_concept_progress():
    first = run_turn(problem(), initial_state(), [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}], text="힌트가 필요해요"), visual_client=DiagnosingSolver())
    changed = problem()
    changed["target_input_text"] = "다음 소문항의 넓이를 구하여라."
    solver = Solver()
    second = run_turn(changed, first["state"], [], request(), visual_client=solver)
    assert solver.contexts[-1]["pending_check"] is None and solver.contexts[-1]["previous_solution"] is None
    assert second["state"]["visual_learning"]["concepts"] == {}


@pytest.mark.parametrize("damage", ["bbox", "condition_reference", "derived_reference"])
def test_invalid_visual_evidence_is_rejected(damage):
    class BadEvidence(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            value = generated["result"]
            if damage == "bbox":
                value["solution"]["conditions"][0]["bbox"] = [0.9, 0.1, 0.1, 0.9]
            elif damage == "condition_reference":
                value["solution"]["goals"][0]["condition_ids"] = ["missing"]
            else:
                value["solution"]["derived_conditions"][0]["depends_on"] = ["d1"]
            return generated

    with pytest.raises(TutorModelError):
        run_turn(problem(), initial_state(), [], request(), visual_client=BadEvidence())


def test_photo_session_end_to_end_saves_private_solution_and_enforces_owner_version_and_idempotency(tutor, monkeypatch):
    database, app, client, runner, owner = tutor

    class Pipeline(TextImageOCRPipeline):
        def __init__(self):
            super().__init__(None, primary_engine="qwen")

        def stream(self, image):
            yield {"type": "result", "result": ocr_result()}

    class OCRTerra(TerraVisionClient):
        def analyze(self, bundle):
            return {"model": MODEL, "status": "completed", "text": json.dumps({
                "body_facts": [], "question_target": None, "unreadable": [], "visual_facts": [
                    {"asset_id": "figure-1", "kind": "segment_length", "target": "CD", "value": "6",
                     "unit": None, "status": "candidate", "evidence": "인쇄된 치수선의 6"}]})}

    monkeypatch.setattr("app.ocr.terra.TerraVisionClient.from_env", lambda **kwargs: OCRTerra(api_key="test-key", **({"model": kwargs["model"]} if "model" in kwargs else {})))
    uploaded = client.post("/submissions/photo", files={"files": ("figure.png", photo(), "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    sid = uploaded.json()["id"]
    app.state.ocr_jobs.pipeline_factory = Pipeline
    queued = client.post(f"/submissions/{sid}/ocr")
    assert queued.status_code == 202, queued.text
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    job = client.get(f"/ocr-jobs/{queued.json()['id']}")
    assert job.status_code == 200 and job.json()['status'] == 'completed', job.text
    confirmed = client.post(f"/submissions/{sid}/confirm", json={"content_text": TEXT, "expected_version_number": 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f"/submissions/{sid}/tutor-sessions", json={
        "expected_input_version_number": confirmed.json()["latest_input"]["version_number"], "target_text": TEXT})
    assert started.status_code == 201, started.text
    session = started.json()
    assert session["problem_visuals"] == [{'id': 'source', 'kind': 'source'}]
    endpoint = f'/tutor-sessions/{session["id"]}'
    visual_url = endpoint + "/visuals/visual-001"
    assert client.get(visual_url).status_code == 200
    assert client.get(endpoint + '/visuals/source').status_code == 200
    with TestClient(app) as other:
        assert other.get(visual_url).status_code == 401
        login(other, "visual-other@example.com")
        assert other.get(visual_url).status_code == 404

    solver = Solver()
    monkeypatch.setattr(type(runner), "__call__", lambda self, p, s, e, r: run_turn(p, s, e, r, visual_client=solver))
    body = {"request_id": "visual-request-001", "expected_revision": 0, **request()}
    first = client.post(endpoint + "/turns", json=body)
    assert first.status_code == 200, first.text
    public = first.json()
    assert "visual_solution" not in public["state"]
    assert "visual_solution" not in public["events"][0]["state_after"]
    assert "AB=12" not in json.dumps(public, ensure_ascii=False)
    assert len(solver.contexts) == 1, public["events"][0]["response"]
    assert len(solver.problems[0]["_visual_images"]) == 1
    assert len(solver.problems[0]["visual_problem_package"]["visual_conditions"]) == 1
    assert client.post(endpoint + "/turns", json=body).status_code == 200
    assert len(solver.contexts) == 1
    with submission_connection(database) as connection:
        internal = tutor_sessions.snapshot(connection, owner_id=owner, session_id=session["id"], include_diagnostics=True)
        assert internal["state"]["visual_solution"]["solution"]["final_answer"] == "AB=12"

    solver = RepairSolver()
    completion_body = {"request_id": "visual-request-002", "expected_revision": 1, **request("submit", RECTANGLE_STEPS)}
    completed = client.post(endpoint + "/turns", json=completion_body)
    assert completed.status_code == 200, completed.text
    saved = completed.json()
    assert saved["state"]["visual_tutoring"]["status"] == "completed"
    assert not saved["state"]["solved"] and not saved["state"]["independent_verified"]
    assert saved["events"][-1]["response"]["visual_review"]["current_judgement"] == "correct"
    assert saved["events"][-1]["steps"] == RECTANGLE_STEPS
    assert "visual_learning" not in saved["state"] and "visual_solution" not in saved["state"]
    evidence = client.get(endpoint + "/learning-evidence")
    assert evidence.status_code == 200, evidence.text
    observation = evidence.json()["events"][-1]
    assert observation["visual_observation"]["tutoring_completed"] is True
    assert observation["visual_observation"]["verified"] is False
    assert len(observation["visual_observation"]["corrections"]) == 2
    assert observation["verification"]["tool_supported"] is False
    assert observation["verification"]["judgement"] == "undetermined"
    assert observation["attempt"]["independent_verified"] is False
    assert "visual_solution" not in json.dumps(observation)
    assert saved["events"][-1]["response"]["guidance"]["next_hint_intent"] is None
    assert client.post(endpoint + "/turns", json=completion_body).status_code == 200
    assert len(solver.contexts) == 1
    after = client.post(endpoint + "/turns", json={"request_id": "visual-request-003", "expected_revision": 2,
                                                  **request("hint", RECTANGLE_STEPS)})
    assert after.status_code == 200, after.text
    assert after.json()["events"][-1]["response"]["reason"] == "already_completed"
    assert len(solver.contexts) == 1
    assert client.get(endpoint).json()["state"]["visual_tutoring"]["status"] == "completed"

    # An edited confirmed source invalidates this session and its cached visual plan.
    edited = client.post(f"/submissions/{sid}/confirm", json={"content_text": TEXT + " 추가 조건", "expected_version_number": 1})
    assert edited.status_code == 200, edited.text
    assert client.post(endpoint + "/turns", json={**body, "request_id": "visual-stale-request", "expected_revision": 3}).status_code == 409
    assert len(solver.contexts) == 1
