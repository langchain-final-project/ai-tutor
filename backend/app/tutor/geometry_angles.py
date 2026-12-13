"""Check one unknown angle from explicitly confirmed planar angle relationships."""

import re
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import permutations

from .formula_text import unwrap_parentheses
from .geometry_exact import inconsistent_dimensions
from .step_verifier import MAX_TEXT, expression_value, normalize_math_text
from .visual_context import VISUAL_CONDITIONS_HEADING

VERTICAL_ANGLE_TYPE = '7205016'
PARALLEL_ANGLE_TYPE = '7205037'
TRIANGLE_ANGLE_TYPE = '7206009'
EXTERIOR_ANGLE_TYPE = '7206010'
STRAIGHT_RIGHT_ANGLE_TYPE = '7205011'
PARALLEL_TRIANGLE_ANGLE_TYPE = '7205038'
STRAIGHT_RIGHT_ANGLE_HINT = '이웃한 각들이 평각이나 직각 전체를 이루는지 보고 크기의 합을 식으로 적어 보세요.'
PARALLEL_TRIANGLE_ANGLE_HINT = '평행선의 각 관계로 삼각형 안의 각을 하나 정한 뒤, 세 내각의 합을 구해 보세요.'

_RULE_NAMES = {
    'vertical': '맞꼭지각',
    'corresponding': '동위각',
    'alternate': '엇각',
    'same_side_inside': '동측내각',
    'same_side_outside': '동측외각',
    'triangle': '삼각형의 내각의 합',
    'exterior': '삼각형의 외각',
    'straight': '일직선 위의 이웃한 각',
    'right': '직각을 이루는 이웃한 각',
}
_RULE_TYPES = {
    'vertical': VERTICAL_ANGLE_TYPE,
    'corresponding': PARALLEL_ANGLE_TYPE,
    'alternate': PARALLEL_ANGLE_TYPE,
    'same_side_inside': PARALLEL_ANGLE_TYPE,
    'same_side_outside': PARALLEL_ANGLE_TYPE,
    'triangle': TRIANGLE_ANGLE_TYPE,
    'exterior': EXTERIOR_ANGLE_TYPE,
    'straight': STRAIGHT_RIGHT_ANGLE_TYPE,
    'right': STRAIGHT_RIGHT_ANGLE_TYPE,
}
_ANGLE_TOTALS = {'same_side_inside': 180, 'same_side_outside': 180, 'triangle': 180, 'straight': 180, 'right': 90}
_PARALLEL_RULES = frozenset({'corresponding', 'alternate', 'same_side_inside', 'same_side_outside'})
_RULE_TERMS = {
    'vertical': r'맞꼭지각',
    'corresponding': r'동위각',
    'alternate': r'엇각',
    'same_side_inside': r'동측내각|같은쪽내각',
    'same_side_outside': r'동측외각|같은쪽외각',
    'triangle': r'(?:삼각형(?:의)?)?(?:세)?내각(?:의)?합',
    'exterior': r'(?:삼각형(?:의)?)?(?:한)?외각',
    'straight': r'일직선|평각|보각',
    'right': r'직각(?!삼각형|변)|여각',
}
_ANGLE_LABEL = r'(?:[A-Z]{3}|[A-Z]|[a-z])'
_VALUE = r'[0-9a-z().+*/-]{1,40}'
_DEGREE = r'°?'
_ANGLE_PART = rf'(?:∠{_ANGLE_LABEL}|{_VALUE}{_DEGREE})'
_PARTS = rf'{_ANGLE_PART}(?:[와과,]{_ANGLE_PART}){{1,3}}'
_LINEAR_PAIR = re.compile(
    r'두직선이(?:한점에서)?(?:만날때|교차할때|만나|교차하여)(?:생기는|이루는)(?:네|4개(?:의)?)각중(?:에서)?'
    r'한각(?:의크기)?[이가은는](?P<given>\d{1,3}(?:\.\d{1,6})?)°(?:이다\.|일때,?)'
    r'(?:이|그)각[과에](?:이웃|인접)(?:한|하는)각(?:의크기)?[을를]구하(?:여라|세요|시오|라)[.?]?'
)
_ANGLE_PARTITION = re.compile(
    r'(?P<whole>평각|직각)(?:∠[A-Z]{3})?[을를](?:나눈|이루는)'
    r'(?:이웃한)?(?P<count>두|세|네|[234]개(?:의)?)?각(?:도)?(?:의크기)?[은는이가]?(?:각각|차례로|순서대로|좌측부터|왼쪽부터)?'
    rf'(?P<parts>{_PARTS})(?![와과,]{_ANGLE_PART})(?=도|[,;.!?。]|[가-힣]|$)'
)
_PARTITION_COUNTS = {'두': 2, '세': 3, '네': 4, '2': 2, '3': 3, '4': 4}
_ASK = re.compile(
    rf'(?:∠(?P<angle>{_ANGLE_LABEL})(?:의)?크기|(?P<variable>[a-z])(?:의)?값)[을를은는]?'
    r'(?:구(?:하여라|하라|하시오|하세요|해보세요)|[?？])'
)
_ASSIGN = re.compile(rf'(?:∠|(?<![가-힣])각)(?P<label>{_ANGLE_LABEL})(?:의크기)?(?:=|:|는|은|이|가)'
                     rf'(?P<value>{_VALUE}){_DEGREE}')
