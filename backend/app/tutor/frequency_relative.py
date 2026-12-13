"""확인된 계급의 도수와 전체 도수로 상대도수를 검증한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .frequency_percentage import (
    FrequencyTablePercentage, _COUNT, _HEADER, _NUMBER, _TOPIC, _UNIT, _assemble, _cells, _compact,
    _display, _row, _source_agrees, _step, _table_parts,
)
from .step_verifier import _ExpressionIssue
from .unit_type_matcher import stem as question_stem
from .visual_context import VISUAL_CONDITIONS_HEADING


RELATIVE_FREQUENCY_TYPE = '7208033'
RELATIVE_FREQUENCY_REMEDIATION = '묻는 계급의 도수를 전체 도수로 나누면 상대도수가 돼요.'
_ASK = r'(?:를구(?:하여라|하시오|하세요)|는)[?？.。]?'
_DIRECT = re.compile(
    rf'(?:도수의총합이(?P<sum>{_COUNT})인도수분포표에서어떤계급의|전체도수가(?P<total>{_COUNT})일때[,]?계급의?)'
    rf'도수가(?P<count>{_COUNT})일때[,]?(?:이계급의)?상대도수{_ASK}(?:□)?'
)
# The observation and the requested group must describe the same activity.
_STUDENT_GROUP = re.compile(
    rf'(?:(?:어느|어떤|우리|한|이)?(?:학교|학급|반)의?)?(?:전체|총)?학생(?:들)?(?:총)?'
    rf'(?P<total>{_COUNT})명중(?P<count>{_COUNT})명이'
    r'(?P<activity>(?:도보|걸어서|[가-힣]{1,10}로)등교|[가-힣]{1,10}[을를](?:좋아|선호|이용|선택))'
    rf'(?:한다[.。]|할때,?)(?P=activity)하는학생(?:들)?의상대도수{_ASK}'
)
_START = r'(?:(?<=[가-힣]\.)|(?<![0-9.+\-−‒–])(?<![0-9],))'
_RANGE = re.compile(rf'{_START}({_NUMBER})({_UNIT})?이상({_NUMBER})({_UNIT})?미만인계급의상대도수{_ASK}\Z')
_AT = re.compile(rf'{_START}({_NUMBER})({_UNIT})인(?:학생|자료)(?:이|가)?속하는계급의상대도수{_ASK}\Z')
_OTHER_ASK = re.compile(r'[?？]|[를을]구(?:하고|하여라|하시오|하세요|한뒤)')
_ANSWER_LABEL = re.compile(r'^(?:답|상대도수|비율|백분율|x)[:=]')
_TABLE_LABEL = re.compile(r'^(?:구간|계급|해당구간|선택한계급|구간도수|해당도수|해당학생수|부분도수|합계|전체도수|전체학생수|[A-Z□])[:=]')
_TABLE_FORMAT = '원본에서 해당 계급의 범위와 도수, 표의 합계를 확인해 주세요. 확인란에 각 행을 “16~18: 15”처럼 적어 주세요.'


@dataclass(frozen=True, kw_only=True)
class RelativeFrequencyProblem(FrequencyTablePercentage):
    type_code = RELATIVE_FREQUENCY_TYPE
    given_count: int | None = None
    point: Fraction | None = None
    partial: bool = False

    @property
    def subtotal(self):
        return self.given_count if self.given_count is not None else super().subtotal

    @property
    def answer(self):
        return Fraction(self.subtotal, self.total)

    @property
    def key(self):
        return self.type_code, self.subtotal, self.total

    @property
    def recommendation_text(self):
        if self.given_count is not None:
            return (f'도수의 총합이 {self.total}인 도수분포표에서 어떤 계급의 도수가 {self.subtotal}일 때, '
                    '이 계급의 상대도수를 구하여라.')
        opening = '다음 도수분포표의 일부분을 보고' if self.partial else '다음 도수분포표를 보고'
        target = (f'{_display(self.lower)}{self.unit} 이상 {_display(self.upper)}{self.unit} 미만인 계급' if self.point is None
                  else f'{_display(self.point)}{self.unit}인 학생이 속하는 계급')
        rows = '\n'.join(f'{row.interval}: {row.count}' for row in self.rows)
        return f'{opening} {target}의 상대도수를 구하여라.\n{rows}\n합계: {self.total}'

    @property
    def instruction(self):
        return '묻는 계급의 도수와 전체 도수를 어떻게 나누는지 계산으로 보여 주세요.'

    def _rate_value(self, text):
        value = self._value(text.removesuffix('%'))
        return value / 100 if text.endswith('%') else value

    def matches_answer(self, text):
        try:
            return self._rate_value(_compact(text).rstrip('\\')) == self.answer
        except ValueError:
            return False

    def is_work(self, text):
        try:
            return bool(_ANSWER_LABEL.match(_compact(text)) or super().is_work(text))
        except ValueError:
            return False

    def check_step(self, text):
        value = _compact(text)
        if _TABLE_LABEL.match(value):
            return super().check_step(text)
        labelled_answer = _ANSWER_LABEL.match(value)
        numeric = value.replace(self.blank, '0') if self.blank else value
        if labelled_answer or re.fullmatch(r'[-+0-9.()*/=%]+', numeric):
            value = _ANSWER_LABEL.sub('', value, count=1)
            try:
                sides = value.split('=')
                if labelled_answer and labelled_answer[0].startswith('백분율'):
                    sides = [part if part.endswith('%') else part + '%' for part in sides]
                matches = all(self._rate_value(part) == self.answer for part in sides)
                return _step(matches, True, 'relative', '해당 도수를 전체 도수로 나눈 값과')
            except ValueError as error:
                raise _ExpressionIssue('frequency_step_notation', self.instruction) from error
        raise _ExpressionIssue('frequency_step_notation', self.instruction)

    def help(self, verification, action):
        if action == 'answer':
            blank = (f'표의 합계에서 적혀 있는 도수를 빼면 빈칸은 {self.missing_count}이에요. '
                     if self.blank and self.blank in {row.count for row in self.selected} else '')
            return f'{blank}해당 도수 {self.subtotal}을 전체 도수 {self.total}으로 나누면 상대도수는 {_display(self.answer)}예요.'
        error = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        if error and error['reason_code'] != 'frequency_relative_mismatch' and self.rows:
            return super().help(verification, action)
        if action == 'scaffold':
            return f'전체 도수 {self.total}을 분모에 놓고, 문제에서 묻는 계급의 도수를 분자에 적어 보세요.'
        if self.point is not None:
            return '표에서 주어진 값 이상이 되는 시작 경계와 미만이 되는 끝 경계를 확인해 해당 행을 먼저 찾아볼까요?'
        return '묻는 계급의 도수와 합계를 찾아보세요. 두 수 중 어떤 것을 전체 도수로 나누어야 할까요?'


def _query(text):
    body = _compact(text)
    if '도수분포표' not in body or body.count('상대도수') != 1:
        return None
    if (match := _RANGE.search(body)) and not _OTHER_ASK.search(body[:match.start()]):
        lower, unit1, upper, unit2 = match.groups()
        units = {unit for unit in (unit1, unit2) if unit}
        if len(units) == 1 and Fraction(lower) < Fraction(upper):
            return (Fraction(lower), Fraction(upper), units.pop()), None, '일부분' in body
    if (match := _AT.search(body)) and not _OTHER_ASK.search(body[:match.start()]):
        return (None, None, match[2]), Fraction(match[1]), False
    return None


def _prepare_table(pairs, query):
    bounds, point, partial = query
    if point is not None:
        rows = [_row(left, right, bounds[2]) for pair in pairs for left, right in [tuple(map(_compact, pair))]
                if left != '합계' and not _HEADER.fullmatch(left)]
        selected = [row for row in rows if row.lower is not None and row.lower <= point < row.upper]
        if len(selected) != 1:
            return None
        bounds = selected[0].lower, selected[0].upper, bounds[2]
    table = _assemble(bounds, pairs, partial=partial)
    if len(table.selected) != 1:
        return None
    return RelativeFrequencyProblem(table.lower, table.upper, table.unit, table.rows, table.total, table.selected,
                                    point=point, partial=partial)


def read_relative_frequency(text):
    if len(text) > 10000 or '상대도수' not in text or VISUAL_CONDITIONS_HEADING in text:
        return None
    try:
        body, pairs, _ = _table_parts(question_stem(text).strip())
        if not pairs:
            statement = _compact(body)
            direct = _DIRECT.fullmatch(statement) or _STUDENT_GROUP.fullmatch(statement)
            if not direct:
                return None
            total, count = int(direct['total'] or direct['sum']), int(direct['count'])
            if 0 < total and 0 <= count <= total:
                return RelativeFrequencyProblem(None, None, '', (), total, (), given_count=count)
            return None
        if not (query := _query(body)):
            return None
        if (problem := _prepare_table(pairs, query)) and _source_agrees(body, problem, pairs):
            return problem
    except ValueError:
        pass
    return None


def prepare_relative_frequency_photo(text, notes):
    if not re.search(r'계급\s*의\s*상대\s*도수\s*(?:를\s*구|는)', text) or not _TOPIC.search(text):
        return None, None
    try:
        body, original, latex = _table_parts(question_stem(text).strip())
        query = _query(body)
        if query is None:
            return None, '원본에서 질문에 나온 값과 구해야 할 계급의 범위를 다시 확인해 주세요.'
        problem = _prepare_table(_cells(notes), query)
        if problem and _source_agrees(body, problem, original, latex=latex):
            return problem, None
        return None, _TABLE_FORMAT
    except ValueError:
        return None, _TABLE_FORMAT
