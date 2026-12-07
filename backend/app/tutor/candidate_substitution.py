"""Check which candidates satisfy a given linear equation or inequality."""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from .step_verifier import MAX_TEXT, expression_value, normalize_math_text

CANDIDATE_EQUATION = '7103040'
CANDIDATE_INEQUALITY = '8103004'
CANDIDATE_SUBSTITUTION_TYPES = {
    CANDIDATE_EQUATION: ((1, 1, '03'), '방정식의 해 확인',
                         '주어진 수를 하나씩 대입해 좌변과 우변이 같은지 확인해 보세요.'),
    CANDIDATE_INEQUALITY: ((2, 1, '03'), '부등식의 해 확인',
                           '주어진 수를 하나씩 대입해 부등호가 나타내는 관계가 성립하는지 확인해 보세요.'),
}
_CLARIFY = '대입해 볼 값들 또는 정수의 범위와, 확인할 식을 모두 적어 주세요.'
_VARIABLE = r'[A-Za-z]'
_NUMBER = r'(?:[+-]?(?:\d{1,9}(?:\.\d{1,9})?|\.\d{1,9})(?:/\d{1,9})?|\([+-]?\d{1,9}/\d{1,9}\))'
_RELATION = r'<=|>=|!=|=|<|>'
_SIGNS = {'=': {0}, '<': {-1}, '>': {1}, '<=': {-1, 0}, '>=': {0, 1}, '!=': {-1, 1}}
_INTEGER = r'(?:음이아닌정수|자연수|정수)'
_MAX_CANDIDATES = 20
_PROMPT = re.compile(r'^(?:다음)?(?P<domain>.+?)(?:일|인)때[,，]?(?:다음)?'
                     r'(?P<kind>일차방정식|방정식|일차부등식|부등식)(?P<relation>[^가-힣]+)'
                     r'(?:의해(?:를(?:모두)?(?:구하여라|구하시오|구하세요|구해보세요|구해요)|는\?)'
                     r'|(?:을|를)만족하는(?P<variable>[A-Za-z])의값을(?:모두)?(?:구하여라|구하시오|구하세요))[.。!?]?')
_LIST = re.compile(rf'(?P<variable>{_VARIABLE})(?:의값이|가|는)(?P<list>.+?)(?:중(?:하나)?)?')
_WORD_LIMITS = re.compile(rf'(?P<low>{_NUMBER})(?P<lower>이상|초과)(?P<high>{_NUMBER})'
                          rf'(?P<upper>이하|미만)(?:의|인)?(?P<kind>{_INTEGER})')
_NAMED_LIMITS = re.compile(rf'(?P<low>{_NUMBER})보다크고(?P<high>{_NUMBER})보다작은(?P<kind>{_INTEGER})')
_FROM_TO = re.compile(rf'(?P<low>{_NUMBER})부터(?P<high>{_NUMBER})까지(?:의|인)?(?P<kind>{_INTEGER})')
_UPPER = re.compile(rf'(?P<high>{_NUMBER})(?P<upper>이하|미만)(?:의|인)?(?P<kind>음이아닌정수|자연수)')
_SYMBOL_LIMITS = re.compile(rf'(?P<low>{_NUMBER})(?P<lower><=|<)(?P<variable>{_VARIABLE})'
                            rf'(?P<upper><=|<)(?P<high>{_NUMBER})(?:의|인)?(?P<kind>{_INTEGER})')
_ABSOLUTE = re.compile(rf'\|(?P<variable>{_VARIABLE})\|(?P<upper><=|<)(?P<high>{_NUMBER})(?:의|인)?정수')
_ROW = re.compile(rf'(?P<variable>{_VARIABLE})=(?P<candidate>{_NUMBER})'
                  r'(?::|：|에서는|일때[,，:]?|대입[:：]?)(?P<work>.+)')
_RESULT_LABEL = re.compile(r'^(?:(?:정답|답)(?:은|는|이)?[:：=]?|해(?:는[:：=]?|[:：=]))')


def _compact(text):
    if len(text) > MAX_TEXT or re.search(r'\d\s+\d', text):
        raise ValueError('Unsupported candidate input')
    for latex, plain in ((r'leqslant|leq|le', '<='), (r'geqslant|geq|ge', '>='),
                         (r'neq|ne', '!='), (r'lvert|rvert|vert', '|')):
        text = re.sub(rf'\\(?:{latex})(?![A-Za-z])', plain, text)
    return ''.join(normalize_math_text(text).split()).translate(str.maketrans({
        '≤': '<=', '≥': '>=', '≠': '!=', '，': ',', 'ｘ': 'x', 'ｙ': 'y',
    })).strip('\\')


