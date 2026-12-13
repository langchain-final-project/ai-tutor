"""확인한 직각과 변 길이를 바탕으로 피타고라스 풀이를 검증한다."""

import re
from dataclasses import dataclass, replace
from fractions import Fraction

from .formula_text import unwrap_parentheses
from .geometry_exact import geometry_measurements, inconsistent_dimensions, length_unit, rational_square_root
from .quadratic import _polynomial
from .step_verifier import MAX_TEXT, expression_value, normalize_math_text

PYTHAGOREAN_SIDE = '8208001'
PYTHAGOREAN_CLASSIFY = '8208019'
PYTHAGOREAN_UNKNOWN = '8208015'
RECTANGLE_DISTANCE = '8208025'
RECTANGLE_DISTANCE_HINT = '직사각형에서 마주 보는 꼭짓점까지의 거리 제곱을 각각 더해 두 합을 비교해 보세요.'
RIGHT_TRIANGLE_CHOICES = '8208014'
RIGHT_TRIANGLE_CHOICES_HINT = '각 보기에서 가장 긴 변의 제곱을 나머지 두 변의 제곱의 합과 비교해 보세요.'

_CONFIRM_RIGHT = '어느 꼭짓점이 직각인지, 또는 빗변이 어느 변인지 원본에서 확인해 주세요.'
_CONFIRM_RIGHT_MARK = '원본 그림에 직각 표시가 있는지, 있다면 어느 꼭짓점인지 확인해 주세요.'
_CONFIRM_LENGTHS = '그림에 표시된 각 변의 길이와 미지수의 위치를 확인해 주세요.'
_CONFIRM_CONFLICT = '본문과 확인한 조건의 직각 위치나 변의 길이가 서로 달라요. 원본 표시를 확인해 주세요.'
_OPT_NUM = r'(?:\d{1,10}(?:\.\d{1,10})?|\.\d{1,10})'
_RATIONAL = rf'{_OPT_NUM}(?:/{_OPT_NUM})?'
_ROOT = rf'√(?:\((?P<group>{_RATIONAL})\)|(?P<bare>{_OPT_NUM}))'
_RADICAL = re.compile(rf'(?P<factor>{_RATIONAL}\*?)?{_ROOT}(?:/(?P<divisor>{_OPT_NUM}))?')
_LENGTH_ATOM = rf'(?:{_RATIONAL}\*?)?√(?:\({_RATIONAL}\)|{_OPT_NUM})(?:/{_OPT_NUM})?|{_RATIONAL}'
_TERM = rf'(?:{_LENGTH_ATOM}|[a-z](?:[+-]{_RATIONAL})?|{_RATIONAL}\*?[a-z](?:[+-]{_RATIONAL})?|{_RATIONAL}[+-][a-z])'
_TERM_END = r'(?=$|[,.;:!?。！？)]|[가-힣])'
_UNIT = r'(?:mm|cm|dm|km|m|㎜|㎝|㎞|미터|센티미터|밀리미터|데시미터|킬로미터)'
_RIGHT_MARK = re.compile(
    rf'(?:∠|각)([A-Z]{{1,3}})(?:의크기)?(?:(?:=|이|가|는|은)90(?:°|도)?{_TERM_END}|(?:이|가|는|은)직각)'
    r'|(?:꼭짓점|점)?([A-Z])(?:에서|이|가)직각'
)
_ANGLE_VALUE = re.compile(rf'(?:∠|각)([A-Z]{{1,3}})(?:의크기)?(?:=|이|가|는|은)([0-9]{{1,3}}(?:\.[0-9]+)?)(?:°|도)?{_TERM_END}')
_TRIANGLE_LABEL = re.compile(r'(?:삼각형|△)([A-Z]{3})(?![A-Z])')
_RECTANGLE_LABEL = re.compile(r'직사각형([A-Z]{4})(?![A-Z])')
_NAMED_SIDE = re.compile(
    rf'(?:선분|변)?([A-Z]{{2}})(?:의길이)?(?:=|는|은|이|가)\(?({_TERM})\)?({_UNIT})?{_TERM_END}'
)
_THREE_SIDES = re.compile(
    r'세변(?:의길이(?:의비)?)?(?:가|는|이|은)(?:각각)?(.+?)(?=인(?:직각)?삼각형|일때|인경우|이고|이다|[.;。]|$)'
)
_REQUEST_RIGHT = re.compile(r'(?:가|이)되(?:기위한|도록|려면)|되게하는')
_REQUEST_CLASSIFY = re.compile(r'(?:어떤삼각형|삼각형의종류|예각[·,]?직각[·,]?둔각|예각,?직각,?둔각)')
_ASK = re.compile(r'(?:구하(?:여라|시오|세요)|구해(?:라|줘|보세요|주세요)|말하(?:여라|시오|세요)|말해줘|구하라|얼마|알려)')
_TARGET_SIDE = re.compile(r'([A-Z]{2})의길이(?:를|을)')
_RELATION = re.compile(r'[=<>≤≥]')
_CLASSIFICATION = re.compile(r'(예각|직각|둔각)(?:삼각형)?(?:이다|이에요|입니다)?')
_LEGS = re.compile(
    rf'(?:두직각변의길이|직각을이루는두변의길이|직각을낀두변의길이)(?:는|가|=)(?:각각)?'
    rf'({_TERM})({_UNIT})?[,:과와]({_TERM})({_UNIT})?{_TERM_END}'
)
_ASK_HYPOTENUSE = re.compile(
    rf'직각삼각형(?:의|에서){_LEGS.pattern}(?:이다[.。]|일때,?|인경우,?)'
    r'(?:이직각삼각형의)?빗변의길이를(?:구하시오|구하여라|구하세요|구하라|구해보세요)[.。]?'
)
_HYPOTENUSE = re.compile(rf'빗변(?:의길이)?(?:는|가|=|이|은)({_TERM})({_UNIT})?{_TERM_END}')
_HYPOTENUSE_LABEL = re.compile(r'빗변(?:은|이|=|인)([A-Z]{2})|([A-Z]{2})(?:이|가)빗변')
_NO_PICTURE = object()
_ZERO = Fraction()
_CHOICE_LABELS = 'ㄱㄴㄷㄹㅁㅂ'
_CHOICE_MARKS = str.maketrans({mark: label for marks in ('㉠㉡㉢㉣㉤㉥', '①②③④⑤⑥')
                              for mark, label in zip(marks, _CHOICE_LABELS, strict=True)})
