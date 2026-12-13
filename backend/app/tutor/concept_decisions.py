"""Check multiplication laws, function rules, and the shared solutions of two lines."""

import ast
import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from .geometry_exact import rational
from .linear_system import _ARRAY, _row, solve_system_rows, system_row_key
from .step_verifier import MAX_TEXT, _equation, expression_notation, normalize_math_text
from .unit_type_matcher import canonical

MULTIPLICATION_LAW = '7102036'
FUNCTION_DEFINITION = '8105001'
SYSTEM_SOLUTION_COUNT = '8105088'
CONCEPT_DECISION_TYPES = {
    MULTIPLICATION_LAW: ((1, 1, '02'), '곱셈의 교환·결합·분배 법칙',
                        '곱하는 순서, 괄호로 묶은 위치, 합이나 차에 곱하는 수가 어떻게 달라졌는지 살펴보세요.'),
    FUNCTION_DEFINITION: ((2, 1, '05'), '함수의 뜻과 반례',
                          'x값 하나를 정했을 때 그에 대응하는 y값이 정확히 하나인지 확인해 보세요.'),
    SYSTEM_SOLUTION_COUNT: ((2, 1, '05'), '두 직선의 관계와 연립방정식의 해의 개수',
                            '두 식을 같은 꼴로 정리하고 직선이 일치하는지, 평행한지, 한 점에서 만나는지 살펴보세요.'),
}
_LAYOUT = re.compile(r'\\(?:begin|end)\s*\{(?:array|aligned|cases|gathered)\}(?:\s*\{[lcr]+\})?')
_BREAK = re.compile(r'\\{2,4}(?:\[[^\]]+\])?')
_PARTS = str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(20)})
_PREFIX = re.compile(r'^(?:답(?:은)?|정답|따라서|그러므로)[:=：]?')
_SPLIT_REASON = re.compile(r'\.(?!\d)|[;；\n]|(?:이므로|여서|라서|따라서|그러므로)')
_SELECTED = re.compile(r'\(([1-9])\)')
_NUM = r'[+-]?(?:\d{1,9}(?:\.\d{1,9})?|\.\d{1,9})(?:/\d{1,9})?'
_PAIR = re.compile(rf'\(({_NUM}),({_NUM})\)')
_LAW_GROUP = re.compile(r'\(([가나다1-3])\)[:=：]?')
_LAW_NAMES = {'교환': '교환법칙', '결합': '결합법칙', '분배': '분배법칙'}
_LAW_REASON = {
    '교환': r'(?:(?:곱하는|곱셈의)?(?:순서|차례)|(?:두)?인수의위치)(?:를|만|가|는)?(?:서로)?(?:바꾸|바꿨|바뀌|바뀌었|바뀐|달라)',
    '결합': r'(?:먼저곱(?:하는|할)|괄호|묶(?:는|은)|어느두수).*?(?:묶|바꾸|바꿨|바뀌|달라|같|뿐)',
    '분배': r'(?:괄호(?:안의)?|두항|각항|합이나차).*?(?:각각|모두|마다).*?곱',
}
_LAW_MARK = re.compile(r'(교환|결합|분배)(?:법칙)?')
_LAW_OPTION = re.compile(r'[①-⑩]')
_CHOICE_ANSWER = re.compile(r'(?:(?:정답|답)(?:은|는)?[:=：]?)?([①-⑩]|\d{1,2})(?:번)?(?:입니다|이에요|예요|이다)?')
_FUNCTION_START = re.compile(r'(?:y(?:가|는)?x의함수|함수인지|함수인가|함수입니까|함수이(?:다|는지)|함수여부)')
_COUNT_QUERY = re.compile(r'(?:해(?:의|는)?개수|해가무수히많다.{0,18}해가없다|평행.{0,20}일치.{0,12}교차)')
_COUNT_ANSWER = re.compile(r'^(?:연립방정식의)?(?:해의개수(?:는|가|:|=)?)?(?:해(?:가|는)?)?'
                           r'(무수히많|무한(?:히많|개)|없|\d{1,4}(?:개|$)|한개|두개|세개|유일)')
_LINE_REASON = {
    'infinite': r'(?:(?:두)?(?:직선|그래프|식)(?:이|은|가)?(?:서로)?(?:일치|같)|일치한다|기울기와y?절편이(?:모두)?같)',
    'none': r'(?:평행|기울기(?:는|가)?같.{0,18}y?절편(?:이|은)?다르)',
    'one': r'(?:한점에서(?:만나|교차)|교차(?:한다|한다는)|기울기(?:가|는)?(?:서로)?다르)',
}
_COUNT_TEXT = {'none': '해가 없어요.', 'one': '해가 한 개예요.', 'infinite': '해가 무수히 많아요.'}


