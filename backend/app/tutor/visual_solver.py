"""Text-and-image problem solving; provider output is an AI review, not tool proof."""

import base64
from hashlib import sha256
import json
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ocr.terra import MODEL, TerraVisionClient, TerraVisionError
from .inference import TutorModelError, model_slot, record_usage
from .visual_classification import VisualClassification
from .teaching_policy import TEACHING_VERSION
from .step_source import original_steps
from .terra_tutor_prompt import build_terra_prompt
from .solver_config import SOL_MODEL, solver_model, solver_transport, strict_output_schema
from pathlib import Path


SCHEMA = "visual-solution-v6"
SOLVER_PROMPT_VERSION = f'separate-solver-{TEACHING_VERSION}'

INSTRUCTIONS = """
독립된 여러 문제 중 선택한 문제만 다루되, 그 문제 안의 (1)·(2)·(가)·(나)는 함께 다루세요.
"""

WORK_INSTRUCTIONS = """
question_items가 있으면 모든 item의 id와 label을 보존해 review.item_reviews에 물음별 판정을 기록하세요.
각 물음의 step_ids에는 그 물음을 실제로 다룬 활성 줄만 넣으세요. 답하지 않은 물음은 not_answered이며 complete=false입니다.
풀이가 있는 응답의 review.request_kind는 학생의 현재 요청에 따라 none, confirmation, help 중 하나입니다.
현재 줄이 맞는지 묻는 확인 요청과 다음 단계·설명을 요구하는 도움 요청을 구분하세요.
학생이 OB=x처럼 정의한 문자와 전체 풀이에서 일관된 대응을 인정하되, 모호하거나 모순된 정의를 추측하지 마세요.
changed_step_ids의 수정한 풀이를 다시 검토하고 과거의 확인 질문을 자동으로 현재 오류로 이어 붙이지 마세요.
키보드로 수정한 글은 현재 학생 입력입니다. 이미지와 다르다는 이유만으로 OCR 후보로 제외하지 마세요.
손글씨의 각도 기호, 점 이름, 분수의 범위는 원본과 대조하세요. 서로 다른 양의 숫자가 우연히 같아도 같은 양으로 간주하지 마세요.
"""



class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Goal(Contract):
    id: str = Field(min_length=1, max_length=80)
    goal: str = Field(min_length=1, max_length=500)
    hint: str = Field(min_length=1, max_length=1000)
    explanation: str = Field(max_length=2000)
    image_ids: list[str] = Field(max_length=8)
    condition_ids: list[str] = Field(max_length=40)


class VisualCondition(Contract):
    id: str = Field(min_length=1, max_length=80)
    statement: str = Field(min_length=1, max_length=500)
    source: Literal["text", "image"]
    image_id: str | None
    evidence: str = Field(min_length=1, max_length=500)
    bbox: list[float] | None = Field(min_length=4, max_length=4)
    uncertain: bool


class DerivedCondition(Contract):
    id: str = Field(min_length=1, max_length=80)
    statement: str = Field(min_length=1, max_length=500)
    depends_on: list[str] = Field(min_length=1, max_length=40)


class Solution(Contract):
    status: Literal["ready", "needs_confirmation"]
    problem_summary: str = Field(max_length=2000)
    solution_summary: str = Field(max_length=4000)
    final_answer: str | None = Field(max_length=2000)
    goals: list[Goal] = Field(max_length=12)
    uncertain: list[str] = Field(max_length=20)
    conditions: list[VisualCondition] = Field(max_length=40)
    derived_conditions: list[DerivedCondition] = Field(max_length=40)


class StepReview(Contract):
    step_id: str = Field(min_length=1, max_length=100)
    judgement: Literal["correct", "incorrect", "undetermined"]
    reason: str = Field(max_length=1000)
    image_ids: list[str] = Field(max_length=8)
    condition_ids: list[str] = Field(max_length=40)
    role: Literal["work", "question", "final_answer", "ocr_candidate"]
    superseded_by_step_id: str | None


class Diagnosis(Contract):
    error_kind: Literal["none", "visual_reading", "calculation", "concept_application", "insufficient_evidence", "answer_format"]
    step_id: str | None
    condition_ids: list[str] = Field(max_length=40)
    student_interpretation: str | None = Field(max_length=500)
    concept_id: str | None = Field(max_length=80, pattern=r"^[a-z][a-z0-9_-]*$")
    concept_name: str | None = Field(max_length=120)
    reason: str = Field(max_length=1000)
    check_question: str | None = Field(max_length=500)
    check_id: str | None
    check_judgement: Literal["correct", "incorrect", "undetermined", "not_answered"]


