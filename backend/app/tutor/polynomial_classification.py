"""다항식의 차수와 동류항을 정확한 문자부로 확인한다."""

import re
from collections import defaultdict
from dataclasses import dataclass

from .algebra_practice import (
    _degree,
    _math_text,
    _parse,
    _signed_addends,
    _spelling,
    _value,
)
from .formula_text import split_top_level
from .step_verifier import MAX_TEXT

POLYNOMIAL_DEGREE, LIKE_TERMS = '7103023', '7103027'
POLYNOMIAL_CLASSIFICATION_TYPES = {
    POLYNOMIAL_DEGREE: ((1, 1, '03'), '다항식의 차수와 일차식 판단하기',
                         '식을 정리한 뒤, 차수가 가장 큰 항의 문자에 붙은 지수를 확인해 보세요.'),
    LIKE_TERMS: ((1, 1, '03'), '동류항 찾기', '계수는 달라도 문자와 각 문자의 지수가 같은 항끼리 모아 보세요.'),
}

_LABELS = 'ㄱㄴㄷㄹㅁㅂㅅㅇ'
_MARKS = str.maketrans({chr(ord('㉠') + index): label for index, label in enumerate(_LABELS)})
_CHOICE_LABEL = re.compile(rf'([{_LABELS}])[.:)]?')
_DEGREE = re.compile(r'(?:다음)?(?:다항식|식)(.+?)(?:에서|의)차수를(?:(구|말)(?:하여라|하시오|하세요)|'
                     r'(?:말하고|구하고)[,，]?일차식인지(?:아닌지)?(?:말|판단)(?:하여라|하시오|하세요))')
_DEGREE_HEAD = re.compile(r'(?:다음)?(?:다항식|식)(?:의|에서)차수를(?:구|말)(?:하여라|하시오|하세요)[.:：](.+)')
_SELECT_LINEAR = re.compile(r'다음(?:<보기>|보기)?중(?:에서)?일차식(?:인것)?(?:을|를)모두(?:골라라|찾아라|고르시오)[.:：]?(?:<보기>)?(.+)')
_LIKE_REFERENCE = re.compile(r'다음(?:<보기>|보기)?중(?:에서)?(.+?)(?:와|과)동류항인것(?:을모두(?:찾아라|골라라|고르시오)|'
                             r'의개수를(?:구하여라|구하시오|구하세요))[.:：]?(?:<보기>)?(.+)')
_LIKE_GROUP = re.compile(r'(?:다음)?(?:다항식|식)(.+?)에서동류항을(?:모두)?(?:찾아라|골라라|말하여라|구하여라)')
_LIKE_GROUP_HEAD = re.compile(r'(?:다음)?(?:다항식|식)에서동류항을(?:모두)?(?:찾아라|골라라|말하여라|구하여라)[.:：](.+)')
_FINAL = re.compile(r'^(?:정답|답)(?:은|는)?[:：=]')
_DEGREE_ANSWER = re.compile(r'(?:차수(?:는|=|:))?(\d+)(?:차)?')
_EFFORT = re.compile(r'(?:(?:최고차항|차수가가장큰항)(?:은|는|:|=)|(?:문자(?:부|부분)|문자와차수)(?:는|:|=))(.+)')
_DOMAIN = {'분모에문자가있다', '문자가분모에있다', '분모에x가있다', '다항식이아니다'}
_NO_DEGREE = {'차수가없다', '차수없음', '정해지지않는다'}


def _clean(text):
    return _math_text(text.translate(_MARKS)).rstrip('.。?？')


def _expressions(text):
    return tuple(_parse(term) for term in split_top_level(text, ',，、'))


def _values(expression):
    terms, excluded = _value(expression)
    return tuple(sorted(terms.items())), tuple(sorted(excluded))


def _choice_formulas(text):
    labels = list(_CHOICE_LABEL.finditer(text))
    if len(labels) < 2 or labels[0].start() or tuple(label[1] for label in labels) != tuple(_LABELS[:len(labels)]):
        raise ValueError('Expected ordered choices')
    ends = [label.start() for label in labels[1:]] + [len(text)]
    return tuple(text[label.end():end].rstrip(',;，；') for label, end in zip(labels, ends))


def _term(expression):
    value, domain = _values(expression)
    if domain or len(value) != 1:
        raise ValueError('Expected one polynomial term')
    return value[0]


def _term_set(text):
    return frozenset(map(_term, _expressions(text)))


def _parse_groups(text):
    separator = ',，、;' if re.search(r'와|과', text) else ';'
    return frozenset(_term_set(re.sub(r'와|과', ',', group)) for group in split_top_level(text, separator))


