# 단답 진단 전용 수치 답안 판별, 튜터 풀이 과정의 연산식 허용 유지
# 괄호·부호와 두 수의 분수 표기는 허용하고 나머지 연산은 계산 요구
import ast
import re
from unicodedata import normalize


_FULLWIDTH = str.maketrans({code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)})
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_VULGAR = re.compile(r"[¼½¾⅐-⅞]")


def answer_notation(value):
    # 공통 수식 분석기의 연산자 처리 전 토큰 경계 보존
    # 전체 NFKC 변환 시 2³이 23, 1½이 11/2로 바뀌는 오류 방지
    value = normalize('NFC', value.strip()).translate(_FULLWIDTH)
    value = re.sub(r"[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + m[0].translate(_SUPERSCRIPTS), value)
    if re.search(r"[\d.]\s*[¼½¾⅐-⅞]|[¼½¾⅐-⅞]\s*[\d.¼½¾⅐-⅞]", value):
        raise ValueError("Ambiguous mixed fraction")
    value = _VULGAR.sub(lambda m: "(" + normalize("NFKC", m[0]) + ")", value)
    value = value.replace("–", "-").replace("⁄", "/")
    return re.sub(r"^\\therefore(?![A-Za-z])\s*", "", value)


class IncompleteAnswer(ValueError):
    # 산술식은 읽을 수 있지만 최종 수치 답안은 아닌 경우
    pass


def is_final_number(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        return False
    try:
        node = ast.parse(text.strip(), mode='eval').body
    except (SyntaxError, ValueError, RecursionError):
        return False

    def signed_number(value):
        if isinstance(value, ast.UnaryOp) and isinstance(value.op, (ast.UAdd, ast.USub)):
            value = value.operand
        return isinstance(value, ast.Constant) and type(value.value) in (int, float)

    if signed_number(node):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        node = node.operand
    return (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
            and signed_number(node.left) and signed_number(node.right))


def copied_numeric_notation(answer, source, official):
    # 미계산 나눗셈의 단순 복사와 실제 계산 결과인 분수 구분
    # 1/4 + 1/4의 답 2/4는 허용하고 2/4를 약분하라는 문제의 원문 복사는 제외
    if not is_final_number(answer):
        return False
    def shape(text):
        try:
            return ast.dump(ast.parse(text.strip().replace('÷', '/'), mode='eval').body)
        except (SyntaxError, ValueError, RecursionError, AttributeError):
            return None
    try:
        source_node = ast.parse(source.strip().replace('÷', '/'), mode='eval').body
    except (SyntaxError, ValueError, RecursionError, AttributeError):
        return False
    if isinstance(source_node, ast.UnaryOp):
        source_node = source_node.operand
    if not isinstance(source_node, ast.BinOp) or not isinstance(source_node.op, ast.Div):
        return False  # 이미 소수로 쓴 수는 별도 계산 불필요
    candidate = shape(answer)
    return candidate != shape(official) and candidate == shape(source)