_RIGHT_CHOICE_PROMPT = re.compile(
    r'(?:다음중|세변의길이가(?:각각)?다음(?:보기|<보기>|과)?(?:와같은삼각형중에서|같은삼각형중에서|같을때)[,，]?)'
    r'직각삼각형(?:이되는|인|이아닌)것(?:을모두|만을|을)?(?:골라라|고르시오|고르세요|골라보세요|고르면\?|은\?)'
    r'[.:]?(?:<보기>|보기:?)?(.*)'
)
_OPTION = re.compile(rf'([{_CHOICE_LABELS}])[.):]?([^{_CHOICE_LABELS}]+)')
_CHOICE_PROOF = re.compile(rf'([{_CHOICE_LABELS}])[:.](.+)')
_NOT_EQUAL = re.compile(r'([^=<>≤≥≠!]+)(?:≠|!=)([^=<>≤≥≠!]+)')


def _compact(text):
    text = normalize_math_text(text)
    text = text.replace('\\sqrt', '√').replace('sqrt', '√')
    text = re.sub(r'루트\s*(?=[0-9(])', '√', text)
    text = re.sub(rf'\\(?:mathrm|text)\s*\{{\s*~?\s*({_UNIT})\s*\}}', r'\1', text)
    symbols = {'\\angle': '∠', '\\triangle': '△', '\\circ': '°', '\\degree': '°'}
    text = re.sub(r'\\(?:angle|triangle|circ|degree|overline|overrightarrow|overleftrightarrow|mathrm|text)(?![a-z])',
                  lambda m: symbols.get(m[0], ''), text)
    text = re.sub(r'\^\s*\{\s*(2|°)\s*\}', r'^\1', text)
    text = text.replace('²', '^2').replace('^°', '°').replace('，', ',')
    # 공백만으로 떨어진 숫자를 OCR에서 하나의 수로 합치지 않는다.
    text = re.sub(r'(?<=[0-9])\s+(?=[0-9])', '?', text)
    text = re.sub(r'\{([A-Z]{2,3}|cm|mm|km|m)\}', r'\1', text)
    return ''.join(text.split()).replace('{', '(').replace('}', ')')


def _length_square(text):
    text = unwrap_parentheses(re.sub(rf'{_UNIT}$', '', text))
    if match := _RADICAL.fullmatch(text):
        factor = Fraction((match['factor'] or '1').rstrip('*'))
        divisor = Fraction(match['divisor'] or '1')
        square = (factor / divisor) ** 2 * Fraction(match['group'] or match['bare'])
        if square <= 0:
            raise ValueError('Nonpositive length')
        return square
    _, rational = expression_value(text, '')
    if rational <= 0:
        raise ValueError('Nonpositive length')
    return rational * rational


def _polynomial_values(text, variable):
    # 근호가 남는 경우에는 그 근호를 제곱한 항만 유리수 다항식으로 바꾼다.
    def squared_root(match):
        return f'({_length_square(match[1])})'

    text = re.sub(rf'\(({_LENGTH_ATOM})\)\^2', squared_root, text)
    text = re.sub(rf'(√(?:\({_RATIONAL}\)|{_OPT_NUM}))\^2', squared_root, text)

    def rational_root(match):
        square = _length_square(match[0])
        value = rational_square_root(square)
        return f'({value})' if value is not None else match[0]

    text = _RADICAL.sub(rational_root, text)
    if '√' in text or len(text) > MAX_TEXT:
        raise ValueError('Unsupported radical expression')
    return _polynomial(text, variable).coefficients


def _sum_terms(text):
    text = unwrap_parentheses(text)
    depth = start = 0
    operator = '+'
    for index, character in enumerate(text):
        if character == '(':
            depth += 1
        elif character == ')':
            depth -= 1
        elif (depth == 0 and character in '+-' and index
                and text[index - 1] not in '+-*/^'):
            yield operator, text[start:index]
            operator, start = character, index + 1
    yield operator, text[start:]


def _additive_terms(text, variable):
    terms = tuple(_sum_terms(text))
    if len(terms) != 2:
        return None
    (_, left), (operator, right) = terms
    return _polynomial_values(left, variable), operator, _polynomial_values(right, variable)


def _plus(left, right, sign=1):
    return tuple(a + sign * b for a, b in zip(left, right))


def _at_root(polynomial, square):
    constant, linear, quadratic = polynomial
    rational = rational_square_root(square)
    reduced = constant + quadratic * square
    return reduced + linear * rational == 0 if rational is not None else reduced == linear == 0


def _positive_roots(polynomial):
    constant, linear, quadratic = polynomial
    if not quadratic:
        if not linear:
            if not constant:
                raise ValueError('The problem does not determine a length')
            return ()
        value = -constant / linear
        return (value * value,) if value > 0 else ()
    discriminant = linear * linear - 4 * quadratic * constant
    if discriminant < 0:
        return ()
    if not linear:
        square = -constant / quadratic
        return (square,) if square > 0 else ()
    root = rational_square_root(discriminant)
    if root is None:
        raise ValueError('Unsupported length radicals')
    roots = {(-linear + root) / (2 * quadratic), (-linear - root) / (2 * quadratic)}
    return tuple(value * value for value in roots if value > 0)


