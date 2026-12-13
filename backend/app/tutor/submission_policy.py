"""풀이 확인 결과를 학생에게 보일 행동으로 변환한다. 모델은 판정을 변경할 수 없다."""

from dataclasses import dataclass
import re

from .answer_format import FRACTION_MESSAGE, FRACTION_REASON
from .expression_recovery import RECOVERY_STATUS
from .frequency_percentage import FREQUENCY_PERCENTAGE_STATUS
from .number_problem import CORRECTION_TYPE
from .problem_target import ARITHMETIC_STATUSES
from .step_verifier import ASSESSMENT_REASONING_REQUIRED


_SUBMITTED_QUESTION = re.compile(
    r'^(?:왜|어떻게|무엇을|무엇이)\s|[?？]\s*$|'
    r'(?:나요|까요|궁금해요|(?:설명해|알려|도와)\s*(?:주세요|줘요?))\s*[.!。]?\s*$'
)


def is_submitted_question(text):
    return bool(_SUBMITTED_QUESTION.search(text))


def question_only_submission(intent, text, *, assessment, has_steps, help_comment=False):
    """A practice question sent via the submit button is still a help request."""
    if intent != 'submit' or assessment or has_steps:
        return False
    return is_submitted_question(text) or (help_comment and not re.search(r'[\d=＝]', text))


def can_explain_equation(observed):
    """확인한 등식 자체만으로 해와 대입 검산을 제시할 수 있는지 판정한다."""
    return (observed['problem_supported'] and not observed['table'] and observed['solution'] is not None
            and observed['target_analysis']['status'] == 'single_equation')


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    message: str
    source: str = 'policy'


def input_check_message(observed, *, neutral=False):
    """채점에 앞서 확인할 줄과 표기만 안내한다."""
    result = observed["verification"]
    unresolved = result["earliest_unresolved_step_id"]
    if unresolved is None and result["reason_code"] == "word_setup_unreadable":
        unresolved = next((row["step_id"] for row in result["steps"]
                           if row["reason_code"] == "word_setup_unreadable"), None)
    line = next(((index, step) for index, step in enumerate(observed["steps"], 1)
                 if step["id"] == unresolved), None)
    if line is None:
        return None
    index, step = line
    prefix = f"풀이 {index}번째 줄"
    if step["state"] == "uncertain":
        return (f"{prefix}이 아직 ‘확인 필요’예요. 사진과 대조해 수정한 뒤 ‘사용’을 선택해 주세요. "
                "아래 줄에 다시 적었다면 원래 줄을 ‘지운 줄’로 바꾸고 제출해 주세요.")
    row = next((row for row in result["steps"] if row["step_id"] == unresolved), {})
    code = row.get("reason_code")
    if code == 'ambiguous_divisor':
        return f"{prefix}에서 나누는 수가 분수라면 분수 전체를 괄호로 묶어 주세요."
    if (code == "unsupported_variable"
            and observed["target_analysis"]["status"] not in ARITHMETIC_STATUSES | {
                RECOVERY_STATUS, FREQUENCY_PERCENTAGE_STATUS, "substitution", "rational_order",
            }):
        variable = observed["source"]["variable"] if observed["source"] else None
        if variable:
            return f"{prefix}에 다른 문자가 있어요. 같은 미지수라면 대소문자까지 ‘{variable}’로 맞춰 주세요."
    if code in {"invalid_syntax", "ambiguous_notation", "ambiguous_division", "word_setup_unreadable"}:
        return f"{prefix}의 수식을 읽기 어려워요. 괄호와 연산 기호를 확인하고, 생략한 곱셈은 × 또는 *로 적어 주세요."
    if neutral:
        return f"{prefix}의 입력을 확인하기 어려워요. 기호와 표기를 확인한 뒤 다시 제출해 주세요."
    if code in {"order_notation", "order_values", "inequality_notation", "frequency_step_notation", "unreadable_structured_step"}:
        return f"{prefix}을 확인해 주세요. {row['reason']}"
    return f"{prefix}의 수식을 자동으로 확인하기 어려워요. 숫자와 기호를 확인한 뒤 다시 제출해 주세요."


