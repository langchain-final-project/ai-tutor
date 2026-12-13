"""Detect answer disclosures in student-facing Terra hints and review fields."""

import re

from .answer_format import numeric_final_value
from .measurement_units import normalize_measurements
from .response_math import terminal_answer_claim


_NAME = r'(?<![A-Za-z])(?:[A-Z]{1,3}|[a-z])(?![A-Za-z])'
_PROPERTY = r'(?:의\s*)?(?:길이|크기|값|각도)?'
_GOAL = re.compile(rf'({_NAME})\s*{_PROPERTY}\s*(?:을|를|은|는|이|가)?\s*(?:구하|구해|얼마|몇|[?？])')
_LABEL = re.compile(rf'({_NAME})\s*{_PROPERTY}\s*(?:은|는|이|가|도|역시|또한|[:=])\s*')
_CONCLUSION = re.compile(
    r'(?:정답|(?<!오)답|최종\s*(?:값|결과)|구하는\s*[가-힣 ]{0,12}|'
    r'(?P<quantity>합|차|곱|몫|전체|총원|학생\s*수|확률|비율))\s*(?:은|는|이|가|[:=])\s*$'
    r'|(?:따라서|그러므로|결국)\s*$')
_SCALAR = re.compile(
    r'(?<![\d./])(?P<number>[+-]?(?:\d{1,32}(?:\.\d{1,32})?|\.\d{1,32})(?:/\d{1,32})?)'
    r'\s*(?P<unit>m[Ll]|L|[cdkm]?m(?:\^?[23]|²|³)?|(?:세?제곱)?(?:밀리|센티|데시|킬로)?미터|'
    r'(?:밀리)?리터|°|도|%|퍼센트|명|개|가지|장|번)?'
    r'(?![A-Za-z\d/^]|\.\d)')
_ASSERTION = re.compile(
    r'\s*(?:입니다|이에요|예요|이다|이죠|이야|이고|이므로|이니|[이가]?\s*(?:됩니다|돼요|나와요)|'
    r'(?:을|를|으로|로)?\s*(?:적어|쓰세요|쓰면|입력해)|[.!。,]|$)')
_CHOICE = re.compile(
    r'(?<!\d)(?:[①-⑳]\s*번?|\d{1,2}\s*번)\s*(?:을|를|이|가|은|는)?\s*'
    r'(?:고르세요|고르면\s*(?:돼요|됩니다)|택하세요|선택하세요|선택해\s*(?:주세요|보세요)|'
    r'맞(?:아요|습니다)|옳(?:아요|습니다)|(?:정답|답)(?:입니다|이에요))')


def _notation(text):
    text = text.replace('−', '-').replace('＝', '=').replace('⁄', '/').replace('％', '%')
    text = re.sub(r'\\(?:[()[\],! ]|left|right|mathrm|text|overline|angle|boxed)|\$|\*\*', '', text)
    text = re.sub(r'\\(?:[dt]?frac)\s*\{([+-]?\d+)\}\s*\{(\d+)\}', r'\1/\2', text)
    text = re.sub(r'\^?\{?\\circ\}?', '°', text)
    text = re.sub(r'(?<=\d)\s*/\s*(?=\d)', '/', text)
    return text.replace('{', '').replace('}', '').replace(r'\%', '%')


def _quantity(match, value):
    """Compare exact values in metres, square/cubic metres or the stated dimension."""
    number, unit = match['number'], match['unit'] or ''
    if unit in ('%', '퍼센트'):
        return value / 100, ''
    if unit == '도':
        unit = '°'
    if unit.startswith(('c', 'd', 'k', 'm', 'L')) or unit.endswith(('미터', '리터')):
        unit = re.sub(r'(?<!\^)([23])$', r'^\1', unit)
        converted = _SCALAR.fullmatch(normalize_measurements(number + unit, 'm'))
        if converted:
            return numeric_final_value(converted['number']), converted['unit']
    return value, unit


def _same_amount(candidate, expected):
    raw, expected_raw = numeric_final_value(candidate['number']), numeric_final_value(expected['number'])
    if raw is None or expected_raw is None:
        return False
    if (raw == expected_raw and (not candidate['unit'] or not expected['unit'])
            and not {candidate['unit'], expected['unit']}.intersection({'%', '퍼센트'})):
        return True
    try:
        return _quantity(candidate, raw) == _quantity(expected, expected_raw)
    except ValueError:
        return False


def exposes_answer(message, answer, target):
    """A matching number alone may be a given, intermediate value or option to inspect."""
    text = _notation(message)
    target = _notation(target or '')
    expected = re.sub(r'^(?:정답|답)\s*(?:은|는|[:：=])\s*', '', _notation(answer or '').strip().rstrip('.'))
    if _CHOICE.search(text):
        return True
    names = set(_GOAL.findall(target))
    if (match := _LABEL.match(expected)) and _SCALAR.fullmatch(expected[match.end():]):
        names.add(match[1])
        expected = expected[match.end():]
    names.update(name[::-1] for name in list(names) if name.isupper())
    # A known length of AC is not the requested length of OB.
    scoped = _LABEL.sub(lambda m: m[0] if m[1] in names else '중간값은 ', text) if names else text
    if terminal_answer_claim(scoped, target, include_unlabeled=True):
        return True
    scalar = _SCALAR.fullmatch(expected)
    if not scalar:
        # Keep the literal guard for compound symbolic answers.
        compact = re.sub(r'\s+', '', expected)
        return len(compact) >= 3 and compact in re.sub(r'\s+', '', text)
    for candidate in _SCALAR.finditer(text):
        if not _ASSERTION.match(text, candidate.end()) or not _same_amount(candidate, scalar):
            continue
        prefix = text[max(0, candidate.start() - 64):candidate.start()]
        # A concluding calculation can precede the final scalar: "전체 학생 수는 10÷0.4=25명".
        # Preserve the named quantity while removing only an arithmetic chain ending in '='.
        prefix = re.sub(r'[+\-]?\d[\d\s.+*/÷×−()=\-]*=\s*$', '', prefix)
        if any(m[1] in names and m.end() == len(prefix) for m in _LABEL.finditer(prefix)):
            return True
        if claim := _CONCLUSION.search(prefix):
            quantity = claim['quantity']
            if not quantity or quantity in target:
                return True
    return False
