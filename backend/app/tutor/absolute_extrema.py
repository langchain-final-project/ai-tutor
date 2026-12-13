"""절댓값으로 두 수를 고른 뒤 원래 부호를 유지해 더하는 문제."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import unwrap_parentheses
from .step_verifier import MAX_TEXT, expression_value, normalize_math_text


_QUESTION = (r'절댓값이(?:가장큰수와(?:절댓값이)?가장작은수|가장작은수와(?:절댓값이)?가장큰수)'
             r'의합(?:을구(?:하시오|하여라|하세요|하라|해보세요|해보자|해주세요)|은(?:얼마인가요)?)'
             r'[.。?？:：]?')
_AMONG = r'(?:유리)?수(?:들)?중(?:에서)?'
_TITLE = re.compile(r'절댓값(?:의)?(?:크기)?(?:순서)?(?:대로|로)?(?:줄세우기|나열하기|비교하기|비교|정렬)')
_NUMBER = r'(?:\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
_TERM = rf'[+-]?(?:{_NUMBER}|\([+-]?{_NUMBER}\))'
_CHOICE = rf'가장(큰|작은)수(?:는|은|[:=])({_TERM})'
_LABELED = re.compile(
    rf'절댓값이?{_CHOICE}(?:(?:,|(?:이고|이고요|이며|입니다\.|이다\.),?)(?:절댓값이?)?{_CHOICE})?'
    r'(?:입니다|이에요|예요|이다)?'
)
_PAIR = re.compile(r'(?:(?:주어진수중에서고른)?원래(?:두)?수|해당하는두수)(?:는|은|[:=])(.+?)(?:와|과|,)(.+)')
_SUM = re.compile(rf'({_TERM})([+-])({_TERM})')
_COMMON_DENOMINATOR = re.compile(r'\([+-]?\d+[+-][+-]?\d+\)/(?:\d+|\(\d+\))')


def _normalize(text):
    text = normalize_math_text(text).translate(str.maketrans('，＜＞：', ',<>:'))
    text = re.sub(r'\\(?:lvert|rvert|vert)(?![A-Za-z])', '|', text)
    # 구분 기호가 없는 숫자를 붙여서 다른 수로 읽지 않는다.
    if re.search(r'\d\s+\d', text):
        raise ValueError
    return re.sub(r'\s+', '', text).replace('절대값', '절댓값')


def _value(text):
    term = unwrap_parentheses(text)
    if not re.fullmatch(_TERM, term):
        raise ValueError
    return expression_value(term, '')[1]


def read_absolute_extrema(text):
    if len(text) > MAX_TEXT or '절' not in text:
        return None
    try:
        body = _normalize(text)
        match = (re.fullmatch(rf'(?:다음|아래|주어진)(?:{_AMONG}|중(?:에서)?){_QUESTION}(.+)', body)
                 or re.fullmatch(rf'(?:다음(?:수)?)?(.+?)(?:중(?:에서)?|{_AMONG}){_QUESTION}', body))
        if not match:
            return None
        items = match[1].removesuffix('.').split(',')
        if not 2 <= len(items) <= 16:
            return None
        values = tuple(sorted(map(_value, items), key=abs))
    except ValueError:
        return None
    # 같은 거리의 양수와 음수 중 어떤 수를 택할지 결정할 수 없다.
    if abs(values[0]) == abs(values[1]) or abs(values[-1]) == abs(values[-2]):
        return None
    return AbsoluteExtremaSum(values)


@dataclass(frozen=True)
class AbsoluteExtremaSum:
    values: tuple[Fraction, ...]  # 0에 가까운 순서의 원래 수

    type_code = '7102010'
    instruction = '각 수의 절댓값을 비교한 뒤, 고른 두 수를 원래 부호대로 더해 보세요.'
    unreadable_step = '절댓값 순서나 고른 수, 두 수를 더한 식을 한 줄씩 확인해 주세요.'

    @property
    def key(self):
        return self.type_code, self.values

    @property
    def answer(self):
        return self.values[0] + self.values[-1]

    def is_work(self, text):
        return bool(re.search(r'\d', text) and not re.search(r'[?？]|왜|어떻게|나요|힌트', text))

    def _check_comparison(self, order):
        parts = re.split(r'([<>=])', order)
        terms, marks = parts[::2], parts[1::2]
        if not marks or ('|' not in order and len(terms) != len(self.values)):
            raise ValueError
        magnitudes = []
        for term in terms:
            if term.startswith('|') and term.endswith('|'):
                original = _value(term[1:-1])
                if original not in self.values:
                    return False, False
                magnitudes.append(abs(original))
            else:
                magnitudes.append(_value(term))
        expected = list(map(abs, self.values))
        signs = ['<' if a < b else '>' if a > b else '=' for a, b in zip(magnitudes, magnitudes[1:])]
        if marks != signs:
            return False, False
        full_order = magnitudes == expected or magnitudes == expected[::-1]
        if not full_order and '|' in order and not set(magnitudes) <= set(expected):
            raise ValueError
        return full_order or '|' in order, full_order

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _normalize(text).removesuffix('.')
        small, large = self.values[0], self.values[-1]
        if _TITLE.fullmatch(work):
            return True, False, 'absolute_plan', '절댓값을 비교하는 방법으로 시작했어요.'
        if '<' in work or '>' in work or '|' in work:
            order = re.sub(r'^절댓값(?:의?(?:크기)?순서는?|의?크기는|(?:의?크기)?[을를]비교하면)[:,=]?', '', work)
            comparisons = [self._check_comparison(part) for part in order.split(',')]
            if not all(valid for valid, _ in comparisons):
                return False, False, 'absolute_order_error', '각 수에서 0까지의 거리와 비교 기호를 확인해 보세요.'
            # 한 수의 절댓값을 구하거나 일부만 비교한 줄은 전체 순서의 근거로 쓰지 않는다.
            if not any(full for _, full in comparisons):
                return True, False, 'absolute_magnitude', '절댓값을 확인했어요. 나머지 수와 비교해 보세요.'
            resolved.add('order')
            return True, False, 'absolute_order', '절댓값을 순서대로 나열했어요.'
        if chosen := _LABELED.fullmatch(work):
            choices = [(chosen[1], _value(chosen[2]))]
            if chosen[3]:
                choices.append((chosen[3], _value(chosen[4])))
            if any(value != (large if label == '큰' else small) for label, value in choices):
                return False, False, 'absolute_choice_error', '절댓값을 비교한 뒤 원래 수의 부호를 확인해 보세요.'
            resolved.update(label for label, _ in choices)
            return True, False, 'absolute_choice', '절댓값에 해당하는 원래 수를 확인했어요.'
        if pair := _PAIR.fullmatch(work):
            if {_value(pair[1]), _value(pair[2])} != {large, small}:
                return False, False, 'absolute_choice_error', '선택한 두 수가 원래 목록에서 어떤 부호였는지 확인해 보세요.'
            resolved.update(('큰', '작은'))
            return True, False, 'absolute_pair', '고른 두 수를 확인했어요.'

        work = re.sub(r'^(?:정답|답|두수의합|합)(?:은|는|[:=])?', '', work)
        has_value = has_sum = False
        for part in work.split('='):
            if addition := _SUM.fullmatch(part):
                left, right = _value(addition[1]), _value(addition[3])
                if addition[2] == '-':
                    right = -right
                if not has_sum and {left, right} != {large, small}:
                    return False, False, 'absolute_terms_error', '고른 두 수의 부호를 유지해서 더했는지 확인해 보세요.'
                value, has_sum = left + right, True
            elif (has_sum or 'sum' in resolved) and _COMMON_DENOMINATOR.fullmatch(unwrap_parentheses(part)):
                # 원래 두 수가 확인된 뒤의 통분식은 계산만 검사하고, 최종값이나 독립 근거로 세지 않는다.
                value = expression_value(part, '')[1]
            else:
                value, has_value = _value(part), True
            if value != self.answer:
                return False, False, 'absolute_sum_error', '두 수의 부호를 확인하고 합을 다시 계산해 보세요.'
        if has_sum:
            resolved.add('sum')
        if not has_value:
            return True, False, 'absolute_sum_setup', '두 수를 고른 식이 맞아요. 계산한 값까지 적어 주세요.'
        if require_reasoning and not ({'order', 'sum'} & resolved or {'큰', '작은'} <= resolved):
            return True, False, 'absolute_reasoning_required', '어떤 두 수를 더했는지도 적어 주세요.'
        return True, True, 'absolute_complete', '문제에서 요구한 두 수의 합이 맞아요.'

    def help(self, verification, action):
        if action == 'answer':
            small, large = self.values[0], self.values[-1]
            addend = f'({small})' if small < 0 else str(small)
            return (f'정답은 {self.answer}예요. 절댓값이 가장 큰 수는 {large}이고 가장 작은 수는 {small}이에요. '
                    f'원래 부호대로 더하면 {large} + {addend} = {self.answer}예요.')
        for step in verification['steps']:
            if step['step_id'] == verification['first_error_step_id']:
                return step['reason']
        if action == 'scaffold':
            return '수직선에서 0에 가장 가까운 수와 가장 먼 수를 찾고, 두 수의 부호를 확인해 볼까요?'
        return self.instruction