@dataclass(frozen=True)
class _Side:
    text: str
    polynomial: tuple
    linear: Fraction = _ZERO
    constant: Fraction = _ZERO

    def positive_at(self, square):
        if not self.linear:
            return self.polynomial[0] > 0
        if self.linear > 0 and self.constant >= 0:
            return True
        if self.linear < 0 and self.constant <= 0:
            return False
        product = self.linear ** 2 * square
        constant = self.constant ** 2
        return product > constant if self.linear > 0 else product < constant


def _side(text, variable):
    text = unwrap_parentheses(re.sub(rf'{_UNIT}$', '', text))
    if not re.search(r'[a-z]', text):
        return _Side(text, (_length_square(text), _ZERO, _ZERO))
    linear, constant = expression_value(text, variable)
    if not linear:
        return _Side(text, (_length_square(text), _ZERO, _ZERO))
    return _Side(text, (constant ** 2, 2 * linear * constant, linear ** 2), linear, constant)


def _display_length(square):
    root = rational_square_root(square)
    return str(root) if root is not None else f'√({square})'


@dataclass(frozen=True)
class PythagoreanProblem:
    source_text: str
    type_code: str
    sides: tuple
    hypotenuses: tuple
    variable: str = ''
    side_labels: tuple = ()
    answers: tuple = ()
    triangle_kind: str = ''
    unit: str = ''

    unreadable_step = '각 변과 제곱식, 마지막 답을 확인해 주세요. 근호는 √ 또는 sqrt로 적을 수 있어요.'
    relation_hint = '빗변의 제곱과 직각변 두 제곱의 합을 나타낸 식도 적어 주세요.'
    incorrect_relation_hint = '빗변이 직각을 마주 보는지와 양변의 제곱 관계를 다시 확인해 보세요.'
    incorrect_terms_hint = '제곱식의 각 항이 그림에서 확인한 변에 대응하는지 확인해 보세요.'
    incorrect_length_hint = '빗변을 다시 확인하고, 제곱에서 구한 양의 값을 확인해 보세요.'

    @property
    def key(self):
        cases = tuple(sorted(
            (self.sides[index].polynomial, tuple(sorted(s.polynomial for i, s in enumerate(self.sides) if i != index)))
            for index in self.hypotenuses
        ))
        return self.type_code, cases, self.answers, self.triangle_kind

    @property
    def instruction(self):
        if self.triangle_kind:
            return '가장 긴 변의 제곱을 다른 두 변의 제곱의 합과 비교해 삼각형의 종류를 적어 주세요.'
        return '직각을 마주 보는 변과 직각을 이루는 두 변의 제곱 관계를 쓰고, 구한 값을 적어 주세요.'

    def is_work(self, text):
        return bool(re.search(r'\d|=|²|√|삼각형|빗변', text))

    def _squares(self, index):
        leg1, leg2 = (side.polynomial for i, side in enumerate(self.sides) if i != index)
        return leg1, leg2, self.sides[index].polynomial

    def _grounded_comparison(self, texts, polynomials):
        """비교에 쓰인 제곱항마다 주어진 변에 대응하는지 확인한다."""
        aligned = unsupported_terms = False
        for index in self.hypotenuses:
            leg1, leg2, longest = self._squares(index)
            comparisons = ((leg1, '+', leg2, longest), (longest, '-', leg1, leg2), (longest, '-', leg2, leg1))
            for first, operator, second, other in comparisons:
                value = _plus(first, second, 1 if operator == '+' else -1)
                for position in range(2):
                    if polynomials[position] != value or polynomials[1 - position] != other:
                        continue
                    aligned = True
                    terms = _additive_terms(texts[position], self.variable)
                    if terms == (first, operator, second) or operator == '+' and terms == (second, '+', first):
                        return True, False, True
                    unsupported_terms |= terms is not None
        return False, unsupported_terms, aligned

    def _classify_step(self, text, resolved):
        leg1, leg2, longest = self._squares(self.hypotenuses[0])
        leg_sum = _plus(leg1, leg2)[0]
        if named := re.fullmatch(r'가장긴변(?:의길이)?(?:=|은|는|이|가)(.+)', text):
            if _length_square(named[1]) != longest[0]:
                return False, False, 'pythagorean_longest_side', '세 변의 길이를 비교해서 가장 긴 변을 골라 보세요.'
            return True, False, 'pythagorean_longest_side', '가장 긴 변의 제곱을 다른 두 변의 제곱의 합과 비교해 보세요.'
        if final := _CLASSIFICATION.fullmatch(text):
            if final[1] != self.triangle_kind:
                return False, False, 'pythagorean_triangle_kind', '가장 긴 변의 제곱과 나머지 제곱의 합을 다시 비교해 보세요.'
            if 'comparison' not in resolved:
                return True, False, 'pythagorean_reasoning_required', '세 변 중 가장 긴 변을 고르고, 제곱을 비교한 식도 적어 주세요.'
            return True, True, 'pythagorean_triangle_kind', '제곱의 비교와 삼각형의 종류가 일치해요.'

        parts = _RELATION.split(text)
        if not 2 <= len(parts) <= 5:
            raise ValueError('Expected a comparison or equality chain')
        polynomials = [_polynomial_values(part, '') for part in parts]
        for index, relation in enumerate(_RELATION.findall(text)):
            left, right = (polynomial[0] for polynomial in polynomials[index:index + 2])
            if not {'<': left < right, '>': left > right, '=': left == right,
                    '≤': left <= right, '≥': left >= right}[relation]:
                return False, False, 'pythagorean_square_comparison', '양쪽을 먼저 계산하고 비교 기호를 확인해 보세요.'
            pair = parts[index:index + 2]
            grounded, unsupported, aligned = self._grounded_comparison(pair, polynomials[index:index + 2])
            if unsupported:
                return False, False, 'pythagorean_square_terms', '비교식의 각 항이 주어진 변의 제곱인지 확인해 보세요.'
            if relation == '=' and left == right == leg_sum and any(
                _additive_terms(part, '') in {(leg1, '+', leg2), (leg2, '+', leg1)} for part in pair
            ):
                resolved.add('leg_sum_checked')
            if relation in '<>=' and (grounded or aligned and 'leg_sum_checked' in resolved):
                resolved.add('comparison')
            elif not aligned and relation != '=':
                return False, False, 'pythagorean_longest_side', '주어진 변 중 가장 긴 변의 제곱과 나머지 두 변의 제곱의 합을 비교해 주세요.'
        return True, False, 'pythagorean_square_comparison', '제곱을 비교한 뒤 예각, 직각, 둔각 중 하나를 적어 보세요.'

    def _substitute_sides(self, text):
        replacements = {label: side.text for label, side in zip(self.side_labels, self.sides)}
        return re.sub(r'[A-Z]{2}', lambda m: f'({replacements.get("".join(sorted(m[0])), m[0])})', text)

    def _checked_relation(self, _written, substituted, polynomials):
        grounded, unsupported, _ = self._grounded_comparison(substituted, polynomials)
        return grounded, unsupported

    def _numeric_square_setup(self, parts, polynomials):
        """A numeric leg sum/difference can precede introducing a variable."""
        if len(self.hypotenuses) != 1 or len(self.answers) != 1:
            return False
        unknown = [i for i, side in enumerate(self.sides) if side.text == self.variable]
        if len(unknown) != 1:
            return False
        # In a chain the named side and its derivation need not be adjacent.
        target = self.sides[unknown[0]].polynomial
        if any(poly not in (target, (self.answers[0], 0, 0)) for poly in polynomials):
            return False
        return any(self._grounded_comparison((part, self.variable + '^2'), (poly, target))[0]
                   for part, poly in zip(parts, polynomials))

    def _equation_step(self, text, resolved):
        written = text.split('=')
        if not 2 <= len(written) <= 5:
            raise ValueError('Expected a single equation or an equality chain')
        parts = [self._substitute_sides(part) for part in written]
        polynomials = [_polynomial_values(part, self.variable) for part in parts]
        checked_relation = self._numeric_square_setup(parts, polynomials)
        for offset, (left, right) in enumerate(zip(polynomials, polynomials[1:])):
            difference = _plus(left, right, -1)
            if any(difference) and not all(_at_root(difference, value) for value in self.answers):
                return False, False, 'pythagorean_relation_changed', self.incorrect_relation_hint
            grounded, unsupported = self._checked_relation(written[offset:offset + 2], parts[offset:offset + 2], (left, right))
            if unsupported:
                return False, False, 'pythagorean_square_terms', self.incorrect_terms_hint
            checked_relation |= grounded
        if checked_relation:
            resolved.add('relation')
        return True, False, 'pythagorean_equivalent_step', '입력한 식을 확인했어요. 양의 길이를 구해 마지막 답을 적어 주세요.'

    def _answer_values(self, text):
        branches = re.split(r'또는|[,;]', text)
        answers = []
        target_labels = {label for label, side in zip(self.side_labels, self.sides) if side.text == self.variable}
        target_labels.update(label[::-1] for label in tuple(target_labels))
        target_labels.add(self.variable)
        for branch in branches:
            sides = branch.split('=')
            if len(sides) == 2:
                if sides[0] in target_labels:
                    branch = sides[1]
                elif sides[1] in target_labels:
                    branch = sides[0]
                else:
                    return None
            elif len(sides) != 1:
                return None
            try:
                answers.append(_length_square(branch))
            except (ValueError, ArithmeticError):
                return None
        return tuple(sorted(set(answers)))

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        text = re.sub(r'^(?:답|해)(?:은)?[:：]?', '', _compact(text)).rstrip('.。')
        text = re.sub(r'^(?:피타고라스정리(?:로|에따라|에의하여)|가장긴변의제곱과비교하면)[:,]?', '', text)
        written, evidence = geometry_measurements(text, self.unit, resolved)
        checked = self._check_normalized(written, resolved, require_reasoning, written != text)
        if checked[0]:
            resolved.update(evidence)
        return checked

    def _check_normalized(self, written, resolved, require_reasoning, converted):
        text = re.sub(rf'(?<=[\d)]){_UNIT}(?:\^[23])?(?=[=+*/^<>,.;)-]|$)', '', written)
        if '°' in written:
            return False, False, 'pythagorean_wrong_unit', '각도와 길이의 단위를 구분해 적어 주세요.'
        if text != written:
            dimensions = dict.fromkeys(re.findall(r'[A-Z]{2}|[a-z]', text), 1)
            parts = re.split(r'[=<>≤≥,;]|또는', written)
            if self.triangle_kind:
                expected = 1 if '가장긴변' in text else 2
                parts[0] = re.sub(r'^가장긴변(?:의길이)?(?:은|는|이|가)', '', parts[0])
            elif self._answer_values(text) is not None:
                expected = 1
            elif not dimensions and '^2' in text and '√' not in text:
                expected = 2
            else:
                expected = None
                if not dimensions and '=' in text and '√' not in text:
                    operands = text.split('=')
                    polynomials = [_polynomial_values(part, self.variable) for part in operands]
                    if self._numeric_square_setup(operands, polynomials):
                        expected = 2
            if inconsistent_dimensions(parts, dimensions, expected=expected):
                return False, False, 'pythagorean_wrong_unit', '변의 길이와 길이의 제곱에 맞는 단위를 확인해 보세요.'
        if self.triangle_kind:
            return self._classify_step(text, resolved)
        if side := re.fullmatch(r'빗변(?:은|이|=)([A-Z]{2})', text):
            label = ''.join(sorted(side[1]))
            if self.side_labels and label not in {self.side_labels[i] for i in self.hypotenuses}:
                return False, False, 'pythagorean_hypotenuse', '직각을 마주 보는 변을 빗변으로 골라 보세요.'
            return True, False, 'pythagorean_hypotenuse', '빗변과 직각을 이루는 두 변의 제곱을 비교해 보세요.'
        if (answers := self._answer_values(text)) is not None:
            if answers != self.answers:
                if converted:
                    return False, False, 'pythagorean_wrong_unit', '단위를 바꾸어 계산한 길이를 확인해 보세요.'
                return False, False, 'pythagorean_wrong_length', self.incorrect_length_hint
            if (require_reasoning or self.type_code == PYTHAGOREAN_UNKNOWN) and 'relation' not in resolved:
                return True, False, 'pythagorean_reasoning_required', self.relation_hint
            return True, True, 'pythagorean_length', '제곱 관계와 답의 길이를 확인했어요.'
        if '=' in text:
            return self._equation_step(text, resolved)
        raise ValueError('Expected an equation or a length')

    def help(self, verification, action):
        if action == 'answer':
            if self.triangle_kind:
                leg1, leg2, hypotenuse = self._squares(self.hypotenuses[0])
                legs = leg1[0] + leg2[0]
                relation = '=' if legs == hypotenuse[0] else '>' if hypotenuse[0] > legs else '<'
                return f'가장 긴 변의 제곱과 나머지 두 제곱의 합을 비교하면 {hypotenuse[0]}{relation}{legs}이므로 {self.triangle_kind}삼각형이에요.'
            answer = ' 또는 '.join(_display_length(value) for value in self.answers)
            return f'빗변의 제곱과 직각변 두 제곱의 합을 같게 놓고 양의 값을 고르면 {self.variable}={answer}예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        first = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (first or rows[-1])['reason'] if rows else self.instruction