class HelpGuidance(Contract):
    """Both levels are needed so a second hint can reuse the first call."""
    first_hint: str = Field(min_length=1, max_length=1500)
    scaffold: str = Field(min_length=1, max_length=1500)


class Guidance(HelpGuidance):
    guide: str = Field(min_length=1, max_length=1500)
    error_hint: str = Field(min_length=1, max_length=1500)
    next_step: str = Field(min_length=1, max_length=1500)


class QuestionItemReview(Contract):
    item_id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=30)
    judgement: Literal['correct', 'incorrect', 'not_answered', 'undetermined']
    complete: bool
    step_ids: list[str] = Field(max_length=100)
    reason: str = Field(max_length=500)


class WorkReview(Contract):
    request_kind: Literal["none", "confirmation", "help"] = "none"
    item_reviews: list[QuestionItemReview] = Field(default_factory=list, max_length=20)
    judgement: Literal["correct", "incorrect", "undetermined"]
    completion: Literal["complete", "incomplete", "unknown", "no_work"]
    current_goal_id: str | None
    next_goal_id: str | None
    first_error_step_id: str | None
    steps: list[StepReview] = Field(max_length=100)


class VisualHelpResponse(Contract):
    solution: Solution
    guidance: HelpGuidance
    classification: VisualClassification | None


class VisualHelpFollowupResponse(Contract):
    solution_update: Solution | None
    guidance: HelpGuidance
    classification: VisualClassification | None


class VisualHelpResult(Contract):
    solution: Solution
    review: WorkReview
    diagnosis: Diagnosis
    guidance: HelpGuidance
    classification: VisualClassification | None = None


class VisualTutorResult(VisualHelpResult):
    guidance: Guidance
    message: str = Field(min_length=1, max_length=6000)


class VisualTutorFollowup(Contract):
    solution_update: Solution | None
    review: WorkReview
    diagnosis: Diagnosis
    guidance: Guidance
    message: str = Field(min_length=1, max_length=6000)
    classification: VisualClassification | None = None


class ResponseWorkReview(WorkReview):
    request_kind: Literal["none", "confirmation", "help"] = Field(...)
    item_reviews: list[QuestionItemReview] = Field(max_length=20)


class VisualTutorResponse(VisualTutorResult):
    review: ResponseWorkReview
    classification: VisualClassification | None = Field(...)


class VisualTutorFollowupResponse(VisualTutorFollowup):
    review: ResponseWorkReview
    classification: VisualClassification | None = Field(...)


SEPARATE_TYPE_INSTRUCTIONS = """
유형 분류 보완은 별도의 Terra 분류기가 담당합니다. type_reference는 그 분류기의 참고 의견이며
정답이나 도형 조건을 증명한 사실이 아닙니다. 분류 후보에 맞추려고 원문의 조건을 바꾸지 마세요.
문제 본문, 실제 문제 이미지, OCR 판독 후보를 대조하여 선택한 문제를 풀이하세요.
문제에 주어진 조건과 정리로 도출한 조건을 구분하고, 사진의 외형만으로 길이·각도를 추측하지 마세요.
이번 풀이 응답의 classification은 반드시 null입니다. 새로운 유형 코드를 제안하거나 기존 분류를 덮어쓰지 마세요.
"""



def solver_identity(*, text_only=False, model=None):
    prompt = Path(__file__).with_name('terra_tutor_prompt.py').read_bytes()
    prompt += Path(__file__).with_name('teaching_policy.py').read_bytes()
    instructions = (INSTRUCTIONS + WORK_INSTRUCTIONS + SEPARATE_TYPE_INSTRUCTIONS).encode()
    return {'provider': 'openai', 'model': model or solver_model(), 'schema': SCHEMA,
            'prompt_version': SOLVER_PROMPT_VERSION, 'input_mode': 'text' if text_only else 'visual',
            'prompt_sha256': sha256(prompt + instructions + strict_output_schema(SolTutorResponse).__repr__().encode()).hexdigest()}


