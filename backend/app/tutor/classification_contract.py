# 유형 분류의 입출력 형식 검증 전용 모듈
# 모델 실행·검색·DB 저장은 별도 처리
# 동일 문항을 찾지 못해도 유형 확정 가능
# 형식 검증과 수학적 정오 판정은 별개
# 입력 검증은 ClassificationRequest.model_validate(payload) 사용
# 판정 검증은 validate_decision(request, decision_payload), 출력은 result.model_dump(mode="json") 사용

from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StrictStr,
    StringConstraints, TypeAdapter, model_validator,
)


SUPPORTED_GRADES = (1, 2, 3)
Grade = Annotated[int, Field(strict=True, ge=1, le=3)]
Semester = Annotated[int, Field(strict=True, ge=1, le=2)]
TopicCode = Annotated[StrictStr, Field(pattern=r"^[0-9]{7}$")]
ClarificationField = Literal[
    "grade", "confirmation", "question_text", "equations", "conditions",
    "figures", "tables", "targets",
]


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("공백만 있는 문자열은 사용할 수 없습니다.")
    # 수식·기호·숫자 원문 보존
    return value


Text = Annotated[StrictStr, Field(min_length=1, max_length=16000), AfterValidator(_not_blank)]
Identifier = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=255)]


class ContractModel(BaseModel):
    # 오타 필드나 별도 학생 풀이·정답 입력이 묵시적으로 무시되는 오류 방지
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, revalidate_instances="always")


class FigureInput(ContractModel):
    id: Identifier
    description: StrictStr = Field(default="", max_length=16000)
    conditions: list[Text] = Field(default_factory=list, max_length=64)
    unreadable_parts: list[Text] = Field(default_factory=list, max_length=32)
    region_id: Identifier | None = None


class TableInput(ContractModel):
    id: Identifier
    # 병합 머리글을 펼친 직사각형 격자, 의도한 빈칸은 ""로 보존
    rows: list[Annotated[list[StrictStr], Field(min_length=1, max_length=100)]] = Field(min_length=1, max_length=200)
    unreadable_parts: list[Text] = Field(default_factory=list, max_length=32)
    region_id: Identifier | None = None

    @model_validator(mode="after")
    def rectangular(self) -> Self:
        if any(len(row) != len(self.rows[0]) for row in self.rows):
            raise ValueError("표의 모든 행은 같은 열 수를 가져야 합니다.")
        return self


class ClassificationRequest(ContractModel):
    schema_version: Literal["1.0"] = "1.0"
    grade: Grade | None = None
    semester: Semester | None = None
    question_text: StrictStr = Field(default="", max_length=16000)
    equations: list[Text] = Field(default_factory=list, max_length=64)
    conditions: list[Text] = Field(default_factory=list, max_length=64)
    targets: list[Text] = Field(default_factory=list, max_length=16)
    # 존재 여부 미확인(None)과 자료 없음 구분
    has_figure: StrictBool | None = None
    has_table: StrictBool | None = None
    figures: list[FigureInput] = Field(default_factory=list, max_length=16)
    tables: list[TableInput] = Field(default_factory=list, max_length=16)
    user_confirmed: StrictBool = False
    missing_information: list[ClarificationField] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def consistent_input(self) -> Self:
        if not (self.question_text.strip() or self.equations or self.conditions
                or self.figures or self.tables or self.targets):
            raise ValueError("본문·수식·조건 등 분류할 내용을 입력해 주세요.")
        if self.has_figure is False and self.figures:
            raise ValueError("도형 없음 표시와 도형 데이터가 충돌합니다.")
        if self.has_table is False and self.tables:
            raise ValueError("표 없음 표시와 표 데이터가 충돌합니다.")
        for items in (self.figures, self.tables):
            if len({item.id for item in items}) != len(items):
                raise ValueError("같은 종류의 도형·표 ID는 중복할 수 없습니다.")
        return self

    def blocking_fields(self) -> list[ClarificationField]:
        # 명시된 누락 정보만 탐지하고 본문을 통한 도형 추측 제외
        missing = list(self.missing_information)
        if self.grade is None:
            missing.append("grade")
        if not self.user_confirmed:
            missing.append("confirmation")
        if self.has_figure is None or (self.has_figure and not self.figures):
            missing.append("figures")
        if any((not f.description.strip() and not f.conditions) or f.unreadable_parts for f in self.figures):
            missing.append("figures")
        if self.has_table is None or (self.has_table and not self.tables):
            missing.append("tables")
        if any(table.unreadable_parts for table in self.tables):
            missing.append("tables")
        if not self.question_text.strip() and not self.targets:
            missing.append("targets")
        return list(dict.fromkeys(missing))


