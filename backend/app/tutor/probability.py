"""Exact counts for bounded, equiprobable middle-school experiments."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from fractions import Fraction
from itertools import accumulate, permutations, product
from math import isqrt, prod
from operator import eq, ge, gt, itemgetter, le, lt

from .formula_text import split_top_level, top_level_separators, unwrap_parentheses
from .step_verifier import MAX_TEXT, expression_value, normalize_math_text
from .unit_type_matcher import canonical


FAVORABLE_COUNT = '8209002'
DICE_OUTCOMES = '8209009'
ORDERED_COUNT = '8209012'
DIGIT_CARD_COUNT = '8209019'
BASIC_PROBABILITY = '8209032'
COMPLEMENT = '8209044'
INDEPENDENT_EVENTS = '8209055'

PROBABILITY_TYPES = {
    FAVORABLE_COUNT: ('조건을 만족하는 경우의 수', '조건에 맞는 결과를 하나씩 나열하거나, 서로 겹치지 않는 경우로 나누어 세어 보세요.'),
    DICE_OUTCOMES: ('주사위 눈의 조건을 만족하는 경우의 수',
                    '주사위가 두 개면 어느 주사위의 눈인지 구분하고, 두 조건을 모두 만족한 결과는 한 번만 세어 보세요.'),
    ORDERED_COUNT: ('여러 시행의 경우의 수', '각 시행을 순서대로 구분하고, 가능한 결과를 빠짐없이 짝지어 보세요.'),
    DIGIT_CARD_COUNT: ('0이 포함된 카드로 여러 자리 수 만들기',
                       '맨 앞자리에 0을 두지 않고, 한 번 뽑은 카드는 다시 쓸 수 있는지 확인해 보세요.'),
    BASIC_PROBABILITY: ('경우의 수로 확률 구하기', '가능한 전체 결과 수와 조건에 맞는 결과 수를 각각 구해 보세요.'),
    COMPLEMENT: ('여사건으로 확률 구하기', '반대 사건이 일어나는 결과를 세고, 그 확률을 1에서 빼 보세요.'),
    INDEPENDENT_EVENTS: ('독립인 두 사건이 모두 일어날 확률', '각 시행의 확률을 따로 구하고, 두 조건이 동시에 성립하는 확률을 생각해 보세요.'),
}

_SIZES = dict(zip('한 두 세 네 다섯 여섯'.split(), range(1, 7)))
_COUNT = r'[1-9][0-9]{0,2}'
_NATURAL = rf'(?:0|{_COUNT})'
_UNEVEN = re.compile(r'불공정|치우|가중|조작|서로독립이아닌|편향|다른확률로|각면의확률이서로다른')
_COUNTING_TYPES = {FAVORABLE_COUNT, DICE_OUTCOMES, ORDERED_COUNT, DIGIT_CARD_COUNT}
_CARD_AMOUNT = r'(?:[2-9]|10|두|세|네|다섯|여섯|일곱|여덟|아홉|열)'
_CARD_DIGITS = r'(?:(?P<digits>\d(?:,\d){1,9})|0(?:부터|에서)(?P<last>[1-9])까지)'
_CARD_SETUP = (
    rf'(?:숫자)?{_CARD_DIGITS}(?:의숫자|의번호)?(?:이|가|의)?(?:각각)?(?:적힌|써넣은)?'
    rf'(?:(?P<size>{_CARD_AMOUNT})장의?)?카드(?:중에서|에서|중)'
)
_CARD_DRAW = re.compile(
    rf'{_CARD_SETUP}(?:서로다른)?(?P<draw>{_CARD_AMOUNT})장(?:을)?뽑아(?:만들수있는)?'
    r'(?P<restriction>\d{1,3}(?:이상|이하|초과|미만)인)?'
    rf'(?P<places>{_CARD_AMOUNT})자리(?:의)?(?:양의)?(?:정수|자연수)'
    r'(?:(?:를)?만들때[,.:]?|중(?:에서)?)?(?P<condition>.*?)(?:의)?(?:경우의수|개수)$'
)
_CARD_AMOUNTS = {**_SIZES, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}
_DEVICE = re.compile(
    rf'(?:(?:눈이|면에)?1부터(?P<faces>{_COUNT})까지(?:의수|의숫자)?(?:가)?적힌)?'
    rf'(?:공정한|서로다른|정육면체|정십이면체)*(?P<kind>동전|주사위)'
    rf'(?:(?P<copies>{_COUNT})개)?'
)
_DIE_FACES = {'정사면체': 4, '정육면체': 6, '정팔면체': 8, '정십이면체': 12}
_COUNTING_DICE = re.compile(
    rf'(?:(?:각)?면에1(?:부터|에서)(?P<faces>{_COUNT})까지의(?:수|숫자|자연수)가(?:각각)?적(?:힌|혀있는))?'
    rf'(?:서로다른|공정한)*(?:(?P<before>[12])개의|(?P<word>한|두))?'
    rf'(?:(?P<shape>{"|".join(_DIE_FACES)})(?:모양의)?)?(?:서로다른|공정한)*'
    rf'주사위(?:(?P<after>[12])개)?(?P<labels>[A-Z](?:,[A-Z])?)?'
)
_DICE_AGGREGATE = re.compile(r'(?:나온|나오는)?(?:두)?(?:주사위의)?(?:눈(?:의수)?|수)의?(합|곱|차)(?:이|가|은)(.+)')
_DICE_ENDING = re.compile(r'(?:이되는|가되는|인|일|나오는|나올)$')
_TASK = re.compile(r'(?:(?:을|를)?(?:구하(?:여라|라|시오|세요)|구해보세요)|(?:은|는)얼마인가)[.?!]?$')
_EXPERIMENT = re.compile(r'(?:를|을)?(?:차례로|동시에|함께)?(?:(?P<repeats>[1-6])번)?'
                         r'(?:씩)?(?:던졌을때|던질때|던져서|던지는경우|(?P<statement>던진다\.))[,.:]?')
_REPEATED_COIN_NOTES = re.compile(
    r'^(?:(?:동전은공정하다|(?:동전은공정(?:하고|하며),?)?각시행(?:은|이)서로(?:독립이다|영향을주지않는다))\.){1,2}'
)
_COMPARISON = {'이상': ge, '이하': le, '초과': gt, '미만': lt}
_COIN_COUNT = (rf'(?P<bound>정확히|적어도)?(?P<n>{_NATURAL})(?:개|번)'
               r'(?P<comparison>이상|이하|초과|미만)?(?P<only>만)?')
_COIN_FACES = {'앞': 1, '뒤': 0, '뒷': 0}
_WHOLE = ('전체', '전체경우', '전체경우의수', '모든경우의수', '가능한모든경우의수')
_FAVORABLE = ('조건에맞는경우', '조건에맞는경우의수', '유리한경우의수', '해당경우의수', '사건의경우의수')
_OPPOSITE = ('여사건', '여사건의경우의수', '반대경우의수', '반대사건의경우의수')
_ANSWER_LABELS = ('답', '확률', '경우의수', '정답')
_COUNT_LABELS = {
    **dict.fromkeys(_WHOLE, 'total'), **dict.fromkeys(_FAVORABLE, 'favorable'), **dict.fromkeys(_OPPOSITE, 'complement'),
}
_COUNT_HINTS = {
    'total': '각 시행에서 가능한 결과를 구하고 전체 경우의 수를 다시 세어 보세요.',
    'favorable': '조건에 맞는 결과만 순서를 구분해 다시 세어 보세요.',
    'complement': '반대 사건에 해당하는 결과를 다시 세어 보세요.',
}
_EXPLANATION = '전체 경우의 수와 조건에 맞는 경우의 수를 식이나 나열로 보여 주세요.'
_MISSING = '동전이나 주사위의 개수·시행 횟수와 조건에 맞는 결과가 무엇인지 원문에서 확인해 주세요.'
_OUTCOME = r'[\d앞뒤뒷면]+'
_CONTAINER = r'(?:상자|주머니|봉투)'
_CONTAINER_LABEL = rf'(?:{_CONTAINER}[A-Z]|[A-Z](?:{_CONTAINER})?)'
_UNIFORM_CHOICE = r'(?:무작위로|임의로|균등하게|(?:같은|동일한|동등한|똑같은|균등한)확률로)'
_COLORS = {word: aliases[0] for aliases in (
    ('빨간', '빨간색', '빨강', '붉은'), ('흰', '흰색', '하얀'), ('검은', '검은색', '검정', '검정색'),
    ('파란', '파란색', '파랑', '푸른'), ('노란', '노란색', '노랑'), ('초록', '초록색', '녹색'),
) for word in aliases}
_COLOR = '|'.join(_COLORS)
_TWO_COLORS = re.compile(
    rf'(?P<first>{_COLOR})(?P<item>공|구슬)(?P<a>{_COUNT})개[와과,]'
    rf'(?P<second>{_COLOR})(?P=item)(?P<b>{_COUNT})개가(?:들어)?있는(?:상자|주머니)에서'
    rf'(?P<before>{_UNIFORM_CHOICE})?(?P=item)(?:1개|하나)를(?(before)|{_UNIFORM_CHOICE})'
    rf'(?:뽑을|꺼낼)때,?(?P<target>{_COLOR})(?P=item)[이가](?:나올|나오는|뽑힐)'
)
_PICK_ONE = rf'(?:하나|1개|한{_CONTAINER})'
_CONTAINER_CHOICE = re.compile(
    rf'(?:{_UNIFORM_CHOICE})?(?:먼저)?(?P<count>두|세|네|다섯|여섯|[2-9]개(?:의)?)?'
    rf'(?P<group>{_CONTAINER}(?:들|[2-9]개|[A-Z](?:[와과,]{_CONTAINER_LABEL})*)?'
    rf'|{_CONTAINER_LABEL}(?:[와과,]{_CONTAINER_LABEL})+)'
    rf'(?:중(?:에서)?|가운데|에서)?(?:먼저|{_UNIFORM_CHOICE})*{_PICK_ONE}(?:를|을)?'
    rf'(?:먼저|{_UNIFORM_CHOICE})*(?:고른|고르|골라|선택|뽑[은고아는])'
)
_ITEM_DRAW = re.compile(
    rf'(?:(?:그|고른|선택한|선택된|뽑은)?{_CONTAINER}(?:안)?|그안)(?:에서|으로부터)'
    r'[^.!?;]{0,40}?(?:꺼[내낸낼냈]|뽑)'
)
_PICK_PROBABILITY = r'(?:고를|선택할|뽑을)확률(?:은|는|이|가|=)'
_RATIONAL_WEIGHT = r'[+-]?\d+/\d+'
_PROBABILITY_NUMBER = rf'(?:{_RATIONAL_WEIGHT}|\({_RATIONAL_WEIGHT}\)|[+-]?\d+(?:\.\d+)?%?)'
_CONTAINER_PROBABILITY = re.compile(
    rf'(?P<labels>{_CONTAINER_LABEL}(?:[와과,]{_CONTAINER_LABEL})*)(?:를|을)?{_PICK_PROBABILITY}'
    rf'(?:각각)?(?P<values>{_PROBABILITY_NUMBER}(?:(?:,|와|과){_PROBABILITY_NUMBER})*)(?!\d|/|\.\d)'
)
_EQUAL_CONTAINER_PROBABILITIES = re.compile(
    rf'{_CONTAINER}(?:를|을)?{_PICK_PROBABILITY}(?:모두|서로)?(?:같다|동일하다|동등하다)'
)
_CONDITIONAL_CONTAINER = re.compile(
    rf'{_CONTAINER_LABEL}(?:를|을)?(?:(?:골랐|선택했|뽑았)(?:다는조건에서|을때|다면)'
    r'|(?:고른|선택한|뽑은)(?:경우|때))'
)


def _normalize(text):
    # 띄어 쓴 숫자를 이어 붙이면 OCR에서 빠진 기호나 조건을 추측하게 된다.
    text = re.sub(r'(?<=\d)\s+(?=\d)', '?', text)
    text = re.sub(r'(한|두|세|네|다섯|여섯)\s*(?=개|번(?!째))', lambda m: str(_SIZES[m[1]]), text)
    return canonical(text).strip('.').replace('，', ',').replace('공평한', '공정한')


def _devices(text):
    parts = re.split(r'(?<=[개전위])(?:와|과|,)', text)
    devices = []
    for part in parts:
        match = _DEVICE.fullmatch(part)
        if match is None:
            return None
        kind = match['kind']
        copies = int(match['copies'] or 1)
        faces = int(match['faces'] or (12 if '정십이면체' in part else 6))
        shape_counts = {count for shape, count in (('정육면체', 6), ('정십이면체', 12)) if shape in part}
        if (not 1 <= copies <= 6 or not 2 <= faces <= 20 or shape_counts - {faces}
                or (kind == '동전' and (match['faces'] or shape_counts))):
            return None
        values = (0, 1) if kind == '동전' else tuple(range(1, faces + 1))
        devices.extend([(kind, values)] * copies)
    return tuple(devices)


def _counting_dice_devices(text):
    if not (match := _COUNTING_DICE.fullmatch(text)):
        return None
    labels = match['labels'].split(',') if match['labels'] else []
    sizes = {int(count) for count in (match['before'], match['after'], _SIZES.get(match['word']), len(labels)) if count}
    if len(sizes) > 1 or len(labels) != len(set(labels)):
        return None
    copies = sizes.pop() if sizes else 1
    shape = _DIE_FACES.get(match['shape'])
    faces = int(match['faces']) if match['faces'] else shape or 6
    if not 2 <= faces <= 20 or shape and shape != faces:
        return None
    return _devices(f'1부터{faces}까지의수가적힌주사위{copies}개')


def _number_rule(text):
    text = re.sub(r'(?:인눈|인수|인숫자|인|의눈|의수|의숫자)$', '', text)
    if text in {'홀수', '짝수'}:
        return lambda value: value % 2 == (text == '홀수')
    if text == '소수':
        return lambda value: value >= 2 and all(value % divisor for divisor in range(2, isqrt(value) + 1))
    if text in {'제곱수', '완전제곱수'}:
        return lambda value: isqrt(value) ** 2 == value
    if match := re.fullmatch(rf'({_NATURAL})(?:의)?(배수|약수|{"|".join(_COMPARISON)})', text):
        number, mode = int(match[1]), match[2]
        if mode == '배수':
            return lambda value: value % number == 0 if number else value == 0
        if mode == '약수':
            return lambda value: value > 0 and number % value == 0
        return lambda value: _COMPARISON[mode](value, number)
    if re.fullmatch(rf'{_NATURAL}(?:(?:또는|이거나|,){_NATURAL})*', text):
        choices = {int(number) for number in re.findall(r'\d+', text)}
        return choices.__contains__
    return None


def _die_clause(text):
    return re.fullmatch(r'(?:주사위(?:에서는|에서|는|의)?)?(?:나온눈(?:이|의)?|눈(?:이|의)?)?'
                        r'(.+?)(?:인눈|의눈|인수|의수)?(?:가|이)?(?:나오(?:는|고)|나올|나온|이(?:고|다|는)|인|일)?', text)


def _absolute_difference(outcome):
    return abs(outcome[0] - outcome[1])


def _dice_count_clauses(devices, condition):
    if len(devices) > 2 or any(kind != '주사위' for kind, _ in devices):
        return ()
    if len(devices) == 2 and (aggregate := _DICE_AGGREGATE.fullmatch(condition)):
        operation, formula = aggregate.groups()
        expression = {'합': sum, '곱': prod, '차': _absolute_difference}[operation]
        formula = _DICE_ENDING.sub('', formula)
    elif len(devices) == 1:
        condition = re.sub(r'^(?:(?:윗면|바닥면)에)?(?:나온)?(?:눈(?:의수)?|수)(?:가|이|는)', '', condition)
        if not (face := _die_clause(condition)) or not re.search(r'또는|이거나', face[1]):
            return ()
        expression, formula = itemgetter(0), face[1]
    else:
        return ()
    parts = re.split(r'또는|이거나', formula)
    clauses = tuple(_number_rule(part) for part in parts)
    if len(clauses) > 2 or any(rule is None for rule in clauses):
        return ()
    return tuple(lambda outcome, rule=rule: rule(expression(outcome)) for rule in clauses)


def _signed_count_terms(text, sign=1):
    text = unwrap_parentheses(text)
    start, direction = 0, sign
    for index in top_level_separators(text, '+-'):
        yield from _signed_count_terms(text[start:index], direction)
        direction = sign if text[index] == '+' else -sign
        start = index + 1
    tail = text[start:]
    if start:
        yield from _signed_count_terms(tail, direction)
    elif re.fullmatch(_NATURAL, tail):
        yield sign, int(tail)
    else:
        raise ValueError('Expected an explicit count')


def _union_addends(text):
    if '+' not in text:
        return None
    try:
        terms = tuple(_signed_count_terms(text))
    except ValueError:
        return None
    positive = sorted(count for sign, count in terms if sign > 0)
    negative = [count for sign, count in terms if sign < 0]
    if len(positive) == 2 and len(negative) <= 1:
        return positive, negative[0] if negative else None
    return None


def _conflicting_coin_count(match):
    bound, comparison, only = match['bound'], match['comparison'], match['only']
    return ((comparison is not None and (bound == '정확히' or only is not None))
            or (bound == '적어도' and (comparison not in (None, '이상') or only is not None)))


def _event_clause(devices, text):
    coin = tuple(index for index, (kind, _) in enumerate(devices) if kind == '동전')
    die = tuple(index for index, (kind, _) in enumerate(devices) if kind == '주사위')
    if coin and (match := re.fullmatch(
            rf'(?:동전(?:에서는|은|의)?)?(?P<all>모두|전부)?(?P<face>[앞뒤뒷])면(?:이|만|은)?'
            rf'(?:{_COIN_COUNT})?(?:가|이)?(?:나오(?:는|고)|나올|나온|인|일)?', text)):
        if len(coin) > 1 and not (match['n'] or match['all']):
            return None
        bound, comparison = match['bound'], match['comparison']
        if _conflicting_coin_count(match):
            return None
        if match['all'] and match['n'] and (int(match['n']) != len(coin) or comparison or bound == '적어도'):
            return None
        n = int(match['n'] or (len(coin) if match['all'] else 1))
        comparison = comparison or ('이상' if bound == '적어도' else None)
        comparator = _COMPARISON.get(comparison, eq)
        face = _COIN_FACES[match['face']]
        return lambda outcome: comparator(sum(outcome[index] == face for index in coin), n)
    if not die:
        return None
    if (match := re.fullmatch(r'(?:나온)?(?P<arity>두|세|2개|3개|모든)?(?:주사위의)?'
                              r'(?:눈(?:의수)?(?:이|가)?)?(?:모두|서로)*'
                              r'(?:다른|다를|같은|같을)(?:눈(?:이|의)?(?:나올|나오는))?', text)) and len(die) >= 2:
        if {'두': 2, '2개': 2, '세': 3, '3개': 3}.get(match['arity'], len(die)) != len(die):
            return None
        same = '같' in text
        return lambda outcome: len({outcome[index] for index in die}) == (1 if same else len(die))
    if len(die) == 2 and re.fullmatch(r'첫번째(?:에나온)?눈[이가]두번째(?:에나온)?눈보다(?:작은|작을|큰|클)', text):
        compare = lt if '작' in text else gt
        return lambda outcome: compare(outcome[die[0]], outcome[die[1]])
    if match := re.fullmatch(r'(?:나온)?(?P<arity>두|세|2개|3개|모든)?'
                            r'(?:주사위의)?(?:눈|수)(?:의)?(?P<operation>합|곱)(?:이|은|가)(?P<condition>.+?)(?:인|일)', text):
        if {'두': 2, '2개': 2, '세': 3, '3개': 3}.get(match['arity'], len(die)) != len(die):
            return None
        if rule := _number_rule(match['condition']):
            combine = sum if match['operation'] == '합' else prod
            return lambda outcome: rule(combine(outcome[index] for index in die))
    if match := re.fullmatch(r'(첫|두|세|네)번째(?:에나온)?눈(?:은|이|의)?(.+)', text):
        numbered = ('첫', '두', '세', '네').index(match[1])
        clause = _die_clause(match[2])
        if numbered < len(die) and clause and (rule := _number_rule(clause[1])):
            return lambda outcome: rule(outcome[die[numbered]])
    if match := _die_clause(text.removeprefix('모두')):
        if (rule := _number_rule(match[1])) and (len(die) == 1 or text.startswith('모두')):
            return lambda outcome: all(rule(outcome[index]) for index in die)
    return None


def _event(devices, condition):
    condition = re.sub(rf'^적어도({_NATURAL})(개|번)[은는이가]([앞뒤뒷]면)(?:이|은)?', r'\3이적어도\1\2', condition)
    condition = re.sub(r'^(?:동전은)?([앞뒤뒷]면)(?:이|은)?(모두|전부)', r'\2\1이', condition)
    condition = re.sub(r'^처음(?:에나온눈의수(?:는|가)|에는)', '첫번째눈은', condition)
    condition = re.sub(r'(?:두번째나온눈의수(?:는|가)|나중에는)', '두번째눈은', condition)
    condition = condition.replace('눈의수가될', '눈이될').replace('소수가될', '소수일')
    if condition in {'전체', '모든', ''}:
        return lambda _: True
    if (re.fullmatch(r'(?:모두|나온면이모두)(?:같은|같을)(?:면이나오는|면이나올)?', condition)
            and all(kind == '동전' for kind, _ in devices)):
        return lambda outcome: len(set(outcome)) == 1
    if rule := _event_clause(devices, condition):
        return rule
    # '이고'의 '이'가 수의 조사인 경우도 있어 전체 절부터 검사한다.
    for match in re.finditer(r'이고동시에|인동시에|이고|나오고|이며', condition):
        first = condition[:match.start()] + ('나올' if match[0] == '나오고' else '인')
        second = condition[match.end():].lstrip(',')
        left, right = _event_clause(devices, first), _event_clause(devices, second)
        if left is not None and right is not None:
            return lambda outcome: left(outcome) and right(outcome)
    return None


def _factorizations(devices, favorable):
    """Project events onto individual trials and device groups with exact product counts."""
    if not favorable:
        return ()
    by_kind = {}
    for index, (kind, _) in enumerate(devices):
        by_kind.setdefault(kind, []).append(index)
    groupings = (tuple((index,) for index in range(len(devices))), tuple(map(tuple, by_kind.values())))
    results = []
    for grouping in dict.fromkeys(groupings):
        factors = tuple(
            (len({tuple(outcome[i] for i in indices) for outcome in favorable}),
             prod(len(devices[i][1]) for i in indices))
            for indices in grouping
        )
        if prod(count for count, _ in factors) == len(favorable):
            results.append(factors)
    return tuple(results)


@dataclass(frozen=True)
class ProbabilityProblem:
    source_text: str
    type_code: str
    devices: tuple
    favorable: tuple
    total: int
    factorizations: tuple = ()
    union_counts: tuple = ()

    instruction = '조건을 만족하는 경우를 어떻게 셌는지와 답을 적어 주세요.'
    unreadable_step = '전체 경우의 수, 조건에 맞는 경우의 수, 계산식을 한 줄씩 적어 주세요.'

    @property
    def count(self):
        return len(self.favorable)

    @property
    def answer(self):
        return self.count if self.type_code in _COUNTING_TYPES else Fraction(self.count, self.total)

    @cached_property
    def key(self):
        # Reordering distinct device kinds preserves the experiment. Trial order within each kind does not.
        indices = sorted(range(len(self.devices)), key=lambda index: self.devices[index][0])
        devices = tuple(self.devices[index] for index in indices)
        favorable = tuple(sorted(tuple(outcome[index] for index in indices) for outcome in self.favorable))
        return self.type_code, devices, favorable

    def is_work(self, text):
        return bool(re.search(r'\d', text) or re.fullmatch(r'\s*[앞뒤뒷면,;()\-\s]+\s*', text))

    def _enumerated(self, text):
        """Ordered tuples are evidence only when exactly the favorable outcomes were listed."""
        flat = text.strip('{}')
        if self.type_code == DIGIT_CARD_COUNT:
            values = unwrap_parentheses(flat)
            if re.fullmatch(r'\d+(?:[,;]\d+)+', values):
                entries = re.split(r'[,;]', values)
                if any(len(entry) > 1 for entry in entries):
                    listed = [tuple(map(int, entry)) for entry in entries]
                    return len(listed) == self.count and set(listed) == set(self.favorable)
        if len(self.devices) == 1 and (re.fullmatch(rf'{_OUTCOME}(?:[,;]{_OUTCOME})+', flat)
                                       or re.fullmatch(rf'\{{{_OUTCOME}\}}', text)):
            entries = re.split(r'[,;]', flat)
        else:
            entries = re.findall(r'\(([\d,앞뒤뒷면]+)\)', text)
            if entries and len(entries) == 1 and ',' not in entries[0] and not text.startswith('{'):
                return None
            if not entries or re.sub(r'\([\d,앞뒤뒷면]+\)|[,;{}]', '', text):
                return None
        listed = []
        for entry in entries:
            parts = entry.split(',')
            if len(parts) != len(self.devices):
                return None
            outcome = []
            for part, (kind, _) in zip(parts, self.devices):
                part = part.removesuffix('면')
                if kind == '동전' and part in _COIN_FACES:
                    outcome.append(_COIN_FACES[part])
                elif part.isdecimal():
                    outcome.append(int(part))
                else:
                    return None
            listed.append(tuple(outcome))
        return len(listed) == self.count and set(listed) == set(self.favorable)

    def _counting_formula(self, text, *, opposite=False):
        if not opposite and self.union_counts and (union := _union_addends(text)):
            left, right, both = self.union_counts
            counts, overlap = union
            if overlap is not None:
                return counts == sorted((left, right)) and overlap == both
            return counts in (sorted((left, right - both)), sorted((left - both, right)))
        favorable = self.favorable
        factorizations = self.factorizations
        if opposite:
            excluded = set(favorable)
            favorable = tuple(outcome for outcome in product(*(values for _, values in self.devices))
                              if outcome not in excluded)
            factorizations = _factorizations(self.devices, favorable)
        factors = _integer_terms(_expand_powers(text), '*')
        if factors is not None and any(
            1 < len(factors) <= len(grouping) and _without_ones(factors) == _without_ones(n for n, _ in grouping)
            for grouping in factorizations
        ):
            return True
        addends = _integer_terms(text, '+') if self.type_code != DICE_OUTCOMES or len(self.devices) > 1 else None
        if addends is None:
            return False
        parts = sorted(addends)
        if any(parts == sorted(Counter(outcome[index] for outcome in favorable).values())
               for index in range(len(self.devices))):
            return True
        if opposite and all(kind == '동전' for kind, _ in self.devices):
            by_heads = Counter(map(sum, favorable))
            counts = [by_heads[heads] for heads in sorted(by_heads)]
            return parts == sorted(counts) or (len(parts) == 2 and any(
                parts == sorted((left, len(favorable) - left)) for left in accumulate(counts[:-1])
            ))
        return False

    def _grounded_fraction(self, text):
        text = unwrap_parentheses(text)
        opposite = text.startswith('1-')
        count = self.total - self.count if opposite else self.count
        parts = _division_parts(text.removeprefix('1-'))
        if parts is None or _ratio(parts) != (count, self.total):
            return False
        numerator, denominator = map(unwrap_parentheses, parts)
        reduced = self.answer.numerator, self.answer.denominator
        if numerator.isdecimal() and denominator.isdecimal() and (opposite or (count, self.total) != reduced):
            return True
        # The denominator can show how many outcomes each trial contributes.
        factors = _expand_powers(denominator).replace('(', '').replace(')', '')
        total_factors = _integer_terms(factors, '*')
        return ((total_factors is not None and sorted(total_factors) == sorted(len(values) for _, values in self.devices))
                or self._counting_formula(numerator, opposite=opposite))

    def _event_product(self, text):
        if self.type_code != INDEPENDENT_EVENTS:
            return None
        factors = [_ratio(_division_parts(part)) for part in split_top_level(unwrap_parentheses(text), '*')]
        if len(factors) < 2 or any(ratio is None for ratio in factors):
            return None
        actual = sorted(Fraction(*ratio) for ratio in factors)
        return any(actual == sorted(Fraction(*ratio) for ratio in grouping) for grouping in self.factorizations)

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT or re.search(r'\d\s+\d', text):
            raise ValueError('Probability step is too long or has joined numbers')
        text = normalize_math_text(canonical(text)).replace('·', '*').replace(':', '=').removesuffix('.')
        label, equal, remainder = text.partition('=')
        if not equal or label not in _COUNT_LABELS and label not in _ANSWER_LABELS:
            remainder = text.removeprefix('답=').removeprefix('답')
            label = ''
        if (label in _FAVORABLE or not label) and (enumeration := self._enumerated(remainder)) is not None:
            if enumeration:
                resolved.update({'favorable', 'counting_evidence'})
                return True, False, 'probability_enumerated', '조건을 만족하는 결과를 빠짐없이 적었어요.'
            return False, False, 'probability_favorable', _COUNT_HINTS['favorable']
        sides = remainder.split('=')
        if label in _COUNT_LABELS or self.type_code in _COUNTING_TYPES:
            sides = [re.sub(r'(?:가지|개)$', '', side) for side in sides]
        elif label == '경우의수':
            raise ValueError('A probability is not a count')
        if len(sides) > 6:
            raise ValueError('Too many equalities')
        values = [_value(side) for side in sides]
        if key := _COUNT_LABELS.get(label):
            expected = {'total': self.total, 'favorable': self.count, 'complement': self.total - self.count}[key]
            if any(value != expected for value in values):
                return False, False, 'probability_' + key, _COUNT_HINTS[key]
            if key == 'favorable' and self._wrong_union_counts(sides):
                return False, False, 'probability_union_count', PROBABILITY_TYPES[DICE_OUTCOMES][1]
            resolved.add(key)
            if (self.type_code in _COUNTING_TYPES and (key == 'favorable' or key == 'total' and self.count == self.total)
                    and any(self._counting_formula(side) for side in sides)):
                resolved.add('counting_evidence')
                return True, True, 'probability_result_checked', '조건에 맞는 경우의 수와 계산 결과가 맞아요.'
            return True, False, 'probability_' + key + '_checked', '조건에 맞게 경우의 수를 셌어요.'
        if any(value != self.answer for value in values):
            return False, False, 'probability_result', '전체 결과와 조건에 맞는 결과를 구분해 계산식을 확인해 보세요.'
        if self._wrong_union_counts(sides):
            return False, False, 'probability_union_count', PROBABILITY_TYPES[DICE_OUTCOMES][1]
        if self.type_code in _COUNTING_TYPES:
            grounded = 'counting_evidence' in resolved or any(self._counting_formula(side) for side in sides)
        else:
            products = [self._event_product(side) for side in sides]
            if False in products and True not in products:
                return False, False, 'probability_independent_factors', PROBABILITY_TYPES[INDEPENDENT_EVENTS][1]
            grounded = (True in products or any(self._grounded_fraction(side) for side in sides)
                        or ('total' in resolved and bool({'favorable', 'complement'} & resolved)))
        if require_reasoning and not grounded:
            message = self.unreadable_step if self.type_code == DIGIT_CARD_COUNT else _EXPLANATION
            return True, False, 'probability_reasoning_required', message
        return True, True, 'probability_result_checked', '조건에 맞는 경우의 수와 계산 결과가 맞아요.'

    def _wrong_union_counts(self, sides):
        return bool(self.union_counts) and any(
            _union_addends(side) and not self._counting_formula(side) for side in sides)

    def help(self, verification, action):
        if action == 'answer':
            counts = f'전체 {self.total}가지 중 조건을 만족하는 경우는 {self.count}가지예요.'
            if self.type_code in _COUNTING_TYPES:
                return counts
            return f'{counts} 따라서 확률은 {self.count}/{self.total} = {self.answer}예요.'
        if any(step.get('reason_code') == 'probability_reasoning_required'
               for step in (verification or {}).get('steps', [])):
            return _EXPLANATION
        return PROBABILITY_TYPES[self.type_code][1]


@dataclass(frozen=True, kw_only=True)
class SingleBallDraw(ProbabilityProblem):
    target: str
    other: str

    def _is_total_sum(self, value):
        terms = _integer_terms(value, '+')
        return terms is not None and sorted(terms) == sorted((self.count, self.total - self.count))

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT or re.search(r'\d\s+\d', text):
            raise ValueError('Invalid ball draw step')
        value = normalize_math_text(canonical(text)).replace(':', '=').removesuffix('.')
        label, equal, rhs = value.partition('=')
        key = _COUNT_LABELS.get(label) if equal else None
        if equal and (whole := re.fullmatch('전체(공|구슬)?(?:의?수|의?개수)', label)):
            if whole[1] and not self.target.endswith(whole[1]):
                raise ValueError('Count of a different object')
            key = 'total'
        if equal and (color := re.fullmatch(rf'({_COLOR})(공|구슬)(?:의?수|의?개수)?', label)):
            item = _COLORS[color[1]] + color[2]
            if item not in (self.target, self.other):
                raise ValueError('Unknown color or object')
            key = 'favorable' if item == self.target else 'complement'
        if key is None and _integer_terms(label, '+') is not None:
            key, rhs = 'total', value
        if key:
            # An equal sum made from invented group sizes is not the count from the problem.
            sides = [re.sub(r'(?:개|가지)$', '', side) for side in rhs.split('=')]
            if any(not side.isdecimal() and not (key == 'total' and self._is_total_sum(side)) for side in sides):
                raise ValueError('Unverified count calculation')
            tag = {'total': _WHOLE[0], 'favorable': _FAVORABLE[0], 'complement': _OPPOSITE[0]}[key]
            return super().check_step(tag + '=' + rhs, resolved, require_reasoning=require_reasoning)
        if re.search('[,;{}]', value):
            raise ValueError('The balls have no numbered outcomes')
        evidence = resolved.copy()
        for side in (rhs if label in _ANSWER_LABELS else value).split('='):
            parts = _division_parts(side)
            if parts and _ratio(parts) == (self.count, self.total):
                numerator, denominator = map(unwrap_parentheses, parts)
                if numerator.isdecimal() and self._is_total_sum(denominator):
                    evidence.update(('total', 'favorable'))
                elif numerator.isdecimal() and denominator.isdecimal() and 'total' in resolved:
                    evidence.add('favorable')
        return super().check_step(value, evidence, require_reasoning=require_reasoning)

    def help(self, verification, action):
        if action == 'answer':
            return (f'{self.target} {self.count}개와 {self.other} {self.total - self.count}개를 더하면 '
                    f'전체 {self.total}개예요. {self.target}을 뽑을 확률은 {self.count}/{self.total}이에요.')
        return f'두 색의 개수를 더해 분모에 놓고, {self.target}의 개수를 분자에 놓아 볼까요?'


def _expand_powers(text):
    return re.sub(r'([0-9]{1,3})\^(?:\{([2-6])\}|([2-6]))(?!\d)',
                  lambda match: '(' + '*'.join([match[1]] * int(match[2] or match[3])) + ')', text)


def _value(text):
    return expression_value(_expand_powers(text), '')[1]


def _division_parts(text):
    parts = split_top_level(unwrap_parentheses(text), '/')
    return parts if len(parts) == 2 else None


def _ratio(parts):
    if parts is None:
        return None
    try:
        numerator, denominator = map(_value, parts)
    except (ValueError, ArithmeticError):
        return None
    return (int(numerator), int(denominator)) if numerator.denominator == denominator.denominator == 1 and denominator > 0 else None


def _integer_terms(text, operator):
    parts = list(map(unwrap_parentheses, split_top_level(unwrap_parentheses(text), operator)))
    return tuple(map(int, parts)) if len(parts) > 1 and all(part.isdecimal() for part in parts) else None


def _without_ones(numbers):
    return sorted(number for number in numbers if number != 1)


def _card_amount(text):
    return int(text) if text.isdecimal() else _CARD_AMOUNTS[text]


def _digit_cards(source, stem):
    match = _CARD_DRAW.fullmatch(stem)
    if match is None:
        return None
    digits = tuple(map(int, match['digits'].split(','))) if match['digits'] else tuple(range(int(match['last']) + 1))
    places = _card_amount(match['places'])
    if (0 not in digits or len(set(digits)) != len(digits) or not 2 <= places <= min(3, len(digits))
            or places != _card_amount(match['draw']) or match['size'] and _card_amount(match['size']) != len(digits)):
        return None
    condition = re.sub(r'^(?:인수|인정수|인자연수)?중(?:에서)?', '', match['condition'])
    if match['restriction']:
        if condition:
            return None
        condition = match['restriction']
    rule = _number_rule(condition) if condition else lambda number: True
    if rule is None:
        return None
    outcomes = tuple(outcome for outcome in permutations(sorted(digits), places) if outcome[0])
    favorable = tuple(outcome for outcome in outcomes if rule(int(''.join(map(str, outcome)))))
    devices = (('숫자카드', tuple(sorted(digits))),) * places
    uniform_choices = []
    for position in range(places):
        prefixes = {outcome[:position + 1] for outcome in favorable}
        counts = set(Counter(prefix[:-1] for prefix in prefixes).values())
        if len(counts) != 1:
            break
        uniform_choices.append((counts.pop(), len(digits) - position))
    factorizations = (tuple(uniform_choices),) if len(uniform_choices) == places else ()
    return ProbabilityProblem(source, DIGIT_CARD_COUNT, devices, favorable, len(outcomes), factorizations)


def read_probability(text):
    if not isinstance(text, str) or len(text) > 1500 or not re.search(r'확률|경우\s*의\s*수|카드', text):
        return None
    prompt = _normalize(text)
    if _UNEVEN.search(prompt):
        return None
    ask = _TASK.search(prompt)
    if ask is None:
        return None
    stem = prompt[:ask.start()].rstrip('.')
    if '카드' in stem and '자리' in stem:
        return _digit_cards(text, stem)
    ending = re.search(r'(?:의)?(경우의수|확률)$', stem)
    if ending is None:
        return None
    counting = ending[1] == '경우의수'
    body = stem[:ending.start()]
    if not counting and (draw := _TWO_COLORS.fullmatch(body)):
        first, second, target = (_COLORS[draw[key]] + draw['item'] for key in ('first', 'second', 'target'))
        if first == second or target not in (first, second):
            return None
        counts = {first: int(draw['a']), second: int(draw['b'])}
        total = sum(counts.values())
        other = first if target == second else second
        return SingleBallDraw(text, BASIC_PROBABILITY, ((target, tuple(range(total))),),
                              tuple((n,) for n in range(counts[target])), total, target=target, other=other)
    raffle = re.fullmatch(
        rf'(?:(?:총)?({_COUNT})개(?:의)?제비|제비({_COUNT})개)중'
        rf'(?:당첨제비(?:가|는)?({_NATURAL})개|({_NATURAL})개(?:가|는)당첨제비)'
        r'(?:가)?(?:들어있다\.|들어있고|있다\.|있을때[,]?)?(?:이중)?'
        r'(?:무작위로|임의로)1개(?:를)?뽑을때[,]?당첨(?:되는|될)', body)
    if raffle and not counting:
        total, wins = int(raffle[1] or raffle[2]), int(raffle[3] or raffle[4])
        if 0 <= wins <= total:
            return ProbabilityProblem(text, BASIC_PROBABILITY, (('제비', tuple(range(1, total + 1))),),
                                      tuple((value,) for value in range(1, wins + 1)), total)
        return None
    experiment = _EXPERIMENT.search(body)
    if experiment is None:
        return None
    setup = body[:experiment.start()]
    devices = _devices(setup) or (_counting_dice_devices(setup) if counting else None)
    if not devices:
        return None
    condition = body[experiment.end():]
    if experiment['statement']:
        if len(devices) != 1 or devices[0][0] != '동전' or not experiment['repeats']:
            return None
        condition = _REPEATED_COIN_NOTES.sub('', condition, count=1)
    if experiment['repeats']:
        devices *= int(experiment['repeats'])
    total = prod(len(values) for _, values in devices)
    if len(devices) > 6 or total > 2000:
        return None
    condition = condition.removeprefix('나오는')
    complement = re.search(r'(?:이아닌|가아닌|아닌|이아닐|아닐)$', condition)
    if complement:
        condition = condition[:complement.start()].rstrip()
        if condition.endswith(('이상', '이하', '초과', '미만')) or re.search(r'(?:합|곱)[이가은].+', condition):
            condition += '인'
    if not condition and not counting:
        return None
    dice_clauses = _dice_count_clauses(devices, condition) if counting and not complement else ()
    rule = (lambda outcome: any(clause(outcome) for clause in dice_clauses)) if dice_clauses else _event(devices, condition)
    if rule is None:
        return None
    favorable = tuple(outcome for outcome in product(*(values for _, values in devices))
                      if rule(outcome) != bool(complement))
    factorizations = _factorizations(devices, favorable)
    mixed = len({kind for kind, _ in devices}) > 1
    separated = bool(re.search(r'첫번째.*두번째|^모두', condition)) or mixed
    if dice_clauses:
        code = DICE_OUTCOMES
    elif counting:
        code = ORDERED_COUNT if mixed or condition in {'', '전체', '모든'} or '눈보다' in condition else FAVORABLE_COUNT
    elif complement or re.search(r'서로다[를른]', condition):
        code = COMPLEMENT
    elif separated and any(sum(count < total for count, total in factors) >= 2 for factors in factorizations):
        code = INDEPENDENT_EVENTS
    else:
        code = BASIC_PROBABILITY
    union_counts = ()
    if len(dice_clauses) == 2:
        left, right = (sum(clause(outcome) for outcome in favorable) for clause in dice_clauses)
        union_counts = (left, right, left + right - len(favorable))
    return ProbabilityProblem(text, code, devices, favorable, total, factorizations, union_counts)


def _specified_container_probabilities(prompt, selection):
    if re.search(_UNIFORM_CHOICE, selection[0]) or _EQUAL_CONTAINER_PROBABILITIES.search(prompt):
        return True
    labels = set(re.findall(r'[A-Z]', selection['group']))
    count_text = selection['count'] or ''
    number = re.search(r'[2-9](?=개)', count_text or selection['group'])
    count = _SIZES.get(count_text, int(number[0]) if number else len(labels))
    weights = {}
    try:
        for match in _CONTAINER_PROBABILITY.finditer(normalize_math_text(prompt).replace(' ', '')):
            names = re.findall(r'[A-Z]', match['labels'])
            values = re.split(r'[,와과]', match['values'])
            for label, value in zip(names, values, strict=True):
                if labels and label not in labels:
                    continue
                weight = Fraction(value.strip('()%')) / (100 if value.endswith('%') else 1)
                if not 0 <= weight <= 1 or (label in weights and weights[label] != weight):
                    return False
                weights[label] = weight
    except (ValueError, ZeroDivisionError):
        return False
    total = sum(weights.values())
    return (total == 1 and (not count or len(weights) <= count)
            or count >= 2 and len(weights) == count - 1 and total < 1)


def probability_clarification(text):
    if not isinstance(text, str) or len(text) > 1500:
        return None
    if '확률' in text and (selection := _CONTAINER_CHOICE.search(prompt := _normalize(text))):
        question = re.split(r'[?!;]|(?<!\d)\.|\.(?!\d)', prompt.rstrip('.?!;'))[-1]
        probability_requested = '확률' in question and (_TASK.search(question) or question.endswith('확률은'))
        if (probability_requested and (draw := _ITEM_DRAW.search(prompt, selection.end()))
                and not _CONDITIONAL_CONTAINER.search(question)
                and not _specified_container_probabilities(prompt, selection)):
            label = re.search(_CONTAINER, selection['group']) or re.search(_CONTAINER, draw[0])
            name = label[0] if label else '상자'
            return (f'안에서 뽑는 방법만으로는 먼저 {name}를 고르는 확률이 정해지지 않아요. '
                    f'{name}를 고르는 방식이나 각각을 고를 확률이 원문에 있는지 확인해 주세요.')
    if re.search(r'카드.*자리.*(?:개수|경우\s*의\s*수)', text, re.S):
        return '카드에 적힌 숫자, 몇 자리를 만드는지, 같은 카드를 다시 쓸 수 있는지 확인해 주세요.'
    if re.search(r'확률|경우\s*의\s*수', text) and re.search(r'동전|주사위|당첨\s*제비', text):
        prompt = _normalize(text)
        if _UNEVEN.search(prompt):
            return '각 결과가 나올 확률과 시행끼리 서로 영향을 주는지 문제의 조건을 확인해 주세요.'
        if '동전' in prompt and any(_conflicting_coin_count(match) for match in re.finditer(_COIN_COUNT, prompt)):
            return '동전이 나온 횟수 조건에서 정확한 횟수를 뜻하는지, 범위를 뜻하는지 원문에서 확인해 주세요.'
        return _MISSING
    return None


def matches_probability_answer(problem, answer):
    try:
        normalized = normalize_math_text(canonical(answer)).strip(' .\\,，')
        if problem.type_code in _COUNTING_TYPES:
            normalized = normalized.removesuffix('가지').removesuffix('개')
        return _value(normalized) == problem.answer
    except (ValueError, ArithmeticError):
        return False
