"""A formula reminder can lead to assisted completion without extra questioning."""

from copy import deepcopy

import pytest

from app.db.learning_evidence import _visual_observation
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_policy import numeric_checks
from test_visual_tutor import Solver, ocr_result, photo, problem, request, tutor


QUESTION = {"id": "q1", "state": "active", "text": "이거 공식같은게 있었는데 뭐더라"}
ANSWER = {"id": "a1", "state": "active", "text": "넓이 = 10 * 30 = 300"}
EXPLANATION = {"id": "w1", "state": "active", "text": "넓이 = 계급의 크기 * 도수의 총합"}
FOLLOWUP = {"id": "q2", "state": "active", "text": "도수분포다각형과 가로축으로 둘러싸인 부분의 넓이요."}


def frequency_problem():
    value = problem()
    value["target_text"] = "도수분포다각형과 가로축으로 둘러싸인 부분의 넓이를 구하시오."
    return value


class FormulaSolver(Solver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        value = generated["result"]
        value["solution"].update(final_answer="300", problem_summary="도수분포다각형의 넓이",
                                 solution_summary="계급의 크기 10과 도수의 총합 30을 곱합니다.")
        texts = {step["id"]: step["text"] for step in context["steps"]}
        for step in value["review"]["steps"]:
            if step["step_id"].startswith("q"):
                step.update(role="question", judgement="undetermined", reason="학생의 질문입니다.")
            elif step["step_id"] == "a1":
                step.update(role="final_answer", reason="계급의 크기와 총도수를 곱한 답입니다.")
        completed = "a1" in texts
        value["review"].update(judgement="correct" if completed else "undetermined",
                                completion="complete" if completed else "no_work",
                                current_goal_id=None if completed else "g1", next_goal_id=None)
        value["message"] = "잘 풀었어요. 히스토그램으로 공식이 성립하는 이유를 설명해 볼까요?" if completed else "공식은 계급의 크기와 도수의 총합의 곱이에요."
        value["guidance"] = dict.fromkeys(value["guidance"], value["message"])
        return generated


@pytest.mark.parametrize("after_answer", [[], [EXPLANATION], [EXPLANATION, FOLLOWUP]])
def test_formula_help_once_then_correct_application_completes_without_extra_hints(after_answer):
    value, solver = frequency_problem(), FormulaSolver()
    first = run_turn(value, initial_state(), [], request("submit", [QUESTION]), visual_client=solver)
    assert first["state"]["hint_count"] == 1 and first["state"]["assisted"]
    need, = first["response"]["visual_learning_support"]
    assert need["kind"] == "formula_recall" and need["source"] == "student_report"
    assert need["name"] == "도수분포다각형의 넓이 공식"
    assert need["status"] == "help_received"
    assert first["state"]["visual_learning"]["concepts"] == {}

    steps = deepcopy([QUESTION, ANSWER, *after_answer])
    done = run_turn(value, first["state"], [], request("submit", steps), visual_client=solver)
    state, response = done["state"], done["response"]
    assert response["action"] == "tutor_complete"
    assert "도움을 받아" in response["message"] and "히스토그램" not in response["message"]
    assert response["visual_review"]["current_completion"] == "complete"
    assert response["visual_answer_review"]["step_id"] == "a1"
    assert response["guidance"] == {"kind": "notice", "next_hint_intent": None}
    assert response["visual_tutoring"]["outcome"] == "completed_with_help"
    assert response["visual_tutoring"]["hints_delivered"] == state["hint_count"] == 1
    assert state["visual_learning"]["pending_check"] is None
    assert not state["solved"] and not state["independent_verified"]
    assert state["needs_independent_check"] and not state["visual_learning"]["mastery_verified"]
    need, = response["visual_learning_support"]
    assert need["status"] == "applied_with_help" and need["application_source"] == "ai_review"
    assert need["independent_recall"] == "not_checked" and not need["verified"]
    assert state["visual_learning"]["concepts"] == {}
    evidence = _visual_observation(response)
    assert evidence["completion_outcome"] == "completed_with_help"
    assert evidence["support_needs"][0]["kind"] == "formula_recall"
    assert evidence["support_needs"][0]["independent_recall"] == "not_checked"
    assert "student_interpretation" not in evidence["support_needs"][0]

    for intent in ("submit", "hint", "more_help"):
        again = run_turn(value, state, [], request(intent, steps), visual_client=solver)
        assert again["response"]["action"] == "tutor_complete"
        assert again["state"]["hint_count"] == 1
        assert again["response"]["visual_learning_support"] == response["visual_learning_support"]
        assert again["state"]["visual_learning"]["evidence"] == state["visual_learning"]["evidence"]
    assert len(solver.contexts) == 2


@pytest.mark.parametrize("answer", ["300", "答: 300", "x=1/2", "x=-3"])
def test_bare_answers_are_not_promoted_to_completed_work(answer):
    steps = [QUESTION, {**ANSWER, "text": answer}]
    checked = run_turn(frequency_problem(), initial_state(), [], request("submit", steps), visual_client=FormulaSolver())
    assert checked["response"]["action"] != "tutor_complete"
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"


def test_a_labelled_wrong_calculation_blocks_ai_completion():
    steps = [QUESTION, {**ANSWER, "text": "넓이 = 10 * 30 = 301"}, EXPLANATION]
    checked = run_turn(frequency_problem(), initial_state(), [], request("submit", steps), visual_client=FormulaSolver())
    assert checked["response"]["action"] == "error_hint"
    assert checked["response"]["reason"] == "numeric_calculation_error"
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"
    assert checked["response"]["numeric_checks"][0]["judgement"] == "incorrect"
    assert "마지막 답은 AI 검토상 맞아요" not in checked["response"]["message"]
    assert checked["response"]["visual_learning_support"] == []


@pytest.mark.parametrize("damage", ["unknown", "partial", "uncertain", "assessment"])
def test_incomplete_or_uncertain_work_is_not_finished_to_suppress_questions(damage):
    class Held(FormulaSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            result = generated["result"]
            if damage == "unknown":
                result["review"]["steps"][-1]["judgement"] = "undetermined"
            elif damage == "partial":
                result["review"]["completion"] = "incomplete"
            elif damage == "uncertain":
                result["solution"]["conditions"][0]["uncertain"] = True
            return generated
    value = frequency_problem()
    if damage == "assessment":
        value["attempt_mode"] = "independent"
    checked = run_turn(value, initial_state(), [], request("submit", [QUESTION, ANSWER, EXPLANATION]), visual_client=Held())
    assert checked["response"]["action"] != "tutor_complete"
    assert checked["state"]["visual_tutoring"]["status"] == "in_progress"
    assert not checked["state"]["independent_verified"]


def test_formula_question_does_not_establish_a_concept_error_even_if_model_invents_one():
    class Overdiagnosed(FormulaSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated["result"]["diagnosis"].update(error_kind="concept_application", step_id=None,
                concept_id="frequency_area", concept_name="도수분포다각형의 넓이", check_question="왜 성립하나요?")
            return generated
    checked = run_turn(frequency_problem(), initial_state(), [], request("submit", [QUESTION]), visual_client=Overdiagnosed())
    assert checked["response"]["action"] == "guide"
    assert checked["state"]["visual_learning"]["concepts"] == {}
    assert checked["state"]["visual_learning"]["pending_check"] is None
    assert checked["response"]["visual_diagnosis"]["error_kind"] == "none"
    assert checked["response"]["visual_learning_support"][0]["kind"] == "formula_recall"


@pytest.mark.parametrize("question", ["이 공식이 왜 성립하는지 궁금해요", "공식은 기억나는데 계산이 어려워요"])
def test_formula_interest_is_not_recorded_as_recall_difficulty(question):
    checked = run_turn(frequency_problem(), initial_state(), [], request("submit", [{**QUESTION, "text": question}]), visual_client=FormulaSolver())
    assert checked["response"]["visual_learning_support"] == []
    assert checked["state"]["visual_learning"]["concepts"] == {}


def test_numeric_chain_scope_does_not_verify_a_label_or_an_unrelated_equation():
    assert numeric_checks([{**ANSWER, "text": "넓이 = 10 * 30 = 300"}])[0]["scope"] == "numeric_equality_only"
    assert numeric_checks([{**ANSWER, "text": "넓이 = 10 * 30 = 301"}])[0]["judgement"] == "incorrect"
    assert numeric_checks([{**ANSWER, "text": "10x+30=300"}]) == []
    assert numeric_checks([{**ANSWER, "text": "넓이는 10 * 30 = 300인 것 같다"}]) == []


def test_api_persists_assisted_completion_and_exports_recall_separately_from_mastery(tutor, monkeypatch):
    _, app, client, runner, _ = tutor
    target = frequency_problem()["target_text"]

    class Pipeline:
        def stream(self, image):
            yield {"type": "result", "result": {**ocr_result(), "text": target}}

    monkeypatch.setattr("app.ocr_jobs.read_problem_visuals", lambda image, result, **kwargs: result)
    uploaded = client.post("/submissions/photo", files={"files": ("frequency.png", photo(), "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    submission = uploaded.json()["id"]
    app.state.ocr_jobs.pipeline_factory = Pipeline
    assert client.post(f"/submissions/{submission}/ocr").status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f"/submissions/{submission}/confirm", json={
        "content_text": target, "expected_version_number": 1,
    })
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f"/submissions/{submission}/tutor-sessions", json={
        "expected_input_version_number": confirmed.json()["latest_input"]["version_number"], "target_text": target,
    })
    assert started.status_code == 201, started.text
    endpoint = f'/tutor-sessions/{started.json()["id"]}'
    solver = FormulaSolver()
    monkeypatch.setattr(type(runner), "__call__", lambda self, p, s, e, r: run_turn(p, s, e, r, visual_client=solver))
    first_body = {"request_id": "formula-reminder-001", "expected_revision": 0, **request("submit", [QUESTION])}
    first = client.post(endpoint + "/turns", json=first_body)
    assert first.status_code == 200, first.text
    assert first.json()["state"]["hint_count"] == 1
    assert client.post(endpoint + "/turns", json=first_body).status_code == 200
    assert len(solver.contexts) == 1
    completed = client.post(endpoint + "/turns", json={
        "request_id": "formula-reminder-002", "expected_revision": 1,
        **request("submit", [QUESTION, ANSWER, EXPLANATION, FOLLOWUP]),
    })
    assert completed.status_code == 200, completed.text
    saved = client.get(endpoint).json()
    assert saved["state"]["hint_count"] == 1
    assert saved["state"]["visual_tutoring"]["outcome"] == "completed_with_help"
    assert saved["events"][-1]["response"]["action"] == "tutor_complete"
    assert saved["events"][-1]["response"]["guidance"]["next_hint_intent"] is None
    assert not saved["state"]["solved"] and not saved["state"]["independent_verified"]
    assert "visual_learning" not in saved["state"]
    exported = client.get(endpoint + "/learning-evidence")
    assert exported.status_code == 200, exported.text
    event = exported.json()["events"][-1]
    assert event["help"]["hints_delivered"] == 1 and event["help"]["hint_requests"] == 0
    assert event["visual_observation"]["tutoring_completed"]
    assert event["visual_observation"]["support_needs"][0]["status"] == "applied_with_help"
    assert event["visual_observation"]["support_needs"][0]["independent_recall"] == "not_checked"
    assert event["verification"]["judgement"] == "undetermined"
    assert not event["attempt"]["independent_verified"]
