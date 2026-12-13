"""원문은 보존하고 검증할 수 있는 문제와 선택이 필요한 소문항을 구분한다."""

import re
from dataclasses import dataclass, replace
from fractions import Fraction

from .absolute_extrema import AbsoluteExtremaSum, read_absolute_extrema
from .algebra_practice import AlgebraPractice, algebra_choices, read_algebra_practice
from .basic_text_extensions import RealOrder, read_basic_text
from .candidate_substitution import (
    CandidateSubstitution,
    candidate_substitution_clarification,
    read_candidate_substitution,
)
from .concept_decisions import ConceptDecisionProblem, read_concept_decision
from .coordinate_problem import CoordinateProblem, coordinate_scale_clarification
from .core_207_text import Core207TextProblem, read_core_207_text
from .core_m1 import CoreM1Problem, read_core_m1
from .m1_unit2 import read_unit2
from .m1_coordinates import read_coordinate_extension
from .m1_proportions import read_proportion_extension
from .m2_inequalities import read_inequality_extension
from .m2_systems import read_system_extension
from .m2_functions import read_function_extension
from .core_m2 import CoreM2Problem, read_core_m2
from .data_investigations import (
    ExperimentalProbability,
    prepare_data_investigation_photo,
    read_data_investigation,
)
from .expression_recovery import (
    BLANK_EXPRESSION,
    RECOVERY_STATUS,
    ExpressionRecovery,
    read_expression_recovery,
)
from .frequency_percentage import (
    FREQUENCY_PERCENTAGE_STATUS,
    FrequencyTablePercentage,
    read_frequency_percentage,
)
from .frequency_problem import FrequencyTableTotal, read_frequency_total
from .frequency_relative import (
    RelativeFrequencyProblem,
    prepare_relative_frequency_photo,
    read_relative_frequency,
)
from .geometry_problem import (
    GEOMETRY_TYPES,
    GeometryProblem,
    prepare_geometry,
    read_geometry,
)
from .graph_curves import read_curve_drawing
from .graph_drawing import DrawingProblem, read_graph_drawing
from .grouped_factorization import GroupedFactorization, read_grouped_factorization
from .line_reasoning import ExtendedLineProblem
from .linear_context import (
    LinearContext,
    linear_context_clarification,
    read_linear_context,
)
from .linear_function import (
    GRAPH_STATUS,
    LINEAR_FUNCTION_TYPE,
    GraphProblem,
    graph_choice,
    linear_function_choice_stem,
    read_graph_problem,
    read_linear_function,
)
from .linear_inequality import (
    INEQUALITY_HEADER,
    INEQUALITY_STATUS,
    LinearInequality,
    read_linear_inequality,
)
from .linear_system import LinearSystem
from .linear_transform import (
    PARAMETER_TYPE,
    TRANSFORM_INSTRUCTIONS,
    TRANSFORM_STATUS,
    LinearTransform,
    read_linear_transform,
)
from .number_problem import (
    BLANK_TYPE,
    NumberProblem,
    is_blank_prompt,
    read_number_problem,
)
from .number_properties import (
    CommonMultiplesProblem,
    NumberPropertyProblem,
    read_number_property,
    square_completion_clarification,
)
from .number_relations import CoprimePractice, GcdLcmProduct, read_number_relation
from .number_theory import (
    NUMBER_THEORY_STATUS,
    NumberTheoryProblem,
    number_theory_choices,
    read_number_theory,
)
from .polynomial_classification import (
    DegreeProblem,
    LikeTermsProblem,
    read_polynomial_classification,
)
from .polynomial_expansion import PolynomialExpansion, read_polynomial_expansion
from .probability import ProbabilityProblem, probability_clarification, read_probability
from .proportion_context import ProportionContext, prepare_proportion_context_photo, read_proportion_context
from .quadratic import QuadraticProblem, quadratic_choices, read_quadratic
from .quadratic_double_root import QuadraticDoubleRoot, read_quadratic_double_root
from .quadratic_function_practice import (
    ParabolaPractice,
    read_quadratic_function_practice,
)
from .quadratic_kind import QuadraticKindProblem, read_quadratic_kind
from .quadratic_methods import (
    QuadraticMethod,
    QuadraticRootCheck,
    read_quadratic_method,
)
from .radical_position import prepare_radical_position_photo, read_radical_position
from .radical_practice import (
    RadicalPractice,
    SignedSquareRootPractice,
    read_radical_practice,
)
from .rational_order import (
    NUMBER_ORDER_HELP,
    OrderProblem,
    order_choices,
    read_order_problem,
)
from .reciprocal_problem import ReciprocalPointProblem, prepare_reciprocal_photo
from .rectangle_area import RectangleProblem
from .recurring_decimal import (
    RecurringDecimalProblem,
    RecurringDigitProblem,
    RecurringNotationProblem,
    read_recurring_decimal,
    read_recurring_digit,
    read_recurring_notation,
    recurring_decimal_clarification,
    recurring_digit_clarification,
)
from .statistical_inquiry import read_statistical_inquiry
from .statistics_drawing import (
    prepare_statistics_drawing_photo,
    read_statistics_drawing,
)
from .statistics_practice import (
    RepresentativeValueProblem,
    SpreadComparison,
    StatisticsProblem,
    prepare_statistics_photo,
    read_statistics,
    representative_value_clarification,
    spread_comparison_clarification,
)
from .statistics_visual import (
    VisualStatisticsProblem,
    prepare_statistics_visual,
    read_statistics_visual,
)
from .step_verifier import (
    MAX_DEPTH,
    MAX_NUMBER_DIGITS,
    MAX_TEXT,
    _equation,
    _tokens,
    ambiguous_divisor,
    expression_notation,
    expression_value,
    is_simplified_expression,
    normalize_math_operators,
)
from .substitution_problem import Substitution, read_substitution, substitution_choices
from .triangle_construction import prepare_triangle_construction_photo, read_triangle_construction
from .visual_context import VISUAL_CONDITIONS_HEADING
from .visual_problem import prepare_visual_problem
from .word_problem import ConsecutiveSum, NumberComparison, analyze_word_problem

