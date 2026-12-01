"""정수와 유리수 단원에서 빈칸 등식과 바른 계산 문제를 검증기에 연결한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .guided_feedback import _sides
from .step_verifier import RATIONAL_PROFILE, _equation, expression_value, verify
from .word_problem import mark_setup_issue


BLANK_TYPE = '7102026'
CORRECTION_TYPE = '7102027'
NUMBER_PROBLEM_TYPES = {BLANK_TYPE, CORRECTION_TYPE}
_FILL = r'(?:(?:다음)?(?:□|빈칸)(?:안에)?알맞은수를(?:구하여라|구하시오|구하세요|써넣어라|쓰시오))'
_END = r'(?:[.,。:：，]*|(?:일때[,，]?|이성립하도록[,，]?)' + _FILL + r'[.。]*(?:□)?)'
_SYMBOLS = r'[0-9.()+\-*/□]'
_BLANK = re.compile(rf'(?P<first>{_SYMBOLS}+)=\s*(?P<second>{_SYMBOLS}+){_END}')
_VARIABLE = re.compile(r'(?P<equation>[A-Za-z0-9.()+\-*/=]+)일때[,，]?(?P<variable>[A-Za-z])의값을구(?:하여라|하시오|하세요)[.。]?')
_AMOUNT = r'(?:[+-]?\d+(?:\.\d+|/\d+)?|[+-]?\([+-]?\d+(?:\.\d+|/\d+)?\))'
_CORRECTION = re.compile(
    rf'어떤(?:정수|유리수|수)(?:에|에서)(?P<amount>{_AMOUNT})(?:을|를)'
    r'(?P<correct>더해야|빼야|빼어야)할것을잘못하여(?P<wrong>더하였더니|더했더니|빼었더니|뺐더니)'
    rf'(?:그결과가)?(?P<result>{_AMOUNT})(?:이|가)되었다[.。]'
    r'바르게계산한(?:답|값|결과)를?을?구(?:하여라|하시오|하세요)[.。]?'
)
_NUMBER_LINE = re.compile(r'(?:답\s*[:：]\s*)?[\d.\s+*/()=\-−‒×÷（）＝\[\]{}]+')
_SIMPLE_ANSWER = re.compile(rf'(?:답\s*[:：]\s*)?({_AMOUNT})')


@dataclass(frozen=True)
class NumberProblem:
    type_code: str
    equation: str
    answer: Fraction
    adjustment: Fraction | None = None


def is_blank_prompt(text):
    compact = ''.join(text.split()).replace(r'\square', '□').replace('$', '')
    return re.fullmatch(_FILL + r'[.,。:：，]*', compact) is not None


def read_number_problem(text):
    """확인된 원문이 허용한 문제 구조와 일치할 때만 판정 대상을 만든다."""
    if not text:
        return None
    compact = ''.join(text.split()).replace(r'\square', '□')
    try:
        if match := _CORRECTION.fullmatch(compact):
            add = match['correct'] == '더해야'
            if add == match['wrong'].startswith('더'):
                return None
            amount = expression_value(match['amount'], 'x')[1]
            adjustment = amount if add else -amount
            if not adjustment:
                return None
            wrong = expression_value(match['result'], 'x')[1]
            return NumberProblem(CORRECTION_TYPE, f'x-({adjustment})={wrong}', wrong + 2 * adjustment, adjustment)
        body = re.sub(r'^' + _FILL + r'[.,。:：，]*', '', compact)
        match = _BLANK.fullmatch(body)
        if match:
            equation = match['first'] + '=' + match['second']
            if equation.count('□') != 1 or '*' in equation:
                return None
            equation = equation.replace('□', 'x')
        elif match := _VARIABLE.fullmatch(compact):
            equation = match['equation']
            if re.findall(r'[A-Za-z]', equation) != [match['variable']] or '*' in equation or not set('+-') & set(equation[1:]):
                return None
            equation = equation.replace(match['variable'], 'x')
        else:
            return None
        answer = _equation(equation, 'x')['root']
        if answer is not None:
            return NumberProblem(BLANK_TYPE, equation, answer)
    except ValueError:
        return None


def verify_number_problem(problem, source, work):
    """미지수를 구한 등식과, 필요한 경우 바른 연산 결과를 각각 기존 도구로 확인한다."""
    steps = work['steps']
    active = [i for i, step in enumerate(steps) if step['state'] != 'deleted']
    if not active:
        return verify(source, work)
    variable = source['variable']
    notation = str.maketrans('□−‒（）＝', variable + '--()=')
    normalized = [dict(step, text=step['text'].translate(notation).replace(r'\square', variable)) for step in steps]
    if problem.type_code == BLANK_TYPE:
        last = normalized[active[-1]]
        if match := _SIMPLE_ANSWER.fullmatch(last['text'].strip()):
            last['text'] = variable + '=' + match[1]
        return verify(source, dict(work, steps=normalized))

    first = normalized[active[0]]
    if first['state'] == 'uncertain':
        return verify(source, work)
    split = next((i for i in active[1:] if normalized[i]['state'] == 'active'
                  and _NUMBER_LINE.fullmatch(normalized[i]['text'].strip())), len(steps))
    prefix = verify(source, dict(work, steps=normalized[:split]))
    reference = _sides(source['equation'], variable)
    try:
        first_sides = _sides(first['text'], variable)
    except ValueError:
        reason = 'word_setup_required' if _NUMBER_LINE.fullmatch(first['text'].strip()) else 'word_setup_unreadable'
    else:
        if first_sides in (reference, reference[::-1]):
            reason = None
        elif _equation(first['text'], variable)['complete']:
            reason = 'word_setup_required'
        else:
            reason = 'word_setup_mismatch'
    if reason:
        checked = verify(source, work)
        mark_setup_issue(checked, reason, '잘못 계산한 식에서 어떤 수를 미지수로 놓아 보세요.')
        return checked
    if prefix['judgement'] != 'correct' or prefix['completion'] != 'complete':
        if split < len(steps):
            later = verify(source, dict(work, steps=steps[split:]))['steps']
            for row in later:
                if not row['skipped']:
                    row.update(judgement='undetermined', reason_code='word_answer_pending', reason='먼저 처음 수를 구해 주세요.')
            prefix['steps'].extend(later)
        return prefix
    if split == len(steps):
        prefix.update(completion='incomplete', reason_code='word_answer_required')
        return prefix
    suffix_steps = [dict(step, text=re.sub(r'^답\s*[:：]\s*', '', step['text'].strip())) for step in normalized[split:]]
    suffix = verify(dict(source, profile=RATIONAL_PROFILE, equation=str(problem.answer)), dict(work, steps=suffix_steps))
    for key in ('judgement', 'action', 'completion', 'first_error_step_id', 'first_observed_error_step_id', 'earliest_unresolved_step_id', 'reason'):
        prefix[key] = suffix[key]
    prefix['reason_code'] = ('word_answer_mismatch' if suffix['judgement'] == 'incorrect' else
                             'word_answer_verified' if suffix['completion'] == 'complete' and suffix['judgement'] == 'correct' else
                             'word_answer_required' if suffix['judgement'] == 'correct' else suffix['reason_code'])
    prefix['valid_prefix_until_step_id'] = suffix['valid_prefix_until_step_id'] or prefix['valid_prefix_until_step_id']
    prefix['steps'].extend(suffix['steps'])
    return prefix
