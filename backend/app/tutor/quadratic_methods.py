"""Check method-specific quadratic work with exact rational and radical roots."""

import re
from dataclasses import dataclass

from .formula_text import top_level_separators, unwrap_parentheses
from .geometry_exact import compact, formula_key, rational, spelling, square_root, value
from .quadratic import _branches, _compact, _Polynomial, _polynomial
from .step_verifier import MAX_TEXT, expression_notation

ZERO_PRODUCT_TYPE = '9103005'
SUBSTITUTE_ROOT_TYPE = '9103002'
SQUARE_ROOT_METHOD_TYPE = '9103014'
COMPLETING_SQUARE_TYPE = '9103017'
QUADRATIC_FORMULA_TYPE = '9103019'
QUADRATIC_METHOD_TYPES = {
    SUBSTITUTE_ROOT_TYPE: ((3, 1, '03'), '주어진 값을 대입해 이차방정식의 해 확인하기',
                           '후보를 하나씩 양변에 넣고 계산한 값이 같은 후보만 골라 보세요.'),
    ZERO_PRODUCT_TYPE: ((3, 1, '03'), '곱이 0인 이차방정식의 풀이',
                        '곱이 0이면 두 인수 중 적어도 하나가 0이에요. 인수별로 식을 세워 보세요.'),
    SQUARE_ROOT_METHOD_TYPE: ((3, 1, '03'), '제곱근을 이용한 이차방정식의 풀이',
                              '제곱식만 한쪽에 남기고 제곱근의 양수와 음수 경우를 살펴보세요.'),
    COMPLETING_SQUARE_TYPE: ((3, 1, '03'), '완전제곱식을 이용한 이차방정식의 풀이',
                             '이차항의 계수를 1로 만든 뒤, 일차항 계수의 절반을 제곱해 양변에 더해 보세요.'),
    QUADRATIC_FORMULA_TYPE: ((3, 1, '03'), '근의 공식을 이용한 이차방정식의 풀이',
                            '한쪽을 0으로 정리해 a, b, c를 확인하고 근의 공식에 대입해 보세요.'),
}
_METHOD_PATTERNS = {
    ZERO_PRODUCT_TYPE: r'(?:(?:AB=0|곱이0)(?:의)?성질|곱이0임|곱이0인성질)(?:을|를)이용(?:하여|해|해서)',
    SQUARE_ROOT_METHOD_TYPE: r'제곱근을이용(?:하여|해|해서)',
    COMPLETING_SQUARE_TYPE: r'완전제곱식(?:을이용(?:하여|해|해서)|으로고쳐|으로나타내어)',
    QUADRATIC_FORMULA_TYPE: r'근의공식(?:을이용(?:하여|해|해서)|으로)',
}
_SOLVE = r'(?:풀(?:어라|으시오|어보세요|어주세요|어줘|어)|구(?:하여라|하시오|하세요|해))'
_ANSWER = re.compile(r'^(?:정답|답)(?:은)?[:：=]?')
_CONCLUSION = re.compile(r'^(?:따라서|그러므로|∴|\\therefore)')
_REAL = (1, 0)
_ZERO = (0, 0, 0)
_DISCRIMINANT = 'b^2-4*a*c'
_COEFFICIENTS = re.compile(r'[abc]=[^=,]+(?:,[abc]=[^=,]+)*')
_NO_REAL_ROOTS = re.compile(r'(?:실수(?:인)?)?(?:해|실근)(?:이|가|는|은)?(?:없다|없음|없어요)')
_FORMULA_NAMES = str.maketrans({'a': '(11)', 'b': '(13)', 'c': '(17)', 'D': '(19)'})
_CANDIDATE_TASK = re.compile(
    rf'([a-z])의값이([0-9,.+*/()\-]+)일때,?(?:다음)?이차방정식(.+?)의해를(?:모두)?{_SOLVE}'
)
_CANDIDATE_CHECK = re.compile(r'([a-z])=([^:：]+?)(?:(?:을|를)?대입하면|[:：])(.+)')


def _symbolic_formula_key(text):
    return formula_key(text.translate(_FORMULA_NAMES).replace('±', '+'))


_SYMBOLIC_FORMULAS = {_symbolic_formula_key(f'(-b±√({radicand}))/(2a)')
                      for radicand in ('D', _DISCRIMINANT)}


