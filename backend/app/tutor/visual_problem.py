"""학생이 원본에서 확인한 그림·표를 지원되는 수학 문제로 연결한다."""

from math import isqrt
import re

from .frequency_problem import FrequencyTableTotal
from .frequency_percentage import confirmed_class_count, prepare_frequency_percentage_photo, source_frequency_counts
from .linear_system import EqualAxisTriangleIntersection, _row, read_linear_system, system_row_key
from .step_verifier import _ExpressionIssue, expression_notation, expression_value, normalize_math_text
from .visual_context import VISUAL_CONDITIONS_HEADING


_AXIS_ASK = re.compile(r'(?:교점P(?:의좌표)?|점P의좌표)[를은는]?(?:구|[?？])')
_AXIS_AREA = re.compile(r'(?:삼각형|△|\\triangle)AOB의?넓이(?:는|가|:|=)')
_AREA_EXPRESSION = re.compile(r'[0-9+*/().-]{1,64}(?=$|[가-힣、,;。]|\.(?![0-9])|(?:cm|mm|m)(?:²|\^2))')
_AXIS_POSITION = r'(?:([xy])축(?:의?(양|음)의(?:부분|방향|반직선))?|(양|음)의([xy])축)'
_AXIS_POSITION_CLAIM = re.compile(rf'(?:점)?([AB])(?:는|가|:){_AXIS_POSITION}')
_AXIS_POSITIONS_CLAIM = re.compile(rf'A와B는각각{_AXIS_POSITION}[과와,]{_AXIS_POSITION}')
_ORIGIN_COORDINATE = re.compile(r'O[=:]?\(([+-]?\d{1,5}),([+-]?\d{1,5})\)')
_AXIS_COORDINATE = re.compile(r'(?<![A-Za-z])([AB])(?:의좌표(?:는|가))?[=:]?\(([0-9+*/().-]+),([0-9+*/().-]+)\)')
_LENGTH_NOTATION = re.compile(r'\\(?:overline|overrightarrow|underline|vec|mathrm|text)\{(OA|OB)\}')
_EQUAL_LENGTH_TEXT = re.compile(
    r'(?:선분)?(?:OA(?:의길이)?와(?:선분)?OB|OB(?:의길이)?와(?:선분)?OA)'
    r'의길이(?:가|는)같(?:고|으며|다|아요|습니다|음|아(?=(?:OA=OB|OB=OA)))'
)
_EQUAL_LENGTH_FORMULA = re.compile(r'(?<![A-Za-z0-9+*/()-])(?:OA=OB|OB=OA)(?![A-Za-z0-9+*/()-]|\.[0-9])')
_LENGTH_MENTION = re.compile(r'(?<![A-Za-z])O[AB](?![A-Za-z])')
_GIVEN_LINE = re.compile(
    r'(?<![A-Za-z])y\s*=\s*([x0-9.()+*/\-\s]+?)(?=\s*(?:의\s*그래프|[와과]\s*선분|$))'
)
_ORIGIN_NOTE = re.compile(r'(?:점)?O(?:(?:는|가|:)원점|[=:]?\([+-]?0,[+-]?0\))')
_TABLE_ASK = re.compile(r'전체(?:학생(?:의?수)?|인원)(?:는|은|이|를|을)?(?:몇명|구(?:하시오|하여라|하세요))')
_TABLE_RATE = re.compile(
    r'([0-9]{1,3})초이상([0-9]{1,3})초미만인계급에속하는학생(?:의수)?(?:이|은|는)'
    r'전체(?:학생)?의([1-9][0-9]{0,2})%일때'
)
_TABLE_ROW = re.compile(
    r'([0-9]{1,3})초이상([0-9]{1,3})초미만(?:인|의)?(?:계급의?)?도수(?:는|가|:|=)'
    r'([1-9][0-9]{0,3})명(?:이다|이에요|입니다)?[.]?'
)


def _compact(text):
    # 숫자 두 덩어리 사이의 줄바꿈이나 공백을 이어 붙여 새 수를 만들지 않는다.
    text = re.sub(r'(?<=\d)\s+(?=\d)', ';', text)
    return re.sub(r'\s+', '', text).translate(str.maketrans('，：＝−－', ',:=--'))