def _compact(text):
    text = _LAYOUT.sub('', text)
    return re.sub(r'\s+', '', normalize_math_text(text).replace('·', '*')).strip('.。?!:：')


def _success(code, complete=True, message='풀이를 확인했어요.'):
    return True, complete, code, message


def _error(code, message):
    return False, False, code, message


class ConceptDecisionProblem:
    @property
    def instruction(self):
        return CONCEPT_DECISION_TYPES[self.type_code][2]

    @property
    def unreadable_step(self):
        return self.instruction

    def is_work(self, text):
        return bool(re.search(r'[\d=＝×]|교환|결합|분배|함수\s*(?:이다|가\s*아니)|일치|평행|교차|해\s*(?:가\s*)?(?:없|한|무수)|^\s*(?:예|아니요)\s*$', text))

    def help(self, verification, action):
        if action == 'answer':
            return self.explain()
        return next((row['reason'] for row in verification['steps']
                     if row['step_id'] == verification['first_error_step_id']), self.instruction)


def _tree(expression):
    expression = expression_notation(expression.replace(r'\{', '{').replace(r'\}', '}'))
    expression = re.sub(r'([0-9a-z)])(?=\()', r'\1*', expression)
    expression = re.sub(r'\)(?=[0-9a-z])', ')*', expression)
    if len(expression) > 160 or not re.fullmatch(r'[0-9a-c.()+*/-]+', expression) or '**' in expression:
        raise ValueError('Unsupported multiplication expression')

    def terms(node, nested=False):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Add, ast.Sub)):
            op = {ast.Mult: '*', ast.Add: '+', ast.Sub: '-'}[type(node.op)]
            tree = op, terms(node.left, True), terms(node.right, True)
            if (nested and op == '*' and node.col_offset > 0 and expression[node.col_offset - 1] == '('
                    and expression[node.end_col_offset:node.end_col_offset + 1] == ')'):
                return 'group', tree
            return tree
        if isinstance(node, ast.Name) and node.id in ('a', 'b', 'c'):
            return node.id
        return rational(ast.unparse(node).replace(' ', ''))

    try:
        return terms(ast.parse(expression, mode='eval').body)
    except (SyntaxError, RecursionError) as error:
        raise ValueError('Malformed multiplication expression') from error


def _factors(expr):
    if isinstance(expr, tuple) and expr[0] == 'group':
        return _factors(expr[1])
    if isinstance(expr, tuple) and expr[0] == '*':
        _, left, right = expr
        return (*_factors(left), *_factors(right))
    return (expr,)


def _product_shape(expr):
    if isinstance(expr, tuple) and expr[0] == 'group':
        return 'group', _product_shape(expr[1])
    if isinstance(expr, tuple) and expr[0] == '*':
        return _product_shape(expr[1]), _product_shape(expr[2])
    return None


def _distributed(expr):
    if not isinstance(expr, tuple) or expr[0] != '*':
        return None
    _, left, right = expr
    if isinstance(right, tuple) and right[0] in ('+', '-'):
        op, one, two = right
        return op, ('*', left, one), ('*', left, two)
    if isinstance(left, tuple) and left[0] in ('+', '-'):
        op, one, two = left
        return op, ('*', one, right), ('*', two, right)
    return None


def _signed_terms(expression, sign=1):
    if isinstance(expression, tuple) and expression[0] in ('+', '-'):
        op, left, right = expression
        return (*_signed_terms(left, sign), *_signed_terms(right, sign if op == '+' else -sign))
    return ((expression, sign),) if not isinstance(expression, Fraction) else (expression * sign,)


def _law(before, after):
    if _distributed(before) == after or _distributed(after) == before:
        return '분배'
    first, second = _factors(before), _factors(after)
    if before != after and first == second:
        return '결합'
    if first != second and Counter(first) == Counter(second) and _product_shape(before) == _product_shape(after):
        return '교환'
    return None


def _law_options(text, labels):
    """원문에 순서대로 있는 보기를 각 변형의 법칙 이름에 연결한다. 누락된 보기는 추측하지 않는다."""
    markers = list(_LAW_OPTION.finditer(text))
    if len(markers) < 2 or [ord(marker[0]) - ord('①') + 1 for marker in markers] != list(range(1, len(markers) + 1)):
        return ()
    options = []
    for index, marker in enumerate(markers):
        body = _compact(text[marker.end():markers[index + 1].start() if index + 1 < len(markers) else len(text)])
        groups = list(_LAW_GROUP.finditer(body))
        if len(groups) != len(labels) or groups[0].start() or tuple(group[1] for group in groups) != labels:
            return ()
        laws = []
        for position, group in enumerate(groups):
            claim = body[group.end():groups[position + 1].start() if position + 1 < len(groups) else len(body)].strip(',')
            match = _LAW_MARK.fullmatch(claim)
            if match is None:
                return ()
            laws.append(match[1])
        options.append(tuple(laws))
    return tuple(options) if len(set(options)) == len(options) else ()


