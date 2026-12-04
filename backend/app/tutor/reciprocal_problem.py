"""확인한 반비례식과 두 점에 직접 대입한 풀이를 검증한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import _ExpressionIssue, expression_value, normalize_math_text
from .unit_type_matcher import canonical, stem


RECIPROCAL_POINT_TYPE = '7104035'
RECIPROCAL_REMEDIATION = '반비례 그래프 위의 점에서는 x와 y의 곱이 일정해요. 확인한 좌표를 곱해 상수를 구한 뒤 다른 점에 적용해요.'
_FORMULA = r'y=(?:a/x|\(a/x\)|\(\(a\)/\(x\)\))'
_NUMBER = r'[+-]?(?:[0-9]{1,6}(?:\.[0-9]{1,6})?(?:/[0-9]{1,6})?|\([+-]?[0-9]{1,6}/[0-9]{1,6}\)|\(\([+-]?[0-9]{1,6}\)/\([0-9]{1,6}\)\))'
_COORDINATES = rf'\((?P<x>{_NUMBER}),(?P<y>{_NUMBER})\)'
_UNKNOWN_COORDINATES = rf'\((?P<other>{_NUMBER}),b\)'
_POINT = rf'(?P<known_label>[A-Z])?{_COORDINATES}'
_UNKNOWN_POINT = rf'(?P<other_label>[A-Z])?{_UNKNOWN_COORDINATES}'
_VALUE_ASK = r'의값(?:을구(?:하여라|하시오|하세요)|은)'
_ONE_POINT = re.compile(rf'(?:함수|반비례관계식){_FORMULA}의그래프가점{_POINT}를지날때,?(?:상수)?a{_VALUE_ASK}')
_TWO_POINTS = re.compile(rf'(?:함수|반비례관계식){_FORMULA}의그래프가두점{_POINT}[,과와]{_UNKNOWN_POINT}를지날때,?a(?P<op>[+-])b{_VALUE_ASK}')
_PHOTO = re.compile(
    rf'(?:오른쪽|다음|아래)(?:의)?그림은(?:반비례관계를나타내는식|반비례함수|반비례식)'
    rf'{_FORMULA}의그래프이다\.(?:이때,?)?a(?P<op>[+-])b{_VALUE_ASK}[?？.]?(?:\(단,?a는상수이다\.?\))?'
)
_NOTE_PREFIX = r'(?P<{kind}_side>오른쪽|왼쪽)?(?:점)?(?P<{kind}_label>[A-Z])?(?:의?좌표)?(?:은|는|:|=)?'
_KNOWN_NOTE = re.compile(_NOTE_PREFIX.format(kind='known') + _COORDINATES)
_OTHER_NOTE = re.compile(_NOTE_PREFIX.format(kind='other') + _UNKNOWN_COORDINATES)
_QUESTION = '원본 그래프에서 두 점의 좌표를 확인해 주세요. 확인란에 좌표가 모두 적힌 점과 y좌표가 b인 점을 각각 한 줄에 적어 주세요.'


def _compact(text):
    plain = normalize_math_text(stem(text)).strip().removesuffix(r'\square').strip()
    if re.search(r'\d\s+\d', plain):
        raise ValueError('Coordinate digits are separated')
    return canonical(plain).rstrip('.。?？')


def _value(text):
    return expression_value(text, '')[1]


@dataclass(frozen=True)
class ReciprocalPointProblem:
    source_text: str
    x: Fraction
    y: Fraction
    other_x: Fraction | None = None
    operation: str = ''
    type_code = RECIPROCAL_POINT_TYPE

    @property
    def variable_value(self):
        return self.x * self.y

    @property
    def other_y(self):
        return self.variable_value / self.other_x

    @property
    def answer(self):
        if self.other_x is None:
            return self.variable_value
        return self.variable_value + (self.other_y if self.operation == '+' else -self.other_y)

    @property
    def answers(self):
        return (self.answer,)

    @property
    def key(self):
        return self.type_code, self.x, self.y, self.other_x, self.operation

    @property
    def instruction(self):
        return '좌표를 x·y=a에 대입한 식과 마지막 답을 적어 주세요.'

    def has_reasoning(self, steps):
        codes = {row['reason_code'] for row in steps if row['judgement'] == 'correct'}
        return bool('reciprocal_product_verified' in codes and (
            self.other_x is None or 'reciprocal_substitution_verified' in codes))

    def matches_answer(self, text):
        try:
            return _value(_compact(text).rstrip('\\')) == self.answer
        except ValueError:
            return False

    def _known_product(self, text):
        factors = text.strip('()').split('*')
        if len(factors) != 2:
            return False
        try:
            return sorted(_value(factor.strip('()')) for factor in factors) == sorted((self.x, self.y))
        except ValueError:
            return False

    def _other_relation(self, text):
        terms = text.split('*')
        if len(terms) == 2 and 'b' in terms:
            return _value(next(term for term in terms if term != 'b')) == self.other_x
        if match := re.fullmatch(r'b\*([+-]?[0-9.()/-]+)|([+-]?[0-9.()/-]+)b', text):
            return _value(match[1] or match[2]) == self.other_x
        return False

    def check_step(self, text, resolved):
        value = re.sub(r'^답[:=]?', '', _compact(text))
        parts = value.split('=')
        asked = 'a' if self.other_x is None else f'a{self.operation}b'
        if len(parts) == 1:
            return self._check_answer(_value(value), resolved)
        if len(parts) > 3 or any(not part for part in parts):
            raise _ExpressionIssue('reciprocal_notation', self.instruction)
        left, *right = parts
        products = {'xy', 'x*y'}
        if value == 'y=a/x' or left in products and right == ['a'] or left == 'a' and len(right) == 1 and right[0] in products:
            return True, False, 'reciprocal_relation', '반비례에서 좌표의 곱이 일정하다는 관계를 확인했어요.'
        if left == asked and self.other_x is not None:
            return self._check_answer(_value(right[-1]), resolved, all(_value(part) == self.answer for part in right))
        if left == 'a' or len(parts) == 2 and '*' in left and 'b' not in left:
            calculations = right if left == 'a' else parts
            matches = all(_value(part) == self.variable_value for part in calculations)
            grounded = matches and any(self._known_product(part) for part in calculations)
            if not grounded and 'reciprocal_a' not in resolved and any('*' in part for part in calculations):
                matches = False
            if grounded:
                resolved.add('reciprocal_a')
            return (matches, matches and self.other_x is None,
                    'reciprocal_product_verified' if grounded else 'reciprocal_a' if matches else 'reciprocal_product_mismatch',
                    '좌표가 모두 알려진 점에서 x와 y를 곱한 값인지 확인해 보세요.')
        if self.other_x is not None and (left == 'b' or 'b' in left):
            if left == 'b':
                matches = all(_value(part) == self.other_y for part in right)
                division = re.fullmatch(rf'\(?({_NUMBER})\)?/\(?({_NUMBER})\)?', right[0])
                grounded = division is not None and (_value(division[1]), _value(division[2])) == (self.variable_value, self.other_x)
            else:
                matches = self._other_relation(left) and len(right) == 1 and (
                    right[0] == 'a' or _value(right[0]) == self.variable_value)
                grounded = matches
            if grounded and matches:
                resolved.add('reciprocal_b')
            return (matches, False, 'reciprocal_substitution_verified' if grounded and matches else
                    'reciprocal_b' if matches else 'reciprocal_substitution_mismatch',
                    'b가 있는 점의 x좌표를 곱한 값도 같은 상수 a가 되는지 확인해 보세요.')
        raise _ExpressionIssue('reciprocal_notation', self.instruction)

    def _check_answer(self, value, resolved, valid=True):
        matches = valid and value == self.answer
        grounded = 'reciprocal_a' in resolved and (self.other_x is None or 'reciprocal_b' in resolved)
        code = ('reciprocal_answer_with_work' if grounded else 'reciprocal_answer') if matches else 'reciprocal_result_mismatch'
        return matches, matches, code, '문제에서 요구한 값을 다시 계산해 보세요.'

    def help(self, verification, action):
        if action == 'answer':
            intro = f'좌표를 대입하면 a=({self.x})×({self.y})={self.variable_value}예요.'
            if self.other_x is None:
                return intro
            return (f'{intro} 다른 점에서도 x·y=a이므로 b=({self.variable_value})÷({self.other_x})={self.other_y}예요. '
                    f'따라서 a{self.operation}b={self.answer}예요.')
        rows = verification['steps']
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        if error:
            if action == 'scaffold':
                return {
                    'reciprocal_result_mismatch': '앞에서 구한 a와 b를 마지막 식에 다시 넣고, 음수를 뺄 때 부호를 확인해 보세요.',
                    'reciprocal_product_mismatch': '좌표가 모두 주어진 점의 x와 y를 괄호로 묶어 곱해 보세요.',
                    'reciprocal_substitution_mismatch': 'x와 b를 곱한 값이 a라면, 양변을 이 점의 x좌표로 나눠 보세요.',
                }.get(error['reason_code'], error['reason'])
            return error['reason']
        codes = {row['reason_code'] for row in rows if row['judgement'] == 'correct'}
        if self.other_x is not None and codes & {'reciprocal_a', 'reciprocal_product_verified'}:
            if codes & {'reciprocal_b', 'reciprocal_substitution_verified'}:
                return f'구한 a와 b를 a{self.operation}b에 넣고 부호를 확인해 보세요.'
            return '이미 구한 상수 a와 다른 점의 x좌표를 이용해 b를 혼자 남겨 볼까요?'
        if action == 'scaffold':
            return '반비례식의 양변에 x를 곱해 보세요. 좌표를 넣으면 무엇을 곱해야 할까요?'
        return '좌표가 모두 확인된 점에서 x와 y를 어떤 관계로 연결하면 상수 a를 구할 수 있을까요?'


def read_reciprocal_point(text):
    if len(text) > 768 or '그래프' not in text:
        return None
    try:
        body = _compact(text)
        match = _TWO_POINTS.fullmatch(body) or _ONE_POINT.fullmatch(body)
        if not match:
            return None
        return _from_values(text, match.groupdict())
    except ValueError:
        return None


def _from_values(text, readings):
    x, y = _value(readings['x']), _value(readings['y'])
    other = _value(readings['other']) if readings.get('other') else None
    if not x or not y or other == 0 or other == x:
        return None
    if readings.get('known_label') and readings['known_label'] == readings.get('other_label'):
        return None
    if other is not None:
        known_side, other_side = readings.get('known_side'), readings.get('other_side')
        expected_side = '오른쪽' if x > other else '왼쪽'
        if (known_side and known_side != expected_side) or other_side == expected_side:
            return None
    return ReciprocalPointProblem(text, x, y, other, readings.get('op', ''))


def prepare_reciprocal_photo(text, notes):
    """원본을 보고 직접 확인한 좌표가 있을 때만 사진 문제를 구성한다."""
    if '그림' not in text or '반비례' not in text or not re.search(r'a\s*[+\-−‒]\s*b', text):
        return None, None
    try:
        question = _PHOTO.fullmatch(_compact(text))
    except ValueError:
        question = None
    if question is None:
        return None, '본문의 반비례식과 구해야 하는 값을 원본에서 다시 확인해 주세요.'
    try:
        rows = [_compact(line) for line in notes.splitlines() if line.strip()]
        known = [match.groupdict() for row in rows if (match := _KNOWN_NOTE.fullmatch(row))]
        unknown = [match.groupdict() for row in rows if (match := _OTHER_NOTE.fullmatch(row))]
        if len(rows) == 2 and len(known) == len(unknown) == 1:
            values = {**known[0], **unknown[0], **question.groupdict()}
            # 입력 사진과 같은 조건을 가진 텍스트 문제의 추천 키를 공유한다.
            derived = (f'함수 y=a/x의 그래프가 두 점 ({values["x"]},{values["y"]}),'
                       f'({values["other"]},b)를 지날 때, a{values["op"]}b의 값을 구하여라.')
            if problem := _from_values(derived, values):
                return problem, None
    except ValueError:
        pass
    return None, _QUESTION