_TRIANGLE = re.compile(r'(?:△|삼각형)([A-Z]{3})')
_TRIPLET = re.compile(
    rf'(?:세)?내각(?:의크기)?(?:은|는|가|이)?(?:각각|차례로|순서대로)(?P<a>{_VALUE}){_DEGREE},'
    rf'(?P<b>{_VALUE}){_DEGREE},(?P<c>{_VALUE}){_DEGREE}'
)
_SPLIT_TRIPLET = re.compile(
    rf'한내각이(?P<a>{_VALUE}){_DEGREE}와(?P<b>{_VALUE}){_DEGREE}인두각으로나뉘고[,]?'
    rf'나머지두내각은(?P<c>{_VALUE}){_DEGREE}[와과,](?P<d>{_VALUE}){_DEGREE}'
)
_TWO_KNOWN = re.compile(
    rf'삼각형(?:의)?(?:한)?(?:내각의크기는|내각은|각은)(?P<a>{_VALUE}){_DEGREE}(?:이고|이며)[,]?'
    rf'(?:나머지|다른)두내각(?:의크기)?(?:은|는|이|가)(?:각각)?(?P<b>{_VALUE}){_DEGREE}[와과,](?P<c>{_VALUE}){_DEGREE}'
)
_REMOTE_INNER = re.compile(
    rf'(?:그|이)?외각과(?:이웃하지않는|인접하지않는)두내각(?:의크기)?(?:는|가|이)?(?:각각)?'
    rf'(?P<a>{_VALUE}){_DEGREE}[와과,](?P<b>{_VALUE}){_DEGREE}'
)
_EXTERIOR_VALUE = re.compile(rf'(?:한|나머지)외각(?:의크기)?(?:은|는|이|가|=|:)(?P<value>{_VALUE}){_DEGREE}')
_EXT_SIMPLE = re.compile(
    rf'두내각(?:의크기)?(?:가|이|은|는)?(?:각각)?(?P<a>{_VALUE}){_DEGREE}[와과,](?P<b>{_VALUE}){_DEGREE}'
    rf'이고[,]?(?:나머지한내각의|다른꼭짓점의|나머지)?외각(?:의크기)?(?:이|가|은|는)(?P<e>{_VALUE}){_DEGREE}'
)
_PARALLEL_CONFIRMED = re.compile(
    r'(?<![A-Za-z])(?:직선|선분)?[A-Za-z]{1,2}(?:∥|//)(?:직선|선분)?[A-Za-z]{1,2}(?![A-Za-z])'
    r'|(?:평행한두직선|두평행선|평행하는두직선)'
    r'|두직선(?:[A-Za-z]{1,2}[와과,][A-Za-z]{1,2})?(?:은|는|이|가)?(?:서로)?평행(?:하다|한다|이다|일때|이고|하다고)'
    r'|(?:[A-Za-z]{1,2}[와과,][A-Za-z]{1,2})(?:은|는|이|가)(?:서로)?평행(?:하다|한다|이다|일때|이고)'
)
_PARALLEL_NEGATIVE = re.compile(
    r'평행(?:하지않|이아니|은아니|가정|해보|으로보|인지|여부|한두직선인지|인것같|일수도|할수도)'
)
_UNCONFIRMED_ANGLE_VALUE = re.compile(r'(?:°|도)(?:인지는|인지|인것같|일수도|가아니|는아니)')
_UNCONFIRMED_ANGLE_RELATION = re.compile(
    r'(?:맞꼭지각|동위각|엇각|동측내각|동측외각|같은쪽내각|같은쪽외각|외각)'
    r'(?:은|는|이|가)?(?:아니|아닌|인지|이맞는지|으로보|으로추정|일수도)'
)
_NAMED_PARALLEL_SYMBOL = re.compile(r'(?<![A-Za-z])([A-Z]{2})(?:∥|//)([A-Z]{2})(?![A-Za-z])')
_NAMED_PARALLEL_TEXT = re.compile(
    r'([A-Z]{2})[와과,](?:직선|선분)?([A-Z]{2})[은는이가]?(?:서로)?평행(?:하다|한다|이다|일때|이고)'
)
_COLLINEAR_POINTS = re.compile(
    r'(?:점)?([A-Z](?:[-,][A-Z]){2,5}|[A-Z]{3,6})[은는이가]?(?:이순서로|모두)?(?:한)?일직선'
    r'(?:이다|위에있|위의점)'
)
_OTHER_THEOREM = re.compile(r'피타고라스|삼각비|합동|닮음|넓이(?:의)?공식|둘레(?:의)?공식|원주각')
_BOUNDARY = r'(?=°|도|[,;.!?。]|[가-힣]|$)'
_TRANSFER_RULES = _PARALLEL_RULES | {'vertical'}
_TRANSFER_RELATION = '|'.join(_RULE_TERMS[rule] for rule in sorted(_TRANSFER_RULES))
_TRANSFER_ANGLE = re.compile(
    rf'삼각형(?:의)?한내각(?:∠(?P<label>{_ANGLE_LABEL}))?[은는이가]?'
    rf'(?:표시된|주어진)?(?:크기가)?(?P<given>{_VALUE}){_DEGREE}(?:인)?각[와과]'
    rf'(?:서로)?(?P<rule>{_TRANSFER_RELATION})(?:이다|이고|이며)[.;,]?'
    rf'(?:나머지|다른)두내각(?:의크기)?[은는이가]?(?:각각|차례로)?(?P<left>{_VALUE}){_DEGREE}[와과,](?P<right>{_VALUE}){_DEGREE}{_BOUNDARY}'
)
_VERTICAL_LINES = re.compile(
    r'두직선([A-Z]{2})[와과,]([A-Z]{2})[이가은는]?(?:한)?점([A-Z])에서(?:서로)?(?:만나|만난|교차)'
)


