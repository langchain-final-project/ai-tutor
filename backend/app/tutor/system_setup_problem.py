"""두 문장 조건을 그대로 나타내는 연립방정식의 두 식을 확인한다."""

from dataclasses import dataclass
import re

from .linear_system import LinearSystem, _row, _system_body, check_system_step, read_linear_system, system_row_key
from .step_verifier import _ExpressionIssue, expression_notation, normalize_math_text
from .unit_type_matcher import canonical


SYSTEM_SETUP_TYPE = '8104007'
SYSTEM_SETUP_REMEDIATION = '문제에서 정한 두 미지수를 확인하고, 원문의 조건을 하나씩 등식으로 나타내요.'
_NUMBER = r'[1-9][0-9]{0,5}'
_TASK = r'(?:미지수가2개인)?연립(?:일차)?방정식(?:을구하여라|을만들어라|으로나타내어라)'
_PURCHASE = re.compile(
    rf'(?:문방구|가게)에서(?P<a>{_NUMBER})원짜리(?P<item>[가-힣]{{1,12}})x(?P<unit>권|개|자루)[와과]'
    rf'(?P<b>{_NUMBER})원짜리(?P=item)y(?P=unit)을합하여(?P<count>{_NUMBER})(?P=unit)구입하고'
    rf'그값으로(?P<total>{_NUMBER})원을지불할때[,]?{_TASK}'
)
_ANIMALS = re.compile(
    rf'(?P<first>강아지|염소|닭)x마리[와과](?P<second>강아지|염소|닭)y마리를기르는데[,]?'
    rf'(?P=first)[와과](?P=second)이모두(?P<count>{_NUMBER})마리이고[,]?'
    rf'그다리의수는(?P<total>{_NUMBER})개일때[,]?{_TASK}'
)
_BASKETBALL = re.compile(
    rf'(?:프로)?농구경기에서어떤농구선수가(?P<a>[23])점짜리골과(?P<b>[23])점짜리골을합해(?:서|하여)'
    rf'모두(?P<count>{_NUMBER})골을성공시켜(?P<total>{_NUMBER})점을획득하였다고할때[,]?'
    rf'(?P=a)점짜리골을x개[,]?(?P=b)점짜리골을y개라하고{_TASK}'
)
_NATURAL_NUMBERS = re.compile(
    rf'두자연수x,y가있다[.。]x와y를더하면(?P<count>{_NUMBER})이고[,]?'
    rf'x의(?P<a>{_NUMBER})배와y의(?P<b>{_NUMBER})배를더하면(?P<total>{_NUMBER})이다[.。]'
    r'두수를구하는연립방정식을만들어라'
)
_WATER = re.compile(
    rf'다음문장을x,y에관한연립방정식으로나타내어라[.。]xL의물에yL의물을합하면(?P<count>{_NUMBER})L가되고[,]?'
    rf'xL의물에서yL의물을덜어내면(?P<total>{_NUMBER})L가된다'
)
_LEG_COUNTS = {'강아지': 4, '염소': 4, '닭': 2}
_LABEL = r'(?=[가-힣0-9]*[가-힣])[가-힣0-9]{1,35}'
_ASSIGNED = re.compile(rf'(?:([xy])[:=은는]({_LABEL})|({_LABEL})[을를]([xy]))')
_NUMERIC_RESULT = re.compile(r'(?:\([+-]?\d+,[+-]?\d+\)|[xy]=[+-]?\d+(?:[,;][xy]=[+-]?\d+)?)')
_CONDITIONS = ('system_setup_condition_1', 'system_setup_condition_2')


@dataclass(frozen=True, kw_only=True)
class SystemSetupProblem(LinearSystem):
    labels: tuple[str, str]
    condition_hints: tuple[str, str]

    @property
    def instruction(self):
        return '문제에서 정한 x와 y를 사용해 두 가지 조건을 각각 식으로 적어 주세요.'


