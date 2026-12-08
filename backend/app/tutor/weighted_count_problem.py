"""개수 합과 가중 합이 명시된 문장제를 연립 검증기에 연결한다."""

from dataclasses import dataclass, replace
import re

from .linear_system import LinearSystem, _row, check_system_step, read_linear_system, system_row_key
from .step_verifier import expression_notation, normalize_math_text
from .unit_type_matcher import canonical, stem


PURCHASE_TOTAL_TYPE = '8104032'
COUNT_TOTAL_TYPE = '8104033'
WEIGHTED_COUNT_UNIT = (2, 1, '04')
WEIGHTED_COUNT_TYPES = {
    PURCHASE_TOTAL_TYPE: '물건 구입에 대한 문제',
    COUNT_TOTAL_TYPE: '여러 가지 개수에 대한 문제',
}
WEIGHTED_COUNT_REMEDIATION = '두 종류의 개수 합과, 각 개수에 하나당 값을 곱한 합을 서로 다른 두 식으로 나타내요.'
_NUMBER = r'[1-9][0-9]{0,6}'
_LABEL = r'[가-힣]{1,14}?'
_ASK = r'(?P<ask>[^.!?。]{2,80})[.。?]?'
_PURCHASE = re.compile(
    rf'(?P<a>{_NUMBER})원짜리(?P<first>{_LABEL})[와과](?P<b>{_NUMBER})원짜리(?P<second>{_LABEL})[을를]'
    rf'(?:섞어서|섞어|합하여)?(?:모두|총)?(?P<number>{_NUMBER})(?P<unit>개|자루|병|권|장)[을를]?'
    rf'(?:사고|사서|구입하고)[,]?(?P<total>{_NUMBER})원[을를](?:냈다|지불하였다|지불했다)[.。]{_ASK}'
)
_PURCHASE_WITH_CHANGE = re.compile(
    rf'1(?P<unit>개|자루|병|권|장)에(?P<a>{_NUMBER})원인(?P<first>{_LABEL})[와과]'
    rf'1(?P=unit)에(?P<b>{_NUMBER})원인(?P<second>{_LABEL})[을를]합(?:쳐|하여)'
    rf'(?P<number>{_NUMBER})(?P=unit)[을를]사고(?P<total>{_NUMBER})원[을를]냈더니'
    rf'(?P<change>{_NUMBER})원[을를]거스름돈으로받았다[.。]{_ASK}'
)
_ADMISSION = (
    rf'(?:어느)?(?:[가-힣]{{1,12}}의)?입장료[가는](?P<first>어른|성인)[은는이가]?(?P<a>{_NUMBER})원[,]'
    rf'(?P<second>어린이|청소년)[은는이가]?(?P<b>{_NUMBER})원(?:이다[.。]|이고[,]?)'
)
_PAID_ADMISSION = re.compile(rf'{_ADMISSION}(?P<total>{_NUMBER})원[을를]내고(?P<number>{_NUMBER})명이(?:입장(?:하였|했)|들어갔)을때[,]?{_ASK}')
_COUNTED_ADMISSION = re.compile(
    rf'{_ADMISSION}(?:총|모두)?(?P<number>{_NUMBER})명이입장(?:하고|해서|했고)[,]?'
    rf'(?:총)?(?P<total>{_NUMBER})원[을를](?:냈을|지불했을|내었을)때[,]?{_ASK}'
)
_SOLD_ADMISSION = re.compile(
    rf'(?:어느)?[가-힣]{{1,12}}의(?P<first>어른|성인)입장료[는가](?P<a>{_NUMBER})원[,]'
    rf'(?P<second>어린이|청소년)입장료[는가](?P<b>{_NUMBER})원이다[.。]'
    rf'어느날(?:오전|오후)중(?P=first)입장권[과와](?P=second)입장권은모두(?P<number>{_NUMBER})장판매되었고[,]'
    rf'이입장권의판매금액은총(?P<total>{_NUMBER})원이었다[.。]{_ASK}'
)
_CHAIRS = re.compile(
    rf'어떤공장에서(?P<first>다리가(?P<a>{_NUMBER})개인의자)[와과](?P<second>다리가(?P<b>{_NUMBER})개인의자)[를을]만든다[.。]'
    rf'의자는모두합하여(?P<number>{_NUMBER})개를만들어야하고[,]'
    rf'의자다리는모두(?P<total>{_NUMBER})개가있을때[,]{_ASK}'
)
_TEAM = re.compile(
    rf'어느[가-힣]{{1,14}}에총(?P<number>{_NUMBER})개팀(?P<total>{_NUMBER})명의선수가참가하였다[.。]'
    rf'한팀이(?P<a>{_NUMBER})명또는(?P<b>{_NUMBER})명으로구성되어있을때[,]{_ASK}'
)
_WHEELS = re.compile(
    rf'(?:어느[가-힣]{{1,14}}에서)?(?:활동성을앞세운)?(?P<first>삼륜차)와(?:안정성을고려한)?(?P<second>사륜차)를합하여'
    rf'(?P<number>{_NUMBER})대를전시하였다[.。]전시된자동차들의바퀴가모두(?P<total>{_NUMBER})개일때[,]{_ASK}'
)
_BICYCLES = re.compile(
    rf'어느자전거보관대에(?P<first>두발자전거)와(?P<second>네발자전거)가모두합하여(?P<number>{_NUMBER})대가있고[,]'
    rf'바퀴수의합은(?P<total>{_NUMBER})개라고한다[.。]{_ASK}'
)
_ANIMALS = re.compile(
    rf'어떤농장에서(?P<first>닭)과(?P<second>염소)를기르고있는데[,]전체마리수는(?P<number>{_NUMBER})마리이고[,]'
    rf'다리수의합은(?P<total>{_NUMBER})개라고한다[.。]{_ASK}'
)
_WHEEL_COUNTS = {'삼륜차': 3, '사륜차': 4, '두발자전거': 2, '네발자전거': 4}
_LEG_COUNTS = {'닭': 2, '염소': 4}
_SETUP_COUNT = 'weighted_setup_count'
_SETUP_TOTAL = 'weighted_setup_total'
_SETUP = {_SETUP_COUNT, _SETUP_TOTAL}
_ROLE_ASSIGNMENT = re.compile(r'([xy])[:=]((?:[0-9]+원짜리)?[가-힣][가-힣0-9]*|[0-9]+명인팀(?:의?(?:개수|수))?)')
_DEFAULT_ROLES = 'weighted_variable_roles'
_REVERSED_ROLES = 'weighted_variable_roles_reversed'
_SWAP_VARIABLES = str.maketrans('xy', 'yx')