MAX_SOURCE = 24000
MAX_CHOICES = 10
MAX_CHOICE_TEXT = 2000
STRUCTURED_REASONING_STATUS = 'structured_reasoning'
_NUMBER = r'[+-]?(?:\d{1,32}(?:\.\d{0,32})?|\.\d{1,32})'
_FRACTION = re.compile(
    r'\\(?:dfrac|tfrac|frac)\s*(?:\{([A-Za-z0-9.()+*/\-\s]+)\}|([0-9]))'
    r'\s*(?:\{([A-Za-z0-9.()+*/\-\s]+)\}|([0-9]))'
)
_MARKER = re.compile(r'(?<![A-Za-z0-9\\])\(([1-9]\d?)\)')
_EQUATION_PREFIX = r'\s*(?:\d{1,3}(?:[.)]\s*|\s+))?(?:(?:다음|각)\s*)?(?:일차\s*)?방정식(?:들)?\s*'
_HEADER = re.compile(
    _EQUATION_PREFIX +
    r'(?:을\s*(?:풀(?:어라|어보세요|어보자|으시오)|푸시오)|의\s*해를\s*구(?:하여라|하시오|하세요))\s*[.:：]?\s*'
)
# OCR에서 '푸시오'의 받침이 잘못 붙은 경우에도 단일 방정식만 허용한다.
_OCR_EQUATION_HEADER = re.compile(_EQUATION_PREFIX + r'을\s*품시오\s*[.。:：]?\s*')
EQUALITY_PROPERTY_TYPE = '7103042'
EQUALITY_PROPERTY_HEADER = re.compile(
    r'\s*(?:등식의\s*성질을\s*이용하여\s*(?:다음\s*)?(?:일차\s*)?방정식을\s*'
    r'|(?:다음\s*)?(?:일차\s*)?방정식을\s*등식의\s*성질을\s*이용하여\s*)'
    r'풀(?:어라|으시오|어보세요)\s*[.。:：]?\s*'
)
_EXPRESSION_HEADER = re.compile(
    r'\s*(?:다음\s*(?:일차)?식(?:을)?|다음을)\s*'
    r'(?:(?:간단히\s*하|계산하)(?:여라|시오|세요|여\s*보세요)|계산해\s*보세요)[.:：]?\s*'
)
_EXPRESSION_SUFFIX = re.compile(r'\s*(?:을|를)\s*(?:간단히\s*하|계산하)(?:여라|시오|세요|여\s*보세요)[.。]?\s*$')
_DISPLAYED_EQUATION = re.compile(
    r'(?:(?:다음\s*)?(?:일차\s*)?방정식\s*)?([^가-힣]+?)'
    r'(?:[을를]\s*(?:풀어\s*(?:라|보세요)|풀으시오|푸시오|풀면\s*[?？])'
    r'|의\s*해(?:를\s*구(?:하여라|하시오|하세요)|는\s*[?？]))[.。]?\s*'
)
_VALUE_QUESTION = re.compile(
    r'([^가-힣]+?)의\s*값(?:을\s*구(?:하여라|하시오|하세요)|은\s*[?？])[.。]?\s*'
)
_JOINT_OR_CHOICE = re.compile(r'연립|동시에|동시|조건|일\s*때|다음\s*중|고르|옳|알맞|보기|객관식|[①-⑳]')
INTEGER_TYPES = {'+': '7102018', '-': '7102022'}
RATIONAL_TYPES = {'+': '7102020', '-': '7102023', 'signed': '7102029', 'unsigned': '7102030'}
PRODUCT_TYPES = {'*': '7102035', '/': '7102042'}
ARITHMETIC_CODES = {*INTEGER_TYPES.values(), *RATIONAL_TYPES.values(), *PRODUCT_TYPES.values()}
ARITHMETIC_STATUSES = {'integer_arithmetic', 'rational_arithmetic'}
_NUMERAL = r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)'
_AMOUNT = rf'{_NUMERAL}(?:/{_NUMERAL})?'
_SIGNED_TERM = rf'(?:[+-]?{_AMOUNT}|\([+-]?{_AMOUNT}\)|[+-]\({_AMOUNT}\))'
_ARITHMETIC = re.compile(rf'(?P<first>{_SIGNED_TERM})(?P<rest>(?:[+-]{_SIGNED_TERM})+)')
_NEXT_TERM = re.compile(rf'([+-])({_SIGNED_TERM})')
_SUBQUESTION_NUMBERS = str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(20)})
_ANSWER_BOX = re.compile(r'(?:\s|\$|\\q?quad|\{\\q?quad\})*(?:=\s*)?(?:\\square|□)\s*\$?\s*$')


def _open(message='이번에 풀 문제나 식을 확인해 주세요.'):
    return {'status': 'open_problem', 'normalized_text': None, 'choices': [], 'message': message}


def _selection(choices, message='여러 소문항이 있어요. 이번에 풀 번호를 골라 주세요.'):
    return {'status': 'selection_required', 'normalized_text': None, 'choices': choices, 'message': message}


def _subquestion(number, display, target):
    return {'id': f'subquestion-{number}', 'label': f'({number})', 'display_text': display, 'target_text': target}


