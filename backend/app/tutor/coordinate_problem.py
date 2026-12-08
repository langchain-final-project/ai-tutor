"""텍스트로 확인한 좌표, 사분면, 대칭을 검증한다."""

from dataclasses import dataclass
import re

from .step_verifier import _ExpressionIssue, _equation, expression_notation, expression_value, normalize_math_text


COORDINATE_UNIT = (1, 1, '04')
QUADRANT_TYPE, SIGNS_TYPE = '7104007', '7104008'
AXIS_POINT_TYPE = '7104004'
REFLECTION_TYPES = {'x축': '7104009', 'y축': '7104010', '원점': '7104011'}
COORDINATE_TYPES = {
    AXIS_POINT_TYPE: 'x축 또는 y축 위의 점의 좌표',
    QUADRANT_TYPE: '점이 위치한 사분면 알기',
    SIGNS_TYPE: '각 사분면 위의 점의 좌표의 부호 알기',
    **{code: f'{axis}에 대하여 대칭' for axis, code in REFLECTION_TYPES.items()},
}
COORDINATE_HELP = {
    AXIS_POINT_TYPE: '점이 놓인 축의 좌표는 주어진 값을 쓰고, 다른 축의 좌표는 0으로 적어요.',
    QUADRANT_TYPE: 'x좌표와 y좌표의 부호를 각각 확인해 어느 사분면인지 살펴봐요. 축 위의 점은 사분면에 속하지 않아요.',
    SIGNS_TYPE: '주어진 조건에서 각 문자의 부호를 확인한 뒤, 문제에서 묻는 좌표의 부호를 차례로 판단해요.',
    REFLECTION_TYPES['x축']: 'x축에 대칭이면 x좌표는 그대로이고 y좌표의 부호가 바뀌어요.',
    REFLECTION_TYPES['y축']: 'y축에 대칭이면 y좌표는 그대로이고 x좌표의 부호가 바뀌어요.',
    REFLECTION_TYPES['원점']: '원점에 대칭이면 x좌표와 y좌표의 부호가 모두 바뀌어요.',
}
_PAIR = r'(?:[A-Z]\s*)?[\[(]\s*([^,，]+?)\s*[,，]\s*([^,，]+?)\s*[\])]'
_QUADRANT = r'제?\s*([1-4])\s*사분면'
_ASK_QUADRANT = r'(?:는|은)?\s*(?:어느|제\s*몇|어떤)\s*사분면(?:에\s*속하(?:는가|나요)|\s*위에\s*있(?:는지|는가)|인지)(?:\s*(?:구하여라|구하시오|써라|말하여라))?'
_END = r'구(?:하여라|하시오|하세요)'
_AXIS = r'(x\s*축|y\s*축|원점)'
_SIGN_PAIRS = {1: (1, 1), 2: (-1, 1), 3: (-1, -1), 4: (1, -1)}
_SIGN_GIVEN = rf'(?:좌표평면에서\s*)?점\s*{_PAIR}\s*(?:가|이|는)?\s*{_QUADRANT}\s*'
_REFLECTION_SIGNS = {'x축': (1, -1), 'y축': (-1, 1), '원점': (-1, -1)}
_COORDINATE_ASK = re.compile(
    r'(?<![A-Za-z])\$?([xy])\$?\s*좌표\s*(?:의\s*값\s*)?(?:[를을]\s*(?:구|써|쓰)|[은는]\s*(?:얼마|몇))'
)
_GRID_COUNT = r'(?:[1-9]\d*|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*칸'
_AXIS_WORDS = {'x': ('가로축', '가로', '오른쪽|왼쪽'), 'y': ('세로축', '세로', '위|아래')}
_STEP_SIZE = r'(?:(?:한|1)\s*칸\s*(?:의\s*값)?|눈금\s*(?:의\s*)?간격)'
_UNREADABLE_SCALE = (
    rf'(?:{_STEP_SIZE}|눈금\s*(?:의\s*)?(?:숫자|값)?)\s*[은는이가을를]?\s*(?:잘\s*)?'
    r'(?:(?:보이지|읽히지|확인되지|표시되지)\s*않|(?:알|읽을|볼)\s*수\s*없|안\s*보[이여]|못\s*읽|없|모르|흐려|잘렸|가려)'
)