@dataclass(frozen=True)
class LawIdentification(ConceptDecisionProblem):
    changes: tuple
    labels: tuple[str, ...]
    answer_options: tuple[tuple[str, ...], ...] = ()

    type_code = MULTIPLICATION_LAW

    @property
    def key(self):
        return 'law-identification', self.changes

    @property
    def laws(self):
        return tuple(_law(before, after) for before, after in self.changes)

    def check_step(self, text, resolved, *, require_reasoning=False):
        original = _compact(text)
        choice = _CHOICE_ANSWER.fullmatch(original)
        if choice:
            if not self.answer_options:
                raise ValueError('선택지 번호와 법칙을 연결할 수 없습니다. 법칙 이름을 적어 주세요.')
            token = choice[1]
            number = ord(token) - ord('①') + 1 if _LAW_OPTION.fullmatch(token) else int(token)
            if not 1 <= number <= len(self.answer_options):
                return _error('multiplication_law_choice_range', '문제에 있는 보기 번호를 선택해 주세요.')
            # Reuse law and reasoning checks; a choice number is not reasoning evidence.
            work = ','.join(law + '법칙' for law in self.answer_options[number - 1])
        else:
            work = _PREFIX.sub('', original)
        markers = list(_LAW_GROUP.finditer(work))
        if markers:
            if markers[0].start() or any(marker[1] not in self.labels for marker in markers):
                raise ValueError('Unknown transformation label')
            claims = [(self.labels.index(marker[1]), work[marker.end():markers[i + 1].start() if i + 1 < len(markers) else len(work)])
                      for i, marker in enumerate(markers)]
        elif len(parts := work.split(',')) == len(self.laws) and all(_LAW_MARK.fullmatch(part) for part in parts):
            claims = list(enumerate(parts))
        else:
            needed = 'law' if _LAW_MARK.search(work) else 'law_reason'
            pending = next((i for i in range(len(self.laws)) if (needed, i) not in resolved), 0)
            claims = [(pending, work)]
        evidence = set(resolved)
        for index, claim in claims:
            expected = self.laws[index]
            names = {match[1] for match in _LAW_MARK.finditer(claim)}
            reasons = {law for law, pattern in _LAW_REASON.items() if re.search(pattern, claim)}
            if not names and not reasons:
                raise ValueError('Name the law or explain the changed structure')
            if (names and names != {expected}) or (reasons and reasons != {expected}):
                return _error('multiplication_law_mismatch', f'({self.labels[index]})에서 순서가 바뀌었는지, 묶는 위치가 바뀌었는지 확인해 보세요.')
            if names:
                evidence.add(('law', index))
            if reasons:
                evidence.add(('law_reason', index))
        resolved.update(evidence)
        named = all(('law', i) in resolved for i in range(len(self.laws)))
        supported = all(('law_reason', i) in resolved for i in range(len(self.laws)))
        if named and require_reasoning and not supported:
            return _success('multiplication_law_reasoning_required', False, '각 단계에서 무엇이 바뀌었는지 한 줄씩 적어 주세요.')
        return _success('multiplication_law_checked', named)

    def explain(self):
        answer = ', '.join(f'({label}) {_LAW_NAMES[law]}' for label, law in zip(self.labels, self.laws, strict=True)) + '이에요.'
        if self.answer_options and self.laws in self.answer_options:
            answer = chr(ord('①') + self.answer_options.index(self.laws)) + ', ' + answer
        return answer


_DISTRIBUTION_GIVENS = re.compile(rf'a\*?c=({_NUM})(?:,|이고)?a\*?\(b([+-])c\)=({_NUM})')