def _numbered_questions(text, *, include_internal=False):
    """Separate numbered question blocks while retaining their shared introduction/table."""
    marker = re.compile(r'(?m)^[ \t]*(?:\(([1-9]\d?)\)|([1-9]\d?)(?:[.)]|번)?)(?:[ \t]+(?=[가-힣])|[ \t]*(?=\n))')
    markers = list(marker.finditer(text))
    shared_range = re.search(r'\[\s*(\d+)\s*[~～\-–]\s*(\d+)\s*\]', text)
    # Parenthesized numbers are internal tasks unless the shared header says otherwise.
    if not include_internal:
        markers = [match for match in markers if match[2] or (
            shared_range and int(shared_range[1]) <= int(match[1]) <= int(shared_range[2]))]
    if len(markers) < 2:
        return None
    question = re.compile(r'[?？]|구하|구하여|구해|찾으|찾아|얼마|몇|고르|옳|바른|알맞|나타내|증명하|풀어|계산하')
    blocks = []
    for index, match in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        body = text[match.end():end].strip()
        if question.search(body):
            blocks.append((int(match[1] or match[2]), match))
    numbers = [number for number, _ in blocks]
    if len(blocks) < 2 or len(set(numbers)) != len(numbers) or numbers != sorted(numbers):
        return None
    if len(blocks) > MAX_CHOICES:
        return _selection([], '문항이 너무 많아요. 필요한 공통 자료와 풀 문제들이 포함되도록 사진 범위를 줄여 주세요.')
    shared = text[:blocks[0][1].start()].strip()
    if re.search(r'다음\s*중|고르(?:시오|세요|면)|옳(?:은|지\s*않은).*?(?:것|설명)|바른.*?(?:것|설명)', shared):
        # Numeric answer options are not independent questions.
        if not re.search(r'\[\s*\d+\s*[~～\-–]\s*\d+\s*\]', shared):
            return None
    choices = []
    for index, (number, match) in enumerate(blocks):
        end = blocks[index + 1][1].start() if index + 1 < len(blocks) else len(text)
        body = text[match.end():end].strip()
        if not body or len(body) > MAX_CHOICE_TEXT:
            return None
        # Include only the chosen question after the common material, never its neighbour.
        target = '\n\n'.join(part for part in (shared, f'{number}\n{body}') if part)
        choices.append({**_subquestion(number, body, target), 'label': f'{number}번'})
    return _selection(choices, '함께 사용하는 표·그림·공통 조건을 유지하고, 이번에 풀 문제를 선택해 주세요.')


def _notation(text, *, expression=False, preserve_division=False):
    """숫자 분모의 분수와 수식 표식만 변환하며 모호한 평문 나눗셈은 보류한다."""
    if len(text) > MAX_CHOICE_TEXT:
        return None
    value = normalize_math_operators(text.strip(), preserve_division=preserve_division)
    value = value.replace(r'\{', '{').replace(r'\}', '}')
    value = re.sub(r'\\(?:left|right)\s*(?=[()[\]{}])', '', value)
    if expression:
        for token, symbol in ((r'\lbrack', '['), (r'\rbrack', ']'), (r'\lbrace', '{'), (r'\rbrace', '}')):
            value = value.replace(token, symbol)
    value = re.sub(r'\\[()[\]]', ' ', value).replace('$', ' ')
    value = re.sub(r'\\(?:displaystyle|textstyle|qquad|quad)\b|\\[,;! ]', ' ', value)

    def fraction(match):
        numerator, denominator = (match[1] or match[2]).strip(), (match[3] or match[4]).strip()
        if not re.fullmatch(_NUMBER, numerator):
            # 분자 전체를 묶어 x+1/2와 (x+1)/2를 구분한다.
            numerator = '(' + numerator + ')'
        if not re.fullmatch(_NUMBER, denominator):
            denominator = '(' + denominator + ')'
        before, after = value[:match.start()].rstrip(), value[match.end():].lstrip()
        grouped = '(' + numerator + '/' + denominator + ')'
        # LaTeX의 분수 계수만 명시 곱셈으로 옮긴다. 평문 4/3x는 그대로 보류한다.
        if after and (re.match(r'[A-Za-z]', after[0]) or after[0] == '('):
            return grouped if before.endswith('/') else grouped + '*'
        if not before or before[-1] in '+-=(':
            return numerator + '/' + denominator
        return grouped

    # Reduce innermost fraction notation first, then its containing fraction.
    # This changes representation only; the verifier still rejects variable
    # denominators, division by zero and expressions outside its supported scope.
    for _ in range(MAX_DEPTH):
        for match in _FRACTION.finditer(value):
            before = value[:match.start()].rstrip()
            if before and (before[-1].isdigit() or before[-1] == '.'):
                return None  # A mixed numeral must never become a product.
            if re.match(r'\s*(?:[\d.]|\\(?:dfrac|tfrac|frac))', value[match.end():]):
                return None  # Never join an adjacent digit to the denominator.
        converted = _FRACTION.sub(fraction, value)
        if converted == value:
            break
        value = converted
    if re.search(r'\\(?:dfrac|tfrac|frac)\b', value):
        return None  # Unbalanced or over-nested notation is not a valid target.
    value = expression_notation(value) if expression else value.translate(str.maketrans({'[': '(', ']': ')', '{': '(', '}': ')'}))
    value = value.strip()
    if not value or len(value) > MAX_TEXT:
        return None
    return value


def _normalize(text):
    value = _notation(text, preserve_division=True)
    if value is None:
        return None
    letters = set(re.findall(r'[A-Za-z]', value))
    if len(letters) != 1:
        return None
    try:
        parsed = _equation(value, next(iter(letters)))
    except ValueError:
        return None
    # 파싱 전에 공백을 합치면 '1 2x'가 '12x'로 바뀔 수 있어 검증 뒤에만 정리한다.
    return re.sub(r'\s+', '', value) if parsed['root'] is not None else None


def normalize_expression(text):
    try:
        value = _notation(text, expression=True)
    except ValueError:
        return None
    letters = set(re.findall(r'[A-Za-z]', value or ''))
    if len(letters) != 1:
        return None
    try:
        expression_value(value, next(iter(letters)))
    except ValueError:
        return None
    return re.sub(r'\s+', '', value)


def expression_type(text):
    """확인한 연산의 구조를 기존 문제은행 유형에 연결한다."""
    variable = re.search(r'[A-Za-z]', text or '')
    if variable is None or is_simplified_expression(text, variable[0]):
        return None
    depth, operations, previous = 0, set(), None
    for token in _tokens(text, variable[0]):
        symbol = token.value
        # 괄호 안의 합과 단항 부호는 식 전체의 덧셈·뺄셈으로 세지 않는다.
        if depth == 0 and (symbol in {'*', '/'} or
                          (symbol in {'+', '-'} and previous not in {None, '+', '-', '*', '/'})):
            operations.add(symbol)
        depth += (symbol == '(') - (symbol == ')')
        previous = symbol
    if operations & {'+', '-'}:
        if '/' in text:
            return '7103029'
    elif operations == {'/'}:
        return '7103025'
    elif operations == {'*'}:
        return '7103024'
    if re.search(r'\([^()]*\(|\d\*?\(', text):
        return '7103030'
    return '7103028'