def input_key(problem):
    from app.ocr.problem_package import solver_image_assets
    package = problem.get("visual_problem_package") or {}
    value = {"target": problem.get("target_input_text", problem["target_text"]),
             "source_text": problem.get("source_text"), "version": problem.get("input_version_number"),
             "photo": package.get("uploaded_image_sha256"), "assets": package.get("assets", []),
             "ocr_visual_conditions": package.get("visual_conditions", []),
             "ocr_extraction": package.get("visual_condition_extraction"),
             "selection": package.get("selected_region"), "rotation": package.get("rotation_ccw")}
    if package:
        # Never reuse a plan whose image IDs belonged to the previous crop policy.
        value['image_selection'] = [asset['id'] for asset in solver_image_assets(package)]
    if not package and problem.get('geometry_image'):
        value['geometry'] = problem['geometry_image']
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _help_result(value):
    """Only the server can describe unsubmitted work, including on cache hits."""
    if not isinstance(value, dict):
        raise ValueError("도움 응답이 올바르지 않습니다.")
    # Older transports and saved turns may include an unsolicited evaluation.
    # Discard it before parsing, without relaxing the solution/evidence schema.
    data = {k: v for k, v in value.items() if k not in {"review", "diagnosis", "message"}}
    if isinstance(guidance := data.get("guidance"), dict):
        data["guidance"] = {k: v for k, v in guidance.items() if k not in {"guide", "error_hint", "next_step"}}
    data["review"] = WorkReview(judgement="undetermined", completion="no_work", steps=[],
                                current_goal_id=None, next_goal_id=None, first_error_step_id=None)
    data["diagnosis"] = Diagnosis(error_kind="none", step_id=None, condition_ids=[], student_interpretation=None,
                                  concept_id=None, concept_name=None, reason="",
                                  check_question=None, check_id=None, check_judgement="not_answered")
    return VisualHelpResult.model_validate(data)


