"""확인된 다각형의 각과 부채꼴의 호·넓이를 검증한다."""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import pi

from .formula_text import unwrap_parentheses
from .geometry_exact import RATIO, formula_key, geometry_measurements, inconsistent_dimensions, length_unit, rational_square_root
from .quadratic import _polynomial
from .step_verifier import MAX_TEXT, normalize_math_text

INTERIOR_SUM = '7206017'
INTERIOR_ANGLE = '7206019'
EXTERIOR_ANGLE = '7206020'
REGULAR_ANGLE = '7206024'
POLYGON_DIAGONALS = '7206004'
ARC_LENGTH = '7206043'
SECTOR_AREA = '7206044'
VERTEX_DIAGONALS = '7206003'
SIDES_FROM_DIAGONALS = '7206005'
SIDES_FROM_INTERIOR_SUM = '7206018'
REGULAR_EXTERIOR = '7206025'
CIRCLE_MEASURES = '7206042'
SECTOR_FROM_ARC = '7206045'

_PLANE_UNIT = (1, 2, '06')
_VERTEX_HINT = '꼭짓점 수에서 대각선을 그을 수 없는 세 꼭짓점을 빼는 관계를 이용해 보세요.'
_DIAGONALS_HINT = '꼭짓점 수에 한 꼭짓점에서 그은 대각선 수를 곱한 뒤 두 번씩 센 것을 2로 나눠 보세요.'
_INTERIOR_HINT = '한 꼭짓점에서 나뉘는 삼각형의 수와 내각의 합을 식으로 연결해 보세요.'
_EXTERIOR_HINT = '모든 외각이 같고 외각의 합은 360°라는 점을 이용해 보세요.'
_CIRCLE_HINT = '지름과 반지름의 관계를 확인하고 원의 둘레 또는 넓이 공식을 써 보세요.'
_SECTOR_ARC_HINT = '반지름과 호의 길이를 곱한 뒤 2로 나누는 식을 적어 주세요.'
PLANE_EXPANSION_TYPES = {
    VERTEX_DIAGONALS: (_PLANE_UNIT, '한 꼭짓점에서 그을 수 있는 대각선의 수', _VERTEX_HINT),
    SIDES_FROM_DIAGONALS: (_PLANE_UNIT, '대각선의 총수로 다각형 구하기', _DIAGONALS_HINT),
    SIDES_FROM_INTERIOR_SUM: (_PLANE_UNIT, '내각의 합으로 다각형 구하기', _INTERIOR_HINT),
    REGULAR_EXTERIOR: (_PLANE_UNIT, '정다각형의 한 외각의 크기', _EXTERIOR_HINT),
    CIRCLE_MEASURES: (_PLANE_UNIT, '원의 둘레와 넓이', _CIRCLE_HINT),
    SECTOR_FROM_ARC: (_PLANE_UNIT, '반지름과 호의 길이로 부채꼴 넓이 구하기', _SECTOR_ARC_HINT),
}

_ASK = r'(?:을|를)?(?:구하여라|구하세요|구하시오|구하라|구해줘|구해보세요|얼마[인가요]*)'
_LENGTH = r'(?:cm|mm|m|km|㎝|㎜|센티미터|밀리미터|미터)'
_DIMENSIONS = {'i': 0, 'a': 0, 'e': 0, 't': 0, 'r': 1, 'd': 1, 'l': 1, 'c': 1, 's': 2,
               'n': RATIO, 'j': RATIO, 'k': RATIO}
_NUMBER = r'\d{1,6}(?:\.\d{1,6})?(?:/\d{1,6})?'
_ANGLE_FORM = r'[0-9a-z()+.*/-]{1,24}'
_ANGLE_LIST = re.compile(rf'(?P<kind>[내외])각의크기(?:는|가|이|=)(?:각각)?'
                         rf'(?P<forms>{_ANGLE_FORM}°?(?:[,와과]{_ANGLE_FORM}°?){{2,29}})')