def product_operation(text):
    """수의 곱과 나눗셈을 읽는다. 괄호 안 분수는 한 피연산자로 보존한다."""
    if ambiguous_divisor(text):
        return None
    try:
        raw = _notation(_ANSWER_BOX.sub('', text).replace(r'\div', '÷'), expression=True, preserve_division=True)
        if raw is None:
            return None
        expression_value(raw, 'x')
    except ValueError:
        return None
    normalized = ''.join(raw.split())
    atom = rf'[+-]?(?:\({_NUMBER}(?:/{_NUMBER})?\)|{_NUMERAL}(?:/{_NUMERAL})?)'
    match = re.fullmatch(rf'({atom})((?:[*/÷]{atom})+)', normalized)
    if match is None:
        # 6/3은 한 분수 표기인 동시에 나눗셈 문제로도 계산할 수 있다.
        atom = rf'[+-]?(?:\({_NUMBER}(?:/{_NUMBER})?\)|{_NUMERAL})'
        match = re.fullmatch(rf'({atom})((?:[*/÷]{atom})+)', normalized)
    if match is None:
        return None
    rest = re.findall(rf'([*/÷])({atom})', match[2])
    operators, tail = zip(*rest)
    terms = (match[1], *tail)
    operands = tuple(expression_value(term, 'x')[1] for term in terms)
    division = any(op in {'/', '÷'} for op in operators)
    operators = tuple('/' if op == '÷' else op for op in operators)
    normalized = terms[0] + ''.join(('÷' if op == '/' else op) + term for op, term in zip(operators, terms[1:]))
    return normalized, operators, terms, operands, division


def arithmetic_operation(text):
    """지원하는 수 계산의 연산 기호와 피연산자를 읽는다."""
    if product := product_operation(text):
        return product[:4]
    if '÷' in text or r'\div' in text:
        return None
    try:
        raw = _notation(_ANSWER_BOX.sub('', text), expression=True)
        if raw is None:
            return None
        # 공백을 정리하기 전에 파싱해 띄어 쓴 두 숫자를 하나로 해석하지 않는다.
        _, value = expression_value(raw, 'x')
    except ValueError:
        return None
    normalized = ''.join(raw.split())
    match = _ARITHMETIC.fullmatch(normalized)
    if not match or max(abs(value.numerator), value.denominator) >= 10 ** MAX_NUMBER_DIGITS:
        return None
    operators, terms = zip(*_NEXT_TERM.findall(match['rest']))
    terms = tuple(term.replace('(', '').replace(')', '') for term in (match['first'], *terms))
    operands = tuple(expression_value(term, 'x')[1] if '/' in term else Fraction(term) for term in terms)
    return normalized, operators, terms, operands


def _grouped_arithmetic_target(text):
    """혼합 계산과 괄호식을 검증한다. 단순 연산의 학습 유형을 임의로 부여하지 않는다."""
    if len(text) > MAX_CHOICE_TEXT or re.search(r'[\n\r=＝□]', text):
        return None
    try:
        raw = _notation(text, expression=True, preserve_division=True)
        if not raw or not re.fullmatch(r'[0-9\s.()+*/÷-]+', raw):
            return None
        # 나누는 분수의 경계나 생략한 곱셈을 임의로 추측하지 않는다.
        if re.search(r'[÷/]\s*[+-]?[\d.]+\s*/', raw):
            return None
        tokens = _tokens(raw, '')
        if any(token.implicit for token in tokens):
            return None
        if not any(t.value in {'+', '-', '*', '/'} and previous.value[-1] in '0123456789.)'
                   for previous, t in zip(tokens, tokens[1:])):
            return None
        _, value = expression_value(raw, '')
    except ValueError:
        return None
    if max(abs(value.numerator), value.denominator) >= 10 ** MAX_NUMBER_DIGITS:
        return None
    return {'status': 'rational_arithmetic', 'normalized_text': ''.join(raw.split()), 'choices': [],
            'message': '괄호와 연산 순서를 적용한 풀이와 답을 검증할 수 있어요.'}


def _division_clarification(text):
    if ambiguous_divisor(text) and not re.search(r'[가-힣]', text):
        message = '나누는 수가 분수라면 분수 전체를 괄호로 묶어 주세요. 연속 나눗셈은 ÷ 기호로 구분해 주세요.'
        return dict(_open(message), _clarification=message)


def _arithmetic_target(text):
    if clarification := _division_clarification(text):
        return clarification
    operation = arithmetic_operation(text)
    if operation is None:
        return _grouped_arithmetic_target(text)
    normalized, operators, terms, _ = operation
    operator = operators[0]
    mixed = len(set(operators)) > 1
    integer = not mixed and all('.' not in term and '/' not in term for term in terms)
    if operator in PRODUCT_TYPES:
        integer = False
        code = PRODUCT_TYPES['/' if '/' in operators else '*']
    elif integer:
        code = INTEGER_TYPES[operator]
    elif not mixed:
        code = RATIONAL_TYPES[operator]
    else:
        # 맨 앞 음수는 부호를 줄인 식에도 남으므로 그 부호만으로 유형을 바꾸지 않는다.
        signed = terms[0].startswith('+') or any(term.startswith(('+', '-')) for term in terms[1:])
        code = RATIONAL_TYPES['signed' if signed else 'unsigned']
    return {'status': 'integer_arithmetic' if integer else 'rational_arithmetic',
            'normalized_text': normalized, 'choices': [], 'arithmetic_type_code': code,
            'message': '확인한 계산식의 풀이와 답을 검증할 수 있어요.'}