class RectangleDistanceProblem(PythagoreanProblem):
    instruction = relation_hint = RECTANGLE_DISTANCE_HINT
    incorrect_relation_hint = incorrect_terms_hint = RECTANGLE_DISTANCE_HINT
    incorrect_length_hint = '마주 보는 꼭짓점의 거리 제곱끼리 더한 뒤, 구한 제곱의 양의 제곱근을 확인해 보세요.'
    unreadable_step = '마주 보는 꼭짓점까지의 거리를 짝지어 제곱식과 마지막 답을 적어 주세요.'

    @property
    def key(self):
        pairs = [tuple(sorted(side.polynomial for side in self.sides[offset::2])) for offset in (0, 1)]
        return self.type_code, tuple(sorted(pairs)), self.answers

    def _checked_relation(self, written, _substituted, _polynomials):
        groups = {1: [], -1: []}
        for direction, text in zip((1, -1), written):
            for sign, term in _sum_terms(text):
                if named := re.fullmatch(r'\(?([A-Z]{2})\)?\^2', unwrap_parentheses(term)):
                    value = ''.join(sorted(named[1]))
                else:
                    if re.search(r'[A-Z]', term):
                        return False, False
                    value = _polynomial_values(term, self.variable)
                    if not any(value):
                        continue
                groups[direction * (-1 if sign == '-' else 1)].append(value)
        if any(len(group) != 2 for group in groups.values()):
            return False, False
        target = next(label for label, side in zip(self.side_labels, self.sides) if side.text == self.variable)
        unknowns = sum(term == target if isinstance(term, str) else any(term[1:])
                       for group in groups.values() for term in group)
        if unknowns != 1:
            return False, False

        def matches(group, offset):
            slots = [(self.side_labels[index], self.sides[index].polynomial) for index in range(offset, 4, 2)]
            return any(all(term in allowed for term, allowed in zip(group, order))
                       for order in (slots, slots[::-1]))

        grounded = any(matches(groups[1], i) and matches(groups[-1], 1 - i) for i in (0, 1))
        return grounded, not grounded

    def help(self, verification, action):
        if action == 'answer':
            a, b, c, d = self.side_labels
            target = next(label for label, side in zip(self.side_labels, self.sides) if side.text == self.variable)
            return f'{a}²+{c}²={b}²+{d}²에서 양의 길이를 구하면 {target}={_display_length(self.answers[0])}예요.'
        return super().help(verification, action)


