"""Classify the diagonal properties that hold for a whole quadrilateral family."""

import re
from dataclasses import dataclass

QUADRILATERAL_DIAGONALS = '8206058'
DIAGONALS_HINT = '두 대각선의 길이가 같은지, 서로 수직인지, 서로를 이등분하는지 각각 확인해 보세요.'
_EQUAL, _PERP, _BISECT = '등길이', '수직', '이등분'
_SHAPES = {
    '평행사변형': frozenset({_BISECT}), '직사각형': frozenset({_EQUAL, _BISECT}),
    '마름모': frozenset({_PERP, _BISECT}), '정사각형': frozenset({_EQUAL, _PERP, _BISECT}),
    '등변사다리꼴': frozenset({_EQUAL}), '사다리꼴': frozenset(),
}
_SHAPE = re.compile('|'.join(_SHAPES))
_MARKS = '가나다라마바사아자차ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊ㉠㉡㉢㉣㉤㉥㉦㉧㉨㉩①②③④⑤⑥⑦⑧⑨⑩'
_OPTION = re.compile(rf'([{_MARKS}])[.)．]?({_SHAPE.pattern})')
_CHOICE = re.compile(r'([①-⑳])([^①-⑳]+)')
_TRAIT = re.compile(r'길이(?:는|가)?(?:서로)?같|등길이|수직|이등분|길이의같음')
_UNSUPPORTED = re.compile(r'반례|적어도|일부|수있(?:는|다)|될수|그림에서|∠|\d+cm')
_PREFIX = re.compile(r'^(?:정답|답|따라서|그러므로|∴)(?:은|는)?[:=]?')


def _clean(text):
    return ''.join(text.replace('$', '').replace('，', ',').split()).strip('.。!')


def _traits(text):
    return frozenset(_PERP if match[0] == '수직' else _BISECT if match[0] == '이등분' else _EQUAL
                     for match in _TRAIT.finditer(text))


@dataclass(frozen=True)
class QuadrilateralDiagonals:
    options: tuple
    required: frozenset
    result: tuple
    choices: tuple = ()
    count: bool = False

    type_code = QUADRILATERAL_DIAGONALS
    instruction = DIAGONALS_HINT
    unreadable_step = '사각형 이름과 성립하는 대각선 성질을 적거나, 선택한 보기를 적어 주세요.'

    @property
    def key(self):
        if self.choices and not self.required:
            return self.type_code, self.choices
        return self.type_code, self.required, frozenset(shape for _, shape in self.options), self.count

    def is_work(self, text):
        return bool(_SHAPE.search(text) or re.search(rf'[{_MARKS}\d]|대각선', text))

    def _answer(self, text):
        if not self.required:
            if re.fullmatch(r'[①-⑳]', text):
                return text in self.result
            if re.fullmatch(r'[0-9]{1,2}(?:번)?', text):
                return text.removesuffix('번') == str(ord(self.result[0]) - ord('①') + 1)
            if _SHAPE.fullmatch(text):
                return text == dict(self.choices)[self.result[0]][0]
            return None
        if self.count:
            answer, = self.result
            if re.fullmatch(r'[0-9]{1,2}(?:개)?', text):
                return int(text.removesuffix('개')) == answer
            return next((int(choice) == answer for mark, choice in self.choices if text == mark), None)
        options = dict(self.options)
        submitted = [item for item in re.split(r',|그리고|와|과|/', text) if item]
        if len(submitted) == 1:
            if all(mark in options for mark in text):
                submitted = list(text)
            elif ''.join(shapes := _SHAPE.findall(text)) == text:
                submitted = shapes
        if submitted and all(item in _SHAPES or item in options for item in submitted):
            return set(options.get(item, item) for item in submitted) == set(self.result)
        return None

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _PREFIX.sub('', _clean(text)).removesuffix('이다').removesuffix('입니다')
        # Supports individual facts, a list of facts, or one explanation followed by its answer.
        facts, sep, conclusion = re.split(r'(따라서|그러므로|∴)', text, maxsplit=1) if re.search(r'따라서|그러므로|∴', text) else ('', '', text)
        if not sep and (answer := self._answer(conclusion)) is None:
            facts, conclusion = conclusion, ''
        if facts:
            clauses = re.split(r'[.;]', facts)
            for clause in filter(None, clauses):
                match = re.fullmatch(rf'(?P<shape>{_SHAPE.pattern})(?:은|는|이|가|의|:|=)?(?:두)?(?:대각선(?:은|이|의|을)?|서로)?(?P<rule>.+)', clause)
                if match is None or not (traits := _traits(match['rule'])):
                    raise ValueError('Missing diagonal fact')
                available = _SHAPES[match['shape']]
                negative = bool(re.search(r'아니|않|없', match['rule']))
                if (negative and (len(traits) != 1 or traits & available)) or (not negative and not traits <= available):
                    return False, False, 'diagonal_wrong_property', '선택한 사각형에서 그 대각선 성질이 항상 성립하는지 확인해 보세요.'
                resolved.update(('diagonal_fact', match['shape'], trait, not negative) for trait in traits)
        if conclusion:
            answer = self._answer(conclusion)
            if answer is None:
                raise ValueError('Missing diagonal answer')
            if not answer:
                return False, False, 'diagonal_wrong_selection', self.instruction
            resolved.add('diagonal_answer')
        if 'diagonal_answer' not in resolved:
            return True, False, 'diagonal_partial', '확인한 성질에 맞추어 마지막 답을 적어 주세요.'
        if require_reasoning and not self._has_proof(resolved):
            return True, False, 'diagonal_reasoning_required', '선택한 사각형의 대각선에서 어떤 성질이 성립하는지 적어 주세요.'
        return True, True, 'diagonal_verified', '대각선의 성질과 답을 확인했어요.'

    def _has_proof(self, resolved):
        if not self.required:
            shape, claimed = dict(self.choices)[self.result[0]]
            return any(('diagonal_fact', shape, trait, trait in _SHAPES[shape]) in resolved
                       for trait in claimed ^ _SHAPES[shape])
        selected = [shape for _, shape in self.options if self.required <= _SHAPES[shape]]
        return all(('diagonal_fact', shape, trait, True) in resolved for shape in selected for trait in self.required)

    def help(self, verification, action):
        if action != 'answer':
            return next((step['reason'] for step in verification['steps']
                         if step['step_id'] == verification['first_error_step_id']), self.instruction)
        if not self.required:
            mark, = self.result
            shape, _ = dict(self.choices)[mark]
            return f'{mark} {shape}의 대각선 성질은 {", ".join(sorted(_SHAPES[shape]))}이에요.'
        shapes = [shape for _, shape in self.options if self.required <= _SHAPES[shape]]
        names = ', '.join(shapes)
        return f'{names}의 대각선이 해당 조건을 만족해요.' + (f' 모두 {len(shapes)}개예요.' if self.count else '')