def _discriminant(coefficients):
    c, b, a = coefficients
    return b * b - 4 * a * c


def _discriminant_forms(coefficients):
    c, b, a = coefficients
    operation = '+' if a * c < 0 else '-'
    return {f'({coefficient})^2{product}' for coefficient in {b, -b}
            for product in (f'-4*({a})*({c})', f'{operation}4*({abs(a)})*({abs(c)})')}


def _substitution_key(text):
    text = re.sub(r'(?<![\w)])\+(?=√)', '', text.replace('±', '+'))
    return formula_key(text, identities=True)


def _formula_root_keys(coefficients):
    _, b, a = coefficients
    forms = set()
    for expression in _discriminant_forms(coefficients):
        for denominator in (f'(2*({a}))', f'({2 * a})'):
            for sign in ('+', '-'):
                signed_radical = f'{sign}√({expression})'
                forms.add(f'({-b}{signed_radical})/{denominator}')
                forms.add(f'({-b})/{denominator}{signed_radical}/{denominator}')
                if not b:
                    forms.add(f'{signed_radical}/{denominator}')
    return {_substitution_key(text) for text in forms}


def _exact_roots(polynomial):
    c, b, _ = polynomial.monic()
    spread = b * b / 4 - c
    shifts = square_root(spread) if spread else {}
    return frozenset(_root_key(shifts, scale=sign, shift=-b / 2) for sign in (-1, 1))


def _root_key(number, *, scale=1, shift=0):
    terms = {term: scale * amount for term, amount in number.items()}
    terms[_REAL] = terms.get(_REAL, 0) + shift
    return tuple(sorted((term, amount) for term, amount in terms.items() if amount))