@dataclass(frozen=True)
class CoordinateProblem:
    source_text: str
    type_code: str
    answers: tuple
    givens: tuple
    bindings: tuple = ()
    expression: str = ''

    @property
    def instruction(self):
        if self.type_code == AXIS_POINT_TYPE:
            return '축 위의 점의 좌표를 (x, y) 순서로 적어 주세요.'
        if self.type_code == QUADRANT_TYPE or self.type_code == SIGNS_TYPE and len(self.answers) == 1:
            return '점이 속하는 사분면을 적어 주세요.'
        if self.type_code == SIGNS_TYPE:
            return '첫째 좌표, 둘째 좌표 순서로 양수·음수 또는 필요한 부등호를 적어 주세요.'
        if self.expression:
            return '대칭인 좌표를 구하고 문제에서 묻는 식의 값을 적어 주세요.'
        return '대칭인 점의 좌표를 (x, y)로 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.givens, self.expression, self.bindings


def _text(text):
    value = expression_notation(normalize_math_text(text))
    value = re.sub(r'\\(?:lbrack|lbracket)|\{(?=[^{}]*,)', '[', value)
    value = re.sub(r'\\(?:rbrack|rbracket)', ']', value)
    return re.sub(r'\s*(?:\\square|□)\s*$', '', value).strip(' .。?')


def _sign(value):
    return (value > 0) - (value < 0)


def _numbers(pair):
    return tuple(expression_value(value, '')[1] for value in pair)


def coordinate_scale_clarification(text, confirmed_conditions=''):
    """원점에서의 칸 수와 그 축의 눈금 값을 구분한다."""
    body = '\n'.join(' '.join(line.split()) for line in text.splitlines() if line.strip())
    notes = '\n'.join(' '.join(line.split()) for line in (confirmed_conditions or '').splitlines() if line.strip())
    givens = f'{body}\n{notes}'
    for ask in _COORDINATE_ASK.finditer(body):
        axis = ask[1]
        name, word, direction = _AXIS_WORDS[axis]
        label = rf'(?:{axis}|{word})\s*축\s*(?:의|에서는?|은|는)?\s*'
        if not re.search(label + _UNREADABLE_SCALE, givens):
            continue
        distance = rf'(?:(?:{direction})(?:으?로)?\s*{_GRID_COUNT}|{_GRID_COUNT}\s*(?:{direction}))'
        if not re.search(rf'원점\s*(?:에서|보다|으로부터|을\s*기준으로)?\s*{distance}', givens):
            continue
        try:
            scale_text = normalize_math_text(givens)
        except _ExpressionIssue:
            scale_text = givens
        values = set()
        for size in re.finditer(
            rf'{label}{_STEP_SIZE}\s*[은는이가에=:]\s*(\(?(?:\d+(?:\.\d+)?|\.\d+)(?:\s*/\s*\d+)?\)?)'
            r'(?:\s*씩)?(?:\s*(?:이다|이에요|입니다|증가한다|증가해요|커진다))?\s*(?=$|[.;,。\n])',
            scale_text,
        ):
            try:
                if (value := expression_value(size[1], '')[1]) > 0:
                    values.add(value)
            except _ExpressionIssue:
                continue
        if len(values) != 1:
            return (f'{name}에서 한 칸이 나타내는 값을 확인해 주세요. '
                    '눈금 두 개의 값 차이를 그 사이의 칸 수로 나누면 알 수 있어요.')
    return None


def _quadrant(signs):
    return next((number for number, pair in _SIGN_PAIRS.items() if pair == signs), 0)