def _compact(text):
    text = re.sub(r'\\(?:angle|measuredangle)(?![A-Za-z])', '∠', text)
    text = re.sub(r'∠\{([A-Za-z]{1,3})\}', r'∠\1', text)
    text = re.sub(r'\^(?:\{(?:\\circ|\\degree)\}|\\circ|\\degree)|\\(?:circ|degree)', '°', text)
    text = re.sub(r'\\(?:parallel)(?![A-Za-z])', '∥', text)
    text = re.sub(r'\\(?:overleftrightarrow|overrightarrow|overline|mathrm)\{([A-Za-z]+)\}', r'\1', text)
    text = re.sub(r'\\triangle(?![A-Za-z])', '△', text)
    text = text.translate(str.maketrans('，：˚。；', ',:°.;'))
    text = re.sub(r'(?<=[0-9])\s+(?=[0-9])', ';', text)
    text = normalize_math_text(text)
    text = re.sub(r'(?<=[0-9a-z)])도(?=[,.;가-힣]|$)', '°', text)
    return ''.join(text.split())


def _expr(text):
    return text.strip().rstrip('°.')


def _angle_label(label):
    if len(label) == 3:
        return min(label, label[::-1])
    return label


def _found_rules(text):
    # 동측외각의 '외각'은 삼각형의 외각을 주장한 것이 아니다.
    standalone = re.sub(_RULE_TERMS['same_side_outside'], '', text)
    return tuple(rule for rule, pattern in _RULE_TERMS.items()
                 if re.search(pattern, standalone if rule == 'exterior' else text))


def _pairs_for_rule(text, rule):
    term = _RULE_TERMS[rule]
    return tuple((_expr(pair['a']), _expr(pair['b'])) for pair in re.finditer(
        rf'(?:{term})(?:인(?:두각(?:의크기)?|각)|(?:의크기)|의두각(?:의크기)?)?'
        rf'(?:는|은|가|이)?(?:각각)?(?P<a>{_VALUE}){_DEGREE}[와과,](?P<b>{_VALUE}){_DEGREE}{_BOUNDARY}',
        text,
    ))


def _named_pairs(text, rule):
    term = _RULE_TERMS[rule]
    return tuple(tuple(map(_angle_label, labels.groups())) for labels in re.finditer(
        rf'∠({_ANGLE_LABEL})[와과,]∠({_ANGLE_LABEL})(?:는|은|가|이다|이)?(?:서로)?(?:{term})',
        text,
    ))


def _forms_for_labels(labels, assignments):
    if all(label in assignments for label in labels):
        return tuple(assignments[label] for label in labels)
    return None


