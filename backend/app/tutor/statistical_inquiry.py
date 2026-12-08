"""Check inquiry practice with student data and assessment against assigned data."""

import re
from dataclasses import dataclass
from fractions import Fraction
from statistics import mean
from unicodedata import normalize

from .graph_drawing import DrawingProblem, _submitted_fraction

STATISTICAL_INQUIRY = '7208092'
INQUIRY_INSTRUCTION = '같은 방법으로 모은 두 집단의 자료를 입력한 뒤, 각 평균으로 막대의 높이를 정해 보세요.'
INQUIRY_TYPES = {
    STATISTICAL_INQUIRY: ((1, 2, '08'), '직접 수집한 자료로 두 집단의 평균 비교하기', INQUIRY_INSTRUCTION),
}
INQUIRY_TASK = '비교 질문과 수집 계획을 정하고, 직접 모은 두 집단의 자료를 막대그래프로 나타내어 평균을 비교하세요.'
INQUIRY_ASSESSMENT_TASK = '주어진 두 집단의 평균을 막대그래프로 나타내고 비교하세요.'
_PROMPT = re.compile(r'통계[ \t]*탐구[ \t]*[:：][ \t]*([^\n]{4,90})')
_GIVEN_GROUP = re.compile(r'집단\s*([12])\s*[:：]\s*([^|\n]{1,18}?)\s*\|\s*(.{1,72})')
_OBSERVATION = re.compile(r'[0-9]{1,4}(?:\.[0-9]{1,2})?')
_PLAN_FIELDS = {'question': 55, 'measure': 28, 'method': 62}


def _value_text(raw, limit):
    if not isinstance(raw, str) or len(raw) > limit:
        raise ValueError('Expected a short text field')
    return raw.strip()


def _observations(raw):
    if not raw:
        return ()
    parts = [value.strip() for value in raw.replace('，', ',').split(',')]
    if not 1 <= len(parts) <= 8 or any(not _OBSERVATION.fullmatch(value) for value in parts):
        raise ValueError('Expected at most eight nonnegative measurements')
    return tuple(map(Fraction, parts))


@dataclass(frozen=True)
class StatisticalInquiry(DrawingProblem):
    topic: str
    given_groups: tuple[tuple[str, str], ...] = ()
    max_step_length = 1000

    @property
    def key(self):
        if self.given_groups:
            data = tuple(sorted(tuple(sorted(_observations(values))) for _, values in self.given_groups))
            return self.type_code, 'given', data
        topic = normalize('NFKC', self.topic).casefold()
        return self.type_code, ''.join(re.findall(r'\w', topic))

    @property
    def instruction(self):
        return INQUIRY_ASSESSMENT_TASK if self.given_groups else INQUIRY_INSTRUCTION

    @property
    def drawing(self):
        drawing = {'kind': 'statistical_inquiry', 'x_min': 0, 'x_max': 2}
        if self.given_groups:
            drawing['inquiry_groups'] = [{'name': name, 'values': values} for name, values in self.given_groups]
        return drawing

    def missing_evidence(self, resolved, require_reasoning):
        if require_reasoning and not self.given_groups:
            return '직접 모은 자료의 계산은 확인했어요. 무힌트 풀이와 복습은 자료가 주어진 새 문제에서 확인해요.'
        return None

    def check_drawing(self, payload):
        if set(payload) != {'kind', 'question', 'measure', 'method', 'groups', 'comparison'} or payload['kind'] != 'statistical_inquiry':
            raise ValueError('Expected an investigation form')
        groups = payload['groups']
        if (not isinstance(groups, list) or len(groups) != 2
                or any(not isinstance(group, dict) or set(group) != {'name', 'values', 'height'} for group in groups)):
            raise ValueError('Expected exactly two groups')
        plan = {field: _value_text(payload[field], limit) for field, limit in _PLAN_FIELDS.items()}
        names = [_value_text(group['name'], 18) for group in groups]
        if all(names) and names[0].casefold() == names[1].casefold():
            return False, False, 'inquiry_group_names', '두 집단을 구별할 수 있도록 이름을 다르게 적어 주세요.'

        averages = []
        for index, group in enumerate(groups, 1):
            try:
                observations = _observations(_value_text(group['values'], 72))
            except ValueError:
                return False, False, 'inquiry_values', f'{index}번째 집단의 측정값을 쉼표로 구분해 3~8개 적어 주세요.'
            if self.given_groups:
                expected_name, expected_values = self.given_groups[index - 1]
                if names[index - 1] != expected_name or sorted(observations) != sorted(_observations(expected_values)):
                    return False, False, 'inquiry_assigned_data', f'이번 문제에 표시된 {expected_name}의 자료로 풀이해 주세요.'
            height = _value_text(group['height'], 24)
            if len(observations) < 3 or not height:
                continue
            average = mean(observations)
            try:
                matches = _submitted_fraction(height) == average
            except (ValueError, ArithmeticError):
                matches = False
            if not matches:
                return False, False, 'inquiry_mean', f'{index}번째 집단의 막대 높이를 확인해 보세요. 합을 그 집단의 자료 개수로 나누어요.'
            averages.append(average)

        comparison = payload['comparison']
        if comparison not in ('', 'first', 'second', 'same'):
            raise ValueError('Expected a comparison choice')
        if len(averages) < 2 or not self.given_groups and (not all(plan.values()) or not all(names)):
            message = ('두 집단의 자료를 계산해 각 막대의 높이를 완성해 주세요.' if self.given_groups else
                       '비교 질문과 수집 계획을 적고, 두 집단의 자료와 막대 높이를 완성해 주세요.')
            return True, False, 'inquiry_incomplete', message
        if not comparison:
            return True, False, 'inquiry_conclusion_needed', '완성한 막대그래프에서 어느 집단의 평균이 큰지 읽어 주세요.'
        first, second = averages
        expected = 'same' if first == second else 'first' if first > second else 'second'
        if comparison != expected:
            return False, False, 'inquiry_conclusion', '결론을 확인해 보세요. 두 막대의 높이를 같은 눈금에서 비교해요.'
        return True, True, 'inquiry_complete', '입력한 자료의 평균, 막대의 높이, 비교 결과가 서로 맞아요.'

    def answer_help(self):
        return ('집단마다 측정값의 합을 자료 개수로 나눈 값을 막대 높이로 적어요. '
                '높은 막대의 집단이 평균이 더 커요. 높이가 같으면 두 평균이 같아요.')


def read_statistical_inquiry(text):
    if not isinstance(text, str) or not (source := text.strip()):
        return None
    title, *body = source.splitlines()
    if not (match := _PROMPT.fullmatch(title)):
        return None
    topic = match[1].strip()
    if '\n'.join(body).strip() in ('', INQUIRY_TASK):
        return StatisticalInquiry(source, STATISTICAL_INQUIRY, topic)
    if len(body) != 3 or body[0] != INQUIRY_ASSESSMENT_TASK:
        return None
    groups = []
    try:
        for index, line in enumerate(body[1:], 1):
            group = _GIVEN_GROUP.fullmatch(line)
            if group is None or int(group[1]) != index:
                return None
            name, values = group[2].strip(), group[3].strip()
            if not name or len(_observations(values)) < 3:
                return None
            groups.append((name, values))
    except ValueError:
        return None
    if groups[0][0].casefold() == groups[1][0].casefold():
        return None
    return StatisticalInquiry(source, STATISTICAL_INQUIRY, topic, tuple(groups))


def matches_statistical_inquiry_answer(problem, answer):
    return (isinstance(problem, StatisticalInquiry) and bool(problem.given_groups) and isinstance(answer, str)
            and problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, True))