def validate_result(value, *, image_ids, active_steps, has_work, step_order=None, checked_steps=(),
                    student_image_ids=(), allow_ocr_candidates=True, ocr_step_ids=None, expected_items=()):
    if not has_work and active_steps:
        raise ValueError("활성 풀이 줄이 있어 풀이 검토가 필요합니다.")
    result = VisualTutorResult.model_validate(value) if has_work else _help_result(value)
    known = set()
    for condition in result.solution.conditions:
        if condition.id in known:
            raise ValueError("조건 ID가 중복되었습니다.")
        known.add(condition.id)
        if condition.source == "image":
            if condition.image_id in student_image_ids:
                raise ValueError("학생 그림을 문제의 주어진 조건으로 사용할 수 없습니다.")
            if condition.image_id not in image_ids:
                raise ValueError("조건이 알 수 없는 이미지를 참조합니다.")
            if condition.bbox is None and not condition.uncertain:
                raise ValueError("위치 근거 없는 이미지 조건은 확인이 필요합니다.")
        elif condition.image_id is not None or condition.bbox is not None:
            raise ValueError("본문 조건에 이미지 위치를 지정했습니다.")
        if condition.bbox is not None:
            left, top, right, bottom = condition.bbox
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise ValueError("조건의 이미지 좌표가 올바르지 않습니다.")
    if result.solution.status == "ready" and not known:
        raise ValueError("풀이에 사용한 조건 기록이 없습니다.")
    for condition in result.solution.derived_conditions:
        if condition.id in known or not set(condition.depends_on) <= known:
            raise ValueError("도출 조건의 근거가 없거나 순환 참조입니다.")
        known.add(condition.id)
    goals = [goal.id for goal in result.solution.goals]
    if len(set(goals)) != len(goals):
        raise ValueError("단계 목표 ID가 중복되었습니다.")
    if result.solution.status == "ready" and not goals:
        raise ValueError("시각 풀이에 단계 목표가 없습니다.")
    review = result.review
    for goal in (review.current_goal_id, review.next_goal_id):
        if goal is not None and goal not in goals:
            raise ValueError("검토 결과가 알 수 없는 풀이 단계를 참조합니다.")
    step_ids = [step.step_id for step in review.steps]
    for step in review.steps:
        if step.role == 'ocr_candidate' and (not allow_ocr_candidates
                or ocr_step_ids is not None and step.step_id not in ocr_step_ids
                or not set(step.image_ids) & set(student_image_ids)):
            raise ValueError('OCR 판독 차이를 확인할 학생 필기 원본이 없습니다.')
    if len(set(step_ids)) != len(step_ids) or any(item not in active_steps for item in step_ids):
        raise ValueError("검토 결과가 현재 활성 풀이 줄과 일치하지 않습니다.")
    if review.first_error_step_id is not None and review.first_error_step_id not in active_steps:
        raise ValueError("오류 위치가 현재 풀이에 없습니다.")
    positions = {step_id: index for index, step_id in enumerate(step_order or [])}
    by_id = {step.step_id: step for step in review.steps}
    wrong_numeric = {step["step_id"] for step in checked_steps if step["judgement"] == "incorrect"}
    for step in review.steps:
        if step.superseded_by_step_id is None:
            continue
        replacement = by_id.get(step.superseded_by_step_id)
        valid = (replacement is not None and step.judgement == "incorrect" and step.role != "question"
                 and replacement.judgement == "correct" and replacement.role != "question"
                 and replacement.superseded_by_step_id is None and replacement.step_id not in wrong_numeric
                 and step.step_id in positions and replacement.step_id in positions
                 and positions[step.step_id] < positions[replacement.step_id])
        if not valid:
            # An invalid correction claim cannot erase a current error.
            step.superseded_by_step_id = None
    incomplete_review = bool(active_steps - set(step_ids))
    conflicting_review = review.judgement == "correct" and any(
        step.judgement != "correct" and step.role not in {"question", "ocr_candidate"} and step.superseded_by_step_id is None
        for step in review.steps)
    if incomplete_review or conflicting_review:
        # Missing model opinions are not a transport failure or evidence of student error.
        # Keep the usable line reviews, add explicit unknowns, and never promote overall success.
        for step_id in sorted(active_steps - set(step_ids)):
            review.steps.append(StepReview(step_id=step_id, judgement="undetermined",
                                           reason="이 줄의 AI 검토가 누락되어 판단을 보류했어요.",
                                           image_ids=[], condition_ids=[], role="work", superseded_by_step_id=None))
        review.judgement, review.completion, review.first_error_step_id = "undetermined", "unknown", None
        result.diagnosis = Diagnosis(error_kind="insufficient_evidence", step_id=None, condition_ids=[],
                                     student_interpretation=None, concept_id=None, concept_name=None,
                                     reason="일부 풀이 줄의 AI 검토가 누락되거나 전체 판정과 달라 전체 정오·개념 진단을 보류했어요.",
                                     check_question=None, check_id=None, check_judgement="not_answered")
    for item in [*result.solution.goals, *review.steps]:
        if item in result.solution.goals and set(item.image_ids) & set(student_image_ids):
            raise ValueError("학생 그림을 문제 풀이 목표의 주어진 근거로 사용할 수 없습니다.")
        if not set(item.image_ids) <= image_ids:
            raise ValueError("풀이 근거가 알 수 없는 이미지를 참조합니다.")
        if not set(item.condition_ids) <= known:
            raise ValueError("풀이가 알 수 없는 조건을 참조합니다.")
    diagnosis = result.diagnosis
    if not set(diagnosis.condition_ids) <= known or (diagnosis.step_id is not None and diagnosis.step_id not in active_steps):
        raise ValueError("진단의 조건·학생 풀이 근거가 올바르지 않습니다.")
    if bool(diagnosis.concept_id) != bool(diagnosis.concept_name):
        raise ValueError("개념 후보의 식별자와 이름이 일치하지 않습니다.")
    _validate_item_reviews(review, expected_items, active_steps=active_steps, has_work=has_work)
    return result