_ANGLE_ASK = re.compile(rf'(?:∠(?P<angle>[a-z])(?:의크기)?|(?P<variable>[a-z])의값|서로같은각의크기){_ASK}')
_INTERIOR_ASK = re.compile(rf'내각(?:의크기)?의합(?:계)?{_ASK}')
_REGULAR_ASK = re.compile(rf'한내각의크기{_ASK}|정다각형(?:의이름)?{_ASK}')
_SECTOR_ASK = re.compile(rf'(?P<arc>호[A-Z]{{0,3}}의길이){_ASK}|(?P<area>(?:부채꼴의)?넓이){_ASK}')
_COUNT_NAMES = ('', '일', '이', '삼', '사', '오', '육', '칠', '팔', '구')
_COUNT = r'[이삼사오육칠팔구]?십[일이삼사오육칠팔구]?|[삼사오육칠팔구]|[1-9][0-9]?'
_POLYGON = re.compile(rf'(?:정)?({_COUNT})각형')
_DIAGONAL_FROM_ONE = re.compile(r'한꼭짓점에서그을수있는대각선(?:의개수)?(?:는|가|이|=)(\d{1,2})')
_DIAGONAL_TOTAL = re.compile(r'대각선(?:의개수)?(?:는|가|이|=)(\d{1,4})')
_DIAGONAL_LABEL = r'대각선(?:의)?(?:총)?(?:개수|수)'
_DIAGONAL_ASK = rf'(?:{_DIAGONAL_LABEL}(?:는\?|{_ASK})|대각선(?:은|이)?몇개(?:인가|인가요)?\?)'
_DIAGONAL_PROMPT = re.compile(rf'(?:다음)?(?:정)?({_COUNT})각형(?:에서?그을수있는|의|에서){_DIAGONAL_ASK}')
_DIAGONAL_FROM_ONE_PROMPT = re.compile(
    rf'한꼭짓점에서그을수있는대각선의개수가(\d{{1,2}})개인(?:정)?다각형의{_DIAGONAL_ASK}'
)
_REGULAR_GIVEN_ANGLE = re.compile(rf'한내각(?:의크기)?(?:가|이|는|=)({_NUMBER})°')
_VERTEX_ASK = rf'한꼭짓점에서그을수있는{_DIAGONAL_LABEL}'
_EXTERIOR_ONE = r'한외각(?:의크기)?'
_SIDE_COUNT = r'(?:변|꼭짓점)의(?:개수|수)'
_ASK_OR_QUESTION = rf'(?:{_ASK}|(?:는|은)\?|(?:를|을)?(?:말하여라|말하시오|써라|쓰시오))'
_DIRECT_SMALL_POLYGON = re.compile(
    rf'(?:다음)?(?P<regular>정)?(?P<n>{_COUNT})각형의(?P<goal>{_VERTEX_ASK}|{_EXTERIOR_ONE}){_ASK_OR_QUESTION}'
)
_INVERSE_SMALL_POLYGON = re.compile(
    rf'(?:다음)?(?P<given>{_VERTEX_ASK}|{_DIAGONAL_LABEL}|내각의(?:크기의)?합|{_EXTERIOR_ONE})'
    rf'(?:가|이|는|은|=)(?P<number>{_NUMBER})(?P<unit>개|°)?인'
    rf'(?P<regular>정)?다각형(?:의(?P<goal>{_SIDE_COUNT}|이름))?{_ASK_OR_QUESTION}'
)
_MEASURE_LABEL = r'반지름|지름|둘레|넓이|호의길이'
_MEASURE_FACT = rf'(?:원의)?(?:{_MEASURE_LABEL})(?:의길이)?(?:가|이|는|은|=)[0-9π().+*/-]{{1,36}}(?:{_LENGTH})?(?:\^2)?'
_MEASURE_PARTS = re.compile(
    rf'(?:원의)?({_MEASURE_LABEL})(?:의길이)?(?:가|이|는|은|=)([0-9π().+*/-]{{1,36}})({_LENGTH})?(\^2)?'
)
_CIRCLE_PROMPT = re.compile(
    rf'(?:다음)?({_MEASURE_FACT})인원의(둘레(?:의길이)?|넓이){_ASK_OR_QUESTION}'
)
_SECTOR_ARC_PROMPT = re.compile(
    rf'(?:다음)?({_MEASURE_FACT})(?:이고,?|이며,?|,)({_MEASURE_FACT})인부채꼴의넓이{_ASK_OR_QUESTION}'
)
_UNCERTAIN = re.compile(r'추정|불확실|모호|모르겠|안보|인지|것같|같아요|수도있|아닐|아니라')
_UNRELATED = re.compile(r'피타고라스|삼각비|원주각|현의성질|원뿔|원기둥|구의겉넓이|오목|별모양')
_RULES = {
    'interior': re.compile(r'내각의(?:크기의)?합|삼각형으로나누'),
    'exterior': re.compile(r'외각의(?:크기의)?합'),
    'regular': re.compile(r'정다각형|정(?:오|육|칠|팔|구|십[일이삼사오육칠팔구]?|\d+)각형|모든내각의크기가같'),
    'sector': re.compile(r'부채꼴|중심각|원둘레|원의둘레|원의넓이|반지름'),
    'diagonal': re.compile(r'대각선'),
}
_LABELS = {
    '내각(?:의크기)?의합': 'i', '외각(?:의크기)?의합': 'e',
    '반지름(?:의길이)?': 'r', '지름(?:의길이)?': 'd', '중심각(?:의크기)?': 't',
    '호[A-Z]{0,3}의길이': 'l', '원의둘레(?:의길이)?|둘레(?:의길이)?': 'c',
    '부채꼴의넓이|원의넓이|넓이': 's',
    _SIDE_COUNT: 'n', '한내각(?:의크기)?': 'a', _EXTERIOR_ONE: 'e',
    _VERTEX_ASK: 'j',
    _DIAGONAL_LABEL: 'k',
}


def _compact(text):
    text = re.sub(r'\\(?:mathrm|text)\s*\{~?\s*((?:c|m|k)?m)\s*\}', r' \1 ', text)
    text = re.sub(r'\\(?:widehat|overline)\s*\{([A-Z]{2,3})\}', r'\1', text)
    text = re.sub(r'\\angle(?![A-Za-z])', '∠', text)
    text = re.sub(r'\^\s*\{\s*\\(?:circ|degree)\s*\}|\^?\\(?:circ|degree)', '°', text)
    text = re.sub(r'\\pi(?![A-Za-z])|(?<![A-Za-z])pi(?![A-Za-z])', 'π', text)
    text = re.sub(r'\\(?:times|cdot)(?![A-Za-z])', '*', text)
    text = re.sub(r'\\div(?![A-Za-z])', '/', text)
    text = normalize_math_text(text.replace('²', '^2').translate(str.maketrans('，：。；·', ',:.;*')))
    text = re.sub(r'\^\{2\}', '^2', text)
    text = re.sub(r'(?<=\d)\s+(?=\d)', '?', text)
    text = re.sub(r'(?<=\d)\s*도(?=[,.;가-힣]|$)', '°', text)
    return ''.join(text.split())