def analyze_number_problem(text):
    if not re.search(r'□|\\square|(?:일\s*때)|잘못하여', text):
        return None
    try:
        value = _notation(text, expression=True)
    except ValueError:
        return None
    return read_number_problem(value) if value and not re.search(r'\d\s+\d', value) else None


def _number_target(problem):
    blank = problem.type_code == BLANK_TYPE
    return {'status': 'blank_equation' if blank else 'corrected_calculation', 'normalized_text': None,
            'number_type_code': problem.type_code, 'choices': [], '_problem': problem,
            'message': ('빈칸을 문자 하나로 놓고 풀이를 적어 보세요.' if blank else
                        '잘못 계산한 식에서 처음 수를 구하고 바른 계산을 해 보세요.')}


def _single(text):
    if clarification := _division_clarification(text):
        return clarification
    if inequality := read_linear_inequality(text):
        return {'status': INEQUALITY_STATUS, 'normalized_text': None, 'choices': [], '_problem': inequality,
                'message': '문자를 한쪽에 모아 해의 범위를 부등식으로 적어 주세요.'}
    if problem := analyze_number_problem(text):
        return _number_target(problem)
    normalized = _normalize(text)
    if normalized is None:
        normalized = normalize_expression(text)
        if normalized is not None and expression_type(normalized):
            return {'status': 'linear_expression', 'normalized_text': normalized, 'choices': [],
                    'message': '확인한 일차식의 계산을 지원 범위에서 검증할 수 있어요.'}
        return _arithmetic_target(text) or _open()
    return {'status': 'single_equation', 'normalized_text': normalized, 'choices': [],
            'message': '확인한 단일 일차방정식을 지원 범위에서 검증할 수 있어요.'}


def _equality_property_part(text):
    answer_box = re.search(r'\s+([A-Za-z])\s*=\s*(?:\\square|□)\s*\$?\s*$', text)
    if answer_box and text[:answer_box.start()].count('=') == 1:
        equation = text[:answer_box.start()].rstrip()
        if set(re.findall(r'[A-Za-z]', _notation(equation) or '')) == {answer_box[1]}:
            return equation
    return text


@dataclass(frozen=True)
class PreparedTarget:
    analysis: dict
    problem: (
        ExpressionRecovery | LinearTransform | LinearInequality | NumberProblem | NumberTheoryProblem
        | QuadraticProblem | RecurringDecimalProblem | GeometryProblem | ProbabilityProblem | RadicalPractice
        | ParabolaPractice | StatisticsProblem | OrderProblem | Substitution | NumberComparison | ConsecutiveSum
        | GraphProblem | CoordinateProblem | LinearSystem | ExtendedLineProblem | ReciprocalPointProblem
        | FrequencyTableTotal | FrequencyTablePercentage | AlgebraPractice | QuadraticMethod
        | NumberPropertyProblem | CommonMultiplesProblem | RecurringNotationProblem | CoreM1Problem
        | CoreM2Problem | QuadraticRootCheck
        | SignedSquareRootPractice | Core207TextProblem | DrawingProblem | QuadraticKindProblem
        | DegreeProblem | LikeTermsProblem | PolynomialExpansion | RepresentativeValueProblem | VisualStatisticsProblem
        | CoprimePractice | GcdLcmProduct | CandidateSubstitution | RecurringDigitProblem
        | GroupedFactorization | QuadraticDoubleRoot | LinearContext | SpreadComparison
        | RectangleProblem | RealOrder | AbsoluteExtremaSum | ExperimentalProbability | ConceptDecisionProblem | ProportionContext | None
    )
    verification_target: str | None = None
    clarification: str | None = None

    @property
    def learning_type_code(self):
        return self.problem.type_code if self.problem is not None else self.analysis.get('arithmetic_type_code')


def prepare_target(text, *, confirmed_conditions=''):
    """공개 응답과 서버에서 재사용할 풀이 조건을 한 번에 얻는다."""
    analysis = _analyze_target(text, confirmed_conditions=confirmed_conditions)
    # Legacy arithmetic/substitution parsers also expose internal numbered
    # tasks as choices. Keep their task boundaries, but never ask the student
    # to split one exercise just to fit a single-expression verifier.
    if (analysis['status'] == 'selection_required' and len(analysis.get('choices', [])) >= 2
            and not _numbered_questions(text.strip().translate(_SUBQUESTION_NUMBERS))):
        items = [{'id': f'item-{index + 1}', 'label': choice['label'],
                  'question_text': choice['display_text']}
                 for index, choice in enumerate(analysis['choices'])]
        analysis = {**_open('한 문제 안의 물음을 같은 튜터에서 함께 풀어요.'), 'question_items': items}
    problem = analysis.pop('_problem', None)
    clarification = analysis.pop('_clarification', None)
    verification_target = None
    if analysis['status'] == STRUCTURED_REASONING_STATUS:
        # 일반 입력의 그림은 본문으로 읽는다. 검수 원본이나 확인된 사진 메모는 세션에서 결합한다.
        if problem.type_code in GEOMETRY_TYPES or isinstance(problem, VisualStatisticsProblem):
            text = text.partition(VISUAL_CONDITIONS_HEADING)[0]
        verification_target = text.strip()
    elif isinstance(problem, FrequencyTableTotal):
        verification_target = problem.target
    elif isinstance(problem, FrequencyTablePercentage):
        verification_target = problem.recommendation_text
    return PreparedTarget(analysis, problem, verification_target, clarification)