def _validate_item_reviews(review, expected_items, *, active_steps, has_work):
    """Missing task opinions hold completion; absence is never a student error."""
    if not expected_items:
        review.item_reviews = []
        return
    expected = {item['id']: item for item in expected_items}
    received = {}
    for item in review.item_reviews:
        if item.item_id not in expected:
            continue
        if item.item_id in received:
            raise ValueError('같은 물음의 검토 결과가 중복되었습니다.')
        if not set(item.step_ids) <= active_steps:
            raise ValueError('물음의 검토가 현재 학생 풀이에 없는 줄을 참조합니다.')
        item.label = expected[item.item_id]['label']
        if not has_work:
            item.judgement, item.complete, item.step_ids = 'not_answered', False, []
        elif item.judgement in {'correct', 'incorrect'} and not item.step_ids:
            item.judgement, item.complete = 'undetermined', False
        if item.judgement != 'correct':
            item.complete = False
        received[item.item_id] = item
    review.item_reviews = [received.get(item['id']) or QuestionItemReview(
        item_id=item['id'], label=item['label'], judgement='undetermined' if has_work else 'not_answered',
        complete=False, step_ids=[], reason='이 물음의 검토 결과가 없어 판단을 보류했어요.' if has_work else '')
        for item in expected_items]
    if not has_work:
        return
    if any(item.judgement == 'incorrect' for item in review.item_reviews):
        review.judgement, review.completion = 'incorrect', 'incomplete'
    elif any(item.judgement == 'undetermined' for item in review.item_reviews):
        review.judgement, review.completion = 'undetermined', 'unknown'
    elif any(not item.complete for item in review.item_reviews):
        review.completion = 'incomplete'
    elif review.judgement == 'correct':
        review.completion = 'complete'


class SolTutorResponse(VisualTutorResponse):
    classification: None = Field(...)


class SolTutorFollowupResponse(VisualTutorFollowupResponse):
    classification: None = Field(...)


class SolHelpResponse(VisualHelpResponse):
    classification: None = Field(...)


class SolHelpFollowupResponse(VisualHelpFollowupResponse):
    classification: None = Field(...)