def _named_parallel_pair_is_grounded(text, labels):
    first, second = labels
    # Alternating or corresponding angles are at two distinct intersections.
    if (len(first) != 3 or len(second) != 3 or len(set(first)) != 3 or len(set(second)) != 3
            or first[1] == second[1]):
        return False
    first_rays = {frozenset((first[0], first[1])), frozenset((first[1], first[2]))}
    second_rays = {frozenset((second[0], second[1])), frozenset((second[1], second[2]))}
    line_pairs = _NAMED_PARALLEL_SYMBOL.findall(text) + _NAMED_PARALLEL_TEXT.findall(text)
    collinear = [set(re.sub(r'[-,]', '', match[1])) for match in _COLLINEAR_POINTS.finditer(text)]
    for left, right in line_pairs:
        for a, b in ((frozenset(left), frozenset(right)), (frozenset(right), frozenset(left))):
            if len(a | b) != 4 or a not in first_rays or b not in second_rays:
                continue
            first_transversal, = first_rays - {a}
            second_transversal, = second_rays - {b}
            points = first_transversal | second_transversal
            if first_transversal == second_transversal or any(points <= group for group in collinear):
                return True
    return False


def _vertical_from_lines(text, target_angle, assignments):
    lines = _VERTICAL_LINES.search(text)
    if not lines or len(target_angle) != 3:
        return None
    first, second, origin = lines.groups()
    if (target_angle[1] != origin or len(set(first + second + origin)) != 5
            or {target_angle[0], target_angle[-1]} & set(first) == set()
            or {target_angle[0], target_angle[-1]} & set(second) == set()):
        return None
    opposites = {first[0]: first[1], first[1]: first[0], second[0]: second[1], second[1]: second[0]}
    other = _angle_label(opposites[target_angle[0]] + origin + opposites[target_angle[-1]])
    return _forms_for_labels((target_angle, other), assignments)


def _triangle_assignments(text, assignments):
    triangle = _TRIANGLE.search(text)
    if not triangle:
        return ()
    points = triangle[1]
    if len(set(points)) != 3:
        return ()
    angles = []
    for vertex in points:
        others = tuple(point for point in points if point != vertex)
        angle = _angle_label(others[0] + vertex + others[1])
        values = {assignments[name] for name in (vertex, angle) if name in assignments}
        if len(values) > 1:
            raise ValueError('Conflicting labels')
        if not values:
            return ()
        value, = values
        assignments[vertex] = assignments[angle] = value
        angles.append(value)
    return tuple(angles)


def _canonical(value, variable):
    return expression_value(value, variable)


def _value_at(value, variable, solution):
    coefficient, constant = _canonical(value, variable)
    return coefficient * solution + constant


def _numerical_form(value, variable):
    coefficient, constant = _canonical(value, variable)
    return value if coefficient else str(constant)


def _addition(parts):
    return '+'.join(f'({part})' for part in parts)


def _work_shape(value):
    # Ignore redundant parentheses, retaining operations and numbers as distinct
    # evidence. Multiplication by juxtaposition remains accepted in computation.
    return re.sub(r'[()]', '', value)


def _proof_shapes(rule, forms):
    if rule in {'vertical', 'corresponding', 'alternate'}:
        left, right = forms
        return {(left, right), (f'({left})-({right})', '0'), (f'({right})-({left})', '0')}
    if total := _ANGLE_TOTALS.get(rule):
        return ({(_addition(order), str(total)) for order in permutations(forms)}
                | {(part, str(total) + ''.join(f'-({other})' for other in others))
                   for part, *others in permutations(forms)}
                | {(part, f'{total}-({_addition(others)})') for part, *others in permutations(forms)})
    if rule == 'exterior':
        left, right, exterior = forms
        return {(_addition(pair), exterior) for pair in ((left, right), (right, left))} | {
            (left, f'({exterior})-({right})'), (right, f'({exterior})-({left})'),
            (f'({left})+({right})+(180-({exterior}))', '180'),
            (f'({right})+({left})+(180-({exterior}))', '180'),
        }
    return set()


@dataclass(frozen=True)
class TriangleAngleTransfer:
    rule: str
    interior: str
    given: str
    outside: str = ''

    @property
    def form(self):
        return f'180-({self.given})' if self.rule in _ANGLE_TOTALS else self.given