@dataclass(frozen=True, kw_only=True)
class WeightedCountProblem(LinearSystem):
    labels: tuple[str, str]
    unit: str
    total_label: str
    asked: int | None

    @property
    def instruction(self):
        first, second = self.labels
        return f'{first}의 수를 x, {second}의 수를 y로 놓고, 개수의 합과 {self.total_label}의 합을 각각 식으로 적어 주세요.'


def _reverse_roles(problem):
    return replace(problem, labels=problem.labels[::-1], answers=problem.answers[::-1],
                   rows=tuple((b, a, c) for a, b, c in problem.rows),
                   equations=tuple(equation.translate(_SWAP_VARIABLES) for equation in problem.equations),
                   asked=None if problem.asked is None else 1 - problem.asked)


def _check_roles(problem, assignments, resolved):
    first, second = map(canonical, problem.labels)
    possible = ((_DEFAULT_ROLES, (first, second)), (_REVERSED_ROLES, (second, first)))
    locked = resolved & {_DEFAULT_ROLES, _REVERSED_ROLES}
    if not locked and resolved & _SETUP:
        locked = {_DEFAULT_ROLES}
    for role, names in possible:
        if (not locked or role in locked) and all(
            re.fullmatch(rf'{re.escape(names["xy".index(assignment[1])])}(?:의?(?:개수|수))?', assignment[2])
            for assignment in assignments
        ):
            resolved.add(role)
            return True, False, role, '정한 문자에 맞춰 두 종류의 수를 확인해요.'
    if _REVERSED_ROLES in locked:
        problem = _reverse_roles(problem)
    return False, False, _DEFAULT_ROLES, problem.instruction