def _one(facts):
    values = set(facts)
    if len(values) > 1:
        raise ValueError('Conflicting conditions')
    return next(iter(values), None)


def _count(name):
    if name.isdecimal():
        return int(name)
    if '십' in name:
        tens, _, units = name.partition('십')
        return 10 * (_COUNT_NAMES.index(tens) if tens else 1) + _COUNT_NAMES.index(units)
    return _COUNT_NAMES.index(name)


def _terms(text):
    """합의 항만 순서를 무시하고, 수와 연산 기호는 그대로 비교한다."""
    text = unwrap_parentheses(text)
    start, depth, parts = 0, 0, []
    for index, character in enumerate(text):
        if not depth and character == '+' and index and text[index - 1] not in '*/+-':
            parts.append(unwrap_parentheses(text[start:index]))
            start = index + 1
        depth += (character == '(') - (character == ')')
    parts.append(unwrap_parentheses(text[start:]))
    return tuple(sorted(parts))


def _shape(text):
    text = re.sub(r'(?<![\d.])\((\d+(?:\.\d+)?|[a-z])\)(?=\^)', r'\1', text)
    return _terms(re.sub(r'(?<=[0-9a-zπ)])\*(?=[a-zπ(])', '', text))


def _value(text, values):
    text = re.sub(r'[a-z]', lambda m: f'({values[m[0]]})' if m[0] in values else m[0], text)
    # π를 남긴 채 양변을 계산해 정확한 분수 계수를 비교한다.
    text = text.replace('π', 'p')
    try:
        constant, coefficient, squared = _polynomial(text, 'p').coefficients
    except ValueError:
        quot = re.fullmatch(r'(\([^()]+\)|[0-9p.*]+)/(\([^()]+\))', unwrap_parentheses(text))
        if not quot:
            raise
        left, right = (_polynomial(part, 'p').coefficients for part in quot.groups())
        if left[0] or left[2] or right[0] or not right[1] or right[2]:
            raise ValueError('Expected a quotient with cancellable pi')
        return left[1] / right[1], Fraction()
    if squared:
        raise ValueError('Only the first power of pi is supported')
    return constant, coefficient


def _pi(coefficient):
    if coefficient == 1:
        return 'π'
    return f'{coefficient.numerator}π' if coefficient.denominator == 1 else f'({coefficient})π'


def _display(value):
    constant, coefficient = value
    return _pi(coefficient) if coefficient else str(constant)


def _equations(proofs):
    equations = {}
    for name, pairs in proofs:
        equations.setdefault(name, set()).update(frozenset((_shape(left), _shape(right))) for left, right in pairs)
    return equations


