"""Model rectangle word problems and filter quadratic roots by actual side lengths."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import split_top_level
from .geometry_exact import compact, length_unit
from .quadratic import QuadraticProblem, _polynomial

RECTANGLE_AREA = '9103050'
RECTANGLE_HINT = '한 변을 문자로 놓고 다른 변의 길이를 같은 문자로 써 보세요. 두 변의 곱이 주어진 넓이예요.'
_NUMBER = r'(?:\d{1,6}(?:\.\d{1,5})?|\d{1,6}/[1-9]\d{0,5})'
_UNIT = r'(?:mm|cm|km|m|㎜|㎝|㎞)'
_MEASURE = rf'({_NUMBER})(?:({_UNIT}))?'
_AREA = re.compile(rf'넓이(?:는|가|이|=)({_NUMBER})(?:({_UNIT})\^2)?(?=이|인|이?고|일|[,.]|$)')
_PERIMETER = re.compile(rf'둘레(?:의길이)?(?:는|가|이|=){_MEASURE}(?=이|인|이?고|일|[,.]|$)')
_STRING = re.compile(rf'(?:길이(?:는|가|이)|길이){_MEASURE}(?:인|의)끈')
_GAP = re.compile(rf'(?:세로(?:의길이)?보다|짧은변(?:의길이)?보다){_MEASURE}(?:만큼)?(?:더)?길')
_RATIO = re.compile(rf'(?:두변(?:의길이)?|가로와세로)(?:의비)?(?:가|는|는각각|가각각)({_NUMBER}):({_NUMBER})')
_LENGTH_ORDER = re.compile(r'가로(?:의길이)?[가는]세로(?:의길이)?보다(?:더)?(?:길|긴)')
_TASK = re.compile(r'(?:을|를)?(?:각각)?(?:구하여라|구하시오|구해보세요|구해줘|구하세요|구해라)$')
_LONG = r'(?:가로(?:의길이)?|긴변(?:의길이)?)'
_SHORT = r'(?:세로(?:의길이)?|짧은변(?:의길이)?)'
_ROLES = {_LONG: 'long', _SHORT: 'short'}
_GOAL = re.compile(rf'({_LONG}(?:와|과|,){_SHORT}(?:의길이)?의차|'
                   rf'{_LONG}(?:와|과|,){_SHORT}|{_LONG}|{_SHORT}|둘레(?:의길이)?)(?:을|를)?(?:각각)?$')
_DEFINITION = re.compile(rf'({_LONG}|{_SHORT})(?:을|를|=)([a-z])(?:{_UNIT})?(?:로(?:놓는다|놓으면|정한다)|라고(?:하면|하자))?')
_REVERSE_DEFINITION = re.compile(rf'([a-z])=({_LONG}|{_SHORT})')
_DIMENSION_LABEL = re.compile(rf'({_LONG}|{_SHORT}|둘레(?:의길이)?|(?:두변(?:의길이)?의)?차)(?:은|는|이|가)?[:=]?')
_ANSWER_HEAD = re.compile(r'^(?:(?:\(해답\)|정답|답|따라서|∴)(?:은|는)?[:=：]?)+')
_EXPLICIT_ANSWER = re.compile(r'^(?:\(해답\)|정답|답)')
_UNIT_TOKEN = re.compile(rf'(?<=[\da-z)])\(?({_UNIT})\)?(?:\^([23]))?(?![a-z])')
_AFFINE = tuple[Fraction, Fraction]


def _clean(text):
    return compact(text.replace('‒', '-').replace('–', '-').replace('~', '')).strip('.。?!\\')


def _role(label):
    return next((role for pattern, role in _ROLES.items() if re.fullmatch(pattern, label)),
                'perimeter' if label.startswith('둘레') else 'gap')


def _affine(value: _AFFINE, variable):
    coefficient, constant = value
    return _polynomial(f'({coefficient}){variable}+({constant})', variable)


@dataclass(frozen=True)
class AreaModel:
    role: str
    short: _AFFINE
    long: _AFFINE

    def equation(self, area, variable):
        left = _affine(self.short, variable).times(_affine(self.long, variable))
        right = _polynomial(str(area), variable)
        return left, right

    def sides(self, root):
        return tuple(coefficient * root + constant for coefficient, constant in (self.short, self.long))

    def valid_roots(self, roots):
        return {root for root in roots if 0 < (pair := self.sides(root))[0] <= pair[1]}


@dataclass(frozen=True)
class RectangleProblem:
    models: tuple
    short: Fraction
    long: Fraction
    area: Fraction
    goals: tuple
    unit: str

    type_code = RECTANGLE_AREA
    instruction = RECTANGLE_HINT
    unreadable_step = '가로·세로의 곱을 넓이와 연결한 식, 방정식의 해, 또는 문제에서 묻는 길이를 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.short, self.long, self.goals

    @property
    def values(self):
        return {'short': self.short, 'long': self.long, 'gap': self.long - self.short,
                'perimeter': 2 * (self.long + self.short)}

    def is_work(self, text):
        return bool(re.search(r'[0-9]|가로|세로|긴변|짧은변|둘레', text))

    def _strip_units(self, expression, *, dimension=1):
        units = _UNIT_TOKEN.findall(expression)
        if any((self.unit and length_unit(unit) != self.unit) or int(power or '1') != dimension
               for unit, power in units):
            raise ValueError('Incorrect measurement unit')
        return _UNIT_TOKEN.sub('', expression)

    def _final_values(self, work):
        parts = re.split(r'[,;]|이고(?=가로|세로|긴변|짧은변)', work)
        if len(parts) > len(self.goals):
            raise ValueError('Too many lengths')
        found = {}
        for index, part in enumerate(parts):
            label = _DIMENSION_LABEL.match(part)
            goal, expression = (_role(label[1]), part[label.end():]) if label else (self.goals[index], part)
            if goal in found:
                raise ValueError('Repeated length')
            expressions = self._strip_units(expression, dimension=1).split('=')
            numeric = [_polynomial(piece, 'x') for piece in expressions]
            if any(piece.degree for piece in numeric):
                raise ValueError('Expected a numeric length')
            values = [piece.coefficients[0] for piece in numeric]
            if any(number != values[-1] for number in values[:-1]):
                raise ValueError('Unequal lengths')
            found[goal] = values[-1]
        return found

    def matches_answer(self, text):
        work = _ANSWER_HEAD.sub('', _clean(text)).removesuffix('이다')
        return self._final_values(work) == {goal: self.values[goal] for goal in self.goals}

    def _check_final(self, work, resolved, require_reasoning):
        try:
            values = self._final_values(work)
        except ValueError:
            return False, False, 'rectangle_length_value', '길이 계산과 단위를 확인하고, 마지막 값에 문제에서 묻는 길이의 이름을 적어 보세요.'
        if any(value <= 0 or self.values[goal] != value for goal, value in values.items()):
            return False, False, 'rectangle_physical_root', '한 변의 길이는 양수예요. 가로·세로 관계를 만족하며 문제에서 묻는 값인지 확인해 보세요.'
        for goal, number in values.items():
            if goal in self.goals:
                resolved.add(('rectangle_answer', goal, number))
        if any(('rectangle_answer', goal, self.values[goal]) not in resolved for goal in self.goals):
            return True, False, 'rectangle_answer_partial', '다른 길이도 가로와 세로를 구분해서 적어 주세요.'
        if require_reasoning and 'rectangle_model' not in resolved:
            return True, False, 'rectangle_reasoning_required', '두 변의 곱을 넓이로 놓은 등식과 길이를 구한 계산을 적어 주세요.'
        if require_reasoning and 'rectangle_physical_value' not in resolved:
            return True, False, 'rectangle_reasoning_required', '방정식에서 실제 두 변을 양수로 만드는 해도 적어 주세요.'
        return True, True, 'rectangle_complete', '조건에 맞는 양수 길이와 문제에서 묻는 값을 확인했어요.'

    def _model_choices(self, variable, resolved):
        definition = next((part[1:] for part in resolved
                           if isinstance(part, tuple) and part[0] == 'rectangle_definition'), None)
        active = {(part[1], part[2]) for part in resolved if isinstance(part, tuple) and part[0] == 'rectangle_fit'}
        return tuple(model for model in self.models
                     if (not definition or definition == (variable, model.role))
                     and (not active or (variable, model.role) in active))

    def _check_length_relation(self, label, variable, resolved):
        role = _role(label[1])
        expression = self._strip_units(label.string[label.end():].lstrip('='))
        claimed = _polynomial(expression, variable)
        matches = []
        for model in self._model_choices(variable, resolved):
            side = model.long if role == 'long' else model.short
            if _affine(side, variable).coefficients == claimed.coefficients:
                matches.append(('rectangle_fit', variable, model.role))
        if not matches:
            return False, False, 'rectangle_side_relation', '다른 변을 나타낸 식이 주어진 둘레·차·비와 맞는지 확인해 보세요.'
        self._record_models(resolved, matches)
        return True, False, 'rectangle_side_relation', '두 변의 관계를 확인했어요. 이제 두 변의 곱을 넓이와 연결해 보세요.'

    @staticmethod
    def _record_models(resolved, matched):
        old = {part for part in resolved if isinstance(part, tuple) and part[0] == 'rectangle_fit'}
        resolved.difference_update(old)
        resolved.update(matched)

    def _check_condition(self, work, variable, resolved):
        terms = re.split(r'(<=|>=|[<>≤≥])', self._strip_units(work))
        if len(terms) not in (3, 5):
            raise ValueError('Expected one or two comparisons')
        quantities = [_polynomial(term, variable) for term in terms[::2]]
        if any(amount.degree > 1 for amount in quantities):
            raise ValueError('Expected a linear length condition')
        operations = {'<': {-1}, '<=': {-1, 0}, '≤': {-1, 0}, '>': {1}, '>=': {0, 1}, '≥': {0, 1}}
        for model in self._model_choices(variable, resolved):
            left, right = model.equation(self.area, variable)
            roots = model.valid_roots(left.plus(right, -1).roots())
            for root in roots:
                values = [amount.coefficients[0] + amount.coefficients[1] * root for amount in quantities]
                if all((a > b) - (a < b) in operations[mark] for a, mark, b in zip(values, terms[1::2], values[1:])):
                    return True, False, 'rectangle_positive_domain', '실제 길이가 적은 범위에 들어가요. 문제에서 묻는 길이를 적어 주세요.'
        return False, False, 'rectangle_positive_domain', '두 변이 모두 양수인지 확인하고 문제에서 주어진 두 변의 관계도 살펴보세요.'

    def _area_check(self, work):
        work = work.removeprefix('넓이=')
        if len(sides := work.split('=')) != 2:
            return None
        try:
            factors = split_top_level(sides[0], '*')
            if len(factors) != 2:
                return None
            dimensions = sorted(Fraction(self._strip_units(factor)) for factor in factors)
            area = Fraction(self._strip_units(sides[1], dimension=2))
        except (ArithmeticError, ValueError):
            return None
        if area == self.area and dimensions == [self.short, self.long]:
            return True, False, 'rectangle_area_check', '두 변의 곱이 주어진 넓이와 같아요.'
        return None

    def _check_equation(self, work, variable, resolved, require_reasoning, final):
        choices = self._model_choices(variable, resolved)
        if not choices:
            return False, False, 'rectangle_variable', '한 변에 정한 문자를 같은 뜻으로 계속 사용해 보세요.'
        area_unit = f'{self.unit}^2' if self.unit else r'(?:mm|cm|m|km)\^2'
        work = re.sub(rf'(?<=\d)(?:{area_unit})(?=$|=)', '', work)
        work = self._strip_units(work)
        matched = []
        for model in choices:
            left, right = model.equation(self.area, variable)
            original = left.plus(right, -1)
            checker = QuadraticProblem(work, self.type_code, variable, original, original.roots())
            candidate = set(resolved)
            try:
                correct = checker.check_step(work, candidate)[0]
            except ValueError:
                continue
            if correct:
                matched.append((model, candidate))
        if not matched:
            code = 'rectangle_calculation' if 'rectangle_model' in resolved else 'rectangle_model'
            return False, False, code, '두 변을 문자로 나타낼 때 둘레·차·비 조건을 지켰는지 확인한 뒤 넓이 식을 다시 보세요.'
        self._record_models(resolved, (('rectangle_fit', variable, model.role) for model, _ in matched))
        roots_found = False
        accepted_final = set()
        for model, candidate in matched:
            resolved.update(state for state in candidate if not isinstance(state, tuple))
            if len(sides := work.split('=')) == 2:
                try:
                    first, second = (_polynomial(side, variable) for side in sides)
                except ValueError:
                    continue
                for product, area in ((first, second), (second, first)):
                    if (product.factored and area.degree == 0 and area.coefficients[0] == self.area
                            and product.coefficients == model.equation(self.area, variable)[0].coefficients):
                        resolved.add('rectangle_model')
            roots = {part[1] for part in candidate if isinstance(part, tuple) and part[0] == 'root'}
            if roots:
                physical = model.valid_roots(roots)
                roots_found = True
                if physical:
                    resolved.add('rectangle_physical_value')
                if len(physical) == 1 and roots == physical and self.goals == (model.role,):
                    accepted_final.add(next(iter(physical)))
        if roots_found:
            if len(accepted_final) == 1 and (final or len(matched) == 1):
                chosen, = accepted_final
                return self._check_final(str(chosen), resolved, require_reasoning)
            if final:
                return False, False, 'rectangle_physical_root', '방정식의 해 중에서 조건을 만족하고 문제에서 묻는 길이인 값을 골라 보세요.'
            return True, False, 'rectangle_root_candidates', '방정식의 해를 확인했어요. 실제 두 변이 양수인 해를 골라 문제에서 묻는 값을 구해 보세요.'
        if 'rectangle_model' in resolved:
            return True, False, 'rectangle_equation_checked', '넓이 조건을 만족하는 식이에요. 가능한 해를 구하고 실제 길이를 골라 보세요.'
        return True, False, 'rectangle_equation_checked', '정리한 식을 확인했어요. 어떤 두 변을 곱해서 넓이를 만들었는지도 적어 주세요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        cleaned = _clean(text)
        work = _ANSWER_HEAD.sub('', cleaned).removesuffix('입니다').removesuffix('이다')
        definition, reverse = _DEFINITION.fullmatch(work), _REVERSE_DEFINITION.fullmatch(work)
        if definition or reverse:
            variable, label = (definition[2], definition[1]) if definition else reverse.groups()
            role = _role(label)
            if not any(model.role == role for model in self._model_choices(variable, resolved)):
                return False, False, 'rectangle_variable', '한 변에 정한 문자를 같은 뜻으로 계속 사용해 보세요.'
            resolved.add(('rectangle_definition', variable, role))
            return True, False, 'rectangle_definition', '문자가 뜻하는 길이를 확인했어요. 다른 변도 같은 문자로 써 보세요.'
        letters = set(re.findall(r'[a-z]', _UNIT_TOKEN.sub('', work).replace('or', '')))
        if not letters:
            return self._area_check(work) or self._check_final(work, resolved, require_reasoning)
        if len(letters) != 1:
            raise ValueError('Use one variable')
        variable, = letters
        if re.search('[<>≤≥]', work):
            return self._check_condition(work, variable, resolved)
        if (label := _DIMENSION_LABEL.match(work)) and _role(label[1]) in {'long', 'short'}:
            return self._check_length_relation(label, variable, resolved)
        return self._check_equation(work, variable, resolved, require_reasoning, _EXPLICIT_ANSWER.match(cleaned) is not None)

    def help(self, verification, action):
        if action == 'answer':
            unit = f' {self.unit}' if self.unit else ''
            labels = {'long': '긴 변', 'short': '짧은 변', 'gap': '두 변의 차', 'perimeter': '둘레'}
            requested = ', '.join(f'{labels[goal]} {self.values[goal]}{unit}' for goal in self.goals)
            return f'두 변은 {self.short}{unit}, {self.long}{unit}이고 곱은 {self.area}예요. 구하는 값은 {requested}예요.'
        return next((row['reason'] for row in verification['steps']
                     if row['step_id'] == verification['first_error_step_id']), self.instruction)


def _models(mode, parameter, ratio=None):
    x = Fraction(1), Fraction(0)
    if mode == 'half_perimeter':
        other = Fraction(-1), parameter
        return AreaModel('short', x, other), AreaModel('long', other, x)
    if mode == 'gap':
        return AreaModel('short', x, (Fraction(1), parameter)), AreaModel('long', (Fraction(1), -parameter), x)
    long, short = ratio
    return (AreaModel('short', x, (long / short, Fraction(0))),
            AreaModel('long', (short / long, Fraction(0)), x),
            AreaModel('scale', (short, Fraction(0)), (long, Fraction(0))))


def read_rectangle_area(text):
    body = _clean(text)
    question = body.split('(단,', 1)[0].rstrip('.。?!')
    if '직사각형' not in body or not (area_match := _AREA.search(body)) or not (task := _TASK.search(question)):
        return None
    goal_matches = list(_GOAL.finditer(question[:task.start()]))
    if not goal_matches:
        return None
    goal = goal_matches[-1][1]
    goals = ('gap',) if goal.endswith('의차') else ('long', 'short') if re.search('[,와과]', goal) else (_role(goal),)
    perimeter = _PERIMETER.search(body) or _STRING.search(body)
    gap, ratio = _GAP.search(body), _RATIO.search(body)
    if sum(item is not None for item in (perimeter, gap, ratio)) != 1:
        return None
    if '가로' in goal and goals != ('gap',) and not (_LENGTH_ORDER.search(body) or gap):
        return None
    units = {length_unit(match[2]) for match in (area_match, perimeter, gap) if match and match[2]}
    if len(units) > 1:
        return None
    unit = units.pop() if units else ''
    area = Fraction(area_match[1])
    if not area or area > 10 ** 7:
        return None
    if ratio:
        factors = tuple(sorted(map(Fraction, ratio.groups()), reverse=True))
        if factors[-1] == 0:
            return None
        models = _models('ratio', None, factors)
    else:
        parameter = Fraction((perimeter or gap)[1]) / (2 if perimeter else 1)
        if parameter <= 0:
            return None
        models = _models('half_perimeter' if perimeter else 'gap', parameter)
    model = models[0]
    left, right = model.equation(area, 'x')
    physical = model.valid_roots(left.plus(right, -1).roots())
    if len(physical) != 1:
        return None
    short, long = model.sides(next(iter(physical)))
    if short == long and (_LENGTH_ORDER.search(body) or re.search(r'긴변|짧은변', goal)):
        return None
    return RectangleProblem(models, short, long, area, goals, unit)