def _number(text):
    if not re.fullmatch(_NUMBER, text):
        raise ValueError('Expected a number')
    return expression_value(text, '')[1]


def _bounded_integers(low, high, lower_closed, upper_closed, kind='정수'):
    first = ceil(low) if lower_closed else floor(low) + 1
    last = floor(high) if upper_closed else ceil(high) - 1
    if kind != '정수':
        first = max(first, int(kind == '자연수'))
    if not 1 <= last - first + 1 <= _MAX_CANDIDATES:
        raise ValueError('Candidate range must be small and nonempty')
    return tuple(Fraction(number) for number in range(first, last + 1))


def _limits(domain):
    for pattern, lower_closed, upper_closed in (
            (_WORD_LIMITS, '이상', '이하'), (_NAMED_LIMITS, None, None),
            (_FROM_TO, True, True), (_SYMBOL_LIMITS, '<=', '<=')):
        if match := pattern.fullmatch(domain):
            return _bounded_integers(_number(match['low']), _number(match['high']),
                                     lower_closed is True or bool(lower_closed and match['lower'] == lower_closed),
                                     upper_closed is True or bool(upper_closed and match['upper'] == upper_closed),
                                     match['kind'])
    if match := _UPPER.fullmatch(domain):
        return _bounded_integers(Fraction(0), _number(match['high']), True, match['upper'] == '이하', match['kind'])
    if match := _ABSOLUTE.fullmatch(domain):
        high = _number(match['high'])
        return _bounded_integers(-high, high, match['upper'] == '<=', match['upper'] == '<=')
    return None


def _number_list(text, variable):
    if text in {'해가없다', '해가없음', '없다', '없음', '해는없다', '∅', '{}'}:
        return frozenset()
    parts = re.split(r',|및|와|과', text.removeprefix('{').removesuffix('}'))
    if not 1 <= len(parts) <= _MAX_CANDIDATES:
        raise ValueError('Expected a bounded list of candidate values')
    values = []
    for part in parts:
        part = part.removeprefix(f'{variable}=')
        if part.startswith('(') and part.endswith(')'):
            part = part[1:-1]
        values.append(_number(part))
    if len(set(values)) != len(values):
        raise ValueError('A candidate occurs twice')
    return frozenset(values)


def _candidates(domain, variable):
    if match := _LIST.fullmatch(domain):
        if match['variable'] != variable:
            raise ValueError('Changed variable')
        tail = match['list']
        return _limits(tail) or tuple(sorted(_number_list(tail, variable)))
    if match := _ABSOLUTE.fullmatch(domain) or _SYMBOL_LIMITS.fullmatch(domain):
        if match['variable'] == variable:
            return _limits(domain)
    raise ValueError('Missing or conflicting candidate conditions')


def _sign(left, right):
    return (left > right) - (left < right)