@dataclass(frozen=True)
class DistributedValue(ConceptDecisionProblem):
    ac: Fraction
    operation: str
    difference: Fraction

    type_code = MULTIPLICATION_LAW

    @property
    def key(self):
        return 'distributed-value', self.ac, self.operation, self.difference

    @property
    def value(self):
        return self.difference + self.ac * (1 if self.operation == '-' else -1)

    def _shows_distribution(self, expression):
        first, second = map(lambda side: Counter(_signed_terms(_tree(side.replace('x', 'a')))), expression.split('='))
        contribution = self.ac if self.operation == '+' else -self.ac
        return any((left == Counter([self.difference]) and right == Counter([('a', 1), contribution]))
                   or (left == Counter([('a', 1)]) and right == Counter([self.difference, -contribution]))
                   for left, right in ((first, second), (second, first)))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _PREFIX.sub('', _compact(text))
        work = re.sub(r'a(?=[bc(])', 'a*', work)
        if re.search(r'[xy]', work):
            raise ValueError('Keep the products named in the question')
        if work.count('=') > 1:
            pieces = work.split('=')
            evidence = set(resolved)
            complete = False
            for left, right in zip(pieces, pieces[1:]):
                result = self.check_step(f'{left}={right}', evidence, require_reasoning=require_reasoning)
                if not result[0]:
                    return result
                complete |= result[1]
            resolved.update(evidence)
            return _success('multiplication_distribution', complete)
        grouped, expanded = f'a*(b{self.operation}c)', f'a*b{self.operation}a*c'
        if work in {f'{grouped}={expanded}', f'{expanded}={grouped}'}:
            resolved.add('distribution_identity')
            return _success('multiplication_distribution', False)
        if '=' in work and work.count('=') == 1 and _law(*map(_tree, work.split('='))) == '분배':
            return _error('multiplication_distribution_givens', '문제에 주어진 a×(b−c) 식을 펼쳐 보세요.')
        expression = work.replace('a*b', 'x').replace('a*c', f'({self.ac})').replace(grouped, f'({self.difference})')
        if 'x' in expression and '=' in expression:
            equation = _equation(expression, 'x')
            if equation['root'] != self.value:
                return _error('multiplication_distribution_value', '괄호를 풀 때 두 번째 항의 부호와 주어진 값을 다시 확인해 보세요.')
            if 'a*c' in work or self._shows_distribution(expression):
                resolved.add('distribution_identity')
            finished = equation['complete']
        else:
            try:
                finished = rational(expression) == self.value
            except ValueError:
                if '=' in expression:
                    left, right = expression.split('=', 1)
                    if rational(left) == rational(right):
                        return _success('multiplication_distribution_given', False)
                raise
            if not finished:
                return _error('multiplication_distribution_value', '분배법칙으로 두 항을 만들어 a×b의 값을 다시 확인해 보세요.')
        if require_reasoning and finished and 'distribution_identity' not in resolved:
            return _success('multiplication_law_reasoning_required', False, '분배법칙으로 어떤 식을 얻는지 적어 주세요.')
        return _success('multiplication_distribution', finished)

    def explain(self):
        undo = '+' if self.operation == '-' else '−'
        return f'a×(b{self.operation}c)=a×b{self.operation}a×c이므로 a×b={self.difference}{undo}({self.ac})={self.value}예요.'


def _law_problem(text, compact):
    compact = compact.replace('[', '(').replace(']', ')')
    if '연립' in compact or not re.search(r'법칙|a\*?\(b[+-]c\)', compact):
        return None
    if (givens := _DISTRIBUTION_GIVENS.search(compact)) and re.search(r'a\*?b의값', compact):
        ac, operation, difference = givens.groups()
        return DistributedValue(rational(ac), operation, rational(difference))
    changes, labels = [], []
    for line in text.splitlines():
        if match := re.fullmatch(r'\(([가나다1-3])\)\s*:?\s*(.+?)=(.+)', _compact(line)):
            before, after = map(_tree, match.group(2, 3))
            if _law(before, after) is None:
                return None
            labels.append(match[1])
            changes.append((before, after))
    if not changes and (match := re.search(r'([a-c0-9.()+*/-]+)=([a-c0-9.()+*/-]+)(?:에서|에)(?:사용한|이용한)', compact)):
        before, after = map(_tree, match.groups())
        if _law(before, after):
            changes.append((before, after))
            labels.append('1')
    if changes and len(labels) == len(set(labels)):
        return LawIdentification(tuple(changes), tuple(labels), _law_options(text, tuple(labels)))
    return _law_original(text)