@dataclass(frozen=True)
class PlaneProblem:
    type_code: str
    signature: tuple
    goal: str
    facts: tuple
    proofs: tuple
    required: frozenset
    rules: frozenset
    instruction: str
    unit: str = ''
    polygon_name: bool = False
    regular_name: bool = True

    unreadable_step = '주어진 수와 도형의 성질을 연결한 등식을 한 줄씩 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.signature

    @property
    def answer(self):
        return _value(dict(self.facts)[self.goal], {})

    def is_work(self, text):
        return bool(re.search(rf'\d|[=＝π]|{_COUNT}각형', text))

    def _work_and_rules(self, text):
        text = re.sub(r'^(?:정답|답)(?:(?:은|이|는|가|:)[:=]?|=)?', '', text)
        text = text.rstrip('.。')
        text = re.sub(r'∠([a-z])(?:의크기)?', r'\1', text)
        for label, variable in _LABELS.items():
            text = re.sub(rf'(?:{label})(?:=|은|는|가|이)(?=[-+\dπa-z(])', variable + '=', text)
        text = re.sub(rf'^([{self.goal}nrls])(?:은|는|가|이)(?=[-+\dπ(])', r'\1=', text)
        head = re.match(r'^([가-힣\d]+?(?:이므로|이어서|하므로|라서|에따라|정리하면|따라서))[,：:]?', text)
        tail = re.search(r'\(([가-힣\d]+)\)$', text)
        claims = tuple(match[1] for match in (head, tail) if match and match[1] not in {'따라서', '정리하면'})
        if head:
            text = text[head.end():]
        if tail:
            text = text[:-(len(tail[0]))]
        changed = any(_UNRELATED.search(claim) or _UNCERTAIN.search(claim) or
                      re.search(r'\d|않|아닌|아니', claim) or
                      not (rules := {key for key, pattern in _RULES.items() if pattern.search(claim)}) or
                      rules - self.rules for claim in claims)
        return text, changed

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        math, changed = self._work_and_rules(_compact(text))
        if changed:
            return False, False, 'geometry_plane_rule_changed', '이 문제에서 주어진 각이나 길이와 사용한 성질을 다시 대조해 보세요.'
        if self.polygon_name and (named := re.fullmatch(rf'(정)?({_COUNT})각형(?:이다|이에요|입니다)?', math)):
            if _count(named[2]) != self.answer[0] or bool(named[1]) != self.regular_name:
                return False, False, 'geometry_plane_wrong_answer', self.instruction
            return self._complete(resolved, require_reasoning)
        math, unit_evidence = geometry_measurements(math, self.unit, resolved)
        for label, variable in _LABELS.items():
            math = re.sub(rf'(?:{label})(?=[=+*/)-]|$)', variable, math)
        math = math.translate(str.maketrans('θℓSLC', 'tlslc'))
        written = math.split('=')
        math = math.replace('°', '')
        units = re.findall(rf'({_LENGTH})(?:\^[23])?(?==|$)', math)
        math = re.sub(rf'{_LENGTH}(?:\^[23])?(?=[=+*/(),.-]|$)', '', math)
        parts = tuple(unwrap_parentheses(part.removesuffix('개')) for part in math.split('='))
        if not all(parts) or len(parts) > 7:
            raise ValueError('Unsupported equality chain')
        facts = dict(self.facts)
        evaluated = tuple(_value(part, facts) for part in parts)
        if len(set(evaluated)) > 1 or len(parts) == 1 and evaluated[0] != self.answer:
            return False, False, 'geometry_plane_calculation_changed', '주어진 수를 식에 넣고 양변의 계산을 대조해 보세요.'
        proofs = _equations(self.proofs)
        evidence = {name for left, right in zip(parts, parts[1:]) for name, pairs in proofs.items()
                    if frozenset((_shape(left), _shape(right))) in pairs}
        # A student can put the calculation and its value on separate lines.
        # Accept only a known formula for this goal, never a bare result.
        if len(parts) == 1 and re.search(r'[+*/^-]', parts[0]):
            evidence.update(name for name, pairs in self.proofs
                            if any(left == self.goal and _shape(right) == _shape(parts[0]) for left, right in pairs))
        identity = all(formula_key(part, identities=True) == ('name', self.goal) for part in parts)
        final = (evaluated[0] == self.answer and not self.polygon_name and
                 not identity and (self.goal in parts or len(parts) == 1
                                   or not any(re.search(r'[a-zθ]', part) for part in parts)))
        dimensions = dict(_DIMENSIONS)
        if self.unit == '°':
            dimensions[self.goal] = 0
        # An exact partly substituted expression, e.g. r*16/2 with a known
        # arc of 16, can omit one length unit. Do not exempt its neighbours.
        forms = {_shape(right) for _, pairs in self.proofs for _, right in pairs}
        implicit = {part for part in parts if part not in dimensions and _shape(part) in forms}
        if inconsistent_dimensions(written, dimensions, expected=dimensions.get(self.goal) if final else None,
                                   implicit=implicit, values=facts):
            return False, False, 'geometry_plane_unit_changed', '개수, 각도, 길이, 넓이에 맞는 단위를 확인해 보세요.'
        if final and units and self.unit:
            expected_length = self.unit.removesuffix('²')
            if any(length_unit(length) != length_unit(expected_length) for length in units):
                return False, False, 'geometry_plane_unit_changed', '길이와 넓이에서 사용하는 단위를 다시 확인해 보세요.'
        resolved.update(evidence, unit_evidence)
        if final:
            return self._complete(resolved, require_reasoning)
        return True, False, 'geometry_plane_equivalent_step', '이 등식을 확인했어요. 이어서 구하는 값을 적어 주세요.'

    def _complete(self, resolved, require_reasoning):
        if require_reasoning and not self.required <= resolved:
            return True, False, 'geometry_plane_reasoning_required', '답의 값을 확인했어요. ' + self.instruction
        return True, True, 'geometry_plane_answer', '문제의 조건과 계산으로 답을 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            name = '정' if self.regular_name else ''
            value = f'{name}{self.answer[0]}각형' if self.polygon_name else _display(self.answer) + self.unit
            return f'{self.instruction} 계산하면 {value}예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        wrong = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (wrong or rows[-1])['reason'] if rows else self.instruction


def _proof(name, results, expressions):
    return name, tuple((result, expression) for result in results for expression in expressions)


def _formula_problem(code, signature, goal, facts, proofs, rules, unit='', *, named=False, regular=False):
    return PlaneProblem(code, signature, goal, tuple(facts.items()), tuple(proofs),
                        frozenset(name for name, _ in proofs), frozenset(rules),
                        PLANE_EXPANSION_TYPES[code][2], unit, named, regular)


def _small_polygon(text):
    if direct := _DIRECT_SMALL_POLYGON.fullmatch(text):
        n = _count(direct['n'])
        vertex = direct['goal'].startswith('한꼭짓점')
        if n < 3 or not (direct['regular'] or vertex):
            return None
        goal = 'j' if vertex else 'e'
        code = VERTEX_DIAGONALS if vertex else REGULAR_EXTERIOR
        result = str(n - 3 if vertex else Fraction(360, n))
        expressions = ('n-3', f'{n}-3') if vertex else ('360/n', f'360/{n}')
        proof = _proof('answer', (goal, result), expressions)
        return _formula_problem(code, (n, goal), goal, {'n': str(n), goal: result}, (proof,),
                                ('diagonal',) if vertex else ('regular', 'exterior'), '' if vertex else '°')

    inverse = _INVERSE_SMALL_POLYGON.fullmatch(text)
    if not inverse:
        return None
    given, value = inverse['given'], Fraction(inverse['number'])
    named = inverse['goal'] in (None, '이름')
    regular = bool(inverse['regular'])
    if given.startswith('한외각'):
        if not regular or inverse['unit'] != '°' or value <= 0:
            return None
        code, n, symbol = REGULAR_EXTERIOR, 360 / value, 'e'
        proofs = (_proof('sides', ('n', str(n)), ('360/e', f'360/{value}')),)
        rules = ('regular', 'exterior')
    elif given.startswith('내각'):
        if inverse['unit'] != '°':
            return None
        code, n, symbol = SIDES_FROM_INTERIOR_SUM, value / 180 + 2, 'i'
        proofs = (
            _proof('sides', ('i', str(value)), ('(n-2)*180', '180*(n-2)', f'({n}-2)*180', f'180*({n}-2)')),
            _proof('sides', ('n', str(n)), ('i/180+2', f'{value}/180+2')),
        )
        rules = ('interior',)
    elif inverse['unit'] == '°' or value.denominator != 1:
        return None
    elif given.startswith('한꼭짓점'):
        code, n, symbol = VERTEX_DIAGONALS, value + 3, 'j'
        proofs = (
            _proof('sides', ('n', str(n)), ('j+3', f'{value}+3', f'3+{value}')),
            _proof('sides', ('j', str(value)), ('n-3', f'{n}-3')),
        )
        rules = ('diagonal',)
    else:
        code, symbol = SIDES_FROM_DIAGONALS, 'k'
        n = next((candidate for candidate in range(3, 100) if candidate * (candidate - 3) == 2 * value), 0)
        proofs = (
            _proof('sides', ('k', str(value)), ('n(n-3)/2', 'n*(n-3)/2', f'{n}*({n}-3)/2', f'{n}*{n-3}/2')),
            _proof('sides', (str(2 * value),), ('n(n-3)', 'n*(n-3)', f'{n}*({n}-3)')),
        )
        rules = ('diagonal',)
    if n != int(n) or not 3 <= n <= 99:
        return None
    facts = {'n': str(n), symbol: str(value)}
    return _formula_problem(code, (int(n), 'n', regular, named), 'n', facts, proofs, rules,
                            named=named, regular=regular)