def _input_text(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Quadratic work is too long')
    text = re.sub(r'\\(?:neq|ne)(?![a-z])|!=', '≠', text)
    text = re.sub(r'\\(?:geq|ge)(?![a-z])|>=', '≥', text)
    return expression_notation(compact(text.replace(r'\pm', '±').replace('；', ';')).rstrip('.。\\'))


def _square_equality(left, right):
    """Check that one side is a perfect square and the other is constant."""
    if left.degree == 0:
        left, right = right, left
    if left.degree != 2 or right.degree:
        return False
    c, b, a = left.coefficients
    return b * b == 4 * a * c


def _given_square(body, sides, variable):
    if _square_equality(*sides):
        return True
    for text, opposite in zip(body.split('='), reversed(sides)):
        if opposite.degree:
            continue
        for index in top_level_separators(text, '+-', balanced=True):
            if (index and text[index - 1] not in '+-*/' and _polynomial(text[:index], variable).square
                    and not _polynomial(text[index:], variable).degree):
                return True
    return False


def _written_square(text, variable):
    expression = unwrap_parentheses(text)
    if not expression.endswith('^2'):
        return False
    base = expression[:-2]
    return base == variable or unwrap_parentheses(base) != base


@dataclass(frozen=True)
class QuadraticRootCheck:
    source_text: str
    variable: str
    candidates: tuple
    left: _Polynomial
    right: _Polynomial
    type_code = SUBSTITUTE_ROOT_TYPE
    preserve_answer_prefix = True
    unreadable_step = '예를 들어 x=1: 2(1)²+1=3(1)처럼 후보와 양변 계산을 한 줄에 적어 주세요.'

    @property
    def key(self):
        return 'quadratic-root-check', self.left.plus(self.right, -1).monic(), self.candidates

    @property
    def instruction(self):
        return QUADRATIC_METHOD_TYPES[self.type_code][2]

    @staticmethod
    def _evaluate(polynomial, candidate):
        c, b, a = polynomial.coefficients
        return (a * candidate + b) * candidate + c

    @property
    def roots(self):
        return frozenset(candidate for candidate in self.candidates
                         if self._evaluate(self.left, candidate) == self._evaluate(self.right, candidate))

    def is_work(self, text):
        return bool(re.search(r'[0-9=≠]|없', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _CONCLUSION.sub('', _input_text(text))
        answer = _ANSWER.match(text)
        if answer:
            text = text[answer.end():]
        if trial := _CANDIDATE_CHECK.fullmatch(text):
            variable, raw_candidate, calculation = trial.groups()
            candidate = rational(raw_candidate)
            if variable != self.variable or candidate not in self.candidates:
                return False, False, 'quadratic_candidate_not_given', '문제에 주어진 후보 값을 하나 골라 대입해 보세요.'
            parts = re.split(r'(=|≠)', calculation)
            if len(parts) != 3:
                raise ValueError('Expected one comparison between the sides')
            given_pair = (self._evaluate(self.left, candidate), self._evaluate(self.right, candidate))
            written_pair = rational(parts[0]), rational(parts[2])
            if written_pair not in (given_pair, given_pair[::-1]) or ((parts[1] == '=') != (given_pair[0] == given_pair[1])):
                return False, False, 'quadratic_candidate_substitution', '이 후보를 원래 방정식의 양변에 넣고 다시 계산해 보세요.'
            resolved.add(('quadratic_candidate', candidate))
            return True, False, 'quadratic_candidate_checked', '양변의 값을 확인했어요. 남은 후보도 확인해 보세요.'
        no_roots = _NO_REAL_ROOTS.fullmatch(text)
        results = (frozenset() if no_roots else
                   frozenset(rational(part.removeprefix(f'{self.variable}=')) for part in _branches(text)))
        roots = self.roots
        if results - roots or (answer or no_roots) and results != roots:
            return False, False, 'quadratic_candidate_wrong_result', '양변의 값이 같아지는 후보를 빠짐없이 적어 보세요.'
        if results != roots:
            return True, False, 'quadratic_candidate_more_roots', '아직 확인할 후보가 남아 있어요.'
        if require_reasoning and any(('quadratic_candidate', candidate) not in resolved for candidate in self.candidates):
            return True, False, 'quadratic_candidate_reasoning_required', '각 후보를 대입한 뒤 양변의 값이 같은지 식으로 보여 주세요.'
        return True, True, 'quadratic_candidate_roots', '주어진 후보 중 방정식의 해를 모두 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            result = ', '.join(f'{self.variable}={root}' for root in sorted(self.roots))
            return f'양변의 값이 같은 후보는 {result}예요.' if result else '주어진 후보 중 양변의 값이 같은 수가 없어요.'
        return self.instruction


@dataclass(frozen=True)
class QuadraticMethod:
    source_text: str
    variable: str
    type_code: str
    original: _Polynomial
    given_sides: frozenset
    roots: frozenset
    preserve_answer_prefix = True

    unreadable_step = '한 줄에는 식 하나를 적어 주세요. 두 해는 쉼표로 나누거나 ±로 나타낼 수 있어요.'

    @property
    def instruction(self):
        return QUADRATIC_METHOD_TYPES[self.type_code][2]

    @property
    def key(self):
        return 'quadratic', self.original.monic()

    def is_work(self, text):
        return bool(re.search(r'[=＝0-9√]', text) or (
            self.type_code in {QUADRATIC_FORMULA_TYPE, SQUARE_ROOT_METHOD_TYPE} and '없' in text
        ))

    def _quadratic_step(self, text, resolved):
        if len(parts := text.split('=')) != 2 or self.variable not in text:
            return None
        try:
            left, right = (_polynomial(part, self.variable) for part in parts)
        except ValueError:
            return None
        if max(left.degree, right.degree) < 2:
            return None
        difference = left.plus(right, -1)
        if difference.degree != 2 or difference.monic() != self.original.monic():
            return (False, False, 'quadratic_method_square_changed',
                    '양변에 적용한 계산과 제곱을 전개했을 때의 계수를 확인해 보세요.')
        if self.type_code == QUADRATIC_FORMULA_TYPE:
            zero_form = left if right.coefficients == _ZERO else right if left.coefficients == _ZERO else None
            if zero_form:
                resolved.add(('formula_coefficients', zero_form.coefficients))
            return True, False, 'quadratic_method_equivalent', self.instruction
        sides = frozenset((left.coefficients, right.coefficients))
        if self.type_code == ZERO_PRODUCT_TYPE:
            return True, False, 'quadratic_method_split_factors', self.instruction
        if (_square_equality(left, right) and sides != self.given_sides
                and _written_square(parts[int(left.degree == 0)], self.variable)):
            resolved.add('square_step')
            return True, False, 'quadratic_method_square_step', '제곱의 값에서 양수와 음수 경우를 확인해 보세요.'
        return True, False, 'quadratic_method_equivalent', self.instruction

    def _root_branch(self, branch):
        if re.search('[π°가-힣]', branch) or set(re.findall('[A-Za-z]', branch)) - {self.variable}:
            raise ValueError('Only numeric expressions are supported')
        parts = branch.split('=')
        if len(parts) == 1 and self.variable not in branch:
            return _root_key(value(branch)), True, False, False
        if len(parts) != 2:
            raise ValueError('Expected one root equation')
        left, right = parts
        if self.variable in right and self.variable not in left:
            left, right = right, left
        polynomial = _polynomial(left, self.variable)
        if polynomial.degree != 1:
            raise ValueError('Expected a linear branch equation')
        constant, coefficient, _ = polynomial.coefficients
        rhs = value(right)
        root = _root_key(rhs, scale=1 / coefficient, shift=-constant / coefficient)
        isolated = unwrap_parentheses(left) == self.variable
        zero_condition = not rhs and (not isolated or len(self.roots) > 1)
        centered = not isolated and constant / coefficient == self.original.monic()[1] / 2
        return root, isolated, zero_condition, centered

    def _root_work(self, text):
        roots, finals, conditions, square_roots = set(), set(), set(), set()
        for branch in _branches(text):
            if branch.count('±') > 1:
                raise ValueError('Ambiguous signs')
            signs = (branch.replace('±', '+'), branch.replace('±', '-')) if '±' in branch else (branch,)
            for signed in signs:
                root, isolated, zero_condition, centered = self._root_branch(signed)
                roots.add(root)
                if isolated:
                    finals.add(root)
                if zero_condition:
                    conditions.add(root)
                if centered:
                    square_roots.add(root)
        return roots, finals, conditions, square_roots

    def _formula_coefficients(self, resolved):
        transformed = {step[1] for step in resolved if isinstance(step, tuple) and step[0] == 'formula_coefficients'}
        return {self.original.coefficients} | transformed

    def _formula_setup(self, text, resolved):
        left, _, right = text.partition('=')
        coefficients = self._formula_coefficients(resolved)
        if self.variable not in 'abc' and _COEFFICIENTS.fullmatch(text):
            labels, numbers = zip(*(part.split('=') for part in text.split(',')))
            values = tuple(map(rational, numbers))
            if len(set(labels)) != len(labels) or not any(
                tuple(group['cba'.index(label)] for label in labels) == values for group in coefficients
            ):
                return False, False, 'quadratic_method_wrong_coefficients', self.instruction
            return True, False, 'quadratic_method_coefficients', self.instruction
        if left == self.variable and '=' not in right and '±' in right and re.search('[abcD]', right):
            if _symbolic_formula_key(right) in _SYMBOLIC_FORMULAS:
                return True, False, 'quadratic_method_formula', self.instruction
            return (False, False, 'quadratic_method_wrong_formula',
                    '분자의 -b와 b²-4ac, 분모의 2a를 확인해 보세요.')
        if not right:
            return None
        symbolic_key = formula_key(_DISCRIMINANT)
        keys = {formula_key(form) for group in coefficients for form in _discriminant_forms(group)}
        if (left.casefold() in {'d', '판별식'} and left != self.variable) or formula_key(left) == symbolic_key:
            numeric = [part for part in right.split('=') if formula_key(part) != symbolic_key]
        elif formula_key(left) in keys:
            numeric = text.split('=')
        else:
            return None
        if numeric:
            values = {rational(part) for part in numeric}
            if not any(values == {_discriminant(group)} for group in coefficients):
                return (False, False, 'quadratic_method_wrong_discriminant',
                        'b²에서 4ac를 빼요. 특히 a와 c의 부호를 확인해 보세요.')
            if any(formula_key(part) in keys for part in numeric):
                resolved.add('formula_substitution')
        return True, False, 'quadratic_method_discriminant', '이 값을 근호 안에 넣고 분자와 분모를 확인해 보세요.'

    def _formula_chain(self, text, resolved):
        parts = text.split('=')
        if len(parts) < 3 or parts[0] != self.variable or len(_branches(text)) != 1:
            return None, None
        work, setup = [], None
        for part in parts[1:]:
            row = f'{self.variable}={part}'
            if setup := self._formula_setup(row, resolved):
                if not setup[0]:
                    return None, setup
            else:
                work.append(self._root_work(row))
        if not work:
            return None, setup
        if any(roots != work[-1][0] for roots, *_ in work):
            return None, (False, False, 'quadratic_method_wrong_root', '근의 공식을 계산하는 동안 해가 달라졌어요.')
        return work[-1], None

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _CONCLUSION.sub('', _input_text(text))
        explicit_answer = _ANSWER.match(text)
        if explicit_answer:
            text = text[explicit_answer.end():]
        formula_method = self.type_code == QUADRATIC_FORMULA_TYPE
        square_method = self.type_code == SQUARE_ROOT_METHOD_TYPE
        if (formula_method or square_method) and _NO_REAL_ROOTS.fullmatch(text):
            if self.roots:
                return False, False, 'quadratic_method_wrong_root', '근호 안의 값에서 실수 해가 나오는지 다시 확인해 보세요.'
            evidence = {'formula_substitution'} if formula_method else {'square_step', 'square_nonnegative'}
            if require_reasoning and not evidence & resolved:
                reason = ('b²-4ac에 계수를 대입해 계산한 줄을 적어 주세요.' if formula_method
                          else '제곱식만 남기거나 제곱한 값이 0 이상인 이유를 식으로 보여 주세요.')
                return True, False, 'quadratic_method_reasoning_required', reason
            return True, True, 'quadratic_method_roots', '근호 안의 값이 음수여서 실수 해가 없어요.'
        if square_method and not self.original.coefficients[1]:
            if text == f'{self.variable}^2≥0':
                resolved.add('square_nonnegative')
                return True, False, 'quadratic_method_square_step', '제곱한 값은 0 이상이에요. 양변에 이 조건을 적용해 보세요.'
            if (equality := re.fullmatch(r'(.+)\^2=(.+)', text)) and self.variable not in text and '±' not in text:
                candidate, actual = value(equality[1]), value(equality[2])
                if _root_key(candidate) not in self.roots or actual != value(f'({equality[1]})^2'):
                    return False, False, 'quadratic_method_wrong_root', '적은 수를 제곱해서 원래 제곱식의 값이 되는지 살펴보세요.'
                resolved.add(('square_root', _root_key(candidate)))
                return True, False, 'quadratic_method_square_step', '이 해를 제곱하여 확인했어요. 가능한 해를 모두 적어 보세요.'
        if formula_method and (setup := self._formula_setup(text, resolved)) is not None:
            return setup
        if '±' not in text and (quadratic := self._quadratic_step(text, resolved)) is not None:
            return quadratic
        chain, chain_message = self._formula_chain(text, resolved) if formula_method else (None, None)
        if chain_message:
            return chain_message
        roots, finals, conditions, square_roots = chain or self._root_work(text)
        if roots - self.roots:
            return False, False, 'quadratic_method_wrong_root', '적은 값과 부호를 원래 방정식에 대입해 확인해 보세요.'
        all_finals = finals | {root for root in self.roots if ('final_root', root) in resolved}
        if explicit_answer and finals and finals != self.roots:
            return False, False, 'quadratic_method_missing_root', '아직 빠진 해가 있어요. 다른 인수나 제곱근의 반대 부호도 확인해 보세요.'
        if formula_method and '√' in text:
            substitutions = set().union(*(_formula_root_keys(group) for group in self._formula_coefficients(resolved)))
            if any(_substitution_key(part) in substitutions
                   for branch in _branches(text) for part in branch.split('=')):
                resolved.add('formula_substitution')
        resolved.update(('final_root', root) for root in finals)
        resolved.update(('zero_condition', root) for root in conditions)
        resolved.update(('square_root', root) for root in square_roots)
        if all_finals != self.roots:
            return True, False, 'quadratic_method_more_roots', '문자를 혼자 남기고 나올 수 있는 해를 모두 적어 보세요.'
        if require_reasoning:
            if self.type_code == ZERO_PRODUCT_TYPE:
                proven = all(('zero_condition', root) in resolved for root in self.roots)
                reason = '각 인수가 0이 되는 조건을 각각 적어 주세요.'
            elif self.type_code == COMPLETING_SQUARE_TYPE:
                proven = 'square_step' in resolved
                reason = '양변을 어떻게 바꿔 완전제곱식을 만들었는지 적어 주세요.'
            elif formula_method:
                proven = 'formula_substitution' in resolved
                reason = 'b²-4ac에 계수를 대입해 계산한 줄이나 그 식을 근의 공식에 넣은 줄을 적어 주세요.'
            else:
                proven = 'square_step' in resolved or all(('square_root', root) in resolved for root in self.roots)
                reason = '제곱식만 남기거나, 제곱근의 두 부호를 적용한 줄을 적어 주세요.'
            if not proven:
                return True, False, 'quadratic_method_reasoning_required', reason
        return True, True, 'quadratic_method_roots', '원래 이차방정식의 해를 모두 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            answers = ', '.join(f'{self.variable}={spelling(dict(root))}' for root in sorted(self.roots))
            if self.type_code == ZERO_PRODUCT_TYPE:
                return f'각 인수를 0으로 놓아 얻은 해는 {answers}예요.'
            if self.type_code == QUADRATIC_FORMULA_TYPE:
                coefficients = self.original.coefficients
                _, b, a = coefficients
                discriminant = _discriminant(coefficients)
                if not self.roots:
                    return f'근호 안의 값은 {discriminant}예요. 음수의 제곱근은 실수 범위에 없으므로 실수 해가 없어요.'
                return f'근의 공식에 대입하면 {self.variable}=({-b}±√({discriminant}))/({2 * a})예요. 해는 {answers}예요.'
            c, b, _ = self.original.monic()
            shift = '+' + str(b / 2) if b > 0 else str(b / 2) if b else ''
            square = f'({self.variable}{shift})²={b * b / 4 - c}'
            if not self.roots:
                return f'{square}로 정리돼요. 제곱한 값은 0 이상이므로 실수 해가 없어요.'
            return f'제곱식으로 정리하면 {square}예요. 가능한 해는 {answers}예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        first = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (first or rows[-1])['reason'] if rows else self.instruction


def read_quadratic_method(text):
    if not isinstance(text, str) or not any(word in text for word in ('제곱근', '완전제곱식', '성질', '곱이', '공식', '값이')):
        return None
    try:
        prompt = _compact(text)
        if match := _CANDIDATE_TASK.fullmatch(prompt):
            variable, raw_candidates, body = match.groups()
            candidates = tuple(sorted({rational(part) for part in raw_candidates.split(',')}))
            if not 2 <= len(candidates) <= 12 or body.count('=') != 1:
                return None
            left, right = (_polynomial(part, variable) for part in body.split('='))
            if left.plus(right, -1).degree == 2:
                return QuadraticRootCheck(text, variable, candidates, left, right)
            return None
        for code, method in _METHOD_PATTERNS.items():
            prefix = re.fullmatch(rf'(?:다음)?이차방정식(?:을|의해를){method}{_SOLVE}[.。:]?(.+)', prompt)
            fronted = re.fullmatch(rf'{method}(?:다음)?이차방정식(?:을|의해를){_SOLVE}[.。:]?(.+)', prompt)
            suffix = re.fullmatch(rf'(?:이차방정식)?(.+?)(?:을|를|의해를){method}{_SOLVE}', prompt)
            match = prefix or fronted or suffix
            if not match:
                continue
            body = match[1]
            variables = set(re.findall(r'[A-Za-z]', body))
            if len(variables) != 1 or body.count('=') != 1:
                return None
            (variable,) = variables
            left, right = (_polynomial(side, variable) for side in body.split('='))
            original = left.plus(right, -1)
            if original.degree != 2:
                return None
            if code == ZERO_PRODUCT_TYPE and not (
                left.factored and right.coefficients == _ZERO or right.factored and left.coefficients == _ZERO
            ):
                return None
            if code == SQUARE_ROOT_METHOD_TYPE and not _given_square(body, (left, right), variable):
                return None
            roots = (frozenset() if code in {QUADRATIC_FORMULA_TYPE, SQUARE_ROOT_METHOD_TYPE} and _discriminant(original.coefficients) < 0
                     else _exact_roots(original))
            return QuadraticMethod(text, variable, code, original,
                                   frozenset((left.coefficients, right.coefficients)), roots)
    except (ArithmeticError, ValueError):
        return None
    return None


def matches_quadratic_method_answer(problem, answer):
    try:
        if isinstance(problem, QuadraticRootCheck):
            return problem.check_step(answer, set())[:2] == (True, True)
        text = _ANSWER.sub('', _CONCLUSION.sub('', _input_text(answer)))
        if not problem.roots:
            return bool(_NO_REAL_ROOTS.fullmatch(text))
        roots, finals, _, _ = problem._root_work(text)
        return roots == finals == problem.roots
    except (ArithmeticError, ValueError):
        pass
    return False