_FUNCTION_ASK = re.compile(r'함수(?:인지|인가|입니까|여부|인지아닌지|가되는지)')
_FUNCTION_YES = re.compile(r'^(?:y(?:는|가)?)?(?:x의)?함수(?:이다|입니다|예요|다)(?![가-힣])|^예$|^함수$')
_FUNCTION_NO = re.compile(r'^(?:y(?:는|가)?)?(?:x의)?함수(?:가|는)?(?:아니|아닙|아냐)|^아니(?:요|다)?$')
_FUNCTION_UNIQUE = re.compile(r'(?:x값|x의값|입력).*?(?:y값|y의값|출력).*?(?:하나(?:씩|만|로|이다|정해)|유일)')
_FUNCTION_PAIR = rf'x=({_NUM})(?:일때|이면|에서|,)y(?:=|는|값은)({_NUM})'
_FUNCTION_WITNESS = re.compile(rf'{_FUNCTION_PAIR}(?:또는|과|와|,|및)(?:y=)?({_NUM})')
_FUNCTION_SINGLE = re.compile(_FUNCTION_PAIR)
_FUNCTION_EXPRESSION = re.compile(r'y=([0-9xy.()+*/-]+)(?![0-9a-z.()+*/=^²³√-])')
_PRICE = re.compile(r'한개에([0-9]+)원.{0,25}x개.{0,12}(?:값|가격)(?:이|은)?y원')
_PAIR_DOMAIN = re.compile(r'(?:정의역|입력(?:의집합)?|x값의집합)[:=：]?\{([^{}]+)\}')


@dataclass(frozen=True)
class FunctionDecision(ConceptDecisionProblem):
    relation: str
    data: tuple = ()
    domain: tuple = ()

    type_code = FUNCTION_DEFINITION

    @property
    def key(self):
        return self.type_code, self.relation, self.data, self.domain

    @property
    def function(self):
        if self.relation == 'line':
            return True
        return self.relation == 'pairs' and all(len({y for arg, y in self.data if arg == x}) == 1 for x in self.domain)

    def includes(self, x, y):
        if self.relation == 'pairs':
            return (x, y) in self.data
        if self.relation == 'absolute':
            return y.denominator == 1 and x == abs(y)
        if x.denominator != 1 or y.denominator != 1:
            return False
        if self.relation == 'divisors':
            return x > 0 and y > 0 and x % y == 0
        if self.relation == 'odd_sum':
            return x > 0 and y > 0 and (x + y) % 2 == 1
        return self.relation == 'pencil_case' and x >= 0 and y >= 0

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _PREFIX.sub('', _compact(text))
        conclusions = set()
        evidence = set(resolved)
        for piece in filter(None, _SPLIT_REASON.split(work)):
            if _FUNCTION_NO.search(piece):
                conclusions.add(False)
            if _FUNCTION_YES.search(piece):
                conclusions.add(True)
            points = [tuple(map(rational, p)) for p in _PAIR.findall(piece)]
            if witness := _FUNCTION_WITNESS.search(piece):
                x, first, second = map(rational, witness.groups())
                points += [(x, first), (x, second)]
            elif single := _FUNCTION_SINGLE.search(piece):
                points.append(tuple(map(rational, single.groups())))
            if points:
                if self.relation == 'line':
                    a, b, c = self.data
                    valid = all(a * x + b * y == c for x, y in points)
                else:
                    valid = all(self.includes(x, y) for x, y in points)
                if not valid:
                    return _error('function_counterexample_invalid', '적은 대응쌍이 문제에서 준 조건을 실제로 만족하는지 확인해 보세요.')
                evidence.update(('function_pair', *point) for point in points)
            if self.relation == 'line' and not points and (formula := _FUNCTION_EXPRESSION.search(piece)):
                if system_row_key(_row(formula[0])) != self.data:
                    return _error('function_rule_changed', '한 x값에 어떤 y값이 정해지는지 주어진 식이나 값을 다시 확인해 보세요.')
                evidence.add('function_reason')
            if _FUNCTION_UNIQUE.search(piece):
                if not self.function:
                    return _error('function_unique_output', '같은 x에 대응하는 서로 다른 y값을 찾을 수 있는지 확인해 보세요.')
                if self.relation == 'pairs':
                    evidence.add('function_reason')
            absent = re.search(rf'x=({_NUM})(?:에서|에|일때)(?:대응하는)?y(?:값)?(?:가|이)?없', piece)
            if absent and self.relation == 'pairs':
                x = rational(absent[1])
                if x not in self.domain or any(arg == x for arg, _ in self.data):
                    return _error('function_counterexample_invalid', '정의역에 속하면서 대응하는 y가 없는 x값을 확인해 보세요.')
                evidence.add('function_reason')
        if conclusions and conclusions != {self.function}:
            return _error('function_decision_wrong', 'x 하나에 y가 정확히 하나씩 대응하는지 다시 확인해 보세요.')
        points = [item[1:] for item in evidence if isinstance(item, tuple) and item[0] == 'function_pair']
        if any(y != other_y and x == other_x for x, y in points for other_x, other_y in points):
            evidence.add('function_reason')
        if not conclusions and evidence == resolved and not (_FUNCTION_UNIQUE.search(work) and self.function):
            raise ValueError('Expected a function judgment or a reason')
        resolved.update(evidence)
        if conclusions and require_reasoning and 'function_reason' not in resolved:
            message = ('각 x에서 y가 하나로 정해지는 관계식이나 대응 관계를 적어 주세요.' if self.function
                       else '같은 x에서 다른 두 y값이 실제로 가능한 예나 y가 없는 예를 적어 주세요.')
            return _success('function_reasoning_required', False, message)
        return _success('function_decision_checked', bool(conclusions))

    def explain(self):
        if self.function:
            return '한 x값에 정확히 하나의 y값이 대응하므로 y는 x의 함수예요.'
        examples = {'absolute': 'x=2에 y=2와 y=−2', 'divisors': 'x=6에 y=1과 y=2',
                    'odd_sum': 'x=1에 y=2와 y=4', 'pencil_case': '연필이 1자루인 필통에 볼펜이 0자루 또는 1자루'}
        if self.relation in examples:
            return f'{examples[self.relation]}가 가능하므로 함수가 아니에요.'
        for x in self.domain:
            outputs = sorted({y for arg, y in self.data if arg == x})
            if len(outputs) > 1:
                return f'x={x}에 서로 다른 y={outputs[0]}, y={outputs[1]}가 대응하므로 함수가 아니에요.'
            if not outputs:
                return f'정의역의 x={x}에 대응하는 y가 없으므로 함수가 아니에요.'
        raise ValueError('No counterexample')