def _measurement(text):
    match = _MEASURE_PARTS.fullmatch(text)
    if match is None:
        raise ValueError('Expected a measured length or area')
    label, form, unit, power = match.groups()
    name = {'반지름': 'r', '지름': 'd', '둘레': 'c', '넓이': 's', '호의길이': 'l'}[label]
    constant, coefficient = _value(form, {})
    if ((name != 's' and power) or (name == 's' and unit and not power)
            or min(constant, coefficient) < 0 or bool(constant) == bool(coefficient)):
        raise ValueError('Expected a positive length or area with consistent units')
    return name, (constant, coefficient), length_unit(unit) if unit else ''


def _radius_proof(diameter):
    return _proof('radius', ('r', str(diameter / 2)), ('d/2', f'{diameter}/2'))


def _circle(text):
    if not (prompt := _CIRCLE_PROMPT.fullmatch(text)):
        return None
    name, (constant, coefficient), unit = _measurement(prompt[1])
    goal = 's' if prompt[2] == '넓이' else 'c'
    if name == goal or name == 'l' or (name in {'r', 'd'}) != bool(constant):
        return None
    proofs = []
    if name == 'r':
        radius = constant
    elif name == 'd':
        radius = constant / 2
        if goal == 's':
            proofs.append(_radius_proof(constant))
    elif name == 'c':
        radius = coefficient / 2
        proofs.append(_proof('radius', ('r', str(radius)), ('c/(2π)', f'{_pi(coefficient)}/(2π)')))
    else:
        radius = rational_square_root(coefficient)
        if radius is None:
            return None
        proofs.extend((
            _proof('radius', ('s', _pi(coefficient)), ('π*r^2', f'π*({radius})^2', f'π*{radius}^2')),
            _proof('radius', (str(coefficient),), ('r^2',)),
        ))
    diameter = 2 * radius
    facts = {'r': str(radius), 'd': str(diameter), 'c': _pi(diameter), 's': _pi(radius**2)}
    forms = [form for r in ('r', str(radius)) for form in (
        (f'π*({r})^2', f'π*{r}^2', f'{r}^2*π', f'π*{r}*{r}') if goal == 's'
        else (f'2π*{r}', f'2*π*{r}', f'2*{r}*π')
    )]
    if goal == 'c':
        forms += ['π*d', 'd*π', f'π*{diameter}', f'{diameter}*π']
    proofs.append(_proof('answer', (goal, facts[goal]), forms))
    return _formula_problem(CIRCLE_MEASURES, (name, radius, goal), goal, facts, proofs, ('sector',),
                            unit + ('²' if goal == 's' and unit else ''))


def _sector_from_arc(text):
    if not (prompt := _SECTOR_ARC_PROMPT.fullmatch(text)):
        return None
    first, second = map(_measurement, prompt.groups())
    measures = {row[0]: row[1:] for row in (first, second)}
    radius_name = 'd' if 'd' in measures else 'r'
    if measures.keys() != {'l', radius_name}:
        return None
    (radius_value, radius_pi), radius_unit = measures[radius_name]
    (arc_value, arc_pi), arc_unit = measures['l']
    radius = radius_value / 2 if radius_name == 'd' else radius_value
    if (radius_pi or radius <= 0 or (radius_unit and arc_unit and radius_unit != arc_unit)
            or (arc_pi > 2 * radius if arc_pi else arc_value / (2 * radius) > pi)):
        return None
    arc = _display((arc_value, arc_pi))
    area = _display((radius * arc_value / 2, radius * arc_pi / 2))
    facts = {'r': str(radius), 'd': str(2 * radius), 'l': arc, 's': area}
    forms = [form for r in ('r', str(radius)) for length in ('l', arc)
             for form in (f'{r}*{length}/2', f'{length}*{r}/2', f'({r}*{length})/2', f'1/2*{r}*{length}')]
    proofs = [_proof('answer', ('s', area), forms)]
    if radius_name == 'd':
        proofs.append(_radius_proof(radius_value))
    unit = radius_unit or arc_unit
    return _formula_problem(SECTOR_FROM_ARC, (radius, arc), 's', facts, proofs, ('sector',),
                            unit + ('²' if unit else ''))


