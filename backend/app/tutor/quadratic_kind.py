"""전개한 뒤 이차항이 남는 함수인지 확인한다."""

import re
from dataclasses import dataclass

from .algebra_practice import _degree, _math_text, _parse, _proof_shape, _value

QUADRATIC_KIND = '9104001'
QUADRATIC_KIND_TYPES = {
    QUADRATIC_KIND: ((3, 1, '04'), '이차함수인지 판단하기',
                     'y가 x의 식으로 주어졌는지 보고, 식을 전개한 뒤 가장 높은 차수를 확인해 보세요.'),
}

_LABELS = 'ㄱㄴㄷㄹㅁㅂ'
_MARKS = str.maketrans({chr(ord('㉠') + i): label for i, label in enumerate(_LABELS)})
_CHOICES = re.compile(r'다음(?:<보기>|보기)?중(?:y가x에대한)?이차함수(?:가)?(아닌|인)것을모두(?:골라라|고르시오|골라보세요)[.:]?(?:<보기>)?(.+)')
_SINGLE = re.compile(r'다음식이이차함수인지(?:판단하여라|판단하시오|판단해보세요)[.:](.+)')
_OPTION = re.compile(rf'([{_LABELS}])[.:)](.+)')
_EVIDENCE = re.compile(rf'(?:([{_LABELS}])[:.])?(.+)')
_TASK_FORM = re.compile(r'[x0-9()+*/^.-]+')
_FINAL = re.compile(r'^(?:정답|답)(?:은|는)?[:=]?')
_DOMAIN = {'분모에x가있다', '분모에x가있음', 'x가0이면정의되지않는다', 'x≠0', 'x!=0'}
_NO_Y = {'y가없다', 'y가없는방정식', 'y가정해지지않는다'}
_YES = {'이차함수', '이차함수이다', '맞다', '예'}
_NO = {'이차함수가아니다', '아니다', '아니오'}


def _poly(text):
    if not _TASK_FORM.fullmatch(text):
        raise ValueError('Expected an expression in x')
    return _value(_parse(text))


@dataclass(frozen=True)
class _Choice:
    formula: str
    polynomial: tuple
    domain: frozenset
    defines_y: bool

    @classmethod
    def read(cls, formula):
        left, right = formula.split('=')
        if left == 'y':
            polynomial, domain = _poly(right)
        else:
            before, lhs_domain = _poly(left)
            after, rhs_domain = _poly(right)
            polynomial = {key: before.get(key, 0) - after.get(key, 0) for key in before.keys() | after.keys()}
            polynomial = {key: value for key, value in polynomial.items() if value}
            domain = lhs_domain | rhs_domain
        return cls(formula, tuple(sorted(polynomial.items())), domain, left == 'y')

    @property
    def degree(self):
        return _degree(dict(self.polynomial))

    @property
    def quadratic(self):
        return self.defines_y and not self.domain and self.degree == 2

    def check_reason(self, reason):
        if reason in _DOMAIN:
            return bool(self.domain)
        if reason in _NO_Y:
            return not self.defines_y
        if degree := re.fullmatch(r'차수(?:는|=)(\d+)', reason):
            return self.defines_y and not self.domain and bool(self.polynomial) and self.degree == int(degree[1])
        if coefficient := re.fullmatch(r'(?:이차항의?계수|x\^2의계수)(?:는|=)(.+)', reason):
            number, exclusions = _poly(coefficient[1])
            return (self.defines_y and not self.domain and not exclusions and not (number.keys() - {()})
                    and number.get((), 0) == dict(self.polynomial).get((('x', 2),), 0))
        if reason.startswith('y=') and self.defines_y:
            rewritten = self.read(reason)
            return (rewritten.polynomial, rewritten.domain) == (self.polynomial, self.domain)
        return None