@dataclass(frozen=True)
class RightTriangleChoices:
    choices: tuple
    choose_right: bool

    type_code = RIGHT_TRIANGLE_CHOICES
    instruction = RIGHT_TRIANGLE_CHOICES_HINT
    unreadable_step = '보기 번호와 비교식을 함께 적어 주세요. 예를 들어 ㄱ: 3²+4²=5²처럼 쓸 수 있어요.'

    @property
    def key(self):
        computed = frozenset(tuple(side.polynomial[0] for side in problem.sides) for _, problem in self.choices)
        return self.type_code, self.choose_right, computed

    @property
    def answer(self):
        return frozenset(label for label, problem in self.choices
                         if (problem.triangle_kind == '직각') == self.choose_right)

    def is_work(self, text):
        return bool(re.search(rf'[{_CHOICE_LABELS}㉠-㉥①-⑥]|\d|=', text))

    def matches_answer(self, text):
        answer = re.sub(r'^(?:정답|답)(?:은|는)?[:：]?', '', _compact(text).translate(_CHOICE_MARKS)).rstrip('.')
        if answer in {'없음', '없다'}:
            return not self.answer
        selected = re.sub(r'[,、와과및]', '', answer)
        if not re.fullmatch(rf'[{_CHOICE_LABELS}]+', selected):
            raise ValueError('Expected choice labels')
        return len(selected) == len(set(selected)) and frozenset(selected) == self.answer

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        work = _compact(text).translate(_CHOICE_MARKS)
        if (proof := _CHOICE_PROOF.fullmatch(work)) and (case := dict(self.choices).get(proof[1])):
            label, equation = proof.groups()
            if unequal := _NOT_EQUAL.fullmatch(equation):
                first, second = unequal.groups()
                left = _polynomial_values(first, '')[0]
                right = _polynomial_values(second, '')[0]
                if left == right:
                    return False, False, 'pythagorean_square_comparison', '양쪽의 제곱을 계산한 값이 같은지 확인해 보세요.'
                equation = first + ('<' if left < right else '>') + second
            if not _RELATION.search(equation):
                raise ValueError('Expected a comparison of squared lengths')
            state = {name for index, name in resolved if index == label}
            correct, _, reason, feedback = case.check_step(equation, state)
            if correct:
                resolved.update((label, name) for name in state)
            return correct, False, reason, feedback
        if not self.matches_answer(text):
            return False, False, 'pythagorean_choices_changed', self.instruction
        if require_reasoning and any((label, 'comparison') not in resolved for label, _ in self.choices):
            return True, False, 'pythagorean_reasoning_required', self.unreadable_step
        return True, True, 'pythagorean_choices_verified', '가장 긴 변을 기준으로 직각인지 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            answer = ', '.join(sorted(self.answer)) or '없음'
            return f'{self.instruction} 조건에 맞는 보기는 {answer}예요.'
        failure = next((row for row in verification['steps']
                        if row['step_id'] == verification['first_error_step_id']), None)
        return failure['reason'] if failure else self.instruction