class _Classification:
    @property
    def instruction(self):
        return POLYNOMIAL_CLASSIFICATION_TYPES[self.type_code][2]

    unreadable_step = instruction

    def is_work(self, text):
        return bool(re.search(r'[A-Za-z0-9ㄱ-ㅅ㉠-㉧]|차수|일차식|동류항|상수항|분모|없음', text))

    def help(self, verification, action):
        if action == 'answer':
            return self.answer_help
        return next((row['reason'] for row in verification['steps']
                     if row['step_id'] == verification['first_error_step_id']), self.instruction)

    def _wrong(self, code):
        return False, False, code, self.instruction

    def _done(self, correct, checked, required, code):
        if not correct:
            return self._wrong(code)
        if required and not checked:
            return True, False, 'polynomial_classification_reason_required', self.instruction
        return True, True, 'polynomial_classification_complete', '문자와 차수를 맞게 판단했어요.'


@dataclass(frozen=True)
class DegreeProblem(_Classification):
    entries: tuple
    goal: str

    type_code = POLYNOMIAL_DEGREE

    @property
    def key(self):
        return self.type_code, self.goal, tuple(sorted(self.entries))

    @staticmethod
    def _number(entry):
        terms, domain = entry
        return _degree(dict(terms)) if terms and not domain else None

    @property
    def answer(self):
        if self.goal == 'choice':
            return frozenset(label for label, entry in zip(_LABELS, self.entries) if self._number(entry) == 1)
        return self._number(self.entries[0])

    @property
    def answer_help(self):
        if self.goal == 'choice':
            return f'일차식은 {", ".join(sorted(self.answer)) or "없음"}이에요. {self.instruction}'
        if self.answer is None:
            return '정리한 식의 차수는 정해지지 않아요.'
        kind = '일차식이에요.' if self.answer == 1 else '일차식이 아니에요.'
        return f'차수는 {self.answer}이고, {kind}'

    def _evidence(self, text, resolved):
        if self.goal == 'choice':
            if not (marked := re.fullmatch(rf'([{_LABELS}])[:：](.+)', text)):
                return None
            label, text = marked.groups()
            index = _LABELS.index(label)
            if index >= len(self.entries):
                raise ValueError('Unknown choice label')
        else:
            index = 0
        terms, domain = entry = self.entries[index]
        degree = self._number(entry)
        if (claim := _EFFORT.fullmatch(text)) and text.startswith(('최고차항', '차수가가장큰항')):
            key, coefficient = _term(_parse(claim[1]))
            valid = degree == sum(power for _, power in key) and dict(terms).get(key) == coefficient
        elif not terms and not domain and (claim := re.fullmatch(r'정리(?:한식)?[:=：](.+)', text)):
            valid = _values(_parse(claim[1])) == entry
        elif self.goal == 'choice' and (claim := _DEGREE_ANSWER.fullmatch(text)):
            valid = degree == int(claim[1])
        elif self.goal == 'choice' and (text in _DOMAIN or text in _NO_DEGREE):
            valid = bool(domain) if text in _DOMAIN else degree is None
        else:
            return None
        if not valid:
            return self._wrong('polynomial_degree_evidence')
        resolved.add(index)
        return True, False, 'polynomial_degree_evidence_checked', '항의 차수를 확인했어요. 문제에서 구하는 답도 적어 보세요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _FINAL.sub('', _clean(text))
        if evidence := self._evidence(text, resolved):
            return evidence
        checked = len(resolved) == len(self.entries)
        if self.goal == 'choice':
            choices = re.sub(r'[,，、와과]', '', text)
            if choices in {'없음', '없다'}:
                choices = ''
            if re.fullmatch(rf'[{_LABELS}]*', choices) is None:
                raise ValueError('Expected labels')
            return self._done(frozenset(choices) == self.answer, checked, require_reasoning, 'polynomial_degree_answer')
        degree, _, kind = text.partition(',')
        if claimed := _DEGREE_ANSWER.fullmatch(degree):
            correct = self.answer == int(claimed[1])
        elif degree in _NO_DEGREE:
            correct = self.answer is None
        else:
            raise ValueError('Expected a degree')
        if self.goal == 'degree_and_linear':
            linear = {'일차식', '일차식이다', '일차식이에요'}
            other = {'아니다', '일차식아님', '일차식이아니다', '일차식이아니에요'}
            if correct and not kind:
                return True, False, 'polynomial_kind_needed', '이 식이 일차식인지도 적어 보세요.'
            correct = correct and kind in (linear if self.answer == 1 else other)
        return self._done(correct, checked, require_reasoning, 'polynomial_degree_answer')


