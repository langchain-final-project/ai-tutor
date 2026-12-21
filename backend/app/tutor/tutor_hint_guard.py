# 두 번째 모델 호출 없이 이미 해석한 과제와 생성된 힌트 대조

from fractions import Fraction
import re

from .answer_format import numeric_final_value
from .problem_target import ARITHMETIC_STATUSES
from .quadratic import QuadraticProblem
from .radical_practice import ROOTS, RadicalPractice
from .step_verifier import expression_value, normalize_math_operators
from .visual_answer_guard import _notation, exposes_answer


# 그리스 문자·수학 연산자·점 이름·LaTeX 명령 제외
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
# 독립적인 피연산자를 제외하고 결론과 연결식의 마지막 항만 고려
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
        # 일반적인 조건부 정의와 해당 분수의 분류 구분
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
        # 이름이 붙은 대입식은 그대로 유지
        # 주어진 변이나 구성 요소가 실제 질문과 달라도 최종 답과 값이 같을 가능성 고려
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
            # 이전 학생 풀이의 영향 없이 힌트 후보 자체의 정답 노출 여부 검사
            return task.check_step(candidate, set())[:2] == (True, True)
    except (ArithmeticError, ValueError, TypeError):
        # 미지원 식은 정답 제공의 근거에서 제외
        return False
    return False


def unsafe_hint(message, observed) -> str | None:
    # 학생 채점과 분리해 힌트의 출력 제한 사유만 반환
    target = (observed.get('source') or {}).get('equation') or ''
    if any(m[0] not in target and m[0].lower() not in _MATH_TERMS for m in _FOREIGN.finditer(message)):
        return 'unexpected_language'
    if not observed.get('problem_supported') or not observed.get('problem_confirmed'):
        return None
    task = observed.get('structured_reasoning') or observed.get('table') or observed.get('number_theory')
    if (isinstance(task, QuadraticProblem) and task.source_zero_form
            and re.search(r'이차항(?:이|은|의\s*계수가)\s*0(?:이\s*되|입니다|이에요|인\s*형태)', message)):
        # 한쪽을 0으로 정리해도 원래 방정식의 최고차항 유지
        return 'generated_math_not_verified'
    arithmetic = None
    if (observed.get('target_analysis') or {}).get('status') in ARITHMETIC_STATUSES:
        try:
            arithmetic = expression_value(target, '')[1]
        except (ArithmeticError, ValueError):
            return None
    if task is None and arithmetic is None:
        return None  # 일차방정식·부등식·그래프는 별도 보호 규칙 적용
    # Terra의 검사는 이름이 붙은 단일 수치 목표로 제한
    # 복합 사건에서 부분 사건의 확률은 유효한 중간값으로 인정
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
        # 부호만 다른 두 근은 한쪽을 알려도 나머지 근까지 노출
        if (isinstance(task, RadicalPractice) and task.type_code == ROOTS and len(task.exact) == 2
                and re.fullmatch(rf'{_RADICAL}|{_NUMBER}', candidate)
                and _is_final('±' + candidate.lstrip('+-'), task, None)):
            return 'terminal_answer_removed'
    return None