def _symbolic_sign(expression, signs):
    """확정할 수 있는 부호만 반환한다. 같은 부호 두 수의 차처럼 모호하면 보류한다."""
    value = re.sub(r'\s+', '', expression)
    if value in signs:
        return signs[value]
    if value.startswith('-'):
        sign = _symbolic_sign(value[1:], signs) if re.fullmatch(r'[-+]?[a-z](?:\^\{?\d+\}?)?', value[1:]) else None
        return -sign if sign is not None else None
    if match := re.fullmatch(r'([a-z])\^(?:([1-9]\d?)|\(([1-9]\d?)\))', value):
        sign = signs.get(match[1])
        return sign ** int(match[2] or match[3]) if sign is not None else None
    if match := re.fullmatch(r'([a-z])\*?([a-z])|([a-z])/([a-z])', value):
        a, b = match.groups()[:2] if match[1] else match.groups()[2:]
        return signs[a] * signs[b] if a in signs and b in signs else None
    if match := re.fullmatch(r'([a-z])([+-])([a-z])', value):
        a, op, b = match.groups()
        if a in signs and b in signs and signs[a] == signs[b] * (1 if op == '+' else -1):
            return signs[a]
    return None


def _read_signs(text, body):
    if match := re.fullmatch(rf'{_SIGN_GIVEN}(?:(?:위에\s*|에\s*)있을|위의\s*점일)\s*때\s*[,]?\s*(.+)', body):
        a, b, quadrant, task = match.groups()
        a, b = a.strip(), b.strip()
        if a == b or not re.fullmatch('[a-z]', a) or not re.fullmatch('[a-z]', b):
            return None
        signs = dict(zip((a, b), _SIGN_PAIRS[int(quadrant)]))
        if re.fullmatch(rf'{a}\s*와\s*{b}\s*의\s*부호를\s*(?:각각\s*)?(?:{_END}|써라|말하여라)', task):
            return CoordinateProblem(text, SIGNS_TYPE, tuple(signs.values()), tuple(signs.values()))
    elif match := re.fullmatch(r'([a-z])\s*([<>])\s*0\s*[,，]\s*([a-z])\s*([<>])\s*0\s*일\s*때\s*[,]?\s*(.+)', body):
        a, op_a, b, op_b, task = match.groups()
        if a == b:
            return None
        signs = {name: 1 if op == '>' else -1 for name, op in ((a, op_a), (b, op_b))}
    else:
        return None
    if asked := re.fullmatch(rf'(?:다음\s*)?점\s*{_PAIR}\s*{_ASK_QUADRANT}', task):
        new_signs = tuple(_symbolic_sign(value, signs) for value in asked.groups())
        if None not in new_signs:
            return CoordinateProblem(text, SIGNS_TYPE, (_quadrant(new_signs),),
                                     (*sorted(signs.items()), *asked.groups()))
    return None