def _right_triangle_choices(text):
    prompt = _RIGHT_CHOICE_PROMPT.fullmatch(text.translate(_CHOICE_MARKS))
    if prompt is None:
        return None
    body = prompt[1].rstrip('.')
    choices = []
    end = 0
    for option in _OPTION.finditer(body):
        label, lengths = option.groups()
        if option.start() != end or any(key == label for key, _ in choices):
            return None
        end = option.end()
        measurements = lengths.rstrip(';').split(',')
        parts = [re.fullmatch(rf'({_LENGTH_ATOM})({_UNIT})?', length) for length in measurements]
        if len(parts) != 3 or not all(parts):
            return None
        units = {length_unit(part[2]) for part in parts if part[2]}
        if len(units) > 1:
            return None
        sides = tuple(sorted((_side(part[1], '') for part in parts), key=lambda side: side.polynomial[0]))
        a, b, c = (side.polynomial[0] for side in sides)
        kind = '직각' if a + b == c else '예각' if a + b > c else '둔각'
        choices.append((label, PythagoreanProblem(text, RIGHT_TRIANGLE_CHOICES, sides, (2,), triangle_kind=kind,
                                                  unit=next(iter(units), ''))))
    if not 2 <= len(choices) <= 6 or end != len(body):
        return None
    return RightTriangleChoices(tuple(choices), '직각삼각형이아닌' not in text)


def _named_lengths(raw, labels=None):
    lengths = {}
    for match in _NAMED_SIDE.finditer(raw):
        label = ''.join(sorted(match[1]))
        if labels is not None and label not in labels:
            continue
        term, unit = unwrap_parentheses(match[2]), match[3]
        if label in lengths:
            previous, previous_unit = lengths[label]
            if previous != term or unit and previous_unit and unit != previous_unit:
                return None
            unit = unit or previous_unit
        lengths[label] = (term, unit)
    return lengths


def _named_facts(raw, target_side):
    names = tuple(dict.fromkeys(tuple(sorted(m[1])) for m in _TRIANGLE_LABEL.finditer(raw)))
    if len(names) > 1 or (lengths := _named_lengths(raw)) is None:
        return _NO_PICTURE, None
    vertices = set()
    for match in _RIGHT_MARK.finditer(raw):
        label = match[1] or match[2]
        if len(label) == 2:
            return _NO_PICTURE, None
        vertices.add(label[1] if len(label) == 3 else label)
    if len(vertices) > 1:
        return _NO_PICTURE, None
    for label, angle in _ANGLE_VALUE.findall(raw):
        vertex = label[1] if len(label) == 3 else label
        if vertex in vertices and Fraction(angle) != 90:
            return _NO_PICTURE, None
    if not lengths:
        return None, None
    points = set(names[0]) if names else set(''.join(lengths))
    if len(points) != 3 or any(len(set(key)) != 2 or set(key) - points for key in lengths):
        return _NO_PICTURE, None
    if target_side and set(target_side) <= points and target_side not in lengths:
        lengths[target_side] = ('x', None)
    if len(lengths) != 3:
        return lengths, None
    claims = set()
    if vertices:
        right = vertices.pop()
        if right not in points:
            return _NO_PICTURE, None
        claims.add(next(label for label in lengths if right not in label))
    claims.update(''.join(sorted(a or b)) for a, b in _HYPOTENUSE_LABEL.findall(raw))
    if len(claims) > 1 or claims - lengths.keys():
        return _NO_PICTURE, None
    return lengths, next(iter(claims), None)


