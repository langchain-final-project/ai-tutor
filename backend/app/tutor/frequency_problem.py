"""부분 도수와 상대도수가 주어진 문제를 같은 일차방정식으로 확인한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import (
    MAX_DEPTH, _ExpressionIssue, _equation_result, _equation_sides, expression_notation,
    expression_value, normalize_math_text,
)


FREQUENCY_TOTAL_TYPE = '7208034'
_COUNT = r'[1-9][0-9]{0,5}'
_NUMBER = r'(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})'
_RATE = rf'(?:{_NUMBER}%|{_NUMBER}|\(?{_COUNT}/{_COUNT}\)?)'
_DIRECT_PART = re.compile(
    rf'계급의도수가(?P<count>{_COUNT})(?:이고|이며)[,，]?'
    rf'(?:이|그)계급의상대도수가(?P<rate>{_RATE})'
    r'(?:일때[,，]?|였다[.。]|이다[.。])'
)
_DIRECT_RATE = re.compile(
    rf'상대도수가(?P<rate>{_RATE})인계급의(?:학생의?수|도수)가(?P<count>{_COUNT})(?P<unit>명)?'
    r'(?:일때[,，]?|이었다[.。]|이다[.。])'
)
_STUDENT_PERCENT = re.compile(
    rf'미만인학생(?:의?수가|은|이)(?P<count>{_COUNT})(?P<unit>명)(?:이고|이며)[,，]?'
    rf'(?:이는|이수가|그수가)(?P<scope>[1-9][0-9]?학년)?전체의(?P<rate>{_NUMBER}%)'
    r'(?:를차지할때[,，]?|라고한다[.。]|이다[.。]|일때[,，]?)'
)
_INTERVAL_PART = re.compile(
    rf'(?<![\d.])(?P<lower>\d{{1,3}})초이상(?P<upper>\d{{1,3}})초미만인계급'
    rf'(?:에속하는학생이|의도수가)전체(?:학생)?의(?P<rate>{_NUMBER}%)(?:이고|이며)[,，]?'
    rf'(?:이|그)계급의도수(?:가|는)(?P<count>{_COUNT})(?P<unit>명)일때[,，]?'
)
_TOTAL_ASK = re.compile(
    r'(?:(?:전체도수|도수의총합)(?:를|을)구(?:하여라|하시오|하세요)[.。]?'
    r'|(?:전체도수|도수의총합|전체학생의?수)는[?？]'
    r'|전체학생의?수(?:를|을)구(?:하여라|하시오|하세요)[.。]?'
    r'|전체학생(?:은|이|의?수는)(?:모두)?몇명(?:인가|인지구(?:하여라|하시오|하세요))[.。?？]?)'
    r'(?:\\square)?$'
)
_ANSWER = re.compile(rf'(?:답\s*[:：]?\s*)?(?:x\s*=\s*)?([+-]?{_NUMBER})\s*(명|개)?')
_PERCENT = re.compile(rf'(?<![.0-9])({_NUMBER})\s*\\?%')
_INTERVAL_RATE = re.compile(
    rf'([0-9]{{1,3}})초(이상|초과)([0-9]{{1,3}})초(미만|이하)'
    rf'(?:인계급(?:에속하는학생|의도수)?)?(?:이|은|는|가)전체(?:학생)?의({_NUMBER}%)'
    r'(?:이다|입니다)?'
)
_PART_COUNT = re.compile(
    rf'전체(?:학생)?의({_NUMBER}%)(?:가|는|=)([0-9]{{1,6}})(명|개)(?:이라는말|이라는뜻|이다|입니다)?'
)
_DEFINE_TOTAL = re.compile(r'전체(?:학생(?:의?수)?|인원)?(?:를|을)x(?:명)?(?:로|으로|라|라고)(?:두면|두자|놓으면|놓자|하면|하자)')
_RECIPROCAL_PRODUCT = re.compile(rf'\s*({_COUNT})\s*\*\s*(\(?\s*{_COUNT}\s*/\s*{_COUNT}\s*\)?)\s*')
_TOTAL_SCOPE = re.compile(r'(?:이자료의|(?P<scope>[가-힣]{1,15}반|[1-9][0-9]?학년)|이때[,，]?)?')
_GRADE_SCOPE = re.compile(r'(?<![0-9])[1-9][0-9]?학년')
_CLASS_SCOPE = re.compile(r'^(?:어느|어떤)?([가-힣]{1,15}반)(?=의?학생|에서)')
_SETUP = 'frequency_total_setup_verified'
_DIRECT = 'frequency_total_calculation_verified'
_SETUP_RETRY = '첫 식에서 확인한 도수와 상대도수가 각각 어떻게 쓰였는지 확인해 보세요.'


def division_terms(text):
    """수 전체를 한 번 나누는 식에서 피제수와 제수를 찾는다."""
    text = expression_notation(text).strip()
    for _ in range(MAX_DEPTH + 1):
        depth, slash = 0, None
        wrapped = text.startswith('(') and text.endswith(')')
        for index, char in enumerate(text):
            if depth == 0 and index:
                wrapped = False
                # 10+2/x에서 나누어지는 항은 2뿐이다. (10+2)/x와 구별한다.
                if char in '+-' and slash is None:
                    return None
            if char == '/' and depth == 0:
                if slash is not None:
                    return None
                slash = index
            depth += (char == '(') - (char == ')')
        if wrapped:
            text = text[1:-1].strip()
        else:
            return (text[:slash], text[slash + 1:]) if slash is not None else None
    return None


def _ratio(text):
    if text.endswith('%'):
        return Fraction(text[:-1]) / 100
    if text.startswith('(') != text.endswith(')'):
        raise ValueError('Unpaired parentheses in relative frequency')
    return Fraction(text.removeprefix('(').removesuffix(')'))


@dataclass(frozen=True)
class FrequencyTableTotal:
    type_code = FREQUENCY_TOTAL_TYPE
    lower: int | None
    upper: int | None
    rate: int | Fraction
    count: int
    unit: str = ''
    rate_label: str = ''

    def __post_init__(self):
        if not 0 < self.ratio <= 1 or self.count <= 0 or (self.count / self.ratio).denominator != 1:
            raise ValueError('Whole frequency requires a positive count and an exact integer total')

    @property
    def ratio(self):
        return Fraction(self.rate, 100) if isinstance(self.rate, int) else self.rate

    @property
    def answer(self):
        return int(self.count / self.ratio)

    @property
    def target(self):
        return f'({self.ratio})*x={self.count}'

    @property
    def key(self):
        return 'frequency_total', self.count, self.ratio

    def matches_answer(self, text):
        try:
            match = _ANSWER.fullmatch(normalize_math_text(text).strip(' \\'))
        except _ExpressionIssue:
            return False
        return bool(match and self._unit_matches(match[2]) and Fraction(match[1]) == self.answer)

    def _unit_matches(self, unit):
        return not unit or unit == (self.unit or ('명' if self.lower is not None else '개'))

    def is_work(self, text):
        return self._stated_step(text) is not None or bool(re.fullmatch(r'[0-9x+*/=().\s-]+', self.work_text(text)))

    def _stated_step(self, text):
        """학생이 원본 표에서 확인한 계급과 도수만 근거로 설명을 대조한다."""
        if self.lower is None or self.upper is None:
            return None
        try:
            plain = normalize_math_text(text).replace(r'\%', '%').replace('％', '%')
        except _ExpressionIssue:
            return None
        if re.search(r'\d\s+\d', plain):
            return None
        body = re.sub(r'\s+', '', plain).removesuffix('.')
        if match := _INTERVAL_RATE.fullmatch(body):
            if (int(match[1]), match[2], int(match[3]), match[4]) != (self.lower, '이상', self.upper, '미만'):
                return False, False, 'frequency_total_interval', '문제에서 정한 계급의 양 끝 값과 이상·미만을 확인해 보세요.'
            if _ratio(match[5]) != self.ratio:
                return False, False, 'frequency_total_rate', '해당 계급의 학생이 전체의 몇 퍼센트인지 확인해 보세요.'
            return True, False, 'frequency_total_interval_verified', '문제의 계급 범위와 비율이 일치해요.'
        if match := _PART_COUNT.fullmatch(body):
            if (_ratio(match[1]), int(match[2]), match[3]) != (self.ratio, self.count, '명'):
                return False, False, 'frequency_total_part', '문제의 비율과 원본 표에서 확인한 학생 수를 대조해 보세요.'
            return True, False, 'frequency_total_part_verified', '해당 계급의 도수와 전체에서 차지하는 비율이 맞아요.'
        if _DEFINE_TOTAL.fullmatch(body):
            return True, False, 'frequency_total_unknown', '전체 학생 수를 x로 놓았어요.'
        return None

    def work_text(self, text):
        try:
            plain = normalize_math_text(text).translate(str.maketrans('·⋅', '**'))
        except _ExpressionIssue:
            return text
        match = _ANSWER.fullmatch(plain)
        if match and self._unit_matches(match[2]):
            return f'x={match[1]}'
        plain = re.sub(r'^답\s*[:：]?\s*', '', plain)
        ending = re.search(r'(명|개)\s*$', plain)
        if ending and self._unit_matches(ending[1]):
            plain = plain[:ending.start()].rstrip()
        if not re.fullmatch(r'[0-9x+*/=().%\s\\-]+', plain):
            return text
        return _PERCENT.sub(lambda value: f'({Fraction(value[1]) / 100})', plain)

    def check_step(self, text, resolved):
        if statement := self._stated_step(text):
            return statement
        text = self.work_text(text)
        sides = text.split('=')
        if (len(sides) == 3 and sides[0].strip() == 'x' and '/' in sides[1]
                and 'x' not in sides[1] and re.fullmatch(_NUMBER, sides[2].strip())):
            # x = 도수 ÷ 상대도수 = 전체값에서 두 번째 등호의 계산부터 확인한다.
            if expression_value(sides[1], '')[1] != Fraction(sides[2].strip()):
                return False, False, 'frequency_total_calculation', '두 번째 등호 뒤의 계산 결과를 확인해 보세요.'
            sides = sides[:2]
            text = '='.join(sides)
        if len(sides) == 2:
            for calculation, result in (sides, sides[::-1]):
                isolates_total = result.strip() == 'x'
                if isolates_total and (product := _RECIPROCAL_PRODUCT.fullmatch(calculation)):
                    if int(product[1]) == self.count and expression_value(product[2], '')[1] == 1 / self.ratio:
                        resolved.add(_SETUP)
                        return True, True, _DIRECT, '도수에 상대도수의 역수를 곱해 전체값을 구했어요.'
                    if _SETUP not in resolved:
                        return False, False, 'frequency_total_setup', _SETUP_RETRY
                if terms := division_terms(calculation):
                    numerator, denominator = terms
                    if not re.search(r'[A-Za-z]', calculation):
                        values = tuple(expression_value(term, '')[1] for term in terms)
                        if values == (self.count, self.ratio):
                            if expression_value(calculation, '')[1] != self.answer:
                                return False, False, 'frequency_total_calculation', '묶어 계산한 부분과 나눗셈 순서를 확인해 보세요.'
                            if isolates_total:
                                resolved.add(_SETUP)
                                return True, True, _DIRECT, '문제의 도수를 상대도수로 나누는 식이에요.'
                            if not re.search(r'[A-Za-z]', result):
                                if expression_value(result, '')[1] == self.answer:
                                    resolved.add(_SETUP)
                                    return True, True, _DIRECT, '문제의 도수와 상대도수로 전체값을 구했어요.'
                                return False, False, 'frequency_total_calculation', '확인한 도수를 상대도수로 나눈 값을 다시 계산해 보세요.'
                        if isolates_total and _SETUP not in resolved:
                            return False, False, 'frequency_total_setup', _SETUP_RETRY
                    elif re.fullmatch(r'\s*\(?\s*x\s*\)?\s*', denominator) and not re.search(r'[A-Za-z]', numerator + result):
                        if (expression_value(numerator, '')[1], expression_value(result, '')[1]) == (self.count, self.ratio):
                            resolved.add(_SETUP)
                            return True, False, _SETUP, '해당 도수를 전체 도수로 나눈 비율을 확인했어요.'
                        return False, False, 'frequency_total_setup', _SETUP_RETRY
                elif calculation.count('x') == 1 and re.search(r'/\s*(?:x|\(\s*x\s*\))\s*$', calculation) and 'x' not in result:
                    # 분모가 미지수인 다른 식은 오직 확인한 전체값과 모순될 때만 오답으로 처리한다.
                    substituted = calculation.replace('x', str(self.answer))
                    if expression_value(substituted, '')[1] != expression_value(result, '')[1]:
                        return False, False, 'frequency_total_setup', '분자 전체를 나누려면 괄호로 묶었는지 확인해 보세요.'
        left, right = _equation_sides(expression_notation(text), 'x')
        result = _equation_result(left, right)
        if result['root'] == self.answer and result['complete']:
            return True, True, 'frequency_total_value_verified', '이 줄의 값이 원래 관계를 유지해요.'
        if any((value.coefficient, value.constant, constant.contains_variable, constant.constant)
               == (self.ratio, 0, False, self.count) for value, constant in ((left, right), (right, left))):
            resolved.add(_SETUP)
            return True, False, _SETUP, '확인한 도수와 상대도수의 관계를 나타낸 식이에요.'
        if result['root'] == self.answer and _SETUP in resolved:
            return True, False, 'frequency_total_value_verified', '이 줄의 값이 원래 관계를 유지해요.'
        if _SETUP in resolved:
            return False, False, 'frequency_total_calculation', '앞에서 세운 식은 맞아요. 이 줄에서 양변에 한 계산을 다시 확인해 보세요.'
        return False, False, 'frequency_total_setup', _SETUP_RETRY

    def has_reasoning(self, steps):
        return any(row['judgement'] == 'correct' and row.get('reason_code') in {_SETUP, _DIRECT} for row in steps)

    def help(self, verification, action):
        people = self.unit == '명' or self.lower is not None
        unit = '명' if people else self.unit
        whole = '전체 학생 수' if people else '전체 도수'
        group = f'{self.lower}초 이상 {self.upper}초 미만인 계급' if self.lower is not None else '주어진 계급'
        rate = self.rate_label or (f'{self.rate}%' if isinstance(self.rate, int) else str(self.ratio))
        if action == 'answer':
            opening = '전체는' if people else '전체 도수는'
            return (f'{opening} {self.answer}{unit}이에요. {whole}를 x라 두면 {group}의 도수는 '
                    f'전체에 {rate}를 곱한 값인 {self.count}{unit}이에요. '
                    f'그래서 {self.target}이고, {self.count} ÷ {self.ratio} = {self.answer}이에요. '
                    f'구한 전체에 {rate}를 곱해 해당 계급의 도수가 나오는지 검산할 수 있어요.')
        if verification['first_error_step_id'] and action != 'scaffold':
            error = next((row for row in verification.get('steps', ())
                          if row['step_id'] == verification['first_error_step_id']), {})
            if error.get('reason_code') in {
                'frequency_total_calculation', 'frequency_total_interval', 'frequency_total_rate', 'frequency_total_part',
            }:
                return error['reason']
            return (f'{group}의 도수는 {self.count}{unit}이에요. '
                    f'구한 전체에 {rate}를 곱하면 이 도수와 같은지 확인해 볼까요?')
        if action in {'scaffold', 'next_step'}:
            return (f'전체를 x로 놓으면 이 계급의 도수는 {rate} × x예요. '
                    f'이 값이 {self.count}일 때 x를 혼자 남기려면 무엇으로 나눌까요?')
        if isinstance(self.rate, int):
            return f'{whole}를 x라고 하면, 전체의 {rate}를 x로 어떻게 나타낼 수 있을까요?'
        return f'{whole}를 x라고 하면, 이 계급의 도수를 상대도수 {rate}와 x로 어떻게 나타낼 수 있을까요?'


def read_frequency_total(text):
    """한 계급의 도수와 비율이 함께 주어진, 전체 도수 한 값을 묻는 본문만 처리한다."""
    if len(text) > 768 or any(marker in text for marker in ('<', '|', '\\begin', '[사진에서 확인한 조건]')):
        return None
    try:
        plain = normalize_math_text(text.split('①', 1)[0]).replace(r'\%', '%')
        # 숫자 사이의 공백은 다른 두 수를 한 수로 만들지 않는다.
        if re.search(r'\d\s+\d', plain):
            return None
        stem = re.sub(r'\s+', '', plain)
        if not (question := _TOTAL_ASK.search(stem)):
            return None
        given = stem[:question.start()]
        facts = [match for pattern in (_DIRECT_PART, _DIRECT_RATE, _STUDENT_PERCENT, _INTERVAL_PART)
                 for match in pattern.finditer(given)]
        if len(facts) != 1:
            return None
        match, = facts
        asked_scope = _TOTAL_SCOPE.fullmatch(given[match.end():])
        if not asked_scope:
            return None
        # 부분 도수를 준 학년·반과 전체를 묻는 학년·반이 같은 경우만 계산한다.
        before = given[:match.start()]
        source_scopes = set(_GRADE_SCOPE.findall(before) + _CLASS_SCOPE.findall(before))
        if stated_scope := match.groupdict().get('scope'):
            source_scopes.add(stated_scope)
        if scope := asked_scope['scope']:
            if source_scopes != {scope}:
                return None
        elif len(source_scopes) > 1:
            return None
        label = match['rate']
        lower = upper = None
        if match.re is _INTERVAL_PART:
            lower, upper = int(match['lower']), int(match['upper'])
            if lower >= upper or '%' in before:
                return None
        return FrequencyTableTotal(lower, upper, _ratio(label), int(match['count']),
                                   match.groupdict().get('unit') or '', label.strip('()'))
    except (ValueError, ZeroDivisionError):
        return None
