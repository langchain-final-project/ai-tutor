"""Check named solid properties and exact measurements from confirmed conditions."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .geometry_exact import (
    compact, formula_key, geometry_measurements, inconsistent_dimensions, length_unit, rational_square_root,
    spelling, value, written_unit,
)
from .step_verifier import MAX_TEXT


POLYHEDRON = '7207007'
PLATONIC = '7207011'
PRISM_AREA = '7207028'
CYLINDER_AREA = '7207030'
PRISM_VOLUME = '7207034'
CYLINDER_VOLUME = '7207038'
PYRAMID_AREA = '7207045'
CONE_AREA = '7207047'
PYRAMID_VOLUME = '7207050'
CONE_VOLUME = '7207053'
SPHERE_MEASURES = '7207068'
CUT_PRISM = '7207040'
_UNIT = (1, 2, '07')
SOLID_TYPES = {
    CUT_PRISM: (_UNIT, '일부분을 잘라 낸 기둥의 겉넓이와 부피', '잘라서 생긴 새 면까지 포함해 밑면, 곡면과 자른 면의 넓이를 더해요.'),
    POLYHEDRON: (_UNIT, '조건을 만족시키는 다면체', '밑면 수와 옆면의 모양으로 각기둥·각뿔·각뿔대를 구분하고, 밑면의 변 수를 찾아요.'),
    PLATONIC: (_UNIT, '정다면체의 면과 꼭짓점', '한 면의 모양과 한 꼭짓점에 모이는 면의 수를 함께 확인해요.'),
    PRISM_AREA: (_UNIT, '각기둥의 겉넓이', '두 밑면의 넓이와 밑면 둘레에 높이를 곱한 옆넓이를 더해요.'),
    CYLINDER_AREA: (_UNIT, '원기둥의 겉넓이', '밑면인 원 두 개와 옆면인 직사각형의 넓이를 따로 구해 보세요.'),
    PRISM_VOLUME: (_UNIT, '각기둥의 부피', '밑면의 모양에서 넓이를 계산하고 기둥의 높이를 곱해 보세요.'),
    CYLINDER_VOLUME: (_UNIT, '원기둥의 부피', '지름과 반지름을 구분하고, 원의 넓이에 원기둥의 높이를 곱해요.'),
    PYRAMID_AREA: (_UNIT, '각뿔의 겉넓이', '밑면 하나의 넓이와 옆면 삼각형들의 넓이를 더해요. 옆면 삼각형의 높이를 확인해 보세요.'),
    CONE_AREA: (_UNIT, '원뿔의 겉넓이', '밑면의 원과 옆면의 부채꼴 넓이를 따로 구해 더해요.'),
    PYRAMID_VOLUME: (_UNIT, '각뿔의 부피', '밑넓이에 밑면과 수직인 높이를 곱한 뒤 3으로 나누어요.'),
    CONE_VOLUME: (_UNIT, '원뿔의 부피', '밑넓이와 밑면에 수직인 높이를 곱한 뒤 3으로 나누어요.'),
    SPHERE_MEASURES: (_UNIT, '구의 겉넓이와 부피', '반지름을 확인하고, 반구의 겉넓이에는 밑면의 원도 포함해요.'),
}

_KOREAN_SIDES = ('삼', '사', '오', '육', '칠', '팔', '구', '십', '십일', '십이', '십삼', '십사', '십오')
_SIDE_NAMES = dict(zip(range(3, 16), _KOREAN_SIDES))
_NUMBERS = dict(zip('한 두 세 네 다섯 여섯 일곱 여덟 아홉 열'.split(), range(1, 11)))
_SIZE = r'(?:\d{1,5}(?:\.\d{1,5})?|\(\d{1,5}\)/\(\d{1,5}\))'
_LENGTH = r'(?:mm|cm|m|㎜|㎝|㎞|km)'
_MEASURE = r'(?:mm|cm|m|㎜|㎝|㎞|km)(?:\^[23])?'
_SUFFIX = r'(?:에서|으로|으로서|인|이고|이며|이다|와|과|이|을|를|일|의|라는|만큼|짜리|[.,;)]|$)'
_VALUE_END = rf'({_MEASURE})?(?={_SUFFIX})'
_GIVEN_MARK = r'(?:의?길이)?(?:는|은|가|이|=|:)?'
_ASK = r'(?:를|을|은|는)?(?:구하(?:여라|라|시오|세요)|구해(?:보세요|줘)|얼마(?:인가|인지|예요))'
_FACE_HEIGHT = r'(?:옆면(?:인)?삼각형|옆면|측면)(?:의)?높이'
_COUNT_LABELS = {'밑면의변의개수': 'n', '모서리의개수': 'E', '꼭짓점의개수': 'P', '면의개수': 'F'}
_SHAPE_QUERY = re.compile(r'(?:다면체|입체도형|도형)(?:의이름)?(?:은\?|인가|인지|(?:을|를)?(?:구하|말하|써))')
_MEASURES = {
    '밑넓이': 'B', '밑면의넓이': 'B', '옆넓이': 'L', '옆면의넓이': 'L',
    '원뿔의겉넓이': 'S', '구의겉넓이': 'S', '반구의겉넓이': 'S', '겉넓이': 'S',
    '원기둥의부피': 'V', '원뿔의부피': 'V', '반구의부피': 'V', '구의부피': 'V', '부피': 'V',
    '반지름의길이': 'r', '반지름': 'r', '지름의길이': 'd', '지름': 'd',
    '높이의길이': 'h', '높이': 'h', '모선의길이': 'l', '모선': 'l',
    '중심각의크기': 't', '중심각': 't', '밑면의둘레의길이': 'C', '밑면의둘레': 'C', '밑면인원의둘레': 'C',
    '옆면삼각형의높이': 'l', '옆면인삼각형의높이': 'l', '옆면의높이': 'l',
}
_FILL = dict(zip('BCELFPSVdhlrtnx', ('AA', 'AB', 'AC', 'AD', 'AE', 'AF', 'AG', 'AH',
                                       'AI', 'AJ', 'AK', 'AL', 'AM', 'AN', 'AO')))
_PLATONIC = {
    '정사면체': (3, 3, 4, 4, 6, 0),
    '정육면체': (4, 3, 6, 8, 12, 3),
    '정팔면체': (3, 4, 8, 6, 12, 4),
    '정십이면체': (5, 3, 12, 20, 30, 6),
    '정이십면체': (3, 5, 20, 12, 30, 10),
}
_PLATONIC_LABELS = ('면의모양', '한꼭짓점에모이는면의개수', '면의개수', '꼭짓점의개수',
                    '모서리의개수', '평행한면의쌍의개수')
_PLANAR = {3: '정삼각형', 4: '정사각형', 5: '정오각형'}
_WORD = re.compile(r'각기둥|(?:삼각|사각|오각|육각|칠각|팔각|구각|십각)기둥|각뿔|각뿔대|다면체|'
                   r'정(?:사|육|팔|십이|이십)면체|원기둥|원뿔|반구|(?:구|야구공)의(?:겉넓이|부피)|'
                   r'정육면체|직육면체|육면체|입체도형')
_UNCERTAIN = r'같아요|모르|안보|미확정|모호|추정|(?:인지|일지)모'
_UNSUPPORTED = (r'잘라(?:내|낸)|겹쳐|쌓여|원뿔대|구멍|몇배|용량|원주율은\d|반원인|'
                r'원기둥모양의(?:그릇|컵)[AB]|두(?:원기둥|원뿔)|(?:원기둥|원뿔)두개')
_PRISM = r'각기둥|직육면체|정육면체'
_NEW_SOLID_UNSUPPORTED = (r'반원기둥|빗(?:기둥|각기둥)|빗각뿔|서로붙|옮겨(?:붓|부)|'
                          r'(?:뚜껑|윗면|밑면)(?:이|을)?없|윗면이?열|열린원기둥|'
                          r'(?:\d+개|두개|두)(?:의)?(?:[삼사]?각뿔|[삼사]?각기둥|원기둥)|'
                          r'아니(?:다|며|고|라)|인지(?:다시)?확인|(?:있을|일)수도|'
                          r'(?:것|듯)같(?:다|은|음|습)|(?:인|일)듯(?:하다|함)|보(?:인다|임)')
_DIMENSION = {'B': 2, 'S': 2, 'L': 2, 'V': 3, 'C': 1, 'd': 1, 'h': 1, 'l': 1, 'r': 1, 't': 0}


def _clean(text):
    text = re.sub(r'\\(?:text|mathrm)\s*\{\s*~?\s*([a-z]+)\s*\}', r'\1', text)
    text = re.sub(r'\\(?:times|cdot)(?![A-Za-z])', '*', text)
    text = re.sub(r'(?:\^)?\\(?:circ|degree)', '°', text)
    text = compact(text).replace('；', ';').replace('：', ':').replace('。', '.')
    text = re.sub(r'(?<=\d)(?:센티미터|㎝|밀리미터|㎜|킬로미터|㎞|미터)', lambda m: length_unit(m[0]), text)
    return text


def _eq(expression, bindings=None):
    return value(re.sub(r'[BCELFPSVdhlrtnx]', lambda m: _FILL[m[0]], expression),
                 {_FILL[key]: result for key, result in (bindings or {}).items()})


def _fraction(number):
    return value(str(number))


def _scalar(exact, power=0):
    if exact.keys() != {(1, power)}:
        raise ValueError('Expected a single positive term')
    return exact[(1, power)]


def _positive_root(number, order):
    if order == 2:
        root = rational_square_root(number)
    else:
        # Limits on source numbers keep this search small and exact.
        def cube_root(n):
            high = 1 << ((n.bit_length() + 2) // 3)
            low = 0
            while low + 1 < high:
                middle = (low + high) // 2
                if middle ** 3 <= n:
                    low = middle
                else:
                    high = middle
            return low
        root = Fraction(cube_root(number.numerator), cube_root(number.denominator))
    if not root or root < 0 or root ** order != number:
        raise ValueError('Expected an exact positive radius')
    return root


def _single(values):
    if not values:
        return None
    if any(item != values[0] for item in values[1:]):
        raise ValueError('Conflicting solid dimensions')
    return values[0]


def _measured_value(amount, unit, dimension):
    if dimension is not None and unit and written_unit(f'({amount}){unit}') != ('length', dimension):
        raise ValueError('The given unit does not match the measurement')
    return value(amount)


def _measure(text, label, *, pi=False, dimension=None):
    if pi:
        amount = r'(?:(?:\([0-9+*/.()π-]+\)|[0-9.π]+)(?:[*/][0-9.π]+)*)'
    else:
        amount = _SIZE
    matches = re.findall(rf'(?:{label}){_GIVEN_MARK}({amount}){_VALUE_END}', text)
    return _single([_measured_value(amount, unit, dimension) for amount, unit in matches])


def _length_unit(text):
    return _single(re.findall(rf'(?<=[\dπ)])({_LENGTH})(?:\^[23])?(?={_SUFFIX})', text)) or ''


def _numbers(text):
    text = re.sub(r'(?:개|면)이다|개이고', lambda m: m[0].replace('이다', '').replace('이고', ''), text)
    text = re.sub(r'(밑면(?:은|이|=))하나(?:이다)?', r'\g<1>1개', text)
    for name, count in _NUMBERS.items():
        text = re.sub(rf'{name}(?=개|쌍|밑면)', str(count), text)
    return text


def _side_number(text):
    if text.isdecimal():
        return int(text)
    return next(number for number, name in _SIDE_NAMES.items() if name == text)


def _polyhedron_formulas(kind):
    base_count = 1 if kind == '뿔' else 2
    return {'n': (1, 0), 'E': (2 if base_count == 1 else 3, 0),
            'P': ((1, 1) if base_count == 1 else (2, 0)), 'F': (1, base_count)}


def _polyhedron_facts(text):
    face_kind = _single([name for name, marker in (('기둥', '직사각형'), ('뿔대', '사다리꼴'), ('뿔', '삼각형'))
                         if re.search(rf'옆면(?:의모양)?(?:은|는|이|가|=)(?:모두)?{marker}', text)])
    if face_kind is None:
        return None
    base_count = 1 if face_kind == '뿔' else 2
    if (('밑면이1개' in text or '밑면은1개' in text) and base_count != 1
            or ('2밑면' in text or '한쌍의면이평행' in text) and base_count != 2):
        raise ValueError('Contradictory bases')
    values = {}
    sides = '(?:' + '|'.join(reversed(_KOREAN_SIDES)) + r'|\d{1,2})'
    base = re.findall(rf'밑면(?:의모양)?(?:은|는|이|가|=)(?:합동인)?({sides})각형', text)
    if base:
        values['n'] = _single([_side_number(part) for part in base])
    for label, key in _COUNT_LABELS.items():
        if key != 'n':
            prefix = r"(?<![밑옆구])" if key == "F" else ""
            condition = rf'{prefix}{label.removesuffix("의개수")}(?:의개수)?(?:은|는|이|가|=)(\d{{1,2}})(?!\d)'
            measurements = [int(number) for number in re.findall(condition, text)]
            if key == 'F':
                measurements.extend(_side_number(number) for number in re.findall(rf'({sides})(?=면체)', text))
            if measurements:
                values[key] = _single(measurements)
    formulas = _polyhedron_formulas(face_kind)
    candidates = [n for n in _SIDE_NAMES if values and all(formulas[key][0] * n + formulas[key][1] == known
                                                           for key, known in values.items())]
    if len(candidates) != 1:
        raise ValueError('Insufficient or conflicting polyhedron conditions')
    n, = candidates
    return face_kind, n, values, {key: factor * n + offset for key, (factor, offset) in formulas.items()}


def _regular(text):
    if re.search(r'(?:모두말|이름(?:과|와)|둘다구|정다면체인지)', text):
        return None
    facts = {}
    names = [name for name in _PLATONIC if name in text]
    patterned = (
        (0, r'(?:한면의모양|각면|모든면)(?:은|는|이|가|=)(?:모두|합동인)*(정[삼사오]각형)'),
        (1, r'(?:한|각)?꼭짓점에모(?:이는|인)면(?:의개수)?(?:가|는|은|이|=)(\d+)'),
        (2, r'(?:전체)?(?<![는인옆밑])면의개수(?:가|는|은|이|=)(\d+)'),
        (3, r'꼭짓점의개수(?:가|는|은|이|=)(\d+)'),
        (4, r'모서리의개수(?:가|는|은|이|=)(\d+)'),
        (5, r'평행한(?:면이)?(\d+)쌍'),
    )
    for index, pattern in patterned:
        matches = re.findall(pattern, text)
        if matches:
            facts[index] = _single([int(match) if match.isdecimal() else _side_number(match[1:-2])
                                    for match in matches])
    if not names and not facts:
        return None
    matches = [name for name, properties in _PLATONIC.items() if (not names or name in names)
               and all(properties[index] == given for index, given in facts.items())]
    if len(matches) != 1:
        raise ValueError('Insufficient or conflicting regular polyhedron conditions')
    name, = matches
    result = name
    if name in text:
        if re.search(r'꼭짓점에모이는(?:면|모서리)의개수' + _ASK, text):
            result = str(_PLATONIC[name][1])
        elif re.search(r'(?:한)?면의모양' + _ASK, text):
            result = _PLANAR[_PLATONIC[name][0]]
        else:
            return None
    return name, result, facts


def _setup_keys(formula, facts):
    keys = set()
    occurrences = sorted(set(re.findall(r'[BCELFPSVdhlrtn]', formula)) & facts.keys())
    for mask in range(1 << len(occurrences)):
        substitute = {name: f'({spelling(facts[name])})' for bit, name in enumerate(occurrences) if mask & (1 << bit)}
        written = re.sub(r'[BCELFPSVdhlrtn]', lambda m: substitute.get(m[0], m[0]), formula)
        keys.update(formula_key(written, reduce_fractions=reduce) for reduce in (False, True))
    keys.discard(None)
    return keys


def _unrelated_formula(terms, rules):
    """Disambiguate explicit formulas that happen to produce one correct value."""
    for term in terms:
        names = set(re.findall(r'[BCELFPSVdhlrtn]', term))
        if not names or term in names:
            continue
        comparable = [rule for rule in rules if set(re.findall(r'[BCELFPSVdhlrtn]', rule)) == names]
        if not comparable:
            continue
        test_values = {name: _fraction(2 * index + 3) for index, name in enumerate(sorted(names))}
        if all(_eq(term, test_values) != _eq(rule, test_values) for rule in comparable):
            return True
    return False


def _work(text, labels, *, keep_units=False):
    text = text.strip('.;')
    text = re.sub(r'^(?:답|따라서|그러므로|∴)(?:은)?[:=]?', '', text)
    if labels is _MEASURES:
        text = re.sub(r'(?:직육면체|정육면체|원기둥|[삼사]?각기둥|정?[삼사]?각뿔)의'
                      r'(?=밑넓이|옆넓이|겉넓이|부피|높이)', '', text)
    for label in sorted(labels, key=len, reverse=True):
        text = text.replace(label, labels[label])
    if keep_units:
        return text
    return _without_units(text)


def _without_units(text):
    return re.sub(r'(?<=[\dπ)])(?:mm|cm|m|km)(?:\^[23])?(?=[+*/=),.-]|$)', '', text)


def _display_label(label):
    return {
        'B': '밑넓이', 'S': '겉넓이', 'V': '부피', 'h': '높이',
        'l': '모선', 'r': '반지름', 'L': '옆넓이', 'P': '꼭짓점 수',
    }.get(label, label)


@dataclass
class SolidMeasurement:
    type_code: str
    shape: str
    facts: dict
    bindings: dict
    goals: tuple
    formulas: dict
    unit: str

    instruction = '확인한 길이와 입체도형의 넓이·부피 관계를 식으로 적어 주세요.'
    unreadable_step = '밑넓이, 겉넓이, 부피처럼 구하는 양과 계산식을 등호로 연결해 주세요.'

    @property
    def key(self):
        return (self.type_code, self.shape, self.goals, self.unit,
                tuple(sorted((name, spelling(amount)) for name, amount in self.facts.items())))

    @property
    def answer(self):
        return tuple(self.bindings[name] for name in self.goals)

    def is_work(self, text):
        return bool(re.search(r'[0-9=π]|부피|넓이|높이|모선|반지름', text))

    def _check_step(self, text, resolved):
        text, unit_evidence = geometry_measurements(_clean(text).rstrip('.;'), self.unit, resolved)
        units = re.findall(rf'(?<=[\dπ)])({_LENGTH})(?:\^[23])?(?=[=.;]|$)', text)
        written = _work(text, _MEASURES, keep_units=True)
        quantities = self.bindings
        if 'x' in written and len(self.goals) == 1:
            written = written.replace('x', self.goals[0])
        pieces = _without_units(written).split('=')
        if not 1 <= len(pieces) <= 7 or any(not part for part in pieces):
            raise ValueError('Unsupported solid measurement work')
        result = [_eq(part, quantities) for part in pieces]
        main = next((part for part in pieces if part in quantities), None)
        if len(pieces) == 1 and main is not None:
            raise ValueError('Missing calculation')
        if any(amount != result[0] for amount in result[1:]):
            return False, 'solid_wrong_equation', '도형의 어떤 길이와 넓이를 쓰는지 다시 확인해 보세요.'
        if main is None and len(self.goals) == 1 and result[0] == self.answer[0]:
            main = self.goals[0]
        if main is None:
            main = next((label for label, amount in quantities.items() if amount == result[0]), None)
        if main is None or (len(pieces) == 1 and main not in self.goals):
            return False, 'solid_wrong_value', '원본 조건에 맞게 필요한 양을 다시 계산해 보세요.'
        rules = self.formulas.get(main, ())
        if self.type_code == PYRAMID_AREA and main in {'S', 'L'} and any('h' in part for part in pieces):
            return False, 'solid_wrong_formula', SOLID_TYPES[PYRAMID_AREA][2]
        if self.type_code == PYRAMID_AREA and main == 'S' and ('solid_formula', 'L') not in resolved:
            rules = tuple(rule for rule in rules if rule != 'B+L')
        if _unrelated_formula(pieces, rules):
            return False, 'solid_wrong_formula', SOLID_TYPES[self.type_code][2]
        setups = set().union(*(_setup_keys(rule, quantities) for rule in rules))
        implicit = {part for part in pieces for reduce in (False, True)
                    if (key := formula_key(part, reduce_fractions=reduce)) in setups and key[0] not in {'num', 'name'}}
        values = {name: spelling(amount) for name, amount in quantities.items()}
        if (inconsistent_dimensions(written.split('='), _DIMENSION, expected=_DIMENSION[main],
                                    implicit=implicit, values=values)
                or any(self.unit and unit != self.unit for unit in units)):
            return False, 'solid_wrong_unit', '길이, 넓이, 부피에 맞는 단위를 확인해 보세요.'
        if all(formula_key(part, identities=True) == ('name', main) for part in pieces):
            return True, 'solid_measure_step', '확인한 길이와 넓이를 넣은 계산식도 적어 주세요.'
        resolved.update(unit_evidence)
        if implicit:
            resolved.add(('solid_formula', main))
            # An equation for a given measure can establish the inverse relationship as well.
            if (len(self.goals) == 1 and main in self.facts
                    and any(self.goals[0] in part for part in pieces if part != main)):
                resolved.add(('solid_formula', self.goals[0]))
        if main in self.goals:
            resolved.add(('solid_answer', main))
        return True, 'solid_measure_step', '이 계산을 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError('Solid measurement step too long')
        text = text.strip()
        if len(parts := re.split(r'[,，;]', text)) == len(self.goals) == 2:
            line_evidence = resolved.copy()
            for label, part in zip(self.goals, parts):
                if not re.search(r'[:=]', part):
                    part = f'{_display_label(label)}={part.strip()}'
                part = part.replace(':', '=', 1)
                if not (status := self._check_step(part, line_evidence))[0]:
                    return status[0], False, status[1], status[2]
            resolved.update(line_evidence)
        else:
            if not (status := self._check_step(text, resolved))[0]:
                return status[0], False, status[1], status[2]
        if not all(('solid_answer', goal) in resolved for goal in self.goals):
            return True, False, 'solid_measure_step', '이 계산을 확인했어요. 나머지 구하는 양을 식으로 적어 보세요.'
        if require_reasoning and not all(('solid_formula', goal) in resolved for goal in self.goals):
            return True, False, 'solid_reasoning_required', '값이 맞아요. 확인한 길이가 결과로 이어지는 식을 적어 주세요.'
        return True, True, 'solid_measure_complete', '확인한 조건과 계산이 맞아요.'

    def help(self, verification, action):
        if action == 'answer':
            found = ', '.join(f'{_display_label(name)} {spelling(self.bindings[name])}' for name in self.goals)
            return f'확인한 조건으로 구한 값은 {found}예요.'
        return SOLID_TYPES[self.type_code][2]


@dataclass
class SolidClassification:
    type_code: str
    name: str
    answer: str
    facts: dict
    counts: dict
    kind: str = ''

    instruction = '도형 이름과 조건이 어떻게 연결되는지 적어 주세요.'
    unreadable_step = '밑면의 모양이나 면·꼭짓점·모서리 수에 관한 근거를 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.name, self.answer, tuple(sorted(self.facts.items()))

    def is_work(self, text):
        return bool(re.search(r'[0-9=]|다면체|기둥|각뿔|꼭짓점|면의개수|각형', text))

    def _fact(self, raw):
        if self.type_code == POLYHEDRON:
            compacted = _work(raw, dict(_COUNT_LABELS))
            if compacted in {f'각{self.kind}', self.kind}:
                return True, 'family'
            if found := re.fullmatch(r'밑면(?:은|이|=)([삼사오육칠팔구십]+|\d{1,2})각형', compacted):
                return _side_number(found[1]) == self.counts['n'], 'sides'
            if '=' in compacted:
                parts = [part.removesuffix('개') for part in compacted.replace('x', 'n').split('=')]
                bindings = {name: _fraction(count) for name, count in self.counts.items()}
                values = [_eq(side, bindings) for side in parts]
                if not all(result == values[0] for result in values[1:]):
                    return False, None
                for name, known in self.facts.items():
                    factor, offset = _polyhedron_formulas(self.kind)[name]
                    expected = '*'.join((str(factor), 'n')) if factor != 1 else 'n'
                    expected = f'{expected}+{offset}' if offset else expected
                    inverse = (f'{name}-{offset}' if offset else f'{name}/{factor}' if factor != 1 else name)
                    keys = {formula_key(part, reduce_fractions=False) for part in parts}
                    if (name in parts or str(known) in parts) and formula_key(expected) in keys:
                        return True, 'sides'
                    if 'n' in parts and keys & _setup_keys(inverse, bindings) and name != 'n':
                        return True, 'sides'
                return True, None
        else:
            labels = '|'.join(_PLATONIC_LABELS)
            if match := re.fullmatch(rf'({labels})(?:은|는|이|가|=)([0-9]+개?|정[삼사오]각형)', raw):
                index = _PLATONIC_LABELS.index(match[1])
                actual = _side_number(match[2][1:-2]) if index == 0 else int(match[2].removesuffix('개'))
                return actual == _PLATONIC[self.name][index], index
        return False, None

    def check_step(self, text, resolved, *, require_reasoning=False):
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError('Solid classification step too long')
        raw = _work(_clean(text), {})
        is_answer = raw.rstrip('개') == self.answer
        if not is_answer:
            valid, fact = self._fact(raw)
            if not valid:
                return False, False, 'solid_classification_error', '확인한 조건과 맞는 도형의 성질을 다시 살펴보세요.'
            if fact is not None:
                resolved.add(fact)
            return True, False, 'solid_classification_fact', '이 도형 조건은 맞아요.'
        if self.type_code == POLYHEDRON:
            sufficient = {'family', 'sides'} <= resolved
        elif self.name != self.answer:
            sufficient = any(type(index) is int for index in resolved)
        else:
            confirmed = _PLATONIC[self.name]
            compatible = [name for name, values in _PLATONIC.items()
                          if all(values[index] == confirmed[index] for index in resolved if type(index) is int)]
            sufficient = compatible == [self.name]
        if require_reasoning and not sufficient:
            return True, False, 'solid_reasoning_required', self.unreadable_step
        return True, True, 'solid_classification_complete', '도형과 조건이 맞아요.'

    def help(self, verification, action):
        return f'문제에서 구한 답은 {self.answer}예요.' if action == 'answer' else SOLID_TYPES[self.type_code][2]


def _base_geometry(text, *, check_units=False):
    """Return formulas for the base measures and any rectangular side lengths."""
    dimension = 1 if check_units else None
    square = bool(re.search(r'정사각형|정육면체', text))
    side = _measure(text, '정사각형인밑면의한변|정사각형의한변|한변|한모서리', dimension=dimension) if square else None
    if (side is None or check_units) and (square or re.search(r'직사각형|직육면체', text)):
        width, depth = (_measure(text, label, dimension=dimension) for label in ('가로(?:변)?', '세로(?:변)?'))
    else:
        width, depth = None, None
    if check_units and square:
        _single([edge for edge in (side, width, depth) if edge is not None])
    if side:
        edge = spelling(side)
        return f'({edge})^2', f'4*({edge})', (edge, edge)
    if width and depth:
        if square and width != depth:
            raise ValueError('The sides of a square must be equal')
        first, second = spelling(width), spelling(depth)
        return f'({first})*({second})', f'2*(({first})+({second}))', (first, second)
    measurement = rf'({_SIZE})({_MEASURE if check_units else _LENGTH})?'
    if '직각삼각형' in text:
        legs = _single([tuple(sorted((_scalar(_measured_value(first, first_unit, dimension)),
                                     _scalar(_measured_value(second, second_unit, dimension)))))
                        for first, first_unit, second, second_unit in re.findall(
            rf'(?:직각을낀|직각을이루는)두변(?:의길이)?(?:는|가|=)(?:각각)?'
            rf'{measurement}[,과와]({_SIZE}){_VALUE_END}', text)])
        if legs:
            first, second = legs
            hypotenuse = rational_square_root(first ** 2 + second ** 2)
            measured = _measure(text, '빗변', dimension=dimension)
            if measured and _scalar(measured) != hypotenuse:
                raise ValueError('Contradictory right triangular base lengths')
            perimeter = f'{first}+{second}+{hypotenuse}' if hypotenuse else None
            return f'({first})*({second})/2', perimeter, None
    rhombus = re.search(rf'대각선(?:의?길이)?(?:는|가|=)(?:각각)?{measurement},({_SIZE}){_VALUE_END}', text)
    if rhombus and '마름모' in text:
        first = spelling(_measured_value(rhombus[1], rhombus[2], dimension))
        second = spelling(_measured_value(rhombus[3], rhombus[4], dimension))
        return f'{first}*{second}/2', None, None
    portion = re.search(rf'대각선(?:의?길이)?(?:는|가|=){measurement}'
                        rf'(?:(?:이고|이며),?|,)(?:이|그)?대각선에내린(?:두)?수선(?:의?길이)?(?:는|가|=)(?:각각)?'
                        rf'{measurement},({_SIZE}){_VALUE_END}', text)
    if portion and '사각형' in text:
        first, second, third = (spelling(_measured_value(portion[index], portion[index + 1], dimension))
                                for index in (1, 3, 5))
        return f'{first}*{second}/2+{first}*{third}/2', None, None
    return None, None, None


def _goals(text):
    asks = (r'(?:겉넓이(?:와|과)(?:부피|옆넓이)|(?:부피|옆넓이)(?:와|과)겉넓이|'
            r'겉넓이|부피|옆넓이|높이(?:의길이)?|(?:모선|반지름)(?:의길이)?)')
    matched = re.findall(rf'({asks})(?:(?:를|을)?(?:각각|차례로|순서대로))?(?:{_ASK}|(?:은|는|이|가)?\?)', text)
    if len(matched) != 1:
        return ()
    return tuple(_MEASURES[item] for item in re.split(r'와|과', matched[0]))


def _measurement(text, goals):
    round_shapes = [shape for pattern, shape in (
        ('원기둥', 'cylinder'), ('원뿔', 'cone'), ('반구', 'hemisphere'),
        (r'(?:구(?:의|가|에대하여)|야구공)', 'sphere'),
    ) if re.search(pattern, text)]
    if 'hemisphere' in round_shapes and 'sphere' in round_shapes:
        # 반구의 literally contains 구의. A separate sphere name is a different solid.
        if not re.search(r'(?:구(?:의|가|에대하여)|야구공)', text.replace('반구', '')):
            round_shapes.remove('sphere')
    poly_shapes = [shape for pattern, shape in ((_PRISM, 'prism'), ('각뿔', 'pyramid')) if re.search(pattern, text)]
    shapes = round_shapes + poly_shapes
    if len(shapes) > 1 or re.search(_UNSUPPORTED, text):
        raise ValueError('More than one solid or unsupported composition')
    if not shapes:
        return None
    shape, = shapes
    if shape in {'prism', 'cylinder'} and goals not in {('V',), ('h',), ('r',), ('S',), ('L',), ('L', 'S'), ('S', 'L')}:
        return None
    if shape == 'pyramid' and goals not in {('V',), ('h',), ('S',)}:
        return None
    if shape == 'cone' and len(goals) != 1:
        return None
    if shape in {'sphere', 'hemisphere'} and set(goals) - {'S', 'V'}:
        return None
    labels = {
        'r': '반지름', 'd': '(?<!반)지름', 'h': '높이', 'l': '모선', 'C': '밑면(?:인원)?의둘레',
        'B': '밑넓이|밑면의넓이', 'L': '옆넓이|옆면의넓이', 'S': '겉넓이', 'V': '부피',
    }
    uses_surface = shape in {'prism', 'cylinder'} and (bool(set(goals) & {'S', 'L'}) or (
        goals == ('h',) and any(_measure(text, labels[name], pi=True) is not None for name in ('S', 'L'))))
    check_units = uses_surface or shape == 'pyramid'
    if check_units:
        if re.search(rf'{_UNCERTAIN}|{_NEW_SOLID_UNSUPPORTED}', text):
            raise ValueError('The solid or its measurements are unconfirmed or unsupported')
        labels['h'] = r'(?<!밑면의)(?<!옆면의)(?<!삼각형의)(?<!모서리의)(?<!모선의)(?<!빗면의)높이'
    pyramid_area = shape == 'pyramid' and goals == ('S',)
    if pyramid_area:
        labels['l'] = _FACE_HEIGHT
    if shape == 'cone' and '부채꼴' in text and re.search(r'중심각', text):
        labels['r'] = '밑면(?:인원)?의반지름'
        labels['l'] = '모선|(?:옆면|부채꼴)의반지름|반지름'
    else:
        labels['r'] = r'(?<!부채꼴의)(?<!옆면의)반지름'
        if shape == 'cone' and '부채꼴' in text:
            labels['l'] += '|부채꼴의반지름'
    facts = {name: measurement for name, label in labels.items()
             if (measurement := _measure(re.sub(_FACE_HEIGHT, '', text) if pyramid_area and name == 'h' else text,
                                          label, pi=name in 'CBLSV',
                                          dimension=_DIMENSION[name] if check_units else None)) is not None}
    if m := re.search(r'중심각(?:의크기)?(?:는|가|=)([1-9]\d{0,2})°', text):
        angle = int(m[1])
        if not 0 < angle < 360:
            raise ValueError('Invalid net angle')
        facts['t'] = _fraction(angle)
    unit = _length_unit(text)
    quantities = facts.copy()
    formulas = {}

    def compute(label, formula, *alternates, authoritative=True):
        formulas[label] = (formula, *alternates)
        try:
            result = _eq(formula, quantities)
        except ValueError:
            return
        coefficient = _scalar(result, 1) if (1, 1) in result else _scalar(result)
        if coefficient <= 0:
            raise ValueError('Positive measures are required')
        if label not in quantities:
            quantities[label] = result
        elif authoritative and quantities[label] != result:
            raise ValueError('Contradictory solid measures')

    def surface(base, perimeter, *, lateral_alternates=(), total_alternates=()):
        if 'S' in facts:
            compute('h', '(S-2*B)/C')
        elif 'L' in facts:
            compute('h', 'L/C')
        lateral = (f'({perimeter})*h',) if perimeter else ()
        total = (f'2*({base})+({perimeter})*h',) if base and perimeter else ()
        compute('L', 'C*h', *lateral, *lateral_alternates)
        compute('S', '2*B+L', '2*B+C*h', *total, *total_alternates)

    if shape in {'prism', 'pyramid'}:
        base_text = '밑면은정사각형.' + text if pyramid_area and '정사각뿔' in text else text
        base, perimeter, rectangular = _base_geometry(base_text, check_units=check_units)
        if shape == 'prism' and '정육면체' in text:
            edge = _measure(text, '한모서리|한변', dimension=1 if check_units else None)
            if edge is not None:
                compute('h', spelling(edge))
        if base:
            compute('B', base)
            facts['B'] = quantities['B']
        elif 'B' not in facts:
            raise ValueError('Need base area or the dimensions of a supported base')
        if pyramid_area:
            equal_faces = re.search(r'(?:모든)?옆면(?:의삼각형)?(?:은|는|이|가)(?:모두|서로)*합동', text)
            face_counts = re.findall(r'(밑면|옆면)(?:의개수)?(?:은|는|이|가|=)(\d+)개', _numbers(text))
            if ('정사각형' not in base_text or not rectangular or 'l' not in facts
                    or ('정사각뿔' not in text and not equal_faces)
                    or any(int(count) != (1 if kind == '밑면' else 4) for kind, count in face_counts)
                    or re.search(r'직사각형|삼각뿔|오각뿔|각뿔대|잘라|겹친|붙인|제외', text)):
                raise ValueError('Need a square base and four congruent faces with a confirmed height')
            edge = rectangular[0]
            face_height = _scalar(facts['l'])
            if face_height <= _scalar(value(edge)) / 2 or ('h' in facts and (
                    _scalar(facts['h']) <= 0 or face_height ** 2 != _scalar(facts['h']) ** 2 + _scalar(value(edge)) ** 2 / 4)):
                raise ValueError('Contradictory square pyramid dimensions')
            compute('C', perimeter)
            lateral = f'4*(({edge})*l/2)'
            compute('L', 'C*l/2', lateral, f'2*({edge})*l')
            compute('S', 'B+L', 'B+C*l/2', f'B+{lateral}', f'({base})+{lateral}',
                    f'({edge})*({edge})+({edge})*l*2', f'B+2*({edge})*l')
            type_code = PYRAMID_AREA
        elif shape == 'pyramid':
            direct = (f'({base})*h/3',) if base else ()
            compute('V', 'B*h/3', '(1/3)*B*h', *direct)
            compute('h', '3*V/B', 'V/(B/3)')
            type_code = PYRAMID_VOLUME
        elif uses_surface:
            if perimeter:
                compute('C', perimeter)
                facts['C'] = quantities['C']
            alternate = ()
            if rectangular:
                width, depth = (f'({side})' for side in rectangular)
                alternate = (f'2*({width}*{depth}+{width}*h+{depth}*h)',)
                if '정육면체' in text:
                    alternate += ('6*B', f'6*{width}^2')
            surface(base, perimeter, total_alternates=alternate)
            type_code = PRISM_AREA
        else:
            compute('V', 'B*h')
            compute('h', 'V/B')
            type_code = PRISM_VOLUME
    else:
        compute('r', 'd/2', 'C/(2*π)', 'l*t/360')
        if 'd' not in quantities and 'C' in quantities:
            compute('r', 'C/(2*π)', 'd/2')
        if 't' in quantities and 'l' in quantities:
            compute('r', 'l*t/360', 'l*(t/360)', 'd/2')
        uses_area = shape == 'cone' and (goals in {('S',), ('L',), ('l',)} or ('S' in facts and goals == ('r',)))
        if 'r' not in quantities and 'B' in quantities:
            quantities['r'] = _fraction(_positive_root(_scalar(quantities['B'], 1), 2))
        if shape in {'sphere', 'hemisphere'} and 'r' not in quantities:
            half = shape == 'hemisphere'
            if 'S' in quantities:
                quantities['r'] = _fraction(_positive_root(_scalar(quantities['S'], 1) / (3 if half else 4), 2))
            elif 'V' in quantities:
                quantities['r'] = _fraction(_positive_root(
                    _scalar(quantities['V'], 1) * Fraction(3, 2 if half else 4), 3))
        if 'r' not in quantities and shape in {'cylinder', 'cone'} and {'V', 'h'} <= quantities.keys():
            volume_factor = 3 if shape == 'cone' else 1
            radius_squared = volume_factor * _scalar(quantities['V'], 1) / _scalar(quantities['h'])
            quantities['r'] = _fraction(_positive_root(radius_squared, 2))
        if 'r' not in quantities and uses_area and 'S' in quantities:
            if m := re.search(r'모선(?:의길이)?(?:는|가|=)밑면(?:인원)?의반지름(?:의길이)?의?([1-9]\d?)배', text):
                ratio = int(m[1])
                quantities['r'] = _fraction(_positive_root(_scalar(quantities['S'], 1) / (1 + ratio), 2))
                compute('l', f'{ratio}*r')
        if 'r' not in quantities:
            raise ValueError('Need the confirmed base radius or other known measures')
        compute('B', 'π*r^2')
        if shape == 'cylinder':
            if uses_surface:
                compute('C', '2*π*r', 'π*d')
                compute('d', '2*r')
                surface('π*r^2', '2*π*r', lateral_alternates=('π*d*h',), total_alternates=(
                    '2*π*r*(r+h)', '2*π*r^2+2*π*r*h', '2*π*r^2+π*d*h', '2*π*(d/2)^2+π*d*h',
                ))
                type_code = CYLINDER_AREA
            else:
                compute('V', 'B*h', 'π*r^2*h')
                compute('h', 'V/B', 'V/(π*r^2)')
                type_code = CYLINDER_VOLUME
        elif shape == 'cone' and not uses_area:
            if {'r', 'h', 'l'} <= quantities.keys() and (
                    _scalar(quantities['r'])**2 + _scalar(quantities['h'])**2 != _scalar(quantities['l'])**2):
                raise ValueError('Contradictory right cone dimensions')
            compute('V', 'B*h/3', '(1/3)*B*h', 'π*r^2*h/3', '(1/3)*π*r^2*h')
            compute('h', '3*V/B', 'V*3/(π*r^2)')
            type_code = CONE_VOLUME
        elif shape == 'cone':
            compute('L', 'S-B')
            compute('l', 'L/(π*r)', '(S-B)/(π*r)')
            if 'l' not in quantities or _scalar(quantities['r']) >= _scalar(quantities['l']):
                raise ValueError('Need a slant height longer than the radius')
            compute('L', 'π*r*l', '2*π*r*l/2', 'S-B')
            compute('S', 'B+L', 'π*r^2+π*r*l', 'B+π*r*l', 'π*r*(r+l)')
            type_code = CONE_AREA
        else:
            if shape == 'hemisphere':
                compute('S', '3*π*r^2', '2*π*r^2+π*r^2', '2*B+B', '4*π*r^2/2+B')
                compute('V', '2*π*r^3/3', '(2/3)*π*r^3', '(4/3)*π*r^3/2')
            else:
                compute('S', '4*π*r^2', '4*B')
                compute('V', '4*π*r^3/3', '(4/3)*π*r^3')
            type_code = SPHERE_MEASURES
    if not all(goal in quantities and goal not in facts for goal in goals):
        raise ValueError('Need the confirmed dimensions separate from what is sought')
    return SolidMeasurement(type_code, shape, facts, quantities, goals, formulas, unit)


def prepare_solids(body, notes=''):
    if len(body) + len(notes) > 1500:
        return None, None
    text, conditions = _clean(body), _clean(notes)
    if not _WORD.search(text + conditions):
        return None, None
    try:
        if re.search(_UNCERTAIN, conditions):
            raise ValueError('Unconfirmed solid dimension')
        if not (goals := _goals(text)):
            full = _numbers(text + '.' + conditions)
            if '정다면체' in full or any(name in full for name in _PLATONIC):
                if stored := _regular(full):
                    name, answer, facts = stored
                    return SolidClassification(PLATONIC, name, answer, facts, {}), None
            elif '입체도형' in full or '다면체' in full:
                if stored := _polyhedron_facts(full):
                    kind, sides, facts, counts = stored
                    name = _SIDE_NAMES[sides] + '각' + kind
                    count_goals = [count for label, count in _COUNT_LABELS.items()
                                   if re.search(label + _ASK, text)]
                    if len(count_goals) == 1:
                        return SolidClassification(POLYHEDRON, name, str(counts[count_goals[0]]),
                                                   facts, counts, kind), None
                    if not count_goals and _SHAPE_QUERY.search(text):
                        return SolidClassification(POLYHEDRON, name, name, facts, counts, kind), None
        elif parsed := _measurement(text + '.' + conditions, goals):
            return parsed, None
    except (ArithmeticError, ValueError, OverflowError, RecursionError):
        pass
    return None, '입체도형의 이름, 밑면의 모양과 숫자가 표시된 길이를 원본에서 다시 확인해 주세요.'


def matches_catalog_answer(problem, answer):
    if not isinstance(answer, str):
        return False
    if isinstance(problem, SolidClassification):
        # Some labels include the derivation after the stored answer.
        match = re.match(r'^\s*(?:\$\s*)?([가-힣]+|\d+)', answer)
        return bool(match and match[1].removesuffix('개') == problem.answer)
    try:
        # A single-answer label can be followed by a separate displayed derivation.
        answer = re.sub(r'^\s*\(해답\)\s*', '', answer)
        if len(problem.goals) == 1 and (first := re.match(r'^\s*\$([^$]+)\$', answer)):
            answer = first[1]
        answer = _clean(answer).strip('.;\\')
        answer = re.sub(r',+', ',', answer)
        if len(problem.goals) == 1:
            answer = answer.replace('\\', '')
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError, OverflowError, RecursionError):
        return False
