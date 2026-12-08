"""Verify Garfield's dissection proof without assuming the identity being proved."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .algebra_practice import _math_text, _parse, _value
from .geometry_exact import compact, value, work_text

PYTHAGORAS_PROOF = '8208012'
PYTHAGORAS_PROOF_HINT = '사다리꼴의 전체 넓이와 세 삼각형의 넓이 합을 두 식으로 적어 보세요.'
_CONFIRM = '원본에서 사다리꼴을 이루는 세 삼각형과 각 변 a, b, c가 놓인 위치를 확인해 주세요.'
_UNCERTAIN = re.compile(r'모르|않|아니|아닐|같아요|추정|인지|또는')
_PREFIX = re.compile(r'^(?:(?:정답|답|따라서|그러므로|∴)(?:은|는)?[:=：]?)+')
_CENTRAL_RIGHT = re.compile(r'^∠[A-Z]{3}=90°?$')


def _poly(text):
    text = _math_text(text)
    if not re.fullmatch(r'[abc0-9.()+*/^-]+', text):
        raise ValueError('Expected an area expression')
    computed, excluded = _value(_parse(text))
    if excluded:
        raise ValueError('Areas cannot depend on a variable denominator')
    return computed


def _scale(terms, multiplier):
    return {key: coefficient * multiplier for key, coefficient in terms.items() if coefficient * multiplier}


_AREA = {name: _poly(formula) for name, formula in (
    ('whole', '(a+b)^2/2'), ('small', 'a*b/2'), ('central', 'c^2/2'), ('pieces', 'a*b+c^2/2'),
    ('squares', 'a^2+b^2'), ('hypotenuse_square', 'c^2'),
)}


def _equals(left, right, first, second):
    return (left == first and right == second) or (left == second and right == first)


def _difference(left, right):
    return {var: difference for var in left.keys() | right.keys()
            if (difference := left.get(var, 0) - right.get(var, 0))}


@dataclass(frozen=True)
class GarfieldProof:
    mode: str
    central_angle: str = ''
    measures: tuple = ()

    type_code = PYTHAGORAS_PROOF
    instruction = PYTHAGORAS_PROOF_HINT
    unreadable_step = '전체 넓이, 작은 삼각형의 넓이 또는 넓이 등식을 한 줄씩 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.mode, self.measures

    def is_work(self, text):
        return bool(re.search(r'[abc0-9]|직각|넓이|사다리꼴|피타고라스', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _PREFIX.sub('', work_text(text)).removesuffix('이다')
        if self.measures:
            return self._check_numeric(work, resolved, require_reasoning)
        angle = f'∠{self.central_angle}'
        if self.central_angle and (work.startswith(angle + '=') or work.startswith('가운데각=')):
            if work.split('=', 1)[1].removesuffix('°') != '90':
                return self._wrong('garfield_central_angle', '두 작은 직각삼각형의 예각을 합하면 얼마인지 확인해 보세요.')
            resolved.add('garfield_right_angle')
            return self._reason()
        if work in {'가운데삼각형은직각이등변삼각형', '가운데삼각형은직각이등변', '가운데삼각형은직각삼각형'}:
            if self.mode == 'derive' and 'garfield_right_angle' not in resolved:
                return True, False, 'garfield_reasoning_required', '가운데 각의 크기를 구하는 식이나 결과를 먼저 적어 주세요.'
            return self._reason()
        if '=' not in work:
            raise ValueError('Expected an equality between areas')
        initial, *rest = work.split('=')
        area = {
            '전체': 'whole', '전체넓이': 'whole', '사다리꼴넓이': 'whole', '사다리꼴의넓이': 'whole',
            '작은삼각형': 'small', '작은삼각형넓이': 'small', '작은삼각형의넓이': 'small',
            '가운데삼각형': 'central', '가운데삼각형넓이': 'central', '가운데삼각형의넓이': 'central',
        }.get(initial.rstrip(':'))
        if area:
            if any(_poly(part) != _AREA[area] for part in rest):
                return self._wrong('garfield_area', '그 도형의 밑변과 높이, 넓이 공식에 들어갈 수를 다시 확인해 보세요.')
            resolved.add('garfield_' + area)
            return self._reason()
        terms = [_poly(part) for part in [initial, *rest]]
        complete = False
        difference = _difference(_AREA['squares'], _AREA['hypotenuse_square'])
        for standard, expanded in zip(terms, terms[1:]):
            if any(_equals(standard, expanded, _scale(_AREA['whole'], multiplier), _scale(_AREA['pieces'], multiplier))
                   for multiplier in (1, 2)):
                resolved.add('garfield_decomposition')
                continue
            if standard == expanded and (standard in _AREA.values() or standard in [_scale(_AREA['whole'], 2), _scale(_AREA['pieces'], 2)]):
                continue
            if _difference(standard, expanded) not in (difference, _scale(difference, -1)):
                return self._wrong('garfield_equation', '사다리꼴의 전체 넓이를, 작은 삼각형 두 개와 가운데 삼각형의 넓이 합과 비교해 보세요.')
            if _equals(standard, expanded, _AREA['squares'], _AREA['hypotenuse_square']):
                complete = True
            elif 'garfield_decomposition' not in resolved:
                return True, False, 'garfield_reasoning_required', '정리하기 전 전체 넓이와 세 부분 넓이의 등식을 먼저 적어 주세요.'
        if not complete:
            return self._reason()
        missing = {'garfield_decomposition'}
        if self.mode == 'derive':
            missing.add('garfield_right_angle')
        if self.mode == 'correct':
            missing.add('garfield_central')
        if not missing <= resolved:
            return True, False, 'garfield_reasoning_required', '사다리꼴 넓이의 분해와, 물음에서 확인할 가운데 부분의 근거를 먼저 적어 주세요.'
        return True, True, 'garfield_proof_complete', '넓이의 등식을 정리해 피타고라스 정리를 설명했어요.'

    def _check_numeric(self, work, resolved, require_reasoning):
        a, b = self.measures
        angle = f'∠{self.central_angle}'
        if _CENTRAL_RIGHT.fullmatch(work) and work.startswith(angle):
            resolved.add('garfield_right_angle')
            return self._reason()
        result = Fraction(a * a + b * b, 2)
        _, equal, numeric = work.partition('=')
        if equal:
            if work.startswith('∠'):
                return self._wrong('garfield_central_angle', '가운데 각의 꼭짓점 위치를 확인해 보세요.')
            if work.split('=', 1)[0] not in ('가운데삼각형넓이', '가운데삼각형의넓이', f'△{self.central_angle}', '넓이', '가운데넓이'):
                return self._wrong('garfield_area', '어느 삼각형의 넓이를 구하는 식인지 확인해 보세요.')
        else:
            numeric = work
        claims = numeric.split('=')
        if any(re.search(r'(?:cm|mm|m)$', piece) for piece in claims):
            return self._wrong('garfield_area_unit', '넓이는 길이 단위의 제곱으로 적어 주세요.')
        computed = [value(piece.replace('a', f'({a})').replace('b', f'({b})')) for piece in claims]
        if any(number != value(str(result)) for number in computed):
            return self._wrong('garfield_area', '가운데 직각이등변삼각형의 두 변과 넓이 공식을 확인해 보세요.')
        if require_reasoning and ('garfield_right_angle' not in resolved or
                                  not any('^2' in piece or '/' in piece or '*' in piece for piece in claims)):
            return True, False, 'garfield_reasoning_required', '가운데 각이 직각인 점과 넓이를 구한 식을 적어 주세요.'
        return True, True, 'garfield_area_complete', '가운데 삼각형의 넓이를 확인했어요.'

    @staticmethod
    def _reason():
        return True, False, 'garfield_proof_step', '넓이를 연결한 과정을 확인했어요.'

    @staticmethod
    def _wrong(code, message):
        return False, False, code, message

    def help(self, verification, action):
        if action == 'answer':
            if self.measures:
                a, b = self.measures
                return f'가운데 각은 직각이고, 삼각형의 넓이는 ({a}²+{b}²)/2={Fraction(a*a+b*b, 2)}예요.'
            return '전체 넓이는 (a+b)²/2, 바깥 삼각형 두 개의 넓이 합은 ab, 가운데 넓이는 c²/2예요. 세 부분의 넓이 합을 전체와 같게 두고 정리하면 a²+b²=c²가 돼요.'
        return next((step['reason'] for step in verification['steps']
                     if step['step_id'] == verification['first_error_step_id']), self.instruction)


def prepare_pythagoras_proof(target, notes=''):
    body, observed = compact(target), compact(notes)
    proof_prompt = re.search(r'피타고라스(?:의)?정리(?:를|을)(?:설명|증명)', body)
    named_method = '가필드' in body and ('피타고라스정리' in body or '가운데삼각형의넓이' in body or '△ACE의넓이' in body)
    if not (proof_prompt or named_method):
        return None, None
    if _UNCERTAIN.search(observed) or '사다리꼴' not in body + observed or '합동인두직각삼각형' not in body + observed:
        return None, _CONFIRM
    if measured := re.search(r'바깥직각삼각형의두직각변은(\d{1,3})cm(?:와|과)(\d{1,3})cm', body + observed):
        if '가운데각은∠ACE' not in observed or '△ACE의넓이' not in body:
            return None, _CONFIRM
        a, b = map(int, measured.groups())
        if a and b:
            return GarfieldProof('apply', 'ACE', (a, b)), None
        return None, _CONFIRM
    if '직각변은a와b이고빗변은c' not in observed:
        return None, _CONFIRM
    if '가운데각의크기' in body:
        if central := re.search(r'가운데각은∠([A-Z]{3})', observed):
            return GarfieldProof('derive', central[1]), None
        return None, _CONFIRM
    if '가운데삼각형은직각이등변' not in observed:
        return None, _CONFIRM
    if '잘못된넓이' in body or '가운데넓이의오류' in body:
        return GarfieldProof('correct'), None
    if '작은삼각형의넓이' in body:
        return GarfieldProof('decompose'), None
    if '작은삼각형두개의넓이의합' in body:
        return GarfieldProof('partial'), None
    return GarfieldProof('proof'), None