def _completion_message(observed):
    status = observed['target_analysis']['status']
    number_problem = observed['number_problem']
    message = ("입력한 풀이가 원래 식과 같은 값을 유지했고, 문자항과 상수항을 정리했어요."
               if status == "linear_expression" else "입력한 활성 풀이와 마지막 답이 확인한 등식의 해를 유지해요. 다른 문제를 도움 없이 푸는 독립 확인은 별도로 진행해요.")
    if observed['word_problem']:
        message = "문장의 조건을 담은 식과 마지막 답을 모두 확인했어요."
    elif observed['recovery']:
        message = "주어진 조건을 되돌리는 과정과 마지막 식을 확인했어요."
    elif observed['transform']:
        message = "주어진 조건을 등식으로 옮긴 과정과 마지막 해를 확인했어요."
    elif observed['inequality']:
        message = "입력한 풀이와 마지막 답이 원래 부등식과 같은 해의 범위를 유지해요."
    elif observed['graph']:
        message = '문제에서 요구한 값과 입력한 풀이를 확인했어요.'
    elif observed['table']:
        message = '표의 도수와 상대도수의 관계를 이용한 풀이와 답을 확인했어요.'
    elif observed['number_theory']:
        message = '주어진 자연수와 입력한 풀이를 확인했어요.'
    elif observed['structured_reasoning']:
        message = '문제에서 요구한 답과 적어 준 계산을 확인했어요.'
    elif number_problem:
        message = ("처음 수를 구한 식과 바르게 계산한 최종 답을 확인했어요." if number_problem.type_code == CORRECTION_TYPE
                   else "빈칸에 넣은 수가 원래 등식을 만족해요.")
    elif status in ARITHMETIC_STATUSES or observed['substitution']:
        message = "계산한 줄과 마지막 답이 원래 식의 값과 같아요."
    elif observed['order']:
        message = "문제에서 요구한 수의 비교와 답을 확인했어요."
    return message


def decide_verification(observed, *, intent, assessment, requires_submission, concept_help, has_work):
    """입력 확인과 명시적인 답 요청을 처리한 뒤, 도움 생성 전에 적용하는 공통 규칙."""
    if concept_help:
        return None
    verification = observed['verification']
    submitted = intent == 'submit'
    if submitted and (observed.get('answer_format') or {}).get('required'):
        return Decision('retry', FRACTION_REASON, FRACTION_MESSAGE, 'answer_format_policy')
    if submitted and verification['judgement'] == 'incorrect':
        return Decision('retry', 'incorrect_work_without_hint', '다시 확인할 풀이가 있어요.')

    correct = observed['tool_supported'] and verification['judgement'] == 'correct'
    if correct and verification['completion'] == 'complete':
        if requires_submission and not submitted:
            return Decision('request_attempt', 'assessment_requires_submission',
                            '입력한 풀이를 제출해 주세요. 제출한 풀이를 확인한 뒤 다음으로 이어갈 수 있어요.')
        if assessment:
            return Decision('complete', 'verified_assessment_work', '지원 범위에서 현재 문제의 풀이와 답을 확인했어요.')
        return Decision('complete', 'verified_current_work', _completion_message(observed))
    if not submitted:
        return None
    if correct and assessment:
        message = ('답은 맞아요. 답을 구한 식이나 근거를 함께 적어 주세요.'
                   if verification['reason_code'] == ASSESSMENT_REASONING_REQUIRED
                   else '여기까지 입력한 풀이를 확인했어요. 마지막 답까지 작성해 주세요.')
        return Decision('continue', 'assessment_incomplete_without_hint', message)
    if assessment:
        return Decision('undetermined', 'assessment_not_verified',
                        input_check_message(observed, neutral=True)
                        or '이 문제는 자동 판정 범위 밖이라 이번 독립 수행은 판정을 보류했어요.')
    if correct and has_work:
        message = '여기까지 입력한 풀이가 맞아요. 다음 풀이를 입력해 주세요.'
        # 연습에서도 문제 자체가 특정 풀이 과정을 요구할 수 있다.
        last = next((row for row in reversed(verification['steps']) if not row.get('skipped')), None)
        if (last and last['reason_code'].endswith(('_reasoning_required', '_reason_needed', '_proof_needed'))
                and last.get('reason')):
            message = last['reason']
        return Decision('continue', 'correct_work_without_hint', message)
    if verification['action'] == 'unsupported' and has_work:
        detail = input_check_message(observed) or {
            'variable_denominator': '원래 식의 분모에 문자가 있어 현재 자동 채점할 수 없어요.',
            'unsupported_observation': '입력한 풀이 표현을 현재 자동 채점으로 확인하기 어려워요.',
        }.get(verification['reason_code'], '이 문제는 현재 자동 채점 범위 밖이에요.')
        return Decision('undetermined', 'submitted_work_not_verified', detail + ' 이번 풀이의 판정은 보류했어요.')
    return None