class TerraVisualSolver:
    text_only = False
    def __init__(self, transport=None, *, model=MODEL):
        self.model = model
        self.transport = transport or (TerraVisionClient.from_env(prefix='DIDGO_SOLVER', model=model)
                                       if model == SOL_MODEL else TerraVisionClient.from_env())

    def generate(self, problem, context):
        images = problem.get("_visual_images") or []
        if self.text_only and images:
            raise TutorModelError("텍스트 문제풀이 요청에 이미지가 섞여 있어 입력을 확인해야 해요.")
        if not self.text_only and not 1 <= len(images) <= 13:
            raise TutorModelError("문제풀이에 사용할 문제·필기 이미지를 확인해 주세요.")
        separate_type_review = self.model == SOL_MODEL
        has_work = context["has_work"]
        followup = context.get("previous_solution") is not None
        if has_work:
            contract = VisualTutorFollowupResponse if followup else VisualTutorResponse
            name = "visual_tutor_followup" if followup else "visual_tutor_result"
        else:
            contract = VisualHelpFollowupResponse if followup else VisualHelpResponse
            name = "visual_help_followup" if followup else "visual_help_result"
        prompt_context = dict(context)
        if separate_type_review:
            prompt_context.pop('visual_type_context', None)
            prompt_context.pop('previous_classification', None)
            contract = ((SolTutorFollowupResponse if followup else SolTutorResponse) if has_work
                        else (SolHelpFollowupResponse if followup else SolHelpResponse))
        instructions, metadata = build_terra_prompt(problem, prompt_context, text_only=self.text_only)
        instructions += '\n' + INSTRUCTIONS
        if has_work:
            instructions += WORK_INSTRUCTIONS
        if separate_type_review:
            instructions += '\n' + SEPARATE_TYPE_INSTRUCTIONS
            reference = problem.get('type_match') or {}
            metadata['type_reference'] = {key: reference.get(key) for key in (
                'method', 'status', 'selected_type', 'scope', 'is_provisional', 'crosscheck')}
        # For a whole-photo question the visual contract uses problem_text.
        # A distinct selected subquestion must keep both it and the original.
        if not self.text_only and 'problem_text' not in metadata:
            metadata['problem_text'] = metadata.pop('target_text')
        content = [{"type": "input_text", "text": json.dumps(
            metadata, ensure_ascii=False, allow_nan=False, separators=(',', ':'))}]
        for image in images:
            data = image["data"]
            if not isinstance(data, bytes) or sha256(data).hexdigest() != image["sha256"]:
                raise TutorModelError("저장된 문제 이미지와 풀이 입력이 일치하지 않습니다.")
            content.extend([
                {"type": "input_text", "text": json.dumps({key: image[key] for key in (
                    "id", "kind", "source", "view_role", "overview_image_id", "bbox_in_overview") if key in image}, ensure_ascii=False)},
                {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
                 "detail": "high"},
            ])
        payload = {"model": self.model, "instructions": instructions,
                   "input": [{"role": "user", "content": content}], "store": False,
                   "max_output_tokens": 8192, "reasoning": {"effort": "medium"}, "service_tier": "default",
                   "text": {"verbosity": "low", "format": {"type": "json_schema", "name": name,
                                        "strict": True, "schema": strict_output_schema(contract) if separate_type_review else contract.model_json_schema()}}}
        started = monotonic()
        try:
            with model_slot('sol' if separate_type_review else 'terra'):
                response = self.transport.generate_response(payload)
            if isinstance(usage := response.get('usage'), dict):
                record_usage(usage)
            if response.get("status") != "completed":
                reason = (response.get("incomplete_details") or {}).get("reason")
                detail = "출력 토큰 한도에 도달했습니다." if reason == "max_output_tokens" else "응답이 완료되지 않았습니다."
                raise TutorModelError(f"{self.model} 응답 미완료: " + detail)
            if response.get("model") != self.model:
                raise TutorModelError(f"{self.model} 응답의 모델 식별자가 요청과 다릅니다.")
            parsed = json.loads(response["text"])
            if separate_type_review:
                # Saved full responses may predate the lightweight no-work contract.
                candidate = parsed
                if not has_work and isinstance(parsed, dict):
                    candidate = {key: value for key, value in parsed.items() if key not in {'review', 'diagnosis', 'message'}}
                    if isinstance(candidate.get('guidance'), dict):
                        candidate['guidance'] = {key: value for key, value in candidate['guidance'].items()
                                                 if key in {'first_hint', 'scaffold'}}
                contract.model_validate(candidate)
            if followup:
                # Resolve the plan first. Both full and follow-up turns then pass
                # the same assessment boundary and all evidence checks below.
                if not isinstance(parsed, dict) or "solution" in parsed:
                    raise ValueError("후속 응답의 풀이 갱신 형식이 올바르지 않습니다.")
                update = parsed.pop("solution_update")
                parsed["solution"] = context["previous_solution"] if update is None else update
            active = {step["id"] for step in context["steps"] if step["state"] == "active" and step["text"].strip()}
            result = validate_result(parsed, image_ids={image["id"] for image in images},
                                     student_image_ids={image['id'] for image in images if image['kind'] == 'student_work'},
                                     ocr_step_ids={s['id'] for s in original_steps(
                                         context["steps"], context.get('student_text_source', 'handwriting'))},
                                     active_steps=active, has_work=context["has_work"],
                                     step_order=[step["id"] for step in context["steps"] if step["id"] in active],
                                     checked_steps=context.get("numeric_checks", []), expected_items=context.get("question_items", []))
        except TerraVisionError as error:
            raise TutorModelError(f"{self.model} 호출 실패: " + str(error)) from error
        except ValidationError as error:
            # Schema locations and error types only; never log student work or response values.
            fields = {name for model in (VisualTutorResult, VisualTutorFollowup, Solution, Goal, VisualCondition, DerivedCondition,
                                         WorkReview, StepReview, Diagnosis, Guidance) for name in model.model_fields}
            details = []
            for issue in error.errors(include_input=False, include_context=False, include_url=False)[:4]:
                location = ".".join(str(part) if isinstance(part, int) or part in fields else "?" for part in issue["loc"])
                details.append(f"{location}:{issue['type']}")
            raise TutorModelError(f"{self.model} 응답 형식 오류: " + ", ".join(details)) from error
        except json.JSONDecodeError as error:
            raise TutorModelError(f"{self.model} 응답 JSON을 읽지 못했습니다.") from error
        except ValueError as error:
            raise TutorModelError(f"{self.model} 응답 근거 검증 실패: " + str(error)) from error
        except (KeyError, TypeError) as error:
            raise TutorModelError(f"{self.model} 응답의 필수 데이터 구조가 올바르지 않습니다.") from error
        return {"result": result.model_dump(), "model": self.model,
                **({'source': 'sol_text_model' if separate_type_review else 'terra_text_model'} if self.text_only else {}),
                "usage": {**(response.get("usage") or {}), "model_request_seconds": round(monotonic() - started, 4),
                          'solver_identity': solver_identity(text_only=self.text_only, model=self.model)}}


class TerraTextSolver(TerraVisualSolver):
    """Use the existing Terra transport and tutor contract with text input only."""
    text_only = True


def create_problem_solver(*, text_only=False):
    cls = TerraTextSolver if text_only else TerraVisualSolver
    return cls(solver_transport(), model=solver_model())