def _reflection(text, body):
    body = re.sub(r'^(?:다음\s*중|좌표평면(?:\s*위의|에서))\s*', '', body)
    direct = re.fullmatch(rf'(?:점\s*)?{_PAIR}\s*(?:을|를|과|와)\s*{_AXIS}\s*에\s*대하여\s*'
                          rf'대칭(?:인|시킨|\s*이동한)\s*점(?:\s*[A-Z])?\s*(?:의)?\s*좌표(?:를\s*{_END}|는)', body)
    if direct:
        x, y, axis = direct.groups()
        axis = re.sub(r'\s+', '', axis)
        signs = _REFLECTION_SIGNS[axis]
        values = _numbers((x, y))
        return CoordinateProblem(text, REFLECTION_TYPES[axis], tuple(v * s for v, s in zip(values, signs)), values)
    task = rf'\s*[,，]?\s*([a-z0-9.\s()+*/-]+)\s*의\s*값(?:을\s*{_END}|은)'
    match = re.fullmatch(
        rf'두\s*점\s*{_PAIR}\s*(?:과|와|,)\s*{_PAIR}\s*(?:가|이|는)?\s*(?:서로\s*)?'
        rf'{_AXIS}\s*에\s*대하여\s*(?:서로\s*)?대칭(?:인\s*점)?\s*'
        rf'(?:일\s*때|이다\s*\.\s*이때|이면){task}', body)
    if match:
        x1, y1, x2, y2, axis, expression = match.groups()
    elif match := re.fullmatch(rf'점\s*{_PAIR}\s*의\s*{_AXIS}\s*에\s*대하여\s*대칭인\s*점의\s*'
                               rf'좌표가\s*{_PAIR}\s*이다\s*\.\s*이때{task}', body):
        x1, y1, axis, x2, y2, expression = match.groups()
    else:
        return None
    axis = re.sub(r'\s+', '', axis)
    code = REFLECTION_TYPES[axis]
    signs = _REFLECTION_SIGNS[axis]
    # 두 점 중 한 좌표에 문자 하나가 있을 때 같은 대칭 관계를 등식으로 읽는다.
    bindings = {}
    for left, right, sign in zip((x1, y1), (x2, y2), signs):
        letters = set(re.findall('[a-z]', left + right))
        if len(letters) != 1:
            return None
        name = next(iter(letters))
        value = _equation(f'{sign}*({left})=({right})', name)['root']
        if value is None or name in bindings:
            return None
        bindings[name] = value
    expression = re.sub(r'\s+', '', expression)
    if set(re.findall('[a-z]', expression)) != set(bindings):
        return None
    value = _bound_value(expression, bindings)
    return CoordinateProblem(text, code, (value,), (x1, y1, x2, y2), tuple(sorted(bindings.items())), expression)


def _bound_value(expression, bindings):
    text = re.sub(r'[a-z]', lambda m: f'({bindings[m[0]]})', re.sub(r'(?<=[a-z])(?=[a-z])', '*', expression))
    return expression_value(text, '')[1]


def read_coordinate_problem(text):
    if not any(word in text for word in ('사분면', '대칭', '축')):
        return None
    try:
        body = _text(text)
        if match := re.fullmatch(
            rf'(?:좌표평면에서\s*)?([xy])\s*축\s*위에\s*있고\s*[,]?\s*\1\s*좌표가\s*([^가-힣]+?)\s*인\s*점\s*'
            rf'(?:의\s*)?좌표(?:를\s*{_END}|는)', body,
        ):
            axis, coordinate = match.groups()
            given = _numbers((coordinate,))[0]
            pair = (given, 0) if axis == 'x' else (0, given)
            return CoordinateProblem(text, AXIS_POINT_TYPE, pair, (axis, given))
        if reflection := _reflection(text, body):
            return reflection
        if signs := _read_signs(text, body):
            return signs
        if match := re.fullmatch(rf'(?:좌표평면에서\s*)?점\s*{_PAIR}\s*{_ASK_QUADRANT}', body):
            values = _numbers(match.groups())
            return CoordinateProblem(text, QUADRANT_TYPE, (_quadrant(tuple(map(_sign, values))),), values)
    except (ValueError, ZeroDivisionError):
        pass
    return None


def coordinate_choice(prefix, part):
    if '사분면' not in prefix:
        return None
    if re.fullmatch(r'다음\s*점(?:이\s*속하는\s*사분면을\s*구하여라|은\s*(?:각각\s*)?제\s*몇\s*사분면\s*위의\s*점인지\s*써라)', prefix.strip().rstrip('.。')):
        return f'점 {part.strip().strip("$")}은 제 몇 사분면인지 구하여라.'
    try:
        normalized = _text(prefix)
        header = re.fullmatch(r'(.*?)\s*다음\s*점은\s*제\s*몇\s*사분면\s*위에\s*있는지\s*말하여라', normalized, re.S)
    except _ExpressionIssue:
        return None
    if header:
        return f'{header[1]} 점 {part.strip()}은 제 몇 사분면인지 구하여라.'
    return None