def _polygon_angles(n, forms, exterior, variable):
    total = 360 if exterior else 180 * (n - 2)
    angles = tuple(_polynomial(form, variable).coefficients for form in forms)
    constant, coefficient, squared = map(sum, zip(*angles))
    if squared or not coefficient:
        return None
    answer = Fraction(total - constant, coefficient)
    if any(square or not 0 < fixed + multiple * answer < 180 for fixed, multiple, square in angles):
        return None
    given = '+'.join(forms)
    sums = (str(total),) if exterior else (str(total), f'({n}-2)*180', f'180*({n}-2)')
    proof = list(_proof('setup', sums, (given,))[1])
    unknown = [form for form, (_, multiple, _) in zip(forms, angles) if multiple]
    known = [form for form, (_, multiple, _) in zip(forms, angles) if not multiple]
    if unknown == [variable]:
        for amount in sums:
            proof.extend(((variable, amount + '-' + '-'.join(known)), (variable, f'{amount}-({"+".join(known)})')))
    kind = 'exterior' if exterior else 'interior'
    instruction = ('각 꼭짓점에서 고른 외각을 한 개씩 더한 식을 적어 주세요.' if exterior else
                   '모든 내각을 더한 식을 꼭짓점 수에서 구한 내각의 합과 같게 놓으세요.')
    return PlaneProblem(EXTERIOR_ANGLE if exterior else INTERIOR_ANGLE, (n, tuple(sorted(angles))), variable,
                        (('i', str(180 * (n - 2))), ('e', '360'), (variable, str(answer))),
                        (('setup', tuple(proof)),), frozenset({'setup'}),
                        frozenset({kind}), instruction, '°')


def _polygon_total(n, from_one=None, diagonals=None, interior=None, goal='i', regular=False, name=False):
    total = 180 * (n - 2)
    angle = Fraction(total, n)
    outside = Fraction(360, n)
    results = {'n': str(n), 'i': str(total), 'a': str(angle), 'e': str(outside)}
    total_forms = (f'({n}-2)*180', f'180*({n}-2)', f'{n}*180-360')
    formula = {'i': (*total_forms, '(n-2)*180', '180*(n-2)', 'n*180-360'),
               'a': (f'({total})/{n}', f'{total}/{n}', f'180-360/{n}', *(f'({form})/{n}' for form in total_forms),
                     f'({n}-2)*180/{n}', f'180*({n}-2)/{n}',
                     '(n-2)*180/n', 'i/n', '180-360/n'),
               'n': (f'360/(180-{interior})', f'360/{outside}', '360/e')}
    proofs = [_proof('answer', (goal, results[goal]), formula[goal])]
    required = {'answer'}
    rules = {'interior'} | ({'exterior', 'regular'} if regular else set())
    if from_one is not None or diagonals is not None:
        if from_one is not None:
            proofs.append(_proof('sides', (str(from_one),), ('n-3',)))
            proofs.append(_proof('sides', ('n', str(n)), (f'{from_one}+3', f'3+{from_one}')))
        if diagonals is not None:
            proofs.append(_proof('sides', (str(diagonals),), ('n(n-3)/2', '(n-3)n/2', 'n((n-3)/2)')))
            proofs.append(_proof('sides', (str(2 * diagonals),), ('n(n-3)', '(n-3)n')))
        required.add('sides')
        rules.add('diagonal')
    if interior is not None:
        proofs.append(_proof('sides', ('n', str(n)), formula['n']))
        proofs.append(_proof('sides', ('360',), (f'{outside}n', f'n{outside}')))
        if goal != 'n':
            required.add('sides')
    instruction = ('한 내각과 한 외각의 합으로 외각을 구하고, 360°를 외각으로 나누세요.' if goal == 'n' else
                   '꼭짓점 수로 내각의 합을 구한 뒤 모든 내각이 같다는 점을 식에 쓰세요.' if goal == 'a' else
                   '꼭짓점 수를 확인한 뒤, 한 꼭짓점에서 나눌 수 있는 삼각형 수로 내각의 합을 적으세요.')
    return PlaneProblem(REGULAR_ANGLE if regular else INTERIOR_SUM, (n, from_one, diagonals, interior, goal),
                        goal, tuple(results.items()), tuple(proofs), frozenset(required), frozenset(rules),
                        instruction, '' if name else '°', name)


def _polygon(body, text):
    n = _one(_count(match[1]) for match in _POLYGON.finditer(text))
    if n is not None and not 3 <= n <= 99:
        return None
    if ask := _ANGLE_ASK.search(body):
        group = _one((match['kind'], tuple(re.split(r'[,와과]', match['forms'].replace('°', ''))))
                     for match in _ANGLE_LIST.finditer(text))
        if group:
            kind, forms = group
            n = n or len(forms)
            if n == len(forms) and (kind == '외' or n >= 4):
                return _polygon_angles(n, forms, kind == '외', ask['angle'] or ask['variable'] or 'x')
        return None
    total = _INTERIOR_ASK.search(body)
    regular = bool(re.search(rf'정(?:다|{_COUNT})각형', text))
    regular_ask = _REGULAR_ASK.search(body)
    if not total and not (regular and regular_ask):
        return None
    from_one = _one(int(match[1]) for match in _DIAGONAL_FROM_ONE.finditer(text))
    diagonals = None if from_one is not None else _one(int(match[1]) for match in _DIAGONAL_TOTAL.finditer(text))
    interior = _one(Fraction(match[1]) for match in _REGULAR_GIVEN_ANGLE.finditer(text)) if regular else None
    candidates = {n} if n is not None else set()
    if from_one is not None:
        candidates.add(from_one + 3)
    if diagonals is not None:
        candidates.add(next((count for count in range(3, 100) if count * (count - 3) == 2 * diagonals), 0))
    if interior is not None:
        calculated = 360 / (180 - interior) if 0 < interior < 180 else Fraction()
        candidates.add(int(calculated) if calculated.denominator == 1 else 0)
    if len(candidates) != 1 or not 3 <= next(iter(candidates)) <= 99:
        return None
    n, = candidates
    name = regular and regular_ask is not None and regular_ask[0].startswith('정다각형')
    return _polygon_total(n, from_one, diagonals, interior, 'i' if total else 'n' if name else 'a', regular, name)