def _asked_quantity(text, labels, unit):
    first, second = (re.escape(canonical(label)) for label in labels)
    question = re.sub(r'^이때[,，]?', '', text)
    ask_verb = r'구(?:하여라|하시오|하세요)'
    if re.fullmatch(rf'{first}[와과]{second}(?:의개수를각각{ask_verb}|(?:은|는)?각각몇{unit}씩(?:입장하였는지|만들수있는지){ask_verb})', question):
        return True, None
    for index, label in enumerate((first, second)):
        if re.fullmatch(
            rf'(?:입장한)?{label}[은는](?:모두)?몇{unit}(?:인지{ask_verb}|인가(?:요)?|샀는가|샀나요)', question
        ):
            return True, index
        if re.fullmatch(rf'{label}[을를]몇{unit}(?:샀는가|샀나요|샀는지{ask_verb})', question):
            return True, index
    return False, None


def read_weighted_count_problem(text):
    """두 수량과 가중합, 그리고 묻는 수량을 모두 확인할 수 있는 원문만 읽는다."""
    if (not isinstance(text, str) or len(text) > 700 or not any(word in text for word in ('원', '바퀴', '다리', '팀'))
            or re.search(r'\d(?:\s|\$|\\[()[\]])+\d', text)):
        return None
    body = canonical(stem(text)).removesuffix(r'\square')
    for pattern, type_code, fallback_unit, total_label in (
        (_PURCHASE, PURCHASE_TOTAL_TYPE, '개', '금액'),
        (_PURCHASE_WITH_CHANGE, PURCHASE_TOTAL_TYPE, '개', '금액'),
        (_PAID_ADMISSION, PURCHASE_TOTAL_TYPE, '명', '입장료'),
        (_COUNTED_ADMISSION, PURCHASE_TOTAL_TYPE, '명', '입장료'),
        (_SOLD_ADMISSION, PURCHASE_TOTAL_TYPE, '명', '입장료'),
        (_CHAIRS, COUNT_TOTAL_TYPE, '개', '다리 수'),
        (_TEAM, COUNT_TOTAL_TYPE, '팀', '팀원 수'),
        (_WHEELS, COUNT_TOTAL_TYPE, '대', '바퀴 수'),
        (_BICYCLES, COUNT_TOTAL_TYPE, '대', '바퀴 수'),
        (_ANIMALS, COUNT_TOTAL_TYPE, '마리', '다리 수'),
    ):
        if match := pattern.fullmatch(body):
            values = match.groupdict()
            unit = values.get('unit', fallback_unit)
            if pattern is _TEAM:
                labels = (f'{values["a"]}명인 팀', f'{values["b"]}명인 팀')
            elif pattern is _CHAIRS:
                labels = (f'다리가 {values["a"]}개인 의자', f'다리가 {values["b"]}개인 의자')
            else:
                labels = (values['first'], values['second'])
            if 'a' in values:
                first, second = int(values['a']), int(values['b'])
            else:
                weights = _LEG_COUNTS if pattern is _ANIMALS else _WHEEL_COUNTS
                first, second = (weights[label] for label in labels)
            ask = values['ask']
            if pattern is _PURCHASE_WITH_CHANGE:
                ask = re.sub(rf'1{unit}에({_NUMBER})원인', r'\1원짜리', ask)
                total = int(values['total']) - int(values['change'])
            else:
                total = int(values['total'])
            if labels[0] == labels[1] or pattern is _PURCHASE_WITH_CHANGE:
                if pattern not in {_PURCHASE, _PURCHASE_WITH_CHANGE}:
                    return None
                labels = (f'{first}원짜리 {labels[0]}', f'{second}원짜리 {labels[1]}')
            recognized, asked = _asked_quantity(ask, labels, unit)
            if not recognized or first == second or total <= 0:
                return None
            number = int(values['number'])
            system = read_linear_system(f'연립방정식 x+y={number}; {first}x+{second}y={total}을 풀어라.')
            if system is None or any(n.denominator != 1 or n < 0 for n in system.answers):
                return None
            return WeightedCountProblem(text, type_code, system.equations, system.rows, system.answers,
                                        labels=labels, unit=unit, total_label=total_label, asked=asked)
    return None