@dataclass(frozen=True)
class AngleProblem:
    source_text: str
    rule: str
    variable: str
    forms: tuple[str, ...]
    named: tuple[tuple[str, str], ...]
    target: str
    answer: Fraction
    transfer: TriangleAngleTransfer | None = None

    instruction = '사용한 각의 성질과 한 줄씩 정리한 식을 적어 주세요.'
    unreadable_step = '한 줄씩 각의 관계와 식을 적어 주세요. 예를 들어 x+45+95=180처럼 적을 수 있어요.'

    @property
    def type_code(self):
        return PARALLEL_TRIANGLE_ANGLE_TYPE if self.transfer else _RULE_TYPES[self.rule]

    @property
    def key(self):
        forms = tuple(_canonical(form, self.variable) for form in self.forms)
        if self.transfer:
            return self.type_code, self.transfer.rule, _canonical(self.transfer.given, self.variable), tuple(sorted(forms))
        if self.rule == 'exterior':
            return self.type_code, self.rule, tuple(sorted(forms[:2])), forms[2]
        return self.type_code, self.rule, tuple(sorted(forms))

    def is_work(self, text):
        return (isinstance(text, str) and len(text) <= MAX_TEXT and
                (text.strip().isdecimal() or bool(re.search(r'[0-9] *도(?:\W|$)', text))
                 or any(marker in text for marker in ('=', '＝', '∠', '°', '\\angle'))))

    def _expanded(self, expression):
        terms = dict(self.named)

        def angle(match):
            label = _angle_label(match[1])
            if label not in terms:
                raise ValueError('Unknown angle')
            return f'({terms[label]})'

        return re.sub(rf'∠({_ANGLE_LABEL})', angle, expression)

    def _math_and_reason(self, text):
        # A recognized theorem can be added before an equation or in a note.
        # An arbitrary phrase never grants independent reasoning credit.
        if not re.search(r'[가-힣]', text):
            return text, ()
        reason_head = re.match(
            r'^(?P<reason>[가-힣]+[가-힣0-9°]*?(?:이므로|이라서|이어서|하므로|라서))[:,]?', text,
        ) or re.match(r'^(?P<reason>[가-힣]+)(?:[:,]|(?=[∠0-9a-z(]))', text)
        suffix_pattern = r'(?P<reason>[(（][가-힣][가-힣0-9°]*[)）]|(?:이유[:：]?)?[가-힣]+)$'
        reason_tail = re.search(suffix_pattern, text)
        if reason_head:
            text = text[reason_head.end():]
        if reason_tail:
            text = re.sub(suffix_pattern, '', text)
        math = text.strip(':,')
        given_rules = set()
        for addition in (reason_head, reason_tail):
            if addition is None:
                continue
            phrase = addition['reason'].strip('()（）').replace('°', '')
            if phrase in {'따라서', '정리하면', '이므로'}:
                continue
            claimed = _found_rules(phrase)
            numbers = re.findall(r'\d+', phrase)
            allowed_totals = {str(_ANGLE_TOTALS[rule]) for rule in claimed if rule in _ANGLE_TOTALS}
            if (not claimed or _OTHER_THEOREM.search(phrase)
                    or set(numbers) - allowed_totals):
                return text.strip(':,'), ('unverified',)
            given_rules.update(claimed)
        return math, given_rules

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = re.sub(r'^답(?:은|이)?[:=]?', '', _compact(text))
        text = re.sub(rf'^(∠{_ANGLE_LABEL}|[a-z])(?:는|은|이|가)(?=[+\d.-])', r'\1=', text)
        math, claimed = self._math_and_reason(text)
        if '°' in math:
            dimensions = dict.fromkeys(re.findall(rf'∠{_ANGLE_LABEL}', math), 0)
            if inconsistent_dimensions(math.split('='), dimensions, expected=0):
                return False, False, 'geometry_angle_dimension', '각의 크기와 곱하거나 나누는 수의 단위를 확인해 보세요.'
            math = math.replace('°', '')
        possible = {self.rule}
        right_parts = list(self.forms)
        if self.rule == 'straight' and '90' in right_parts:
            right_parts.remove('90')
            possible.add('right')
        if self.rule == 'exterior':
            possible |= {'triangle', 'straight'}
        if self.transfer:
            possible.add(self.transfer.rule)
        if claimed and (set(claimed) - possible or '아니' in text or '평행하지않' in text):
            return (False, False, 'geometry_angle_reason_changed',
                    '그림에서 확인한 조건과 이 줄에서 사용한 각의 성질을 다시 대조해 보세요.')
        parts = math.split('=')
        if any(not part for part in parts) or len(parts) > 6:
            raise ValueError('Unsupported angle equation')
        expanded = tuple(self._expanded(part) for part in parts)
        values = tuple(_canonical(part, self.variable) for part in expanded)
        numbers = tuple(coefficient * self.answer + constant for coefficient, constant in values)
        if len(set(numbers)) != 1 or (len(parts) == 1 and numbers[0] != self.answer):
            return (False, False, 'geometry_angle_calculation_changed',
                    '확인한 각의 관계에 맞게 두 변이나 합을 비교해 보세요.')
        possible_shapes = _proof_shapes(self.rule, self.forms)
        if self.rule == 'straight' and self.variable in self.forms:
            # A numerical subtraction can show the supplementary relation without naming x.
            substituted = tuple(str(self.answer) if form == self.variable else form for form in self.forms)
            possible_shapes |= _proof_shapes(self.rule, substituted)
        if self.transfer:
            possible_shapes |= _proof_shapes(self.rule, tuple(_numerical_form(form, self.variable) for form in self.forms))
        if 'right' in possible and self.rule == 'straight':
            possible_shapes |= _proof_shapes('right', right_parts)
        proof_shapes = {(frozenset(map(_work_shape, pair))) for pair in possible_shapes}
        has_angle_proof = False
        for index, (first, second) in enumerate(zip(expanded, expanded[1:])):
            shape = frozenset((_work_shape(first), _work_shape(second)))
            if shape not in proof_shapes:
                continue
            direct_value = ((self.variable == unwrap_parentheses(first) and not values[index + 1][0])
                            or (self.variable == unwrap_parentheses(second) and not values[index][0]))
            named_relation = all(re.fullmatch(rf'∠{_ANGLE_LABEL}', part)
                                 for part in parts[index:index + 2])
            # A named relation or an actual theorem can justify a simple equality.
            # Merely writing x=60 does not justify why the angles are equal.
            if direct_value and self.rule in {'vertical', 'corresponding', 'alternate'} and not (claimed or named_relation):
                continue
            has_angle_proof = True
        if self.transfer:
            transfer_shapes = _proof_shapes(self.transfer.rule, (self.transfer.form, self.transfer.given))
            transfer_shapes |= _proof_shapes(self.transfer.rule, (_numerical_form(self.transfer.form, self.variable), self.transfer.given))
            transfer_proof = {frozenset(map(_work_shape, pair)) for pair in transfer_shapes}
            labels = {_angle_label(item) for item in re.findall(rf'∠({_ANGLE_LABEL})', math)}
            paired_names = self.transfer.outside and {self.transfer.interior, self.transfer.outside} <= labels
            uses_transfer = self.transfer.interior in labels and any(
                frozenset(map(_work_shape, pair)) in transfer_proof for pair in zip(expanded, expanded[1:])
            )
            given_reason = self.transfer.rule in claimed
            if given_reason and not uses_transfer and not (has_angle_proof and self.rule in claimed):
                return (False, False, 'geometry_angle_reason_changed',
                        '평행선의 각 관계로 옮긴 내각과 삼각형의 내각합에 사용한 식을 확인해 주세요.')
            if (has_angle_proof and given_reason or uses_transfer and (paired_names or given_reason)):
                resolved.add('geometry_angle_transfer_justified')
        if has_angle_proof:
            resolved.add('geometry_angle_justified')
        target_written = any(unwrap_parentheses(part) == self.variable for part in expanded)
        final = numbers[0] == self.answer and (
            (len(parts) == 1 and values[0][0] == 0)
            or (target_written and any(coefficient == 0 for coefficient, _ in values))
        )
        if final and require_reasoning and (
            'geometry_angle_justified' not in resolved
            or self.transfer and 'geometry_angle_transfer_justified' not in resolved
        ):
            return (True, False, 'geometry_angle_reasoning_required',
                    PARALLEL_TRIANGLE_ANGLE_HINT if self.transfer else '맞는 각도예요. 그림에서 확인한 각의 성질을 식으로 적어 주세요.')
        if final:
            return True, True, 'geometry_angle_answer', '확인한 도형 조건과 식으로 각의 크기를 검산했어요.'
        return True, False, 'geometry_angle_equivalent_step', '이 관계를 확인했어요. 이어서 미지수의 값을 적어 주세요.'

    def help(self, verification, action):
        if action == 'answer':
            return f'{_RULE_NAMES[self.rule]}의 관계를 사용하면 {self.target}의 값은 {self.answer}°예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        wrong = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        if wrong:
            return wrong['reason']
        if self.transfer:
            return PARALLEL_TRIANGLE_ANGLE_HINT
        return f'그림에서 {_RULE_NAMES[self.rule]}에 해당하는 각들이 어떤 관계인지 식으로 나타내 보세요.'