def _function_condition(body):
    points = tuple(sorted(set(tuple(map(rational, p)) for p in _PAIR.findall(body))))
    if points and re.search(r'대응|순서쌍', body):
        if not 1 <= len(points) <= 24:
            return None
        domain = tuple(sorted({x for x, _ in points}))
        if match := _PAIR_DOMAIN.search(body):
            domain = tuple(sorted(set(map(rational, match[1].split(',')))))
            if not domain or any(x not in domain for x, _ in points):
                return None
        return FunctionDecision('pairs', points, domain)
    if re.search(r'자연수x(?:의|가갖는)약수(?:인|를)?y|y가자연수x의약수', body):
        return FunctionDecision('divisors')
    if re.search(r'절댓값이x가되는정수y|정수y의절댓값이x', body):
        return FunctionDecision('absolute')
    if re.search(r'x\+y(?:의값)?이홀수.{0,10}(?:자연수x,y|두자연수)|두자연수x,y.{0,10}x\+y.{0,5}홀수', body):
        return FunctionDecision('odd_sum')
    if re.search(r'필통.{0,16}연필x자루.{0,6}볼펜y자루', body):
        return FunctionDecision('pencil_case')
    if price := _PRICE.search(body):
        return FunctionDecision('line', system_row_key(_row(f'y={price[1]}x')))
    if not re.search(r'x=', body) and len(formulas := _FUNCTION_EXPRESSION.findall(body)) == 1:
        row = _row(f'y={formulas[0]}')
        return FunctionDecision('line', system_row_key(row)) if row[1] else None
    return None


def _function_problem(compact):
    if not _FUNCTION_START.search(compact) or not _FUNCTION_ASK.search(compact):
        return None
    if any(mark in compact for mark in '①②③④⑤') or '중하나' in compact:
        return None
    return _function_condition(compact)


def _system_parts(text):
    text = re.sub(r'\$\s*\(\s*\)\s*$', '$', text)
    text = _ARRAY.sub('', text)
    text = _BREAK.sub('\n', text)
    text = re.sub(r'(?:[.⋯…]|\\ldots|\\cdots)*(?:[ \t]*[㉠㉡])', '', text)
    result = []
    for line in re.split(r'[\n,;，；]', normalize_math_text(text)):
        for chunk in re.findall(r'[xy0-9.()+*/=\- \t]+', line):
            equation = re.sub(r'[ \t]+', '', chunk).strip('.')
            if '=' in equation and re.search('[xy]', equation):
                result.append(equation)
    return tuple(result)


def _system_status(rows):
    if solve_system_rows(rows) is not None:
        return 'one'
    return 'infinite' if system_row_key(rows[0]) == system_row_key(rows[1]) else 'none'


def _count_answer(text):
    if answer := _COUNT_ANSWER.match(_PREFIX.sub('', _compact(text))):
        value = answer[1].removesuffix('개')
        if value.startswith(('무수', '무한')):
            return 'infinite'
        if value in {'없', '0'}:
            return 'none'
        return 'one' if value in {'한', '1', '유일'} else 'other'
    return None