def _quantity_answer(problem, text):
    """수량만 묻는 문항의 단독 답, 또는 이름을 붙인 두 수량을 읽는다."""
    text = re.sub(r'^답(?:은|[:：=])?', '', canonical(text))
    unit = re.escape(problem.unit)
    labels = tuple(map(canonical, problem.labels))
    if problem.asked is not None:
        label = re.escape(labels[problem.asked])
        if match := re.fullmatch(rf'(?:{label}[:=은는이가]?)?([0-9]{{1,7}})(?:{unit})?', text):
            return (int(match[1]),)
        return None
    names = '|'.join(map(re.escape, labels))
    quantity = re.compile(rf'({names})[:=은는이가]?([0-9]{{1,7}})(?:{unit})?')
    pairs = quantity.findall(text)
    if len(pairs) == 2 and {label for label, _ in pairs} == set(labels):
        left = quantity.sub('', text)
        if left in {',', ';', '와', '과'}:
            values = dict(pairs)
            return tuple(int(values[label]) for label in labels)
    return None


def _expected_quantities(problem):
    return problem.answers if problem.asked is None else (problem.answers[problem.asked],)


def check_stored_weighted_answer(problem, answer):
    """문제은행 정답은 실제로 묻는 수량 또는 이름이 붙은 수량 쌍과 대조한다."""
    answer = re.sub(r'\\\\\s*$', '', answer.strip())
    return _quantity_answer(problem, answer) == _expected_quantities(problem)


def _check_setup(problem, expressions, resolved):
    # 값만 우연히 같은 등식으로 원문의 두 개 조건을 세웠다고 판단하지 않는다.
    found = set()
    count, total = map(system_row_key, problem.rows)
    for equation in expressions:
        row = _row(equation)
        key = system_row_key(row)
        if key == count:
            found.add(_SETUP_COUNT)
        elif key == total:
            found.add(_SETUP_TOTAL)
        elif row[0] == row[1] and row[0] != 0:
            return False, False, _SETUP_COUNT, '두 종류의 개수 합이 문제에 나온 전체 개수와 같은지 확인해 보세요.'
        else:
            a, b, c = row
            x, y = problem.answers
            if bool(a) != bool(b) and a * x + b * y == c:
                return True, False, 'weighted_setup_required', '계산한 값은 맞아요. 전체 개수와 가중 합에서 세운 두 식도 보여 주세요.'
            return False, False, _SETUP_TOTAL, f'각 종류의 개수에 하나당 값을 곱한 합을 문제에 나온 {problem.total_label}의 총합과 비교해 보세요.'
    resolved.update(found)
    reason_code = 'weighted_setup_complete' if _SETUP <= resolved else next(iter(found))
    return True, False, reason_code, '원문 조건을 반영한 식이에요.'