@dataclass(frozen=True)
class QuadraticKindProblem:
    choices: tuple[tuple[str, _Choice], ...]
    choose_quadratic: bool
    single: bool = False

    type_code = QUADRATIC_KIND
    instruction = QUADRATIC_KIND_TYPES[QUADRATIC_KIND][2]
    unreadable_step = '보기 번호를 쓰고 차수나 분모를 확인해 주세요. 예를 들어 ㄱ: 차수=2로 적을 수 있어요.'

    @property
    def key(self):
        choices = ((choice.polynomial, choice.domain, choice.defines_y) for _, choice in self.choices)
        return self.type_code, frozenset(choices), self.choose_quadratic

    @property
    def answer(self):
        return frozenset(label for label, choice in self.choices if choice.quadratic == self.choose_quadratic)

    def is_work(self, text):
        return bool(re.search(r'[0-9=ㄱ-ㅂ㉠-㉥]|이차함수|분모|아니|없다|^(?:예|맞다)$', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _FINAL.sub('', _math_text(text.translate(_MARKS))).rstrip('.。')
        label_match = _EVIDENCE.fullmatch(work)
        if label_match:
            label = label_match[1] or (_LABELS[0] if self.single else '')
            if choice := dict(self.choices).get(label):
                reason = label_match[2]
                proven = choice.check_reason(reason)
                if proven is False:
                    return False, False, 'quadratic_kind_reason', '전개 후 이차항이 남는지 또는 x가 분모에 있는지 확인해 보세요.'
                if proven:
                    meaningful = not reason.startswith('y=') or (
                        _proof_shape(_parse(reason[2:])) != _proof_shape(_parse(choice.formula[2:]))
                    )
                    if meaningful:
                        resolved.add(label)
                    return True, False, 'quadratic_kind_step', '식의 형태를 확인했어요. 이차함수인지 판단해 보세요.'
        if self.single:
            if work not in _YES | _NO:
                raise ValueError('Expected a classification')
            correct = (work in _YES) == bool(self.answer)
        else:
            choices = re.sub(r'[,、/와과]', '', work)
            if not choices or choices in {'없다', '없음'}:
                submitted = frozenset()
            elif re.fullmatch(rf'[{_LABELS}]+', choices):
                submitted = frozenset(choices)
            else:
                raise ValueError('Expected choice labels')
            correct = submitted == self.answer
        if not correct:
            return False, False, 'quadratic_kind_answer_changed', '전개한 식에서 y가 정해지고 최고차항이 이차항인지를 다시 확인해 보세요.'
        if require_reasoning and not {label for label, _ in self.choices} <= resolved:
            return True, False, 'quadratic_kind_reason_needed', self.unreadable_step
        return True, True, 'quadratic_kind_verified', '이차함수에 해당하는 식을 정확히 판단했어요.'

    def help(self, verification, action):
        if action == 'answer':
            if self.single:
                return '이차함수예요.' if self.answer else '이차함수가 아니에요.'
            return f'조건에 맞는 보기는 {", ".join(sorted(self.answer)) or "없음"}이에요.'
        row = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        return row['reason'] if row else self.instruction


def read_quadratic_kind(text):
    if not isinstance(text, str) or '이차함수' not in text.replace(' ', ''):
        return None
    try:
        prompt = _math_text(text.translate(_MARKS)).rstrip('.。?')
        if single := _SINGLE.fullmatch(prompt):
            return QuadraticKindProblem(((_LABELS[0], _Choice.read(single[1])),), True, True)
        if match := _CHOICES.fullmatch(prompt):
            options = [_OPTION.fullmatch(part) for part in match[2].split(';')]
            if 2 <= len(options) <= len(_LABELS) and all(options):
                labels = ''.join(option[1] for option in options)
                if labels == _LABELS[:len(options)]:
                    choices = tuple((option[1], _Choice.read(option[2])) for option in options)
                    return QuadraticKindProblem(choices, match[1] == '인')
    except (ValueError, ArithmeticError):
        pass
    return None


def matches_quadratic_kind_answer(problem, answer):
    try:
        return problem.check_step(answer, set())[1]
    except (ValueError, ArithmeticError):
        return False