def _rectangle_distance(target, raw):
    rectangle = _RECTANGLE_LABEL.search(raw)
    goal = _TARGET_SIDE.search(target)
    if not rectangle or not goal:
        return None, None
    vertices = rectangle[1]
    vertex_set = set(vertices)
    inside = set(goal[1]) - vertex_set
    if len(vertex_set) != 4 or len(inside) != 1 or not (set(goal[1]) & vertex_set):
        return None, None
    point, = inside
    unconfirmed = r'아니|아닌|아님|인지|일수|일지도|인것같|(?:으)?로보|(?:이)?라고가정'
    if re.search(rf'(?:직사각형{vertices}|{vertices}(?:은|는|이|가)직사각형)(?:은|는|이|가)?(?:{unconfirmed})', raw):
        return None, '원본에 직사각형으로 주어졌는지 확인해 주세요.'
    present = r'있(?:다(?=[.,;]|[A-Z]{2}|이때|$)|고|으며|을때)'
    if not re.search(rf'{vertices}(?:의|에서)?(?:내부|안쪽|안)(?:에|의)(?:한)?(?:점)?{point}(?![A-Z])'
                     rf'(?:[.,;]|$|에대하(?:여|면)|(?:는|가|이|은){present}|(?:를|을)잡(?:았다|아|고|을때))'
                     rf'|(?:점)?{point}(?:는|가|이|은)직사각형{vertices}(?:의)?(?:내부|안쪽|안)'
                     rf'(?:에{present}|이다(?=[.,;]|$)|[.,;]|$)', raw):
        return None, '점이 직사각형의 내부에 있는지, 어느 꼭짓점까지의 거리가 주어졌는지 확인해 주세요.'
    groups = {frozenset((frozenset(name[::2]), frozenset(name[1::2]))) for name in _RECTANGLE_LABEL.findall(raw)}
    if len(groups) != 1:
        return None, '직사각형의 꼭짓점 이름과 순서를 원본에서 확인해 주세요.'
    labels = tuple(''.join(sorted(vertex + point)) for vertex in vertices)
    target_label = ''.join(sorted(goal[1]))
    facts = _named_lengths(raw, labels)
    if facts is None:
        return None, '본문과 확인한 조건에서 거리가 서로 달라요. 원본에 적힌 길이를 확인해 주세요.'
    target_term, _ = facts.get(target_label, ('x', None))
    if target_term != 'x' or set(facts) - {target_label} != set(labels) - {target_label}:
        return None, _CONFIRM_LENGTHS
    units = {length_unit(unit) for _, unit in facts.values() if unit}
    if len(units) > 1:
        return None, _CONFIRM_LENGTHS

    sides = tuple(_side('x' if label == target_label else facts[label][0], 'x') for label in labels)
    unknown = labels.index(target_label)
    if any(side.linear for i, side in enumerate(sides) if i != unknown):
        return None, _CONFIRM_LENGTHS
    left, opposite, right = (sides[(unknown + offset) % 4].polynomial[0] for offset in (1, 2, 3))
    answer = left + right - opposite
    if answer <= 0:
        return None, _CONFIRM_LENGTHS
    return RectangleDistanceProblem(target, RECTANGLE_DISTANCE, sides, (), 'x', labels, (answer,),
                                    unit=next(iter(units), '')), None