def check_weighted_count_step(problem, text, resolved):
    text = normalize_math_text(text).strip().rstrip('.')
    roles = [_ROLE_ASSIGNMENT.fullmatch(part) for part in re.split(r'[,，;；]', canonical(text))]
    if all(roles):
        return _check_roles(problem, roles, resolved)
    if _REVERSED_ROLES in resolved:
        problem = _reverse_roles(problem)
    if quantities := _quantity_answer(problem, text):
        matches = quantities == _expected_quantities(problem)
        if not _SETUP <= resolved:
            return matches, False, 'weighted_setup_required', '두 가지 조건을 식으로 옮긴 풀이를 먼저 보여 주세요.'
        return matches, matches, 'weighted_answer' if matches else 'weighted_calculation', '요구한 수량을 원래 두 조건으로 확인해 보세요.'
    equations = expression_notation(re.sub(r'^답\s*[:：]?\s*', '', text))
    equations = re.sub(rf'((?:^|[,，;；])\s*[xy]\s*=\s*[+-]?\d+)\s*{re.escape(problem.unit)}(?=\s*(?:$|[,，;；]))',
                       r'\1', equations)
    if not _SETUP <= resolved:
        if re.fullmatch(r'[xy]=[+-]?\d+(?:\s*[,;]\s*[xy]=[+-]?\d+)?', ''.join(equations.split())):
            matches, _, _, _ = check_system_step(problem, equations, set())
            return matches, False, 'weighted_setup_required', '구한 값에 앞서 전체 개수와 가중 합을 각각 어떤 식으로 썼는지 보여 주세요.'
        return _check_setup(problem, re.split(r'[,，;；]', equations), resolved)
    matches, complete, code, reason = check_system_step(problem, equations, resolved)
    if not matches:
        return False, False, 'weighted_calculation', '앞에서 세운 두 식은 유지돼요. 이 줄에서 대입하거나 양변을 더하고 뺀 계산을 확인해 보세요.'
    if problem.asked is not None and code == 'system_one_value':
        complete = 'xy'[problem.asked] in resolved
        if complete:
            return True, True, 'weighted_answer', '문제에서 요구한 수량을 확인했어요.'
    if problem.asked is not None and complete:
        reason = '두 수를 계산했어요. 문제에서 묻는 종류의 수를 확인해 보세요.'
    return matches, complete, code, reason


def weighted_count_help(problem, verification, action):
    rows = [row for row in verification['steps'] if not row['skipped']]
    if any(row['reason_code'] == _REVERSED_ROLES and row['judgement'] == 'correct' for row in rows):
        problem = _reverse_roles(problem)
    first, second = problem.labels
    if action == 'answer':
        labels = problem.labels if problem.asked is None else (problem.labels[problem.asked],)
        answer = ', '.join(f'{label} {value}{problem.unit}' for label, value in zip(labels, _expected_quantities(problem)))
        x, y = problem.answers
        count, weighted = problem.equations
        return (f'{first}의 수를 x, {second}의 수를 y로 놓으면 전체 개수에서 {count}, '
                f'전체 {problem.total_label}에서 정리한 식은 {weighted}예요. 두 식을 연립하면 x={x}, y={y}이므로 '
                f'문제에서 구하는 답은 {answer}이에요.')
    error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
    if error:
        if action == 'scaffold' and error['reason_code'] == _SETUP_TOTAL:
            a, b, _ = problem.rows[1]
            return f'x에는 하나당 값 {a}, y에는 {b}를 곱해요. 두 곱을 더한 값이 문제에서 어떤 값과 같아야 할까요?'
        return error['reason']
    if rows and rows[-1]['reason_code'] == 'system_one_value':
        return '이미 구한 값을 원래 두 식 중 계산하기 쉬운 식에 넣어, 아직 구하지 않은 수량을 찾아 볼까요?'
    verified = {row['reason_code'] for row in rows if row['judgement'] == 'correct'}
    if 'weighted_setup_complete' in verified:
        return '전체 개수와 가중 합을 모두 식으로 옮겼어요. 두 식을 어떻게 정리하면 한 문자만 남을까요?'
    if _SETUP_COUNT in verified:
        return f'전체 개수 식을 확인했어요. 각 종류의 개수에 하나당 값을 곱해서 {problem.total_label}의 합을 어떻게 나타낼까요?'
    if _SETUP_TOTAL in verified:
        return f'{problem.total_label}의 합을 식으로 옮겼어요. 두 종류의 개수를 더하면 문제에 나온 어떤 값이 되나요?'
    if verified & {_DEFAULT_ROLES, _REVERSED_ROLES}:
        return f'{first}의 수를 x, {second}의 수를 y로 정했어요. 두 수의 합을 문제에 나온 전체 개수와 어떻게 연결할까요?'
    return f'{first}의 수를 x, {second}의 수를 y로 놓아 보세요. 두 수의 합을 문제에 나온 전체 개수와 어떻게 연결할까요?'