@dataclass(frozen=True)
class SystemCount(ConceptDecisionProblem):
    equations: tuple[str, str]
    rows: tuple

    type_code = SYSTEM_SOLUTION_COUNT

    @property
    def key(self):
        return self.type_code, tuple(sorted(map(system_row_key, self.rows)))

    @property
    def result(self):
        return _system_status(self.rows)

    def check_step(self, text, resolved, *, require_reasoning=False):
        evidence = set(resolved)
        conclusions = set()
        for piece in _SPLIT_REASON.split(_PREFIX.sub('', normalize_math_text(text))):
            piece = _compact(piece)
            if not piece:
                continue
            count = _count_answer(piece)
            if count:
                conclusions.add(count)
            geometry = {kind for kind, expression in _LINE_REASON.items() if re.search(expression, piece)}
            if geometry:
                if geometry != {self.result}:
                    return _error('system_count_lines_wrong', '두 직선의 기울기와 절편을 각각 비교해 보세요.')
                evidence.add('system_line_relation')
                continue
            if count:
                continue
            if point := _PAIR.search(piece):
                pair = tuple(map(rational, point.groups()))
                if self.result != 'one' or pair != solve_system_rows(self.rows):
                    return _error('system_count_point_wrong', '같은 좌표가 주어진 두 방정식을 모두 만족하는지 대입해 보세요.')
                evidence.add('system_count_proof')
                continue
            if determinant := re.fullmatch(r'(?:D|행렬식)=(.+)', piece):
                a, b, _ = self.rows[0]
                d, e, _ = self.rows[1]
                if rational(determinant[1]) != a * e - b * d:
                    return _error('system_count_determinant', '두 식의 x계수와 y계수의 곱을 교차해 빼는 계산을 확인해 보세요.')
                if self.result == 'one':
                    evidence.add('system_count_proof')
                continue
            if '=' not in piece:
                raise ValueError('Expected a transformed equation, line relation, or solution count')
            row = _row(piece)
            indices = {i for i, original in enumerate(self.rows) if system_row_key(original) == system_row_key(row)}
            if indices:
                evidence.update(('system_count_row', i) for i in indices)
            elif not any(row[:2]):
                _, _, constant = row
                if self.result == 'one' or (not constant) != (self.result == 'infinite'):
                    return _error('system_count_elimination_wrong', '같은 문자의 계수를 맞추고 두 식을 빼면 양변에 무엇이 남는지 확인해 보세요.')
                if constant and self.result == 'none':
                    first, second = self.rows
                    index = 0 if first[0] else 1
                    difference = first[2] * second[index] - second[2] * first[index]
                    if abs(constant) in {abs(difference / first[index]), abs(difference / second[index]), abs(difference)}:
                        evidence.add('system_count_proof')
                    elif not all(('system_count_row', i) in evidence for i in range(2)):
                        return _error('system_count_elimination_wrong', '두 식을 어떻게 배로 만든 뒤 빼었는지 적고 남은 상수를 확인해 보세요.')
            elif self.result != 'one' or sum(v * x for v, x in zip(row[:2], solve_system_rows(self.rows), strict=True)) != row[2]:
                return _error('system_count_changed_equation', '정리한 식이 주어진 두 식 중 하나와 같은 직선인지 확인해 보세요.')
            elif sum(bool(value) for value in row[:2]) == 1:
                evidence.add(('system_solved_variable', 'x' if row[0] else 'y'))
        if {('system_solved_variable', 'x'), ('system_solved_variable', 'y')} <= evidence:
            evidence.add('system_count_proof')
        if conclusions and conclusions != {self.result}:
            return _error('system_count_wrong', '평행이면 교점이 없고, 일치하면 모든 점을 공유하고, 교차하면 교점이 한 개라는 관계를 확인해 보세요.')
        resolved.update(evidence)
        compared_rows = ('system_line_relation' in resolved
                         and all(('system_count_row', i) in resolved for i in range(2)))
        proven = 'system_count_proof' in resolved or compared_rows
        if conclusions and require_reasoning and not proven:
            return _success('system_count_reasoning_required', False, '두 식을 정리한 식이나, 가감 또는 대입으로 확인한 근거를 적어 주세요.')
        return _success('system_count_checked', bool(conclusions))

    def explain(self):
        relation = {'infinite': '두 직선이 일치해서', 'none': '두 직선이 서로 다른 평행선이어서', 'one': '두 직선이 한 점에서 만나서'}
        return relation[self.result] + ' ' + _COUNT_TEXT[self.result]


