"""Exercise both Terra contracts through the public turn policy, without a live provider."""

from copy import deepcopy
import json

import pytest

from app.ocr.terra import MODEL
from app.tutor.session_model import TutorModelError
from app.tutor.session_service import initial_state, run_turn
from app.tutor.telemetry import verdict
from app.tutor.visual_solver import TerraTextSolver, TerraVisualSolver
from test_terra_text_fallback import TextReview, problem as text_problem, text_result
from test_tutor_policy import Model
from test_visual_tutor import DiagnosingSolver, Solver, problem, request, result


class HelpTransport:
    """Respond with only the requested help fields, including on a follow-up."""

    def __init__(self):
        self.calls = []

    def generate_response(self, payload):
        context = json.loads(payload["input"][0]["content"][0]["text"])
        self.calls.append(context)
        followup = context["previous_solution"] is not None
        schema = payload["text"]["format"]["schema"]
        key = "solution_update" if followup else "solution"
        assert set(schema["properties"]) == set(schema["required"]) == {key, "guidance", "classification"}
        assert set(schema["$defs"]["HelpGuidance"]["required"]) == {"first_hint", "scaffold"}
        assert not {"StepReview", "WorkReview", "Diagnosis"}.intersection(schema["$defs"])
        assert "diagnosis" not in payload["instructions"] and "review.steps" not in payload["instructions"]
        assert not context["has_work"] and not context["steps"]
        assert "pending_check" not in context and "numeric_checks" not in context
        example = text_result(context) if context["input_mode"] == "text" else result(context)
        value = {key: None if followup else example["solution"], "classification": None,
                 "guidance": {"first_hint": "어떤 조건이 주어졌나요?",
                              "scaffold": ("이 관계를 첫 번째 조건에 적용해 보세요." if followup else
                                           "<think>보이면 안 되는 메모</think>같은 부분을 표시해 볼까요?")}}
        return {"status": "completed", "model": MODEL, "text": json.dumps(value)}


@pytest.mark.parametrize("text_mode", [False, True])
def test_no_work_contract_cache_followup_and_explicit_answer(text_mode):
    transport = HelpTransport()
    value = text_problem() if text_mode else problem()
    clients = {"text_client": TerraTextSolver(transport)} if text_mode else {"visual_client": TerraVisualSolver(transport)}
    first = run_turn(value, initial_state(), [], request(), **clients)
    assert first["response"]["message"] == "어떤 조건이 주어졌나요?"
    assert first["response"]["visual_review"]["completion"] == "no_work"
    assert first["state"]["visual_diagnosis"]["check_judgement"] == "not_answered"
    assert not first["state"]["answer_revealed"]
    second = run_turn(value, first["state"], [], request(), **clients)
    assert second["response"]["message"] == "같은 부분을 표시해 볼까요?"
    assert second["response"]["usage"]["cache_hit"] and len(transport.calls) == 1
    more = run_turn(value, second["state"], [], request("more_help"), **clients)
    assert more["response"]["message"] == "이 관계를 첫 번째 조건에 적용해 보세요."
    assert transport.calls[-1]["previous_help"][-1]["message"] == second["response"]["message"]
    assert more["state"]["hint_count"] == 3 and not more["state"]["attempts"]
    answer = run_turn(value, more["state"], [], request("answer"), **clients)
    assert answer["response"]["action"] == "answer" and answer["state"]["answer_revealed"]
    assert answer["response"]["message"].startswith("a=1" if text_mode else "AB=12")
    assert len(transport.calls) == 2


@pytest.mark.parametrize("intent, text", [
    ("hint", ""), ("more_help", "왜 그렇게 되나요?"),
    ("submit", "알려줘. 너무 모르겠어. 더 알려줘."), ("submit", "모르겠어요."),
])
@pytest.mark.parametrize("source, client_key, provider", [
    (problem, "visual_client", Solver),
    (text_problem, "text_client", TextReview),
])
def test_empty_notebook_questions_do_not_count_as_attempts(intent, text, source, client_key, provider):
    solver = provider()
    turn = run_turn(source(), {}, [], request(intent, text=text), **{client_key: solver})
    assert not solver.contexts[0]["has_work"]
    assert turn["response"]["guidance"]["kind"] == "hint"
    assert turn["response"]["visual_review"]["steps"] == []
    assert verdict(turn["response"]) == (None, None)
    assert turn["state"]["attempts"] == 0 and not turn["state"]["last_steps"]


def test_local_tutor_receives_question_as_not_submitted():
    model = Model("먼저 핵심 조건을 찾아볼까요?")
    turn = run_turn(text_problem(), {}, [], request("more_help", text="다른 예를 하나 들어 줘."), model_client=model)
    assert model.context["current_work_status"] == "not_submitted"
    assert not turn["state"]["attempts"]


def test_question_cannot_answer_a_pending_check_or_create_a_new_error():
    value = problem()
    state = run_turn(value, {}, [], request("submit", [{"id": "s1", "text": "DM=6", "state": "active"}],
                                            text="어디서 틀렸는지 알려줘"),
                     visual_client=DiagnosingSolver())["state"]
    before = deepcopy(state["visual_learning"])
    assert before["pending_check"]
    payload = dict(request("more_help", text="절반이라는 게 뭔가요?"), notebook_reset=True)
    turn = run_turn(value, state, [], payload, visual_client=DiagnosingSolver())
    assert turn["state"]["visual_learning"] == before
    assert turn["state"]["consecutive_errors"] == state["consecutive_errors"]
    assert "visual_check" not in turn["response"] and turn["response"]["visual_diagnosis"]["error_kind"] == "none"


def test_assessment_and_real_work_keep_the_review_contract():
    for value, payload in [
        (dict(problem(), attempt_mode="independent"), request("submit", text="맞나요?")),
        (problem(), request("submit", [{"id": "row", "text": "DM=3", "state": "active"}], text="맞나요?")),
        (problem(), request("submit", text="DM=3")),
    ]:
        solver = Solver()
        turn = run_turn(value, {}, [], payload, visual_client=solver)
        assert solver.contexts[0]["has_work"] and turn["state"]["attempts"] == 1
        assert turn["response"]["visual_review"]["completion"] != "no_work"


@pytest.mark.parametrize("issue", ["uncertain", "leak", "bad_condition"])
def test_discarding_an_unsolicited_diagnosis_never_bypasses_hint_safeguards(issue):
    class Overdiagnosed(Solver):
        def generate(self, value, context):
            generated = super().generate(value, context)
            data = generated["result"]
            data["diagnosis"] = {"error_kind": "calculation", "step_id": "invented"}
            data["review"] = {"judgement": "correct", "completion": "complete"}
            if issue == "uncertain":
                data["solution"]["conditions"][0]["uncertain"] = True
            elif issue == "leak":
                data["guidance"]["scaffold"] = "정답은 AB=12입니다."
            else:
                data["solution"]["goals"][0]["condition_ids"] = ["missing"]
            return generated

    if issue == "bad_condition":
        with pytest.raises(TutorModelError):
            run_turn(problem(), {}, [], request("more_help"), visual_client=Overdiagnosed())
        return
    turn = run_turn(problem(), {}, [], request("more_help"), visual_client=Overdiagnosed())
    response = turn["response"]
    assert response["action"] == ("ask_confirmation" if issue == "uncertain" else "request_attempt")
    assert response["visual_diagnosis"]["error_kind"] == "none"
    assert "AB=12" not in str(response)
    assert not turn["state"]["hint_count"] and not turn["state"]["solved"]