def _group_terms(terms):
    groups = defaultdict(set)
    for term in terms:
        if term is not None:
            groups[term[0]].add(term)
    return groups


@dataclass(frozen=True)
class LikeTermsProblem(_Classification):
    formulas: tuple
    terms: tuple
    reference: tuple | None
    count: bool = False

    type_code = LIKE_TERMS

    @property
    def key(self):
        return self.type_code, self.reference, self.count, tuple(sorted(term for term in self.terms if term is not None))

    @property
    def answer(self):
        if self.reference is not None:
            terms = tuple(term for term in self.terms if term is not None and term[0] == self.reference)
            return terms if self.count else frozenset(terms)
        return frozenset(frozenset(group) for group in _group_terms(self.terms).values() if len(group) > 1)

    @property
    def answer_help(self):
        names = dict(zip(self.terms, self.formulas))
        if self.count:
            return f'조건에 맞는 동류항은 {len(self.answer)}개예요. {self.instruction}'
        groups = (self.answer,) if self.reference is not None else self.answer
        written = ['와 '.join(sorted(names[term] for term in group)) for group in groups]
        return f'동류항은 {", ".join(sorted(written))}예요. {self.instruction}'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _FINAL.sub('', _clean(text))
        if self.reference is None:
            if match := re.fullmatch(r'(.+?)(?:항|끼리)[:：=](.+)', text):
                label = match[1]
                letters = () if label == '상수' else _term(_parse(label))[0]
                submitted = _term_set(match[2])
                if submitted not in self.answer or any(term[0] != letters for term in submitted):
                    return self._wrong('polynomial_like_term_group')
                resolved.add(submitted)
                if self.answer <= resolved:
                    return self._done(True, True, require_reasoning, 'polynomial_like_term_answer')
                return True, False, 'polynomial_like_term_group_checked', '문자 부분이 같은 항을 한 묶음 찾았어요.'
            correct = _parse_groups(text) == self.answer
        elif (match := _EFFORT.fullmatch(text)) and text.startswith('문자'):
            letters = () if match[1] in {'없음', '상수'} else _term(_parse(match[1]))[0]
            if letters != self.reference:
                return self._wrong('polynomial_like_term_group')
            resolved.add('reference')
            return True, False, 'polynomial_like_term_group_checked', '기준 항의 문자와 지수를 확인했어요.'
        elif self.count:
            claim = re.fullmatch(r'(\d+)(?:개)?', text)
            correct = claim is not None and int(claim[1]) == len(self.answer)
        else:
            correct = _term_set(text) == self.answer
        checked = 'reference' in resolved if self.reference is not None else self.answer <= resolved
        return self._done(correct, checked, require_reasoning, 'polynomial_like_term_answer')


def read_polynomial_classification(text):
    if len(text) > MAX_TEXT or not re.search(r'차수|일차식|동류항', text):
        return None
    try:
        raw = _clean(text)
        if match := _DEGREE.fullmatch(raw) or _DEGREE_HEAD.fullmatch(raw):
            entry = _values(_parse(match[1]))
            if not entry[1]:
                return DegreeProblem((entry,), 'degree_and_linear' if '일차식인지' in raw else 'degree')
        if match := _SELECT_LINEAR.fullmatch(raw):
            formulas = _choice_formulas(match[1])
            return DegreeProblem(tuple(_values(_parse(formula)) for formula in formulas), 'choice')
        if match := _LIKE_REFERENCE.fullmatch(raw):
            reference = _term(_parse(match[1]))[0]
            formulas = tuple(split_top_level(match[2], ',，、'))
            views = tuple(_values(_parse(formula)) for formula in formulas)
            terms = tuple(value[0] if not domain and len(value) == 1 else None for value, domain in views)
            problem = LikeTermsProblem(formulas, terms, reference, '개수를' in raw)
            return problem if problem.answer else None
        if match := _LIKE_GROUP.fullmatch(raw) or _LIKE_GROUP_HEAD.fullmatch(raw):
            addends = tuple(_signed_addends(_parse(match[1])))
            terms = tuple((key, sign * coefficient) for sign, item in addends for key, coefficient in [_term(item)])
            if len(terms) != len(set(terms)):
                return None
            formulas = tuple(_spelling({key: value}) for key, value in terms)
            problem = LikeTermsProblem(formulas, terms, None)
            return problem if problem.answer else None
    except (ArithmeticError, ValueError):
        return None
    return None


def matches_polynomial_classification_answer(problem, answer):
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False