def prepare_session_target(session):
    """같은 확인 원문에서 검증 대상과 학습 유형을 얻는다."""
    if session.get('subject', 'mathematics') != 'mathematics':
        return PreparedTarget(_open(''), None)
    target = session['target_text'].strip()
    original = session.get('source_text', target)
    if session.get('input_kind') != 'photo':
        # 추천 문항의 그림과 조건은 원본과 대조한 같은 문항에서 서버가 함께 저장한다.
        if (session.get('learning_context') and session.get('geometry_image')
                and session.get('target_confirmed', True) and target == original.strip()
                and VISUAL_CONDITIONS_HEADING in target
                and (figure := read_geometry(target) or read_statistics_visual(target))):
            return PreparedTarget(_instruction_analysis(STRUCTURED_REASONING_STATUS, figure.instruction), figure, target)
        return prepare_target(target)
    body = target.partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    notes = (session.get('visual_context') or {}).get('confirmed_conditions') or ''
    same_confirmed_body = (session.get('target_confirmed', True)
                           and body == original.partition(VISUAL_CONDITIONS_HEADING)[0].strip())
    confirmed_notes = notes if same_confirmed_body else ''
    prepared = prepare_target(body, confirmed_conditions=confirmed_notes)
    if prepared.analysis.get('question_items'):
        return prepared
    if same_confirmed_body:
        construction, construction_question = prepare_triangle_construction_photo(body, confirmed_notes)
        if construction is not None:
            return prepare_target(construction.source_text)
        if construction_question:
            return PreparedTarget(_open(construction_question), None, clarification=construction_question)
        radical_position, position_question = prepare_radical_position_photo(body, confirmed_notes)
        if radical_position is not None:
            return prepare_target(radical_position.source_text)
        if position_question:
            return PreparedTarget(_open(position_question), None, clarification=position_question)
        proportion, proportion_question = prepare_proportion_context_photo(body, confirmed_notes)
        if proportion is not None:
            return prepare_target(proportion)
        if proportion_question:
            return PreparedTarget(_open(proportion_question), None, clarification=proportion_question)
        data_target, data_question = prepare_data_investigation_photo(body, confirmed_notes)
        if data_target is not None:
            return prepare_target(data_target)
        if data_question:
            return PreparedTarget(_open(data_question), None, clarification=data_question)
        statistics_drawing, drawing_question = prepare_statistics_drawing_photo(body, confirmed_notes)
        if statistics_drawing is not None:
            return prepare_target(statistics_drawing.source_text)
        if drawing_question:
            return PreparedTarget(_open(drawing_question), None, clarification=drawing_question)
    chart_question = None
    if not isinstance(prepared.problem, DrawingProblem):
        chart, chart_question = prepare_statistics_visual(body, confirmed_notes)
        if chart is not None:
            verification_target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{confirmed_notes}'
            return PreparedTarget(_instruction_analysis(STRUCTURED_REASONING_STATUS, chart.instruction),
                                  chart, verification_target)
    statistics, statistics_question = prepare_statistics_photo(body, confirmed_notes)
    if statistics is not None:
        return PreparedTarget(_instruction_analysis(STRUCTURED_REASONING_STATUS, statistics.instruction),
                              statistics, statistics.source_text)
    if statistics_question or isinstance(prepared.problem, (
        StatisticsProblem, RepresentativeValueProblem, SpreadComparison, VisualStatisticsProblem,
    )):
        question = statistics_question or chart_question or '원본 사진의 자료를 확인해 주세요.'
        return PreparedTarget(_open(question), None, clarification=question)
    if not same_confirmed_body and prepared.analysis['status'] == STRUCTURED_REASONING_STATUS:
        question = '원본 사진에서 문제의 조건을 확인한 뒤 그 문제를 다시 열어 주세요.'
        return PreparedTarget(_open(question), None, clarification=question)
    if isinstance(prepared.problem, RelativeFrequencyProblem) and prepared.problem.given_count is not None:
        return prepared
    if isinstance(prepared.problem, FrequencyTablePercentage):
        # 사진 OCR의 표는 학생이 원본과 대조한 확인란을 통해서만 검증한다.
        prepared = PreparedTarget(_open(), None)
    geometry_target = prepared.learning_type_code in GEOMETRY_TYPES
    if prepared.analysis['status'] != 'open_problem' and not geometry_target:
        return prepared
    if not same_confirmed_body:
        return prepared

    for reader in (prepare_reciprocal_photo, prepare_relative_frequency_photo, prepare_visual_problem):
        visual, question = reader(body, notes)
        if visual is not None or question:
            break
    if isinstance(visual, (LinearSystem, ReciprocalPointProblem)):
        return PreparedTarget(_instruction_analysis(GRAPH_STATUS, visual.instruction), visual, visual.source_text)
    if isinstance(visual, FrequencyTableTotal):
        return PreparedTarget(_frequency_analysis(), visual, visual.target)
    if isinstance(visual, FrequencyTablePercentage):
        return PreparedTarget(_frequency_analysis(visual), visual, visual.recommendation_text)
    if question:
        return replace(prepared, clarification=chart_question or question)
    geometry, question = prepare_geometry(body, notes)
    if geometry is not None:
        # 검증기는 학생이 확인한 메모만 다시 읽는다. OCR 후보나 요청 본문의 추가 메모는 사용하지 않는다.
        verification_target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}' if notes else body
        return PreparedTarget(_instruction_analysis(STRUCTURED_REASONING_STATUS, geometry.instruction),
                              geometry, verification_target)
    if geometry_target or question or chart_question:
        question = chart_question or question or '원본에서 문제를 푸는 데 필요한 도형의 조건을 확인해 주세요.'
        return PreparedTarget(_open(question), None, clarification=question)
    return prepared


def _instruction_analysis(status, instruction):
    return {'status': status, 'normalized_text': None, 'choices': [],
            'work_instruction': instruction, 'message': instruction}


def _frequency_analysis(problem=None):
    if problem:
        return _instruction_analysis(FREQUENCY_PERCENTAGE_STATUS, problem.instruction)
    return _instruction_analysis('single_equation', '도수와 상대도수의 관계를 식으로 적고, 전체 도수를 구해 보세요.')


def analyze_target(text):
    return prepare_target(text).analysis


def read_structured_reasoning(text):
    return _read_text_reasoning(text) or read_statistics_visual(text) or read_geometry(text)