def _problem(source, rule, variable, forms, named, target, *, transfer=None):
    if rule in {'vertical', 'corresponding', 'alternate'}:
        left, right = forms
    elif total := _ANGLE_TOTALS.get(rule):
        left, right = _addition(forms), str(total)
    else:
        left, right = _addition(forms[:2]), forms[2]
    left_coefficient, left_constant = _canonical(left, variable)
    right_coefficient, right_constant = _canonical(right, variable)
    difference = left_coefficient - right_coefficient
    if not difference:
        return None
    answer = (right_constant - left_constant) / difference
    if not 0 < answer < 180:
        return None
    if any(not 0 < _value_at(form, variable, answer) < 180 for form in forms):
        return None
    if transfer and not 0 < _value_at(transfer.given, variable, answer) < 180:
        return None
    return AngleProblem(source, rule, variable, tuple(forms), tuple(sorted(named.items())), target, answer, transfer)


def _triangle_transfers(text, named_target, assignments):
    for match in _TRANSFER_ANGLE.finditer(text):
        if named_target.isupper():
            continue
        rule, = (rule for rule in _found_rules(match['rule']) if rule in _TRANSFER_RULES)
        label = match['label'] or next((label for label in 'abxyz' if label not in assignments), None)
        if not label or (interior := _angle_label(label)) in assignments:
            continue
        transfer = TriangleAngleTransfer(rule, interior, _expr(match['given']))
        yield transfer, (transfer.form, _expr(match['left']), _expr(match['right'])), {**assignments, interior: transfer.form}
    if not (triangle := _TRIANGLE.search(text)):
        return
    vertices = triangle[1]
    interior_angles = {_angle_label(vertex + middle + other) for vertex, middle, other in permutations(vertices)}
    if named_target.isupper() and named_target not in interior_angles | set(vertices):
        return
    for rule in sorted(_PARALLEL_RULES):
        for first, second in _named_pairs(text, rule):
            if not _named_parallel_pair_is_grounded(text, (first, second)):
                continue
            for interior, outside in ((first, second), (second, first)):
                if (interior not in interior_angles or outside in interior_angles or outside not in assignments
                        or interior in assignments or interior[1] in assignments):
                    continue
                transfer = TriangleAngleTransfer(rule, interior, assignments[outside], outside)
                known = {**assignments, interior: transfer.form}
                if forms := _triangle_assignments(text, known):
                    yield transfer, forms, known