def _diagonal_problem(body):
    prompt = body.removesuffix(r'\square').rstrip('.。')
    from_one = None
    if direct := _DIAGONAL_PROMPT.fullmatch(prompt):
        n = _count(direct[1])
    elif derived := _DIAGONAL_FROM_ONE_PROMPT.fullmatch(prompt):
        from_one = int(derived[1])
        n = from_one + 3
    else:
        return None
    if not 3 <= n <= 99:
        return None
    per_vertex = n - 3
    total = n * per_vertex // 2
    answer = _proof('answer', ('k', str(total)), (
        'n(n-3)/2', '(n-3)n/2', 'n*(n-3)/2', '(n-3)*n/2',
        f'{n}({n}-3)/2', f'({n}-3){n}/2', f'{n}*({n}-3)/2', f'({n}-3)*{n}/2',
        f'{n}*{per_vertex}/2', f'{per_vertex}*{n}/2',
    ))
    proofs = [answer]
    if from_one is not None:
        proofs.extend((
            _proof('sides', ('n', str(n)), (f'{from_one}+3', f'3+{from_one}')),
            _proof('sides', (str(from_one),), ('n-3',)),
        ))
    return PlaneProblem(POLYGON_DIAGONALS, (n,), 'k', (('n', str(n)), ('k', str(total))),
                        tuple(proofs), frozenset(name for name, _ in proofs), frozenset({'diagonal'}),
                        '꼭짓점마다 나오는 대각선 수에 꼭짓점 수를 곱하고, 두 번씩 센 것을 2로 나누세요.')


def _sector_fact(text, label, *, pi=False):
    if pi:
        return _one(_value(match[1], {})[1] for match in re.finditer(
            rf'(?:{label})(?:가|이|는|=)([0-9π().+*/-]{{1,36}}){_LENGTH}(?:\^2)?', text)
                    if _value(match[1], {})[0] == 0)
    return _one(Fraction(match[1]) for match in re.finditer(
        rf'(?:{label})(?:가|이|는|=)({_NUMBER})(?:°|{_LENGTH})', text))