def read_system_setup_problem(text):
    if (not isinstance(text, str) or len(text) > 512 or '연립' not in text
            or re.search(r'\d(?:\s|\$|\\[()[\]])+\d', text)):
        return None
    body = canonical(text).replace(r'\mathrm{~L}', 'L').rstrip('.。?')
    for pattern in (_PURCHASE, _ANIMALS, _BASKETBALL, _NATURAL_NUMBERS, _WATER):
        match = pattern.fullmatch(body)
        if not match:
            continue
        data = match.groupdict()
        if pattern is _ANIMALS:
            labels = data['first'], data['second']
            a, b = (_LEG_COUNTS[label] for label in labels)
            first = f'{labels[0]}와 {labels[1]}의 마릿수를 합하면 어떤 수와 같을까요?'
            second = f'{labels[0]} 한 마리의 다리는 {a}개, {labels[1]} 한 마리는 {b}개예요. 두 다리 수를 어떻게 더할까요?'
        elif pattern is _WATER:
            labels = '덜어내기 전 물의 양', '덜어낸 물의 양'
            a, b = 1, -1
            first = '두 양의 물을 합친 조건에서 x와 y를 어떻게 연결할까요?'
            second = '덜어내고 남은 물의 양을 나타낼 때 x와 y 중 어느 것을 빼야 할까요?'
        else:
            a, b = int(data['a']), int(data['b'])
            if pattern is _PURCHASE:
                labels = f'{a}원짜리 {data["item"]}', f'{b}원짜리 {data["item"]}'
                first = '두 종류의 물건을 합해서 산 개수를 x와 y로 어떻게 나타낼까요?'
                second = '각 종류는 단가에 산 개수를 곱해요. 두 금액을 더하면 문제에서 어떤 값과 같을까요?'
            elif pattern is _BASKETBALL:
                labels = f'{a}점짜리 골', f'{b}점짜리 골'
                first = '성공한 골이 모두 몇 개인지 x와 y로 어떻게 나타낼까요?'
                second = '한 골의 점수에 그 골의 개수를 곱해요. 두 득점을 더하면 문제에서 어떤 값과 같을까요?'
            else:
                labels = '첫째 수', '둘째 수'
                first = '두 자연수의 합을 x와 y로 어떻게 나타낼까요?'
                second = '각 자연수의 몇 배를 더한다고 했나요? 그 합을 두 문자로 나타내 보세요.'
        sign = '+' if b >= 0 else '-'
        x_weight, y_weight = (str(weight) if weight != 1 else '' for weight in (a, abs(b)))
        system = read_linear_system(f'연립방정식 x+y={data["count"]};{x_weight}x{sign}{y_weight}y={data["total"]}을 풀어라.')
        if not system or any(value <= 0 or value.denominator != 1 for value in system.answers):
            return None
        return SystemSetupProblem(text, SYSTEM_SETUP_TYPE, system.equations, system.rows, system.answers,
                                  labels=labels, condition_hints=(first, second))
    return None


def _answer_system(text):
    return f'연립방정식 {text.strip()}을 풀어라.'


def check_stored_setup_answer(problem, answer):
    system = read_linear_system(_answer_system(answer))
    return system is not None and system.key == problem.key


def _matches_role(problem, match):
    variable, label = (match[1], match[2]) if match[1] else (match[4], match[3])
    given = canonical(problem.labels['xy'.index(variable)]).replace('짜리', '')
    return re.fullmatch(rf'{re.escape(given)}(?:의?(?:개수|수|권수|마리수|마릿수))?', label.replace('짜리', '')) is not None


def check_system_setup_step(problem, text, resolved):
    text = re.sub(r'^답\s*[:：]?\s*', '', text.strip()).rstrip('.。')
    plain = canonical(text)
    roles = [_ASSIGNED.fullmatch(part) for part in re.split(r'[,;]', re.sub(r'로(?:둔다|정한다|놓는다)$', '', plain))]
    if all(roles):
        matches = all(_matches_role(problem, role) for role in roles)
        first, second = problem.labels
        return (matches, matches and set(_CONDITIONS) <= resolved, 'system_setup_roles',
                '문제에서 정한 문자와 수량을 확인했어요.' if matches else f'문제에서 x는 {first}, y는 {second}에 해당해요. 문자에 연결한 수량을 다시 확인해 보세요.')
    expected = tuple(map(system_row_key, problem.rows))
    needed = next((idx for idx, code in enumerate(_CONDITIONS) if code not in resolved), None)
    if needed is None:
        matches, _, code, reason = check_system_step(problem, text, resolved)
        return matches, matches, code, reason
    if _NUMERIC_RESULT.fullmatch(plain):
        correct, _, _, _ = check_system_step(problem, plain, set())
        return correct, False, 'system_setup_conditions_needed', problem.condition_hints[needed]
    found = set()
    for part in _system_body(_answer_system(text)) or []:
        try:
            row = _row(expression_notation(normalize_math_text(part)))
        except _ExpressionIssue:
            return False, False, _CONDITIONS[needed], problem.condition_hints[needed]
        key = system_row_key(row)
        if key in expected:
            found.add(_CONDITIONS[expected.index(key)])
        elif all(coefficient != 0 for coefficient in row[:2]):
            likely = next((idx for idx, condition in enumerate(expected) if key[:2] == condition[:2]), needed)
            return False, False, _CONDITIONS[likely], problem.condition_hints[likely]
        else:
            return False, False, _CONDITIONS[needed], problem.condition_hints[needed]
    resolved.update(found)
    if set(_CONDITIONS) <= resolved:
        return True, True, 'system_setup_complete', '문제의 두 조건을 각각 올바른 식으로 나타냈어요.'
    if found:
        return True, False, next(iter(found)), '이 식은 원문의 조건을 반영해요.'
    return False, False, _CONDITIONS[needed], problem.condition_hints[needed]


def system_setup_help(problem, verification, action):
    if action == 'answer':
        first, second = problem.equations
        return f'첫 번째 조건을 식으로 나타내면 {first}이고, 두 번째 조건을 식으로 나타내면 {second}예요. 두 식이 문제에서 요구한 연립방정식이에요.'
    active = [row for row in verification['steps'] if not row['skipped']]
    if error := next((row for row in active if row['step_id'] == verification['first_error_step_id']), None):
        return error['reason']
    correct = {row['reason_code'] for row in active if row['judgement'] == 'correct'}
    for index, code in enumerate(_CONDITIONS):
        if code not in correct:
            prefix = '한 조건은 올바르게 옮겼어요. ' if any(code in correct for code in _CONDITIONS) else ''
            return prefix + problem.condition_hints[index]
    return '두 조건을 각각 옮겼는지 문제 문장과 세운 두 식을 비교해 보세요.'
