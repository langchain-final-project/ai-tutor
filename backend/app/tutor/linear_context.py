"""Translate bounded speed, admission and temperature stories into exact linear models."""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import floor

from .formula_text import split_top_level, unwrap_parentheses
from .linear_inequality import check_inequality_step, read_inequality_step, read_linear_inequality
from .step_verifier import MAX_TEXT, _equation, expression_value, normalize_math_text


ROUND_TRIP_SPEED = '7103079'
GROUP_ADMISSION = '8103034'
TEMPERATURE_RELATION = '8105053'
LINEAR_CONTEXT_TYPES = {
    ROUND_TRIP_SPEED: ((1, 1, '03'), '속력이 다른 왕복 거리', '한쪽 거리를 x km로 놓고, 갈 때와 올 때의 시간을 각각 거리÷속력으로 나타내 보세요.'),
    GROUP_ADMISSION: ((2, 1, '03'), '단체 입장료와 일차부등식', '한 명씩 표를 살 때의 총액과 정해진 인원의 단체권 총액을 각각 써 보세요.'),
    TEMPERATURE_RELATION: ((2, 1, '05'), '온도 변화와 일차함수', '처음 온도와 1단위마다 온도가 얼마나 변하는지 찾아보세요.'),
}
_NUMBER = r'(?:\d{1,6}(?:\.\d{1,5})?|\d{1,3}(?:,\d{3}){1,2})'
_SIGNED = rf'[+-]?{_NUMBER}'
_DURATION = rf'(?P<hours>{_NUMBER})시간(?:(?P<minutes>{_NUMBER})분)?|(?P<minutes_only>{_NUMBER})분'
_ASK = r'(?:구하여라|구하시오|구하세요|구해보세요|구한다|구해요)'
_DISTANCE_ASK = re.compile(rf'(?:거리|길이)(?:는|를(?:{_ASK}))$')
_SAME_ROUTE = re.compile(r'왕복|같은(?:길|경로|코스|철로)|되돌아|돌아오|다녀오')
_BOTH_WAYS = re.compile(r'왕복(?:한|하는|으로이동한|하여이동한)?(?:총|전체)?거리|전체(?:이동한|걸은)?거리|총이동거리')
_SPEED = re.compile(rf'시속(?P<speed>{_NUMBER})km(?:/h)?(?![A-Za-z/])')
_OUTBOUND = re.compile(r'(?:올라갈|오를|갈)때(?:에는|는|에)?')
_RETURN = re.compile(r'(?:돌아올|내려올|내려갈|올|내려오는)때(?:에는|는|에)?|달려갔다가|갔다가')
_TIME_END = re.compile(rf'(?:{_DURATION})(?:동안)?이?(?:걸렸|소요되었)(?:다고한다|다고할때|다는데|습니다|을때|더니|다|고)')
_OTHER_ROUTE = re.compile(r'다른(?:길|코스|경로)|쉬(?:고|었|다)|휴식|절반|중간에|구간|도중에|각각의거리')
_DISTANCE_LABEL = re.compile(r'^(?P<name>[A-Za-z])(?:은|는|=)(?P<trip>왕복거리|편도거리|한쪽거리|두지점사이의거리)(?:이다)?$')
_PRICE = re.compile(rf'입장(?:료|요금)(?:가|이|는|은)?(?:1인당|한사람당|한명당)?(?P<price>{_NUMBER})원')
_DISCOUNT = re.compile(rf'(?P<count>\d{{1,5}})명이상[^.0-9]{{0,40}}(?P<rate>{_NUMBER})(?P<unit>%|할)(?:을|를|이|가)?할인')
_FEE_ASK = re.compile(r'몇명(?:이상|부터)[^.。?!]{0,75}(?:유리|이익|더저렴|더싸)')
_FEE_FIXED = re.compile(r'(\d{1,5})명(?:의|분의|으로)?단체(?:권|표|입장권|요금)')
_FEE_ANSWER = re.compile(r'(?P<value>\d{1,6})(?:명이상|명부터|명)?$')
_TEMP_ASK = re.compile(rf'(?:x(?:와|과)y사이의관계식을{_ASK}|y를x에관한식으로나타내(?:어라|시오|세요|라))$')
_INITIAL_TEMP = re.compile(rf'(?:온도|기온)(?:가|이|는|은)?(?P<temperature>{_SIGNED})℃')
_TEMP_AMOUNT = re.compile(rf'(?P<change>{_NUMBER})℃(?:씩|의비율로)?')
_TEMP_INTERVAL = re.compile(rf'(?P<step>{_NUMBER})(?P<unit>분|km|m)(?:에|마다|이(?:지날)?때마다|이지날때마다|동안|씩높아질때마다|당)')
_TEMP_INPUT = re.compile(r'(?:x(?P<unit>분|km|m)(?:후|인|높이|되는곳|인곳|인지점)|x(?P<after>분)뒤)')
_COOLING = re.compile(r'낮아|낮추|내려|떨어|식는|식었|식게|감소')
_HEATING = re.compile(r'높아|올라|오르|오른|오르면|상승|증가')
_LABEL = re.compile(r'^(?:정답|답)(?:은|는)?[:：=]?')
_VALUE_LABEL = re.compile(r'^(초기값|변화율|기울기|y절편|y\(0\))[:：=](.+)$')


