"""Final numerical answer shapes, used only by answer-only diagnostics.

Keep the tutor's expression parser unchanged: working lines intentionally allow
arithmetic. Parentheses and signs are notation; division of two number literals
is a fraction. Other operations still require calculation.
"""
import ast
import re
from unicodedata import normalize


_FULLWIDTH = str.maketrans({code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)})
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_VULGAR = re.compile(r"[¼½¾⅐-⅞]")


def answer_notation(value):
    """Preserve token boundaries before the shared math parser handles operators."""
    # Applying NFKC to an entire answer silently turns 2³ into 23, and 1½ into 11/2.
    value = normalize('NFC', value.strip()).translate(_FULLWIDTH)
    value = re.sub(r"[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + m[0].translate(_SUPERSCRIPTS), value)
    if re.search(r"[\d.]\s*[¼½¾⅐-⅞]|[¼½¾⅐-⅞]\s*[\d.¼½¾⅐-⅞]", value):
        raise ValueError("Ambiguous mixed fraction")
    value = _VULGAR.sub(lambda m: "(" + normalize("NFKC", m[0]) + ")", value)
    value = value.replace("–", "-").replace("⁄", "/")
    return re.sub(r"^\\therefore(?![A-Za-z])\s*", "", value)


class IncompleteAnswer(ValueError):
    """Readable arithmetic, but not a final numerical answer."""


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
    """Reject the original fraction/division while accepting other fraction answers.

    For example 2/4 remains a valid answer to 1/4+1/4, but copying the question
    2/4 is not a completed calculation when its reviewed answer is 1/2.
    """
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
        return False  # A number already written as a decimal needs no calculation.
    candidate = shape(answer)
    return candidate != shape(official) and candidate == shape(source)
