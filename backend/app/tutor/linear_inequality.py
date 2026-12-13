"""일차부등식에서 경계값과 범위를 정확한 분수로 비교한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import (
    MAX_TEXT, _ExpressionIssue, _Linear, _equation_result, _equation_sides,
    ambiguous_divisor, expression_notation, normalize_linear_work, normalize_math_text,
)


INEQUALITY_STATUS = 'linear_inequality'
INEQUALITY_UNIT = (2, 1, '03')
INEQUALITY_TYPES = {
    '8103011': '간단한 일차부등식의 풀이',
    '8103014': '괄호가 있는 일차부등식의 풀이',
    '8103015': '계수가 소수인 일차부등식의 풀이',
    '8103016': '계수가 분수인 일차부등식의 풀이',
    '8103017': '계수가 분수와 소수인 일차부등식의 풀이',
}
INEQUALITY_HEADER = re.compile(
    r'^\s*(?:(?:다음|각)\s*)?(?:일차\s*)?부등식(?:을|들을)\s*(?:풀어\s*(?:라|보세요)|풀으시오|푸시오)\s*[.。:：]?\s*'
)
_QUESTION = re.compile(
    r'(?:(?:다음\s*)?(?:일차\s*)?부등식\s*)?([^가-힣]+?)'
    r'(?:의\s*해(?:를\s*구(?:하여라|하시오|해\s*보세요|하면)|는\s*[?？])'
    r'|[을를]\s*(?:풀어(?:라|\s*보세요)|푸시오))\s*[.。?]?'
)
_RELATION = re.compile(r'(<=|>=|<|>)')
_REVERSED = {'<': '>', '>': '<', '<=': '>=', '>=': '<='}
_LATEX_RELATION = {'lt': '<', 'gt': '>', 'le': '<=', 'leq': '<=', 'ge': '>=', 'geq': '>='}
_RELATION_SYMBOLS = str.maketrans({'≤': '<=', '≥': '>=', '＜': '<', '＞': '>', '≦': '<=', '≧': '>='})
_MATH_FRAGMENT = re.compile(r'[A-Za-z\d({.+*/-][A-Za-z\d(){}.+*/=<> \t-]*')
_RANGE_WORDS = {'미만': '<', '이하': '<=', '초과': '>', '이상': '>='}
_RANGE_BOUND = r'[+\-]?[ \t]*(?:\d|\.\d|\()[\d().+*/ \t-]*'
_UNBOUNDED_INTERVAL = re.compile(
    rf'(?:\(\s*-\s*(?:∞|\\infty)\s*,\s*{_RANGE_BOUND}[)\]]'
    rf'|[\[(]\s*{_RANGE_BOUND},\s*\+?\s*(?:∞|\\infty)\s*\))'
)


@dataclass(frozen=True)
class InequalityStep:
    boundary: Fraction
    relation: str
    complete: bool
    coefficient: Fraction
    constant: Fraction
    left: _Linear
    right: _Linear

    @property
    def solution(self):
        return self.boundary, self.relation

    @property
    def original_relation(self):
        return _REVERSED[self.relation] if self.coefficient < 0 else self.relation


@dataclass(frozen=True)
class LinearInequality:
    source_text: str
    expression: str
    variable: str
    original: InequalityStep
    type_code: str


def _normalize_relations(text):
    return re.sub(r'\\(lt|gt|leq?|geq?)(?![A-Za-z])', lambda match: _LATEX_RELATION[match[1]],
                  text.translate(_RELATION_SYMBOLS))


def _notation(text, *, work=False):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '한 줄의 수식이 너무 깁니다.')
    if work:
        return expression_notation(normalize_linear_work(_normalize_relations(text)))
    if ambiguous_divisor(text):
        raise _ExpressionIssue('ambiguous_divisor', '나누는 수가 분수라면 분수 전체를 괄호로 묶어 주세요.')
    return expression_notation(normalize_math_text(_normalize_relations(text)))


def _parse(expression, variable):
    parts = _RELATION.split(expression)
    if len(parts) != 3:
        raise _ExpressionIssue('inequality_notation', '수식 한 줄에 부등호 하나를 적어 주세요.')
    left_text, relation, right_text = parts
    left, right = _equation_sides(f'{left_text}={right_text}', variable)
    result = _equation_result(left, right)
    coefficient = result['coefficient']
    if not coefficient:
        raise _ExpressionIssue('inequality_variable_cancelled', '이 줄에서 문자항이 사라졌어요. 이전 줄의 계산을 확인해 주세요.')
    if coefficient < 0:
        relation = _REVERSED[relation]
    return InequalityStep(result['root'], relation, result['complete'], coefficient, result['constant'], left, right)


def read_linear_inequality(text):
    text = source_text = text.strip()
    number = re.match(r'^[1-9]\d?(?:[.)]|번)?[ \t]*\n', text)
    if number and INEQUALITY_HEADER.match(text[number.end():]):
        # A selected numbered exercise retains its label in the saved source.
        text = text[number.end():].lstrip()
    if not any(symbol in text for symbol in ('<', '>', '≤', '≥', '＜', '＞', '≦', '≧', r'\le', r'\ge', r'\lt', r'\gt')):
        return None
    if question := _QUESTION.fullmatch(text):
        text = question[1]
    else:
        text = INEQUALITY_HEADER.sub('', text, count=1)
    if re.match(r'^\([1-9][0-9]?\)\s*(?:\$|\\\(|\\\[)', text):
        return None
    try:
        expression = _notation(text)
        letters = set(re.findall(r'[A-Za-z]', expression))
        if len(letters) != 1:
            return None
        variable = next(iter(letters))
        step = _parse(expression, variable)
    except _ExpressionIssue:
        return None
    decimal = re.search(r'\.\d+', expression) is not None
    fraction = '/' in expression
    code = ('8103017' if fraction and decimal else '8103016' if fraction else '8103015' if decimal
            else '8103014' if '(' in expression else '8103011')
    return LinearInequality(source_text, expression, variable, step, code)


def read_inequality_step(text, variable):
    return _parse(_notation(text, work=True), variable)


def inequality_answer_exposed(text, problem):
    """Read a final range in model output with the same notation as student work."""
    if _UNBOUNDED_INTERVAL.search(text):
        return True
    text = re.sub(r'(?m)^[ \t]*\d{1,3}\.[ \t]+(?=\S)', '', _normalize_relations(text))
    variable = problem.variable
    text = re.sub(
        rf'(?<!\w)(?:{re.escape(variable)}(?:의\s*범위)?|해의\s*범위)\s*[은는이가:]\s*'
        rf'(?P<bound>{_RANGE_BOUND})\s*(?P<order>{"|".join(_RANGE_WORDS)})',
        lambda match: f'{variable}{_RANGE_WORDS[match["order"]]}{match["bound"]}',
        text,
    )
    for fragment in _MATH_FRAGMENT.finditer(text):
        expression = fragment[0].strip().rstrip('.')
        if not _RELATION.search(expression):
            continue
        try:
            if read_inequality_step(expression, variable).complete:
                return True
        except _ExpressionIssue:
            continue
    return False


def check_stored_inequality_answer(problem, answer):
    if not answer:
        return False
    answer = re.sub(r'^\s*\(해답\)\s*', '', answer)
    # 수식 끝의 LaTeX 줄바꿈만 버리고 나머지 설명이나 복수 답은 그대로 확인한다.
    answer = re.sub(r'\\\\(?=\s*(?:\$|\\[)\]]|$))', ' ', answer)
    try:
        step = read_inequality_step(answer, problem.variable)
    except _ExpressionIssue:
        return False
    return step.complete and step.solution == problem.original.solution


def check_inequality_step(problem, text):
    return check_inequality_relation(problem, read_inequality_step(text, problem.variable))


def check_inequality_relation(problem, step):
    boundary, relation = problem.original.solution
    if step.relation[0] != relation[0]:
        return False, False, 'inequality_direction', '이 줄에서 해의 범위 방향이 달라졌어요.'
    if step.boundary != boundary:
        return False, False, 'inequality_boundary', '이 줄에서 해의 경계값이 달라졌어요.'
    if step.relation != relation:
        return False, False, 'inequality_inclusion', '이 줄에서 경계값이 해에 포함되는지가 달라졌어요.'
    return True, step.complete, 'equivalent_inequality', '원래 부등식과 같은 해의 범위를 유지해요.'