class TypeCandidate(ContractModel):
    source_topic_code: TopicCode
    source_topic_name: Text
    reference_question_ids: list[Identifier] = Field(default_factory=list, max_length=5)
    # LinearSVC 점수는 음수나 1 초과도 가능하므로 확률 해석 금지
    score: Annotated[float, Field(strict=True, allow_inf_nan=False)] | None = None
    score_name: Identifier | None = None
    reasons: list[Text] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def named_score(self) -> Self:
        if (self.score is None) != (self.score_name is None):
            raise ValueError("점수와 점수 이름은 함께 지정해야 합니다.")
        if len(set(self.reference_question_ids)) != len(self.reference_question_ids):
            raise ValueError("참고 문항 ID가 중복됐습니다.")
        return self


CandidateList = Annotated[list[TypeCandidate], Field(max_length=5)]


class GradeCandidate(ContractModel):
    grade: Grade
    score: Annotated[float, Field(strict=True, allow_inf_nan=False)]
    score_name: Literal["linear_svc_grade_margin"] = "linear_svc_grade_margin"


class DecisionBase(ContractModel):
    schema_version: Literal["1.0"] = "1.0"
    reasons: list[Text] = Field(min_length=1, max_length=16)
    grade: Grade | None = None
    grade_source: Literal["provided", "predicted"] | None = None
    grade_candidates: list[GradeCandidate] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def consistent_grade(self) -> Self:
        if (self.grade is None) != (self.grade_source is None):
            raise ValueError("학년과 학년의 출처는 함께 지정해야 합니다.")
        if len({c.grade for c in self.grade_candidates}) != len(self.grade_candidates):
            raise ValueError("학년 후보가 중복됐습니다.")
        if self.grade_source == "predicted" and (
            not self.grade_candidates or self.grade_candidates[0].grade != self.grade
        ):
            raise ValueError("추정 학년은 학년 후보 1순위와 같아야 합니다.")
        return self


class ClassifiedResult(DecisionBase):
    status: Literal["classified"] = "classified"
    source_topic_code: TopicCode
    source_topic_name: Text
    # 유형만 확정되고 동일 문항이 없으면 None
    matched_question_id: Identifier | None = None
    method: Literal["exact_match", "retrieval", "model", "hybrid", "manual"]
    candidates: CandidateList = Field(default_factory=list)

    @model_validator(mode="after")
    def selected_type(self) -> Self:
        if self.method == "exact_match" and self.matched_question_id is None:
            raise ValueError("동일 문항 매칭에는 실제 매칭 문항 ID가 필요합니다.")
        if self.candidates and self.candidates[0].source_topic_code != self.source_topic_code:
            raise ValueError("최종 선택 유형이 후보 1순위와 다릅니다. 최종 순서를 반영해 주세요.")
        return self


class CandidatesResult(DecisionBase):
    status: Literal["candidates"] = "candidates"
    candidates: Annotated[list[TypeCandidate], Field(min_length=1, max_length=5)]


class ClarificationQuestion(ContractModel):
    field: ClarificationField
    question: Text


class ClarificationResult(DecisionBase):
    status: Literal["needs_clarification"] = "needs_clarification"
    questions: list[ClarificationQuestion] = Field(min_length=1, max_length=16)
    candidates: CandidateList = Field(default_factory=list)


class UnsupportedResult(DecisionBase):
    status: Literal["unsupported"] = "unsupported"


ClassificationDecision = Annotated[
    ClassifiedResult | CandidatesResult | ClarificationResult | UnsupportedResult,
    Field(discriminator="status"),
]
DECISION_ADAPTER = TypeAdapter(ClassificationDecision)


def validate_decision(
    request: ClassificationRequest | dict,
    decision: ClassificationDecision | dict,
) -> ClassificationDecision:
    # 입력과 결과의 일관성 검사, DB 내 실제 유형·문항 존재 여부는 저장 단계에서 확인
    request = ClassificationRequest.model_validate(request)
    result = DECISION_ADAPTER.validate_python(decision)
    effective = request
    if result.grade_source == "provided" and result.grade != request.grade:
        raise ValueError("결과의 학년과 입력한 학년이 다릅니다.")
    if result.grade_source == "predicted":
        if request.grade is not None:
            raise ValueError("입력한 학년을 추정 학년으로 덮어쓸 수 없습니다.")
        effective = ClassificationRequest.model_validate({
            **request.model_dump(), "grade": result.grade,
            "missing_information": [f for f in request.missing_information if f != "grade"],
        })
    if request.grade is not None and request.grade not in SUPPORTED_GRADES:
        if not isinstance(result, UnsupportedResult):
            raise ValueError("현재 지원 범위는 중1~중3입니다. 지원 범위 밖 결과로 반환해야 합니다.")
    if isinstance(result, (ClassifiedResult, CandidatesResult)):
        missing = effective.blocking_fields()
        if missing:
            raise ValueError("입력 확인·정보 보완이 필요합니다: " + ", ".join(missing))
    candidates = getattr(result, "candidates", [])
    if len({c.source_topic_code for c in candidates}) != len(candidates):
        raise ValueError("후보는 문항별이 아닌 유형별로 합쳐야 합니다.")
    return result


def classification_json_schema() -> dict:
    # 프런트엔드와 API가 공유할 JSON 스키마 제공
    return {"input": ClassificationRequest.model_json_schema(), "output": DECISION_ADAPTER.json_schema()}