def _read_text_reasoning(text):
    return (read_function_extension(text) or read_system_extension(text) or read_inequality_extension(text) or read_proportion_extension(text) or read_coordinate_extension(text) or read_unit2(text) or read_triangle_construction(text) or read_radical_position(text) or read_statistical_inquiry(text)
            or read_data_investigation(text) or read_proportion_context(text)
            or read_curve_drawing(text) or read_graph_drawing(text) or read_statistics_drawing(text)
            or read_absolute_extrema(text) or read_concept_decision(text) or read_basic_text(text)
            or read_core_207_text(text) or read_quadratic_kind(text)
            or read_core_m1(text) or read_core_m2(text) or read_polynomial_classification(text)
            or read_polynomial_expansion(text) or read_grouped_factorization(text)
            or read_candidate_substitution(text) or read_quadratic_double_root(text) or read_linear_context(text)
            or read_recurring_decimal(text) or read_recurring_digit(text) or read_recurring_notation(text)
            or read_number_relation(text) or read_number_property(text)
            or read_quadratic_method(text) or read_probability(text) or read_quadratic_function_practice(text)
            or read_radical_practice(text) or read_statistics(text) or read_algebra_practice(text) or read_quadratic(text))


def _analyze_target(text, *, confirmed_conditions='', group_items=True):
    """소문항 선택은 풀이 대상 확정이며 원문 전체의 정오·인식 정확도 판정이 아니다."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_SOURCE:
        return _open('풀 문제를 24000자 이내로 확인해 주세요.')
    original = text.strip().translate(_SUBQUESTION_NUMBERS)
    if choices := _numbered_questions(original, include_internal=not group_items):
        return choices
    from .question_items import question_items
    if group_items and (items := question_items(original)):
        return {**_open('한 문제 안의 물음을 같은 튜터에서 함께 풀어요.'), 'question_items': items}
    if structured := _read_text_reasoning(original):
        analysis = _instruction_analysis(STRUCTURED_REASONING_STATUS, structured.instruction)
        if isinstance(structured, DrawingProblem):
            analysis['drawing'] = structured.drawing
        if isinstance(structured, (QuadraticMethod, QuadraticRootCheck)):
            analysis['supports_final_answer'] = True
        return dict(analysis, _problem=structured)
    if clarification := recurring_decimal_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if clarification := recurring_digit_clarification(original) or candidate_substitution_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if clarification := linear_context_clarification(original) or spread_comparison_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if clarification := probability_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if clarification := square_completion_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if clarification := representative_value_clarification(original):
        return dict(_open(clarification), _clarification=clarification)
    if number_theory := read_number_theory(original):
        return dict(_instruction_analysis(NUMBER_THEORY_STATUS, number_theory.instruction), _problem=number_theory)
    if choices := number_theory_choices(original) or quadratic_choices(original) or algebra_choices(original):
        return _selection(choices)
    if clarification := coordinate_scale_clarification(original, confirmed_conditions):
        return dict(_open(clarification), _clarification=clarification)
    if graph := read_graph_problem(original):
        return dict(_instruction_analysis(GRAPH_STATUS, graph.instruction), _problem=graph)
    if frequency := read_frequency_total(original):
        return dict(_frequency_analysis(), _problem=frequency)
    if relative := read_relative_frequency(original):
        return dict(_frequency_analysis(relative), _problem=relative)
    if percentage := read_frequency_percentage(original):
        return dict(_frequency_analysis(percentage), _problem=percentage)
    body = original.partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    if chart := read_statistics_visual(body):
        return dict(_instruction_analysis(STRUCTURED_REASONING_STATUS, chart.instruction), _problem=chart)
    _, question = prepare_statistics_visual(body)
    if question:
        return dict(_open(question), _clarification=question)
    geometry, question = prepare_geometry(body)
    if geometry is not None:
        return dict(_instruction_analysis(STRUCTURED_REASONING_STATUS, geometry.instruction), _problem=geometry)
    if question:
        return dict(_open(question), _clarification=question)
    function = read_linear_function(original)
    transform = function if isinstance(function, LinearTransform) else read_linear_transform(original)
    if transform:
        return {'status': TRANSFORM_STATUS, 'normalized_text': None, 'choices': [],
                'transform_type_code': transform.type_code, '_problem': transform,
                'message': TRANSFORM_INSTRUCTIONS.get(transform.type_code) or
                           ('미지수가 하나인 식의 해를 먼저 구하고, 그 해를 다른 식에 대입해 보세요.'
                            if transform.first_equation else
                            '주어진 함숫값과 함수식을 등호로 연결한 뒤, 입력값을 구해 보세요.'
                            if transform.type_code == LINEAR_FUNCTION_TYPE else
                            '주어진 해를 원래 식에 넣은 등식을 먼저 적고 미지수를 구해 보세요.'
                            if transform.type_code == PARAMETER_TYPE else
                            '비례식의 내항과 외항의 곱을 등식으로 적고 미지수를 구해 보세요.')}
    if recovery := read_expression_recovery(original):
        blank = recovery.type_code == BLANK_EXPRESSION
        return {'status': RECOVERY_STATUS, 'normalized_text': None,
                'recovery_type_code': recovery.type_code, 'choices': [],
                '_problem': recovery,
                'message': ('빈칸은 □로 적을 수 있어요. 마지막 줄에 빈칸에 들어갈 식을 정리해 주세요.' if blank else
                            '잘못한 연산을 되돌려 빠진 식을 적고, 다음 줄에 바르게 계산한 식을 적어 주세요.')}
    if comparison := read_order_problem(original):
        return {'status': 'rational_order', 'normalized_text': comparison.target_text,
                'order_type_code': comparison.type_code, 'choices': [], '_problem': comparison,
                **({'work_instruction': comparison.instruction} if comparison.type_code in NUMBER_ORDER_HELP else {}),
                'message': '확인한 유리수의 크기와 순서 또는 범위를 검증할 수 있어요.'}
    if choices := order_choices(original):
        return _selection(
            [_subquestion(number, part, problem.target_text if problem else '부등호를 써넣어라. ' + part)
             for number, part, problem in choices],
            '여러 소문항이 있어요. 이번에 비교할 번호를 골라 주세요.',
        )
    substitution = function if isinstance(function, Substitution) else read_substitution(original)
    if substitution:
        return {'status': 'substitution', 'normalized_text': substitution.target_text,
                'substitution_type_code': substitution.type_code, 'choices': [], '_problem': substitution,
                'message': '주어진 값을 식에 넣는 과정과 계산 결과를 확인할 수 있어요.'}
    if choices := substitution_choices(original):
        return _selection(
            [_subquestion(number, target, parsed.target_text if parsed else target)
             for number, _, target, parsed in choices],
            '여러 소문항이 있어요. 주어진 값을 확인하고 이번에 풀 번호를 골라 주세요.',
        )
    if word_problem := analyze_word_problem(original):
        return {'status': 'word_problem', 'normalized_text': None, 'choices': [],
                'word_type_code': word_problem.type_code, '_problem': word_problem,
                'message': '확인한 문장제예요. 첫 풀이 줄에 문장의 관계를 식으로 세워 보세요.'}
    if problem := analyze_number_problem(original):
        return _number_target(problem)
    if len(original) <= MAX_CHOICE_TEXT:
        if displayed := _DISPLAYED_EQUATION.fullmatch(original):
            parsed = _single(displayed[1])
            if parsed['status'] == 'single_equation' or parsed.get('_clarification'):
                return parsed
        if question := _VALUE_QUESTION.fullmatch(original):
            if arithmetic := _arithmetic_target(question[1]):
                return arithmetic
    if arithmetic := _arithmetic_target(original):
        return arithmetic
    markers = list(_MARKER.finditer(original))
    if len(markers) > MAX_CHOICES:
        return _open('소문항이 많아요. 이번에 풀 소문항 하나를 직접 선택해 주세요.')
    if len(markers) >= 2:
        part_ends = [marker.start() for marker in markers[1:]] + [len(original)]
        parts = [(marker[1], original[marker.end():end]) for marker, end in zip(markers, part_ends)]
        numbers = [int(number) for number, _ in parts]
        prefix = original[:markers[0].start()]
        from_one = numbers == list(range(1, len(parts) + 1))
        if from_one and graph_choice(prefix, '') is not None:
            choices = []
            for number, part in parts:
                part = part.strip()
                target = graph_choice(prefix, part)
                if not read_graph_problem(target):
                    break
                choices.append(_subquestion(number, part, target))
            else:
                return _selection(choices)
        if from_one and (stem := linear_function_choice_stem(prefix)):
            choices = []
            for number, part in parts:
                part = part.strip()
                task = part if re.search(r'[가-힣]', part) else part + '의 값을 구하여라.'
                target = stem + task
                if not read_linear_function(target):
                    break
                choices.append(_subquestion(number, part, target))
            else:
                return _selection(choices, '여러 함숫값 문제가 있어요. 이번에 풀 번호를 골라 주세요.')
        property_header = EQUALITY_PROPERTY_HEADER.fullmatch(prefix) is not None
        equation_header = property_header or _HEADER.fullmatch(prefix) is not None
        inequality_header = INEQUALITY_HEADER.fullmatch(prefix) is not None
        expression_header = _EXPRESSION_HEADER.fullmatch(prefix) is not None
        right_to_choose_blank = is_blank_prompt(prefix)
        clear_header = equation_header or inequality_header or expression_header or right_to_choose_blank
        separate = not prefix.strip() or clear_header
        sequential = numbers == list(range(numbers[0], numbers[0] + len(numbers)))
        if separate and sequential and not _JOINT_OR_CHOICE.search(original):
            choices = []
            for number, part in parts:
                part = part.strip(' \t\r\n;；')
                parsed = _single(_equality_property_part(part) if property_header else part)
                normalized = parsed['normalized_text']
                # 명확한 풀이 지시가 있으면 표기 미지원도 먼저 소문항을 고르게 한다.
                # 이때 모호한 4/3x 등에 괄호를 넣어 정답 검증 대상으로 바꾸지 않는다.
                if (not part or len(part) > MAX_CHOICE_TEXT
                        or (normalized is None and not parsed.get('number_type_code')
                            and not (inequality_header and parsed['status'] == INEQUALITY_STATUS)
                            and not (equation_header and part.count('=') + part.count('＝') == 1))):
                    break
                choices.append(_subquestion(number, part, normalized or part))
            else:
                return _selection(choices)
    # 명확한 풀이 지시 뒤의 단일 식만 분리한다. 일반 서술의 조건은 지우지 않는다.
    if misread := _OCR_EQUATION_HEADER.match(original):
        body = original[misread.end():].strip()
        if body.count('=') != 1 or _JOINT_OR_CHOICE.search(body):
            return _open()
        parsed = _single(body)
        return parsed if parsed['status'] == 'single_equation' else _open()
    property_header = EQUALITY_PROPERTY_HEADER.match(original)
    header = property_header or _HEADER.match(original) or _EXPRESSION_HEADER.match(original) or INEQUALITY_HEADER.match(original)
    if header is not None and not _JOINT_OR_CHOICE.search(original):
        body = original[header.end():].strip()
        if arithmetic := _arithmetic_target(body):
            return arithmetic
        marker = _MARKER.match(body)
        if marker is not None:
            body = body[marker.end():].strip()
        if property_header:
            parsed = _single(_equality_property_part(body))
            return parsed if parsed['status'] == 'single_equation' else _open()
        return _single(body)
    if len(markers) == 1 and markers[0].start() == 0:
        after = original[markers[0].end():].lstrip()
        # 번호 뒤 수식 구분자가 있을 때만 소문항 번호로 간주한다.
        if after.startswith(('$', r'\(', r'\[')):
            return _single(after)
    return _single(_EXPRESSION_SUFFIX.sub('', original))


def catalog_subquestion_target(text, number):
    """Extract a pre-reviewed bank excerpt, without exposing an exercise picker to students."""
    analysis = _analyze_target(text, group_items=False)
    return next((item['target_text'] for item in analysis['choices']
                 if item['id'] == f'subquestion-{number}'), None)