def _system_count_problem(text, compact):
    if not re.search(r'연립(?:일차)?방정식|두직선', compact) or not _COUNT_QUERY.search(compact):
        return None
    equations = _system_parts(text)
    if len(equations) != 2:
        return None
    rows = tuple(map(_row, equations))
    if not all(any(row[:2]) for row in rows):
        return None
    return SystemCount(equations, rows)


def read_concept_decision(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return None
    try:
        compact = _compact(text)
        return _system_count_problem(text, compact) or _law_problem(text, compact) or _function_problem(compact)
    except (ValueError, ArithmeticError):
        return None


def matches_concept_decision_answer(problem, answer):
    if not isinstance(problem, ConceptDecisionProblem) or not isinstance(answer, str):
        return False
    try:
        return problem.check_step(answer, set())[0:2] == (True, True)
    except (ValueError, ArithmeticError):
        return False

_ORIGINAL_CALCULATION = re.compile(r'\\begin\s*\{(?:array|aligned)\}(?:\s*\{[lcr]+\})?(.*?)'
                                   r'\\end\s*\{(?:array|aligned)\}', re.S)


def _law_original(text):
    original = _ORIGINAL_CALCULATION.search(text)
    if not original:
        return None
    canonical_lines = tuple(_compact(line).lstrip('=&') for line in _BREAK.split(original[1]))
    if len(canonical_lines) < 3:
        return None
    first, second, third = map(_tree, canonical_lines[:3])
    changes = ((first, second), (second, third))
    if not all(_law(*change) for change in changes):
        return None
    labels = ('가', '나') if '(가)' in text and '(나)' in text else ('1', '2')
    return LawIdentification(changes, labels, _law_options(text, labels))


def _selected_original(text, number):
    markers = list(_SELECTED.finditer(text.translate(_PARTS)))
    if [int(marker[1]) for marker in markers] != list(range(1, len(markers) + 1)) or not 1 <= number <= len(markers):
        return None
    text = text.translate(_PARTS)
    end = markers[number].start() if number < len(markers) else len(text)
    return text[markers[number - 1].end():end].strip()


def _stock_choice(question, answer, choice):
    answer = answer.strip()
    if type(choice) is not int or not 1 <= choice <= 5 or answer != chr(ord('①') + choice - 1):
        return None
    options = re.split(r'[①-⑤]', question) if '①' in question else re.split(r'\([1-5]\)', question)
    return options[choice] if choice < len(options) else None


def curated_concept_decision_target(row, entry):
    """Bind a tidied exercise to the original expressions, option or numbered part."""
    answer = row['answer'] or ''
    if hashlib.sha256(canonical(answer).encode()).hexdigest() != entry.get('source_answer_sha256'):
        return None
    target, source = entry['target_text'], row['question_text']
    code = entry['type_code']
    problem = read_concept_decision(target)
    if not problem or problem.type_code != code:
        return None
    choice, part = entry.get('source_choice'), entry.get('subquestion')
    try:
        if code == FUNCTION_DEFINITION:
            if choice is not None and row['question_type'] == '선택형' and part is None:
                selected = _stock_choice(source, answer, choice)
                original = _function_condition(_compact(selected or ''))
                answer = '함수가 아니다' if '함수가아닌것' in _compact(source) else ''
            elif row['question_type'] == '단답형' and choice is None:
                original = read_concept_decision(source)
                answer = _selected_original(answer, part) if type(part) is int else answer.rsplit(',', 1)[-1]
                if type(part) is int and not _FUNCTION_ASK.search(_compact(_selected_original(source, part) or '')):
                    return None
            else:
                return None
        elif code == SYSTEM_SOLUTION_COUNT and choice is None and row['question_type'] == '단답형':
            if part is not None:
                if type(part) is not int or not _COUNT_QUERY.search(_compact(source)):
                    return None
                source, answer = _selected_original(source, part), _selected_original(answer, part)
                original = read_concept_decision('연립방정식의 해의 개수\n' + (source or ''))
            else:
                original = read_concept_decision(source)
            # Some models append a reformulation after the categorical answer.
            status = _count_answer(answer or '')
            answer = _COUNT_TEXT.get(status, '')
        elif code == MULTIPLICATION_LAW and part is None:
            original = read_concept_decision(source)
            if row['question_type'] == '선택형':
                answer = _stock_choice(source, answer, choice)
            elif choice is not None:
                return None
        else:
            return None
        if original and original.key == problem.key and matches_concept_decision_answer(problem, answer):
            return target
    except (ValueError, ArithmeticError):
        return None
    return None