def check_coordinate_step(problem, text):
    text = re.sub(r'^답\s*[:：]?\s*', '', _text(text))
    answers = problem.answers
    if problem.type_code in {QUADRANT_TYPE, SIGNS_TYPE}:
        if len(answers) == 1:
            match = re.fullmatch(rf'(?:{_QUADRANT}|([1-4]))', text)
            if match:
                actual = (int(match[1] or match[2]),)
            elif re.fullmatch(r'(?:(?:어느\s*)?사분면에(?:도)?\s*속하지\s*않(?:음|아요|는다)|[xy]\s*축\s*위|원점)', text):
                axis = ('원점' if problem.type_code == QUADRANT_TYPE and problem.givens == (0, 0) else
                        'x축위' if problem.type_code == QUADRANT_TYPE and problem.givens[1] == 0 else 'y축위')
                actual = (0,) if '사분면' in text or re.sub(r'\s+', '', text) == axis else (-1,)
            elif problem.type_code == QUADRANT_TYPE and (sign := re.fullmatch(r'([xy])\s*([<>=])\s*0', text)):
                match_sign = _sign(problem.givens['xy'.index(sign[1])]) == {'<': -1, '>': 1, '=': 0}[sign[2]]
                return match_sign, False, 'coordinate_sign_checked', COORDINATE_HELP[problem.type_code]
            else:
                raise _ExpressionIssue('coordinate_notation', problem.instruction)
        else:
            values = re.fullmatch(r'(양수|음수|[+<>-])\s*[,，]\s*(양수|음수|[+<>-])', text)
            if not values:
                raise _ExpressionIssue('coordinate_notation', problem.instruction)
            actual = tuple(1 if value in ('+', '양수', '>') else -1 for value in values.groups())
    elif problem.expression:
        bindings = dict(problem.bindings)
        if match := re.fullmatch(r'([a-z])\s*=\s*(.+)', text):
            if match[1] not in bindings:
                raise _ExpressionIssue('coordinate_notation', problem.instruction)
            matches = _numbers((match[2],))[0] == bindings[match[1]]
            return matches, False, 'coordinate_component_checked', COORDINATE_HELP[problem.type_code]
        parts = text.split('=')
        left = _bound_value(parts[0], bindings) if set(re.findall('[a-z]', parts[0])) <= set(bindings) else None
        if left != answers[0]:
            return False, False, 'coordinate_value_changed', COORDINATE_HELP[problem.type_code]
        if len(parts) == 1 and re.search('[a-z]', text):
            return True, False, 'coordinate_expression_checked', COORDINATE_HELP[problem.type_code]
        actual = _numbers(parts[1:]) if len(parts) > 1 else (left,)
        if len(actual) > 1:
            actual = (answers[0],) if all(value == answers[0] for value in actual) else ()
    else:
        pair = re.fullmatch(_PAIR, text)
        if not pair:
            raise _ExpressionIssue('coordinate_notation', problem.instruction)
        actual = _numbers(pair.groups())
    correct = actual == answers
    return correct, correct, 'verified_coordinate' if correct else 'coordinate_value_changed', COORDINATE_HELP[problem.type_code]


def coordinate_help(problem, action):
    guide = COORDINATE_HELP[problem.type_code]
    if action != 'answer':
        return guide
    if problem.type_code in {QUADRANT_TYPE, SIGNS_TYPE}:
        if len(problem.answers) == 1:
            number = problem.answers[0]
            answer = f'제{number}사분면이에요.' if number else '사분면에 속하지 않아요.'
        else:
            x, y = ('양수' if n > 0 else '음수' for n in problem.answers)
            answer = f'x좌표의 부호는 {x}, y좌표의 부호는 {y}예요.'
    elif problem.expression:
        given = ', '.join(f'{name}={value}' for name, value in problem.bindings)
        answer = f'{given}이므로 {problem.expression}의 값은 {problem.answers[0]}이에요.'
    else:
        x, y = problem.answers
        point = '점' if problem.type_code == AXIS_POINT_TYPE else '대칭인 점'
        answer = f'{point}의 좌표는 ({x}, {y})예요.'
    return f'{answer} {guide}'