def prepare_angles(target, notes=''):
    """Return a checkable problem or a request for a missing confirmed condition."""
    if not isinstance(target, str) or not isinstance(notes, str) or len(target) + len(notes) > 2400:
        return None, None
    source = target.strip()
    try:
        body = _compact(target.partition(VISUAL_CONDITIONS_HEADING)[0])
        confirmation = _compact(notes)
    except ValueError:
        if re.search(r'∠|\\angle|맞꼭지각|동위각|엇각', target):
            return None, '원본에서 각의 크기와 수식 표기를 확인해 주세요.'
        return None, None
    if not confirmation and (pair := _LINEAR_PAIR.fullmatch(body)):
        return _problem(source, 'straight', 'x', (pair['given'], 'x'), {'x': 'x'}, '이웃한 각'), None
    ask = _ASK.search(body)
    if (not ask or (ask.start() and body[ask.start() - 1] in '+-*/')
            or re.search(r'합동|닮음|피타고라스|삼각비|원주각', body)):
        return None, None
    text = body + ';' + confirmation
    named_target = _angle_label(ask['angle'] or '')
    variable = ask['variable'] or (named_target if named_target.islower() else 'x')
    label = f'∠{ask["angle"]}' if ask['angle'] else variable
    angle_frame = bool(named_target or re.search(r'삼각형|평행|맞꼭지각|동위각|엇각|평각|직각', text))
    if not angle_frame:
        return None, None
    if _UNCONFIRMED_ANGLE_VALUE.search(text):
        return None, '확인란에서 각의 크기가 확실하지 않은 부분을 원본과 대조해 주세요.'
    assignments = {variable: variable}
    if named_target:
        assignments[named_target] = variable
    try:
        for found in _ASSIGN.finditer(text):
            name, value = _angle_label(found['label']), _expr(found['value'])
            if name in assignments and _canonical(assignments[name], variable) != _canonical(value, variable):
                raise ValueError('Conflicting angle values')
            assignments[name] = value
        candidates = {}

        def record(rule, forms):
            if forms and (problem := _problem(source, rule, variable, forms, assignments, label)):
                candidates[problem.key] = problem

        found_rules = _found_rules(text)
        parallel = _PARALLEL_CONFIRMED.search(text) and not _PARALLEL_NEGATIVE.search(text)
        parallel_context = bool(set(found_rules) & _PARALLEL_RULES or _PARALLEL_CONFIRMED.search(text))
        if parallel_context and not parallel:
            return None, '원본에 두 직선이 평행하다고 표시되어 있는지 확인해 주세요.'
        if _UNCONFIRMED_ANGLE_RELATION.search(text):
            return None, '구하는 각과 표시된 각이 어떤 관계인지 원본에서 확인해 주세요.'
        for rule in ('vertical', *sorted(_PARALLEL_RULES)):
            if rule == 'vertical' or parallel:
                for forms in _pairs_for_rule(text, rule):
                    record(rule, forms)
                for labels in _named_pairs(text, rule):
                    if rule in _PARALLEL_RULES and not _named_parallel_pair_is_grounded(text, labels):
                        return None, '두 각이 어느 평행선과 절단선이 만나는 곳에 있는지 원본에서 확인해 주세요.'
                    record(rule, _forms_for_labels(labels, assignments))
        record('vertical', _vertical_from_lines(text, named_target, assignments))
        for partition in _ANGLE_PARTITION.finditer(text):
            parts_text = re.split(r'[와과,]', partition['parts'])
            if partition['count'] and _PARTITION_COUNTS[partition['count'][0]] != len(parts_text):
                continue
            if named_target.isupper() and named_target not in {_angle_label(part[1:]) for part in parts_text if part.startswith('∠')}:
                continue
            parts = tuple(assignments.get(_angle_label(part[1:])) if part.startswith('∠') else _expr(part) for part in parts_text)
            if all(parts):
                record('straight' if partition['whole'] == '평각' else 'right', parts)
        if parallel:
            for transfer, forms, known in _triangle_transfers(text, named_target, assignments):
                if problem := _problem(source, 'triangle', variable, forms, known, label, transfer=transfer):
                    candidates[problem.key] = problem
        if split := _SPLIT_TRIPLET.search(text):
            record('triangle', (split['a'] + '+' + split['b'], split['c'], split['d']))
        for reading in (_TRIPLET, _TWO_KNOWN):
            for triple in reading.finditer(text):
                record('triangle', tuple(_expr(triple[key]) for key in ('a', 'b', 'c')))
        if re.search(r'삼각형|△', text):
            if inner := _REMOTE_INNER.search(text):
                for outside in _EXTERIOR_VALUE.finditer(text):
                    record('exterior', tuple(map(_expr, (inner['a'], inner['b'], outside['value']))))
            for simple in _EXT_SIMPLE.finditer(text):
                record('exterior', tuple(_expr(simple[key]) for key in ('a', 'b', 'e')))
            if '외각' not in text:
                record('triangle', _triangle_assignments(text, assignments))
        if len(candidates) > 1:
            return None, '본문과 확인란에서 읽은 각의 크기나 위치가 달라요. 원본과 다시 대조해 주세요.'
        if candidates:
            selected = next(iter(candidates.values()))
            # The equation may be established before some equivalent names were filled in.
            named = {**assignments, **dict(selected.named)} if selected.transfer else assignments
            return replace(selected, named=tuple(sorted(named.items()))), None
    except (ValueError, ArithmeticError):
        return None, '각의 표기나 크기가 서로 맞지 않아요. 원본과 다시 대조해 주세요.'
    if parallel_context:
        if '삼각형' in text or '△' in text:
            return None, '평행선에서 옮길 각과 삼각형의 어느 내각이 연결되는지 원본에서 확인해 주세요.'
        return None, '원본에서 두 각이 동위각인지 엇각인지와 표시된 각의 크기를 확인해 주세요.'
    if 'exterior' in found_rules or '외각' in text:
        return None, '어느 꼭짓점의 변이 연장되는지와 외각, 이웃하지 않는 두 내각의 크기를 확인해 주세요.'
    if '삼각형' in text or '△' in text:
        return None, '삼각형의 세 내각 중 두 각의 크기와 구하는 각의 위치를 확인해 주세요.'
    if '맞꼭지각' in text or _VERTICAL_LINES.search(text):
        return None, '원본에서 서로 마주 보는 두 맞꼭지각의 위치와 표시된 크기를 확인해 주세요.'
    if '평각' in text or '직각' in text:
        return None, '평각 또는 직각을 나눈 각의 위치와 알려진 크기를 원본에서 확인해 주세요.'
    if re.search(r'그림|도형', body):
        return None, '원본에서 구하는 각의 위치와 그 각과 관련된 각의 크기 또는 평행선 표시를 확인해 주세요.'
    return None, None


def matches_catalog_answer(problem, answer):
    try:
        answer = re.sub(r'^\(?해답\)?[:=]?', '', _compact(answer)).rstrip('\\').removesuffix('°')
        if '=' in answer:
            label, answer = answer.split('=', 1)
            if label.removeprefix('∠') not in {problem.variable, problem.target.removeprefix('∠')}:
                return False
        return re.fullmatch(r'\d+(?:\.\d+)?(?:/\d+)?', answer) is not None and Fraction(answer) == problem.answer
    except (ValueError, ZeroDivisionError):
        return False