def _sector(body, text):
    ask = _SECTOR_ASK.search(body)
    if not ask or ('부채꼴' not in text and not re.search(r'내접|호[A-Z]{2}', text)):
        return None
    area_requested = bool(ask['area'])
    r = _sector_fact(text, '반지름(?:의길이)?')
    d = _sector_fact(text, '(?<!반)지름(?:의길이)?')
    t = _sector_fact(text, '중심각(?:의크기)?')
    length = _sector_fact(text, '호[A-Z]{0,3}의길이', pi=True)
    area = _sector_fact(text, '넓이', pi=True)
    unit = _one(length_unit(match[1]) for match in re.finditer(
        rf'(?<=[0-9π)])({_LENGTH})(?:\^2)?', text)) or ''
    proofs = []
    required = {'answer'}
    signature = (r, d, t, length, area, unit)
    if d is not None:
        if r is not None and 2 * r != d:
            return None
        r = d / 2
        proofs.append(_proof('radius', ('r', str(r)), (f'{d}/2', 'd/2')))
        required.add('radius')
    if complement := re.search(rf'중심각의크기가({_NUMBER})°인부채꼴을뺀나머지(?:큰)?부채꼴', text):
        omitted = Fraction(complement[1])
        if t != omitted:
            return None
        t = 360 - omitted
        signature += ('major',)
        proofs.append(_proof('center', ('t', str(t)), (f'360-{omitted}',)))
        required.add('center')
    if circle := re.search(rf'원([A-Z])에서([A-Z]{{2}})는지름이고∠([A-Z]{{3}})=({_NUMBER})°', text):
        # 두 반지름으로 이루는 삼각형과 지름 위의 이웃한 중심각을 차례로 확인한다.
        center, diameter, angle, given = circle[1], circle[2], circle[3], Fraction(circle[4])
        named = re.search(r'부채꼴([A-Z]{3})호|부채꼴([A-Z]{3})의호', text)
        sector = next((group for group in named.groups() if group), '') if named else ''
        if (t is not None or center != angle[2] or len(set(diameter + angle[0] + center)) != 4
                or angle[1] not in diameter):
            return None
        other, = set(diameter) - {angle[1]}
        if sector not in {angle[0] + angle[2] + other, other + angle[2] + angle[0]}:
            return None
        t = 2 * given
        signature += ('diameter', given)
        proofs.append(_proof('center', ('t', str(t)), (f'2*{given}', f'{given}*2', f'{given}+{given}',
                                                      f'360/2-(180-{given}-{given})', f'180-(180-2*{given})')))
        required.add('center')
    if hexagon := re.search(rf'한변의길이가({_NUMBER}){_LENGTH}인정육각형이원에내접', text):
        arc = re.search(r'작은호([A-Z]{2})가정육각형의연이은두변에대응', text)
        if not arc or not ask['arc'] or arc[1] not in ask['arc'] or r is not None or t is not None:
            return None
        r, t = Fraction(hexagon[1]), Fraction(120)
        signature += ('hexagon', r, t)
        proofs.append(_proof('center', ('t', str(t)), ('360/6*2', '2*(360/6)', '60+60', '60*2', '2*60')))
        required.add('center')
    if t is None or not 0 < t <= 360:
        return None
    if r is None and length is not None:
        r = length * 360 / (2 * t)
        proofs.append(_proof('radius', (_pi(length), 'l'), (f'2*π*r*{t}/360', f'2πr*{t}/360', f'2πr*({t}/360)')))
        proofs.append(_proof('radius', ('r', str(r)), (f'{_pi(length)}/(2π*{t}/360)', f'{length}*360/(2*{t})')))
        required.add('radius')
    if r is None and area is not None and area > 0:
        r = rational_square_root(area * 360 / t)
        proofs.append(_proof('radius', (_pi(area), 's'), (f'π*r^2*{t}/360', f'πr^2*({t}/360)')))
        proofs.append(_proof('radius', ('r^2',), (f'{_pi(area)}/(π*{t}/360)', f'{area}*360/{t}')))
        required.add('radius')
    if r is None or r <= 0:
        return None
    proportional_length, proportional_area = 2 * r * t / 360, r * r * t / 360
    if length is not None and proportional_length != length or area is not None and proportional_area != area:
        return None
    facts = {'r': str(r), 'd': str(2 * r), 't': str(t), 'l': _pi(proportional_length), 's': _pi(proportional_area)}
    angle_factors = tuple(dict.fromkeys((str(t), 't')))
    radii = tuple(dict.fromkeys((str(r), 'r')))
    proportion = [f'{angle}/360' for angle in angle_factors] + [str(t / 360)]
    formulas = []
    for radius in radii:
        base = (f'π*{radius}^2', f'{radius}^2*π', f'π*{radius}*{radius}', _pi(r * r)) if area_requested else (
            f'2*π*{radius}', f'2*{radius}*π', f'{radius}*2*π', f'{_pi(2 * r)}')
        for factor in proportion:
            formulas.extend(f'{term}*({factor})' for term in base)
            formulas.extend(f'{term}*{factor}' for term in base)
            formulas.extend(f'({factor})*{term}' for term in base)
        if length is not None and area_requested:
            formulas.extend((f'{radius}*{_pi(length)}/2', f'{_pi(length)}*{radius}/2', f'{radius}*l/2', f'l*{radius}/2'))
    goal = 's' if area_requested else 'l'
    proofs.append(_proof('answer', (goal, facts[goal]), formulas))
    instruction = ('중심각이 한 바퀴에서 차지하는 비율을 원의 넓이에 곱한 식을 적어 주세요.' if area_requested else
                   '중심각이 한 바퀴에서 차지하는 비율을 원의 둘레에 곱한 식을 적어 주세요.')
    return PlaneProblem(SECTOR_AREA if area_requested else ARC_LENGTH, signature, goal, tuple(facts.items()),
                        tuple(proofs), frozenset(required), frozenset({'sector'}), instruction,
                        unit + ('²' if area_requested and unit else ''))


def prepare_plane(target, notes=''):
    """문제와 원본에서 확인한 조건으로 답이 정해지는 경우에만 검증한다."""
    if not isinstance(target, str) or not isinstance(notes, str) or len(target) + len(notes) > 2400:
        return None, None
    try:
        body = _compact(target)
        text = body + ';' + _compact(notes)
        if not notes and not _UNCERTAIN.search(body):
            prompt = body.removesuffix(r'\square').rstrip('.。')
            if extension := _small_polygon(prompt) or _circle(prompt) or _sector_from_arc(prompt):
                return extension, None
    except (ValueError, ArithmeticError):
        return None, None
    if diagonal := _diagonal_problem(body):
        return diagonal, None
    sector = _SECTOR_ASK.search(body) and re.search(r'부채꼴|호[A-Z]{2}', text)
    polygon = re.search(rf'다각형|{_COUNT}각형|[내외]각의크기는', text) and (
        _ANGLE_ASK.search(body) or _INTERIOR_ASK.search(body) or _REGULAR_ASK.search(body))
    if _UNRELATED.search(text) or not (sector or polygon):
        return None, None
    question = ('반지름이나 지름, 중심각, 구하는 호나 색칠 영역을 원본에서 확인해 주세요.' if sector else
                '다각형의 꼭짓점 수와 안쪽 각 또는 바깥쪽 각의 표시를 원본에서 확인해 주세요.')
    try:
        problem = None if _UNCERTAIN.search(text) else _sector(body, text) if sector else _polygon(body, text)
    except (ValueError, ArithmeticError):
        problem = None
    return (problem, None) if problem else (None, question)


def matches_catalog_answer(problem, answer):
    # 라벨에 정답과 풀이가 함께 있는 경우 첫 번째 정답만 대조한다.
    if not isinstance(answer, str):
        return False
    answer = re.sub(r'^(?:\s*\(해답\)|\s*\(정답\))\s*', '', answer.strip())
    if first := re.match(r'^\$([^$]+)\$', answer):
        answer = first[1]
    try:
        return problem.check_step(answer.strip().rstrip(' \\'), set())[1]
    except (ValueError, ArithmeticError):
        return False