def _axis_positions(text):
    claims = _AXIS_POSITION_CLAIM.findall(text)
    for pair in _AXIS_POSITIONS_CLAIM.findall(text):
        claims.extend((('A', *pair[:4]), ('B', *pair[4:])))
    return {(point, axis or alternate_axis, sign or alternate_sign)
            for point, axis, sign, alternate_sign, alternate_axis in claims}


def _axis_areas(text):
    values = set()
    for label in _AXIS_AREA.finditer(text):
        match = _AREA_EXPRESSION.match(text, label.end())
        if match is None:
            raise _ExpressionIssue('axis_triangle_area', '삼각형 AOB의 넓이를 원본에서 확인해 주세요.')
        values.add(expression_value(match[0].rstrip('.'), '')[1])
    return values


def _axis_coordinate_conflict(text, length):
    expected = {'A': (0, length), 'B': (length, 0)}
    for name, x, y in _AXIS_COORDINATE.findall(text):
        if tuple(expression_value(value, '')[1] for value in (x, y)) != expected[name]:
            return f'확인한 넓이와 점 {name}의 좌표가 맞지 않아요. 원본에서 두 조건을 다시 확인해 주세요.'
    return None


def _axis_claim_conflicts(stem, area):
    """확인한 조건과 다른 명시적 조건이 있으면 식을 세우지 않는다."""
    stem = _LENGTH_NOTATION.sub(r'\1', stem)
    expected_axis = {'A': 'y', 'B': 'x'}
    if any(axis != expected_axis[point] or sign == '음' for point, axis, sign in _axis_positions(stem)):
        return '본문과 확인란의 점 위치가 달라요. 각각 어느 축과 방향에 있는지 원본에서 확인해 주세요.'
    if (re.search(r'O(?:는|가)원점(?:이아니|은아니|이지않)', stem)
            or any(int(x) or int(y) for x, y in _ORIGIN_COORDINATE.findall(stem))):
        return '본문과 확인란의 원점 위치가 달라요. 그림에서 O의 위치를 다시 확인해 주세요.'
    # 두 축 방향의 선분 길이가 같을 때만 지원한다. 다른 비율이나 비교가 남으면 확인을 요청한다.
    lengths_left = _EQUAL_LENGTH_FORMULA.sub('', _EQUAL_LENGTH_TEXT.sub('', stem))
    if _LENGTH_MENTION.search(lengths_left):
        return '본문과 확인란에 있는 OA와 OB의 길이 관계를 원본에서 다시 확인해 주세요.'
    body_areas = _axis_areas(stem)
    if area is not None and body_areas and body_areas != {area}:
        return '본문과 확인란의 삼각형 AOB 넓이가 달라요. 원본에서 넓이를 다시 확인해 주세요.'
    return None


def _axis_triangle_notes(notes):
    notes = _LENGTH_NOTATION.sub(r'\1', notes)
    positions = _axis_positions(notes)
    areas = _axis_areas(notes)
    area = next(iter(areas)) if len(areas) == 1 else None
    if conflict := _axis_claim_conflicts(notes, area):
        return None, conflict
    if len(areas) > 1:
        return None, '확인란에 삼각형 AOB의 넓이가 서로 다르게 적혀 있어요. 원본에서 넓이를 다시 확인해 주세요.'
    # 각 조건을 따로 확인해야 학생이 이미 입력한 위치나 길이를 다시 묻지 않는다.
    missing = [label for present, label in (
        (_ORIGIN_NOTE.search(notes), 'O가 원점인지'),
        (('A', 'y', '양') in positions, 'A가 놓인 축과 방향'),
        (('B', 'x', '양') in positions, 'B가 놓인 축과 방향'),
        (_EQUAL_LENGTH_FORMULA.search(notes) or _EQUAL_LENGTH_TEXT.search(notes), 'OA와 OB의 길이 관계'),
        (area is not None, '삼각형 AOB의 넓이'),
    ) if not present]
    if missing:
        return None, f'원본에서 {", ".join(missing)} 확인해 주세요.'
    if not 0 < area <= 9999 or area.denominator != 1:
        return None, '삼각형 AOB의 넓이를 원본과 다시 대조해 주세요.'
    return int(area), None