def prepare_diagonals(target, notes=''):
    if '대각선' not in target or '사각형' not in target:
        return None, None
    text = _clean(target)
    if _UNSUPPORTED.search(text):
        return None, None
    if '옳지않은' in text and '짝지' in text and (start := _CHOICE.search(text)):
        choices = []
        legend = {mark: _traits(rule) for mark, rule in re.findall(r'([㉠-㉩])([^㉠-㉩①-⑳]+)', text[:start.start()])}
        for mark, label in _CHOICE.findall(text):
            shape = _SHAPE.match(label)
            rules = re.findall(r'[㉠-㉩]', label)
            if not shape or not rules or not all(rule in legend and legend[rule] for rule in rules):
                return None, None
            choices.append((mark, (shape[0], frozenset().union(*(legend[rule] for rule in rules)))))
        wrong = tuple(mark for mark, (shape, asserted) in choices if asserted != _SHAPES[shape])
        if len(wrong) == 1:
            return QuadrilateralDiagonals((), frozenset(), wrong, tuple(choices)), None
        return None, None
    if not ('보기' in text and re.search(r'모두|몇개', text)):
        return None, None
    *description, after = re.split(r'[<\[]보기[>\]]', text)
    if not description:
        return None, None
    before = ''.join(description)
    choices = tuple((mark, match[1]) for mark, raw in _CHOICE.findall(after)
                    if (match := re.fullmatch(r'(\d+)개?', raw)))
    after = _CHOICE.split(after, maxsplit=1)[0] if choices else after
    options = tuple(_OPTION.findall(after)) or tuple(('', shape) for shape in _SHAPE.findall(after))
    required = _traits(before)
    if not required and (markings := tuple(_OPTION.finditer(after))):
        required = _traits(after[markings[-1].end():])
    if len(options) < 3 or len(set(shape for _, shape in options)) != len(options) or not required:
        return None, None
    answer = tuple(shape for _, shape in options if required <= _SHAPES[shape])
    count = '몇개' in before
    if not answer or len(answer) == len(options):
        return None, None
    return QuadrilateralDiagonals(options, required, (len(answer),) if count else answer, choices, count), None


def matches_catalog_answer(problem, answer):
    return problem._answer(_PREFIX.sub('', _clean(answer))) is True