def _compact(text):
    if len(text) > MAX_TEXT or re.search(r'\d\s+\d', text):
        raise ValueError('Unsupported model text')
    text = re.sub(r'\\(?:mathrm|text)\s*\{\s*~?\s*(km|m|C)\s*\}', r'\1', text)
    text = re.sub(r'\^(?:\{\s*\\circ\s*\}|\\circ|\{?\*\}?)\s*C|\\degree\s*C|[°º]\s*C', '℃', text)
    text = text.replace(r'\%', '%').replace(r'\sim', '~').replace('·', '*')
    compact = ''.join(normalize_math_text(text).replace('~', '').split()).translate(str.maketrans('，：', ',:'))
    return compact.strip('\\').rstrip('.。?!')


def _number(text):
    return Fraction(text.replace(',', ''))


def _constant(text):
    return expression_value(text, '')[1]


class LinearContext:
    @property
    def instruction(self):
        return LINEAR_CONTEXT_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(re.search(r'[0-9]', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def help(self, verification, action):
        if action == 'answer':
            return self.answer_help
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (error or rows[-1])['reason'] if rows else self.instruction


@dataclass(frozen=True)
class RoundTripSpeed(LinearContext):
    source_text: str
    outward_speed: Fraction
    return_speed: Fraction
    time_hours: Fraction
    asks_round_trip: bool

    type_code = ROUND_TRIP_SPEED
    unreadable_step = '갈 때와 올 때의 시간을 더한 등식을 한 줄에 적거나, 답을 km 단위의 거리로 적어 주세요.'

    @property
    def key(self):
        return self.type_code, tuple(sorted((self.outward_speed, self.return_speed))), self.time_hours, self.asks_round_trip

    @property
    def one_way(self):
        return self.time_hours / (1 / self.outward_speed + 1 / self.return_speed)

    @property
    def answer(self):
        return self.one_way * (2 if self.asks_round_trip else 1)

    @property
    def answer_help(self):
        return (f'편도 거리를 x km로 놓으면 x/{self.outward_speed}+x/{self.return_speed}={self.time_hours}예요. '
                f'편도는 {self.one_way} km이고, 문제에서 묻는 거리는 {self.answer} km예요.')

    def is_work(self, text):
        try:
            return bool(_DISTANCE_LABEL.fullmatch(_compact(text))) or super().is_work(text)
        except ValueError:
            return False

    def _answer_step(self, answer, resolved, require_reasoning):
        if answer != self.answer:
            return False, False, 'round_trip_distance', '마지막에 묻는 거리가 편도인지 왕복인지 확인하고 단위를 맞춰 보세요.'
        if require_reasoning and 'round_trip_model' not in resolved:
            return True, False, 'round_trip_reasoning', '갈 때와 올 때 걸린 시간을 각각 써서 총 시간과 연결해 주세요.'
        return True, True, 'round_trip_distance', '왕복에 걸린 시간에서 문제에서 묻는 거리를 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _LABEL.sub('', _compact(text)).removesuffix('이다')
        definition = next((part[1:] for part in resolved if isinstance(part, tuple) and part[0] == 'round_trip_definition'), None)
        if match := _DISTANCE_LABEL.fullmatch(text):
            dimension = 2 if match['trip'] == '왕복거리' else 1
            if definition and definition != (match['name'], dimension):
                return False, False, 'round_trip_variable', '풀이에서 같은 문자가 계속 같은 거리를 나타내는지 확인해 보세요.'
            resolved.add(('round_trip_definition', match['name'], dimension))
            return True, False, 'round_trip_variable', '문자가 나타내는 거리를 확인했어요. 이제 걸린 시간을 나타내 보세요.'
        letters = set(re.findall(r'[A-Za-z]', text.removesuffix('km').removesuffix('m')))
        if not letters:
            unit = re.search(r'(km|m)$', text)
            answer = _constant(text[:unit.start()] if unit else text)
            return self._answer_step(answer / (1000 if unit and unit[1] == 'm' else 1), resolved, require_reasoning)
        if len(letters) != 1 or definition and definition[0] not in letters:
            return False, False, 'round_trip_variable', '한 가지 거리를 나타내는 문자를 하나만 사용해 주세요.'
        variable = next(iter(letters))
        factor = definition[1] if definition else 1
        if text.endswith('km') and re.fullmatch(rf'{variable}=[0-9./+-]+km', text):
            text = text[:-2]
        result = _equation(text, variable)
        if result['root'] != self.one_way * factor:
            if 'round_trip_model' in resolved:
                return False, False, 'round_trip_calculation', '이 줄의 양변을 정리할 때 거리나 시간이 달라졌는지 확인해 보세요.'
            return False, False, 'round_trip_model', '각 방향의 시간은 같은 편도 거리를 그 방향의 속력으로 나눈 값이에요. 총 시간의 단위도 확인해 보세요.'
        expected = sorted(((1 / (factor * speed), 0) for speed in (self.outward_speed, self.return_speed)))
        sides = text.split('=')
        for left, right in (sides, sides[::-1]):
            terms = split_top_level(unwrap_parentheses(left), '+')
            if len(terms) == 2 and sorted(expression_value(term, variable) for term in terms) == expected:
                if expression_value(right, variable) == (0, self.time_hours):
                    resolved.add('round_trip_model')
                    resolved.add(('round_trip_definition', variable, factor))
                    break
        if result['complete'] and factor == (2 if self.asks_round_trip else 1):
            return self._answer_step(result['root'], resolved, require_reasoning)
        if result['complete'] and factor == 1:
            return True, False, 'round_trip_double_distance', '편도 거리를 구했어요. 왕복 거리를 적어 주세요.'
        return True, False, 'round_trip_equation', '이 등식을 확인했어요. 같은 거리를 두 속력으로 나눈 뒤 문제에서 묻는 거리를 적어 주세요.'


@dataclass(frozen=True)
class GroupAdmission(LinearContext):
    source_text: str
    price: int
    group_count: int
    discount: Fraction

    type_code = GROUP_ADMISSION
    unreadable_step = '일반 입장료와 단체권의 총액을 부등호로 비교한 뒤, 최소 인원을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.price, self.group_count, self.discount

    @property
    def group_price(self):
        return self.price * self.group_count * (1 - self.discount)

    @property
    def answer(self):
        return floor(self.group_price / self.price) + 1

    @property
    def answer_help(self):
        return (f'x명의 일반 요금은 {self.price}x원, 단체권 요금은 {self.group_price}원이에요. '
                f'일반 요금이 단체권 요금보다 커지는 최소 인원은 {self.answer}명이에요.')

    def _answer_step(self, count, resolved, require_reasoning):
        if count != self.answer:
            return False, False, 'group_admission_minimum', '두 요금이 같은 경우를 제외하고, 단체권이 더 싼 가장 작은 자연수를 골라 보세요.'
        if require_reasoning and 'group_admission_model' not in resolved:
            return True, False, 'group_admission_reasoning', '일반 입장료와 단체권의 총액을 비교한 부등식을 적어 주세요.'
        return True, True, 'group_admission_minimum', '단체권이 더 저렴해지는 가장 작은 인원을 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _LABEL.sub('', _compact(text)).removesuffix('이다')
        if answer := _FEE_ANSWER.fullmatch(text):
            return self._answer_step(int(answer['value']), resolved, require_reasoning)
        price = read_linear_inequality(f'{self.price}x>{self.group_price}')
        step = read_inequality_step(text, 'x')
        original_costs = {(self.price, 0), (0, self.group_price)}
        stated_costs = {(side.coefficient, side.constant) for side in (step.left, step.right)}
        if stated_costs == original_costs:
            if step.relation != '>':
                return False, False, 'group_admission_model', '단체권이 더 유리할 때는 일반 요금이 단체권 요금보다 커야 해요. 같은 경우는 제외해요.'
            resolved.add('group_admission_model')
            return True, False, 'group_admission_model_checked', '두 요금의 비교를 확인했어요. 이 부등식을 만족하는 가장 작은 인원을 찾아보세요.'
        if step.complete and step.boundary == self.answer and step.relation == '>=':
            return self._answer_step(self.answer, resolved, require_reasoning)
        correct, _, code, reason = check_inequality_step(price, text)
        if not correct and 'group_admission_model' not in resolved:
            return False, False, 'group_admission_model', '정해진 인원의 원래 총액에서 할인된 금액을 구한 뒤, x명의 일반 총액과 비교해 보세요.'
        return correct, False, code, reason


@dataclass(frozen=True)
class TemperatureRelation(LinearContext):
    source_text: str
    initial: Fraction
    change: Fraction
    interval: Fraction

    type_code = TEMPERATURE_RELATION
    unreadable_step = '초기값과 단위당 변화율을 적은 뒤 y=… 식을 쓰거나, 각각 한 줄에 적어 주세요.'

    @property
    def rate(self):
        return self.change / self.interval

    @property
    def answer(self):
        return self.rate, self.initial

    @property
    def key(self):
        return self.type_code, self.answer

    @property
    def answer_help(self):
        return (f'처음 온도는 {self.initial}℃이고, 한 단위마다 {self.change}÷{self.interval}={self.rate}℃만큼 변해요. '
                f'따라서 y=({self.rate})x+({self.initial})예요.')

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _LABEL.sub('', _compact(text)).replace('℃', '')
        if label := _VALUE_LABEL.fullmatch(text):
            initial = label[1] in ('초기값', 'y절편', 'y(0)')
            expected = self.initial if initial else self.rate
            if any(_constant(term) != expected for term in label[2].split('=')):
                if initial:
                    return False, False, 'temperature_initial', '시간이나 높이가 0일 때 주어진 온도를 확인해 보세요.'
                return False, False, 'temperature_rate', '온도 변화량을 걸린 시간이나 높이의 변화량으로 나누고, 오르내리는 방향을 확인해 보세요.'
            resolved.add('temperature_initial' if initial else 'temperature_rate')
            return True, False, 'temperature_quantity', '문제에서 주어진 값을 확인했어요. y를 x에 관한 식으로 적어 보세요.'
        parts = text.split('=')
        if len(parts) != 2 or parts.count('y') != 1:
            raise ValueError('Expected one formula for y')
        formula = next(part for part in parts if part != 'y')
        rate, start = expression_value(formula, 'x')
        if start != self.initial:
            return False, False, 'temperature_initial', 'x가 0일 때 이 식이 나타내는 온도를 문제의 처음 온도와 비교해 보세요.'
        if rate != self.rate:
            return False, False, 'temperature_rate', 'x가 1만큼 늘 때의 온도 변화량과 방향을 확인해 보세요.'
        if require_reasoning and not {'temperature_initial', 'temperature_rate'} <= resolved:
            return True, False, 'temperature_reasoning', '처음 온도와 단위당 변화율을 각각 어떻게 구했는지 함께 적어 주세요.'
        return True, True, 'temperature_formula', '처음 온도와 일정한 변화율을 반영한 식을 확인했어요.'


def _read_speed(text, body):
    if not _SAME_ROUTE.search(body) or _OTHER_ROUTE.search(body) or not _DISTANCE_ASK.search(body):
        return None
    if len(set(re.findall(r'[A-Z](?:코스|경로)', body))) > 1:
        return None
    speeds = list(_SPEED.finditer(body))
    if len(speeds) != 2 or not _OUTBOUND.search(body[:speeds[0].start()]) or not _RETURN.search(body[speeds[0].end():speeds[1].start()]):
        return None
    time = _TIME_END.search(body, speeds[1].end())
    if not time or re.search(r'\d', body[:speeds[0].start()] + body[speeds[0].end():speeds[1].start()]
                            + body[speeds[1].end():time.start()] + body[time.end():]):
        return None
    hours = _number(time['hours'] or '0')
    minutes = _number(time['minutes'] or time['minutes_only'] or '0')
    if time['hours'] and minutes >= 60:
        return None
    outward, inward = (_number(speed['speed']) for speed in speeds)
    elapsed = hours + minutes / 60
    if min(outward, inward, elapsed) <= 0 or outward == inward:
        return None
    return RoundTripSpeed(text, outward, inward, elapsed, bool(_BOTH_WAYS.search(body[time.end():])))


def _read_fee(text, body):
    ask = _FEE_ASK.search(body)
    if not ask:
        return None
    conditions = body[:ask.start()]
    prices, discounts = list(_PRICE.finditer(conditions)), list(_DISCOUNT.finditer(conditions))
    if len(prices) != 1 or len(discounts) != 1 or re.search(r'어른과|어린이|추가요금|수수료|초과|이하', conditions):
        return None
    price, discount = prices[0], discounts[0]
    amount = _number(price['price'])
    rate = _number(discount['rate']) / (10 if discount['unit'] == '할' else 100)
    count = int(discount['count'])
    fixed = _FEE_FIXED.search(body[ask.start():])
    if amount <= 0 or amount.denominator != 1 or not 0 < rate < 1 or fixed and int(fixed[1]) != count:
        return None
    problem = GroupAdmission(text, int(amount), count, rate)
    return problem if problem.answer < count else None


def _read_temperature(text, body):
    ask = _TEMP_ASK.search(body)
    if not ask or not any(word in body for word in ('물', '기온')):
        return None
    setup = body[:ask.start()]
    initial = _INITIAL_TEMP.search(setup)
    given_input = _TEMP_INPUT.search(setup)
    if not initial or not given_input:
        return None
    source_rate = setup[initial.end():given_input.start()]
    change = _TEMP_AMOUNT.search(source_rate)
    if not change or source_rate[change.start() - 1:change.start()] in ('-', '+') or re.search(r'\d', source_rate[change.end():]):
        return None
    interval_text = source_rate[:change.start()]
    interval = _TEMP_INTERVAL.search(interval_text)
    input_unit = given_input['unit'] or given_input['after']
    if not interval and '매분' in interval_text and not re.search(r'\d', interval_text) and input_unit == '분':
        step, unit = Fraction(1), '분'
    elif interval and not re.search(r'\d', interval_text[:interval.start()] + interval_text[interval.end():]):
        step, unit = _number(interval['step']), interval['unit']
    else:
        return None
    if step <= 0 or (unit == '분') != (input_unit == '분'):
        return None
    direction, _, following = source_rate[change.end():].partition('.')
    warming, cooling = bool(_HEATING.search(direction)), bool(_COOLING.search(direction))
    if warming == cooling or re.search(r'그후|이후|불을끄|가열을멈추', following):
        return None
    if unit != input_unit:
        step = step * 1000 if unit == 'km' else step / 1000
    delta = _number(change['change']) * (1 if warming else -1)
    if delta:
        return TemperatureRelation(text, _number(initial['temperature']), delta, step)


def read_linear_context(text):
    if not isinstance(text, str) or not any(cue in text for cue in ('시속', '할인', '온도', '기온')):
        return None
    try:
        body = _compact(text)
        return _read_speed(text, body) or _read_fee(text, body) or _read_temperature(text, body)
    except (ArithmeticError, ValueError):
        return None


def linear_context_clarification(text):
    if not isinstance(text, str) or read_linear_context(text):
        return None
    try:
        body = _compact(text)
    except ValueError:
        return None
    if _SAME_ROUTE.search(body) and not _OTHER_ROUTE.search(body) and '시속' in body and _DISTANCE_ASK.search(body):
        return '같은 길을 왕복했는지, 갈 때와 올 때의 속력 및 총 시간이 각각 얼마인지 확인해 주세요.'
    if '할인' in body and '입장' in body and _FEE_ASK.search(body):
        return '한 사람의 입장료, 단체권 인원, 할인율과 비교할 요금을 확인해 주세요.'
    if '℃' in body and _TEMP_ASK.search(body):
        return '처음 온도와 온도가 변하는 동안의 시간이나 높이, 온도 변화의 크기와 방향을 확인해 주세요.'
    return None