@dataclass(frozen=True)
class CandidateSubstitution:
    source_text: str
    variable: str
    relation: str
    left: tuple[Fraction, Fraction]
    right: tuple[Fraction, Fraction]
    candidates: tuple[Fraction, ...]

    unreadable_step = '한 줄에 값 하나를 확인해 주세요. 예를 들어 x=2: 5=5처럼 적을 수 있어요.'

    @property
    def type_code(self):
        return CANDIDATE_EQUATION if self.relation == '=' else CANDIDATE_INEQUALITY

    @property
    def instruction(self):
        return CANDIDATE_SUBSTITUTION_TYPES[self.type_code][2]

    @property
    def key(self):
        return self.type_code, self.candidates, self.left, self.relation, self.right

    def _sides(self, candidate):
        return tuple(coefficient * candidate + constant for coefficient, constant in (self.left, self.right))

    @property
    def answer(self):
        return frozenset(value for value in self.candidates if _sign(*self._sides(value)) in _SIGNS[self.relation])

    def is_work(self, text):
        return bool(re.search(r'[0-9∅]|없[다음]', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def _check_comparison(self, row, resolved):
        candidate = _number(row['candidate'])
        if row['variable'] != self.variable or candidate not in self.candidates:
            return False, False, 'candidate_outside_domain', '문제에서 정한 문자와 대입할 값의 범위를 확인해 보세요.'
        work = row['work']
        label = re.search(r'(?:이므로|[,：:]?)\(?(참|거짓)\)?$', work)
        if label:
            work = work[:label.start()]
        parts = re.split(f'({_RELATION})', work)
        if len(parts) < 3 or len(parts) > 11:
            raise ValueError('Expected one comparison')
        comparisons = [index for index in range(1, len(parts), 2) if parts[index] != '=']
        if len(comparisons) > 1:
            raise ValueError('Expected one comparison')
        pivot = comparisons[0] if comparisons else len(parts) - 2
        relation = parts[pivot]
        actual = self._sides(candidate)
        left_values = [expression_value(side, '')[1] for side in parts[:pivot:2]]
        right_values = [expression_value(side, '')[1] for side in parts[pivot + 1::2]]
        if set(left_values) != {actual[0]} or set(right_values) != {actual[1]}:
            return False, False, 'candidate_substitution_value', '대입한 뒤 좌변과 우변의 계산을 각각 다시 확인해 보세요.'
        sign = _sign(*actual)
        if label:
            if relation != self.relation or (sign in _SIGNS[relation]) != (label[1] == '참'):
                return False, False, 'candidate_comparison', '주어진 기호와 비교해 이 식이 참인지 거짓인지 확인해 보세요.'
        else:
            original, stated = _SIGNS[self.relation], _SIGNS[relation]
            if sign not in stated:
                return False, False, 'candidate_comparison', '좌변과 우변의 실제 크기에 맞는 기호를 다시 확인해 보세요.'
            if not (stated <= original or stated.isdisjoint(original)):
                return True, False, 'candidate_relation_needed', '이 비교로 주어진 식이 참인지 거짓인지 확인해 보세요.'
        resolved.add(('candidate_checked', candidate))
        return True, False, 'candidate_checked', '이 값을 대입한 결과가 맞아요. 나머지 값을 확인하고 해를 적어 보세요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _compact(text).rstrip('.。')
        if row := _ROW.fullmatch(text):
            return self._check_comparison(row, resolved)
        answer = _number_list(_RESULT_LABEL.sub('', text).removesuffix('이다'), self.variable)
        if answer != self.answer:
            return False, False, 'candidate_solution_set', '주어진 값 가운데 식을 참으로 만드는 수만 빠짐없이 골라 보세요.'
        if require_reasoning and any(('candidate_checked', value) not in resolved for value in self.candidates):
            return True, False, 'candidate_reasoning_needed', '후보를 각각 대입했을 때의 좌변과 우변을 확인해 주세요.'
        return True, True, 'candidate_solution', '주어진 값 가운데 식을 참이 되게 하는 해를 모두 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            values = ', '.join(map(str, sorted(self.answer)))
            return f'주어진 수를 대입해 확인하면 해는 {self.variable}={values}예요.' if values else '주어진 수를 대입해 확인하면 해가 없어요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (error or rows[-1])['reason'] if rows else self.instruction


def read_candidate_substitution(text):
    if '때' not in text or '해' not in text and '만족하는' not in text:
        return None
    try:
        prompt = _PROMPT.fullmatch(_compact(text))
        if not prompt:
            return None
        parts = re.split(f'({_RELATION})', prompt['relation'])
        if len(parts) != 3:
            return None
        left, relation, right = parts
        variables = set(re.findall(_VARIABLE, left + right))
        if (len(variables) != 1 or relation == '!=' or ('부등식' in prompt['kind']) != (relation != '=')):
            return None
        variable = next(iter(variables))
        if prompt['variable'] and prompt['variable'] != variable:
            return None
        candidates = _candidates(prompt['domain'], variable)
        if candidates:
            return CandidateSubstitution(text, variable, relation, expression_value(left, variable),
                                         expression_value(right, variable), candidates)
    except (ArithmeticError, ValueError):
        return None


def candidate_substitution_clarification(text):
    try:
        prompt = _PROMPT.fullmatch(_compact(text))
        if (prompt and re.search(r'값이|중하나|이상|이하|미만|초과|\||보다|부터|<', prompt['domain'])
                and not read_candidate_substitution(text)):
            return _CLARIFY
    except ValueError:
        return None
    return None
