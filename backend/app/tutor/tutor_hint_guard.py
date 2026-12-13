"""Check generated hints against the already parsed task, without a second model call."""

from fractions import Fraction
import re

from .answer_format import numeric_final_value
from .problem_target import ARITHMETIC_STATUSES
from .quadratic import QuadraticProblem
from .radical_practice import ROOTS, RadicalPractice
from .step_verifier import expression_value, normalize_math_operators
from .visual_answer_guard import _notation, exposes_answer


# Exclude Greek letters, mathematical operators, point names and LaTeX commands.
_FOREIGN = re.compile(
    r'[ぁ-ゟァ-ヿㇰ-ㇿ]|[Ѐ-ԯא-תء-يऀ-ॿก-๛]{2,}|[一-鿿]{2,}|[一-鿿](?=[가-힣])|'
    r'(?<![a-zA-Z\\])[A-Za-z][a-z]{4,}(?![A-Za-z])')
_MATH_TERMS = {'arcsin', 'arccos', 'arctan', 'cosec', 'floor', 'aligned', 'array', 'cases',
               'matrix', 'pmatrix', 'bmatrix', 'vmatrix', 'gathered'}
_NUMBER = r'[+-]?(?:\d{1,24}(?:\.\d{1,24})?|\.\d{1,24})(?:/\d{1,24})?'
_RADICAL = r'[±+-]?(?:\d{1,16})?√(?:\d{1,16}|\(\d{1,16}\))'
_UNIT = r'(?:[cdkm]?m(?:\^?[23]|[²³])?|mL|L|명|개|가지|도|°|%)'
_COPULA = (r'(?:입니다|이에요|예요|이죠|이다|이고|이므로|(?:이?라고|으로|로)(?:적|쓰)|'
           r'[이가]?(?:됩니다|돼요|나와요|되는거|되어요)|\.(?!\d)|[!。！]|$)')
# Consider conclusions and the last member of a chain, never isolated operands.
_RESULT = re.compile(
    rf'(?:^|[=:：→은는이가。]|따라서|결국|즉|구하면|계산하면|이므로|이어서)'
    rf'(?P<value>\({_NUMBER},{_NUMBER}\)|{_RADICAL}(?:,{_RADICAL})?|'
    rf'(?:[a-z]=)?{_NUMBER}(?:또는(?:[a-z]=)?{_NUMBER})?π?{_UNIT}?)'
    rf'(?={_COPULA})')
_DECIMAL = re.compile(rf'(?:유한소수|순환소수|무한소수)(?={_COPULA})')
_CRITERION = re.compile(
    rf'(?<![A-Z])(SSS|SAS|ASA|AA)(?:\([변각-]+\))?(?:조건으로)?(?:합동|닮음)?(?:조건)?(?={_COPULA})')
_NAMED = re.compile(r'(?<![A-Za-z\d+*/∠^-])((?:[A-Z]{2}=){0,3}(?:∠|sin|cos|tan)?[A-Z]{1,3}|[a-z])'
                    r'(?:의)?(?:길이|크기|값)?[=은는이가]$')
_SIGNED_ROOTS = re.compile(r'(?<![\d-])(\d{0,12}√\d{1,12})(?!\d).{1,48}?-\1(?!\d)')


def _claims(text):
    for match in _SIGNED_ROOTS.finditer(text):
        yield '±' + match[1]
    for match in _DECIMAL.finditer(text):
        # A general conditional definition is not a classification of this fraction.
        before = text[:match.start()]
        if (not before.endswith(('이면', '라면', '경우에는', '때는'))
                or re.search(r'\d+=[\d^⁰¹²³⁴⁵⁶⁷⁸⁹×*]+(?:이면|라면)$', before)):
            yield match[0]
    for match in _CRITERION.finditer(text):
        yield match[1]
    for match in _RESULT.finditer(text):
        start = match.start('value')
        prefix = text[max(0, start - 30):start]
        if prefix.endswith(('중간값은', '중간결과는', '주어진값은')):
            continue
        value = match['value'].replace('도', '°')
        # Keep a named assignment intact. A given side or component can happen
        # to equal the final answer even though the task asks for a different one.
        if name := _NAMED.search(prefix):
            yield name[1] + '=' + value
        else:
            yield value


def _is_final(candidate, task, arithmetic):
    try:
        if arithmetic is not None:
            return numeric_final_value(candidate) == arithmetic
        if hasattr(task, 'matches_answer'):
            return task.matches_answer(candidate)
        if hasattr(task, 'check_step'):
            # A fresh evidence set prevents prior student work from changing
            # whether the candidate alone gives away the answer.
            return task.check_step(candidate, set())[:2] == (True, True)
    except (ArithmeticError, ValueError, TypeError):
        # An unsupported expression is not evidence that an answer was given.
        return False
    return False


def unsafe_hint(message, observed) -> str | None:
    """Return an output guard reason for a hint only. Never grade the student."""
    target = (observed.get('source') or {}).get('equation') or ''
    if any(m[0] not in target and m[0].lower() not in _MATH_TERMS for m in _FOREIGN.finditer(message)):
        return 'unexpected_language'
    if not observed.get('problem_supported') or not observed.get('problem_confirmed'):
        return None
    task = observed.get('structured_reasoning') or observed.get('table') or observed.get('number_theory')
    if (isinstance(task, QuadraticProblem) and task.source_zero_form
            and re.search(r'이차항(?:이|은|의\s*계수가)\s*0(?:이\s*되|입니다|이에요|인\s*형태)', message)):
        # Writing the equation with zero on one side does not remove its leading term.
        return 'generated_math_not_verified'
    arithmetic = None
    if (observed.get('target_analysis') or {}).get('status') in ARITHMETIC_STATUSES:
        try:
            arithmetic = expression_value(target, '')[1]
        except (ArithmeticError, ValueError):
            return None
    if task is None and arithmetic is None:
        return None  # Linear equations, inequalities and graphs have their own guards.
    # Limit the Terra guard to named scalar goals. For a compound event, for
    # example, a component's probability is a legitimate intermediate quantity.
    answer = getattr(task, 'answer', None)
    goal = getattr(task, 'goal', None)
    if (isinstance(answer, (Fraction, int)) and isinstance(goal, str)
            and re.fullmatch(r'∠?[A-Z]{1,3}|[a-z]', goal)
            and exposes_answer(message, f'{goal}={answer}', '')):
        return 'terminal_answer_removed'
    text = _notation(normalize_math_operators(message))
    text = text.replace(r'\sqrt', '√').replace(r'\pm', '±').replace(r'\pi', 'π')
    text = re.sub(r'[ \t]+', '', text).replace('\n', '。')
    for candidate in set(_claims(text)):
        if _is_final(candidate, task, arithmetic):
            return 'terminal_answer_removed'
        # For a pair of opposite roots, disclosing either root gives away both.
        if (isinstance(task, RadicalPractice) and task.type_code == ROOTS and len(task.exact) == 2
                and re.fullmatch(rf'{_RADICAL}|{_NUMBER}', candidate)
                and _is_final('±' + candidate.lstrip('+-'), task, None)):
            return 'terminal_answer_removed'
    return None