def _read_problem(target, raw):
    wants_kind = bool(_REQUEST_CLASSIFY.search(target))
    wants_right = bool(_REQUEST_RIGHT.search(target)) and ('직각' in target or '90°' in target)
    variables_match = re.search(r'([a-z])(?:(?:의|에)값|(?:을|를)구)', target)
    target_label = _TARGET_SIDE.search(target)
    target_side = ''.join(sorted(target_label[1])) if target_label else ''
    variable = variables_match[1] if variables_match else 'x' if target_side else ''
    labels = ()
    hypotenuses = ()
    bound = None
    if printed := _THREE_SIDES.search(target):
        entries = tuple(re.split(r'[,：:]', printed[1]))
        if len(entries) != 3:
            return None, _CONFIRM_LENGTHS
        units = {length_unit(match[0]) for entry in entries if (match := re.search(rf'{_UNIT}$', entry))}
        if len(units) > 1:
            return None, _CONFIRM_LENGTHS
        has_role_order = re.search(r'빗변(?:의길이)?(?:는|=|이|은|가)([a-z])', raw)
        if has_role_order and has_role_order[1] in entries:
            hypotenuses = (entries.index(has_role_order[1]),)
    else:
        facts, hypotenuse = _named_facts(raw, target_side)
        if facts is _NO_PICTURE:
            return None, _CONFIRM_CONFLICT
        if facts:
            if len(facts) != 3:
                return None, _CONFIRM_LENGTHS
            units = {length_unit(unit) for _, unit in facts.values() if unit}
            if len(units) > 1:
                return None, _CONFIRM_LENGTHS
            labels = tuple(sorted(facts))
            entries = tuple(facts[label][0] for label in labels)
            if hypotenuse:
                hypotenuses = (labels.index(hypotenuse),)
        else:
            leg_matches = _LEGS.findall(raw)
            hypotenuse_matches = {(term, unit) for term, unit in _HYPOTENUSE.findall(raw)}
            if len({tuple(sorted((a, b))) for a, _, b, _ in leg_matches}) > 1 or len(hypotenuse_matches) > 1:
                return None, _CONFIRM_CONFLICT
            if not hypotenuse_matches and raw == target + ';' and _ASK_HYPOTENUSE.fullmatch(target):
                variable = 'x'
                hypotenuse_matches = {(variable, None)}
            if not leg_matches or not hypotenuse_matches:
                return None, _CONFIRM_LENGTHS
            a, a_unit, b, b_unit = leg_matches[0]
            c, c_unit = next(iter(hypotenuse_matches))
            units = {length_unit(unit) for unit in (a_unit, b_unit, c_unit) if unit}
            if len(units) > 1:
                return None, _CONFIRM_LENGTHS
            entries = (a, b, c)
            hypotenuses = (2,)

    letters = set(re.findall(r'[a-z]', ''.join(re.sub(rf'{_UNIT}$', '', text) for text in entries)))
    if wants_kind:
        if letters:
            return None, _CONFIRM_LENGTHS
        sides = tuple(_side(text, '') for text in entries)
        squares = [side.polynomial[0] for side in sides]
        largest = max(range(3), key=squares.__getitem__)
        rest = [squares[i] for i in range(3) if i != largest]
        # 비교를 하기 전에 두 짧은 변의 합이 가장 긴 변보다 큰지 정확히 확인한다.
        gap = squares[largest] - sum(rest)
        if gap >= 0 and gap * gap >= 4 * rest[0] * rest[1]:
            return None, _CONFIRM_CONFLICT
        kind = '직각' if not gap else '예각' if gap < 0 else '둔각'
        if hypotenuses and kind != '직각':
            return None, _CONFIRM_CONFLICT
        return PythagoreanProblem(target, PYTHAGOREAN_CLASSIFY, sides, (largest,), triangle_kind=kind,
                                  unit=next(iter(units), '')), None

    if len(letters) != 1 or variable not in letters:
        return None, _CONFIRM_LENGTHS
    if match := re.search(rf'{re.escape(variable)}([>≥])({_LENGTH_ATOM}){_TERM_END}', raw):
        bound = (_ZERO if match[2] == '0' else _length_square(match[2])), match[1] == '≥'
    sides = tuple(_side(text, variable) for text in entries)
    # 미지수가 길이 자체거나 양수 범위가 주어진 기본형만 자동 판정한다.
    if not bound and not any(side.linear == 1 and not side.constant for side in sides):
        return None, _CONFIRM_LENGTHS
    if not hypotenuses and not wants_right:
        return None, _CONFIRM_RIGHT
    candidate_indices = hypotenuses or tuple(range(3))
    answers = {}
    for index in candidate_indices:
        leg1, leg2 = [side.polynomial for i, side in enumerate(sides) if i != index]
        equation = _plus(sides[index].polynomial, _plus(leg1, leg2), -1)
        for value in _positive_roots(equation):
            if bound and (value < bound[0] or value == bound[0] and not bound[1]):
                continue
            if all(side.positive_at(value) for side in sides):
                answers.setdefault(index, set()).add(value)
    if not answers:
        return None, _CONFIRM_CONFLICT
    values = tuple(sorted(set().union(*answers.values())))
    if len(values) > 1:
        return None, _CONFIRM_RIGHT
    code = PYTHAGOREAN_UNKNOWN if wants_right else PYTHAGOREAN_SIDE
    return PythagoreanProblem(target, code, sides, tuple(answers), variable, labels, values,
                              unit=next(iter(units), '')), None


def prepare_pythagorean(target, notes=''):
    """본문 또는 학생이 확인한 사진 조건에서만 길이와 직각을 읽는다."""
    if not isinstance(target, str) or not isinstance(notes, str):
        return None, None
    target = target.strip()
    if len(target) > MAX_TEXT * 3 or len(notes) > MAX_TEXT * 4:
        return None, None
    if not any(word in target or word in notes for word in ('삼각형', '△', r'\triangle', '피타고라스', '빗변', '직사각형')):
        return None, None
    try:
        compact_target = _compact(target)
        if not notes and (options := _right_triangle_choices(compact_target)):
            return options, None
        if re.search(r'(?:∠|각)[A-Za-z]{1,3}의크기(?:를|을)', compact_target):
            return None, None
        if not _ASK.search(compact_target):
            return None, None
        raw = compact_target + ';' + _compact(notes)
        problem, rectangle_clarification = _rectangle_distance(compact_target, raw)
        if problem is not None:
            return replace(problem, source_text=target), None
        if not (
            '피타고라스' in compact_target or '직각삼각형' in compact_target
            or _THREE_SIDES.search(compact_target) and _REQUEST_CLASSIFY.search(compact_target)
            or ('삼각형' in compact_target or '△' in compact_target)
            and ('90°' in compact_target or '직각' in compact_target or '빗변' in compact_target)
            or notes and ('그림' in compact_target or '삼각형' in compact_target)
            and ('직각' in notes or '빗변' in notes or '90' in notes)
        ):
            if rectangle_clarification:
                return None, rectangle_clarification
            if notes and '그림' in compact_target and (side := _TARGET_SIDE.search(compact_target)):
                given, _ = _named_facts(raw, '')
                label = ''.join(sorted(side[1]))
                if isinstance(given, dict) and len(given) == 2 and label not in given and set(label) <= set(''.join(given)):
                    return None, _CONFIRM_RIGHT_MARK
            return None, None
        problem, clarification = _read_problem(compact_target, raw)
    except (ValueError, ArithmeticError):
        return None, _CONFIRM_LENGTHS
    if problem:
        return replace(problem, source_text=target), None
    return None, rectangle_clarification or clarification


def matches_catalog_answer(problem, answer):
    try:
        if isinstance(problem, RightTriangleChoices):
            return problem.matches_answer(answer)
        text = re.sub(r'^(?:\(해답\)|(?:답|해)(?:은)?)[:：]?', '', _compact(answer)).rstrip('.。')
        if problem.triangle_kind:
            match = _CLASSIFICATION.fullmatch(text)
            return bool(match and match[1] == problem.triangle_kind)
        return problem._answer_values(text) == problem.answers
    except (ValueError, ArithmeticError):
        return False