def axis_triangle_has_reasoning(problem, steps):
    for step in steps:
        if step['judgement'] != 'correct':
            continue
        code = step['reason_code']
        if code in {'axis_triangle_area', 'axis_triangle_square', 'axis_triangle_length', 'axis_triangle_line'}:
            return True
        if code == 'verified_system_equation':
            try:
                line = _row(expression_notation(normalize_math_text(step['text'])))
                if system_row_key(line) == system_row_key(problem.rows[1]):
                    return True
            except _ExpressionIssue:
                continue
    return False


def prepare_visual_problem(target, notes):
    """지원되는 문제에서 원본 확인란의 조건으로만 검증할 식을 구성한다."""
    stem = target.partition(VISUAL_CONDITIONS_HEADING)[0]
    compact = _compact(stem)
    if '도수분포표' in compact and (frequency := prepare_frequency_percentage_photo(stem, notes)) != (None, None):
        return frequency
    original_notes = notes
    notes = _compact(notes)
    axis_triangle = 'AOB' in compact and 'OA' in compact and 'OB' in compact
    if ('선분AB' in compact and _AXIS_ASK.search(compact)
            and (axis_triangle or (_ORIGIN_NOTE.search(notes) and _axis_positions(notes)))):
        try:
            notes = _compact(normalize_math_text(notes))
            area, question = _axis_triangle_notes(notes)
            if question:
                return None, question
            plain_stem = normalize_math_text(stem)
            lines = _GIVEN_LINE.findall(plain_stem)
            body = _compact(plain_stem)
            if conflict := _axis_claim_conflicts(body, area):
                return None, conflict
            if len(lines) == 1:
                length = isqrt(2 * area)
                slope, constant = expression_value(lines[0].strip(), 'x')
                if slope > 0 and constant == 0 and length ** 2 == 2 * area:
                    if conflict := _axis_coordinate_conflict(body + ';' + notes, length):
                        return None, conflict
                    normalized = f'두 일차방정식 y=({slope})*x와 x+y={length}의 그래프의 교점의 좌표를 구하여라.'
                    system = read_linear_system(normalized)
                    if system is not None:
                        return EqualAxisTriangleIntersection(**vars(system), area=area, intercept=length), None
        except _ExpressionIssue:
            pass
        return None, '확인한 조건을 바탕으로 문제의 직선식과 삼각형 넓이를 원본에서 대조해 주세요.'
    if '도수분포표' in compact and _TABLE_ASK.search(compact):
        rates = _TABLE_RATE.findall(compact)
        if len(rates) == 1:
            lower, upper, rate = map(int, rates[0])
            if lower < upper and rate <= 100:
                if row := _TABLE_ROW.fullmatch(notes):
                    found_lower, found_upper, count = map(int, row.groups())
                    if (found_lower, found_upper) != (lower, upper):
                        count = None
                else:
                    count = confirmed_class_count(original_notes, lower, upper, rate)
                if count and (100 * count) % rate == 0:
                    try:
                        counts = source_frequency_counts(stem, lower, upper, unit='초')
                    except ValueError:
                        return None, '본문 표의 해당 행을 읽기 어려워요. 원본에서 계급과 도수를 확인하고 본문의 표를 수정해 주세요.'
                    if counts and counts != {count}:
                        return None, '본문 표와 확인란의 도수가 달라요. 원본에서 해당 행의 도수를 다시 확인해 주세요.'
                    return FrequencyTableTotal(lower, upper, rate, count), None
                return None, (f'원본 표에서 {lower}초 이상 {upper}초 미만인 행의 도수를 확인해 주세요. '
                              f'확인란에 “{lower}초 이상 {upper}초 미만인 계급의 도수는 …명”처럼 적어 주세요.')
    return None, None
