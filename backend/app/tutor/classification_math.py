"""Bounded, non-evaluating math normalization for retrieval only.

The stored OCR/labels and the exact-match key are never rewritten. Fractions,
radical boundaries, relations and geometric objects remain distinguishable.
"""

from collections import Counter
import re
import unicodedata


def _argument(text, offset):
    while offset < len(text) and text[offset].isspace():
        offset += 1
    if offset >= len(text):
        return None
    if text[offset] != "{":
        return text[offset], offset + 1
    level = 1
    for end in range(offset + 1, min(len(text), offset + 8000)):
        level += (text[end] == "{") - (text[end] == "}")
        if not level:
            return text[offset + 1:end], end + 1
    return None


def normalize_search(text, _depth=0):
    text = text[:32000].replace("²", "^2").replace("³", "^3")
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"</?(?:table|tbody|thead|tr|td|th|p|br|span|div)\b[^>]*>", " ", text, flags=re.I)
    for command, value in (("leq", "≤"), ("geq", "≥"), ("neq", "≠"),
                           ("le", "≤"), ("ge", "≥"), ("lt", "<"), ("gt", ">"),
                           ("times", "*"), ("cdot", "*"), ("div", "/"),
                           ("parallel", "∥"), ("perp", "⊥"), ("angle", "∠"),
                           ("triangle", "△"), ("circ", "°")):
        text = re.sub(r"\\" + command + r"\b", lambda _: value, text)
    text = text.translate(str.maketrans({"−": "-", "‒": "-", "×": "*", "÷": "/"}))
    text = re.sub(r"\\(?:overline|overrightarrow|overleftrightarrow|vec)\s*\{([^{}]+)\}", r"\1", text)
    text = re.sub(r"\\(?:left|right|displaystyle|textstyle)\b|\\[()\[\]]|\$", "", text)
    text = re.sub(r"\\(?:mathrm|mathbf|mathit|text)\s*\{([^{}]*)\}", r"\1", text)
    if _depth < 12:
        pattern = re.compile(r"\\(?:dfrac|tfrac|frac|sqrt)\b")
        parts, offset = [], 0
        for match in pattern.finditer(text):
            if match.start() < offset:
                continue
            first = _argument(text, match.end())
            if first is None:
                continue
            numerator, end = first
            denominator = None if match[0] == r"\sqrt" else _argument(text, end)
            if match[0] != r"\sqrt" and denominator is None:
                continue
            parts.append(text[offset:match.start()])
            if denominator:
                value, end = denominator
                parts.append("(" + normalize_search(numerator, _depth + 1) + ")/(" + normalize_search(value, _depth + 1) + ")")
            else:
                parts.append("sqrt(" + normalize_search(numerator, _depth + 1) + ")")
            offset = end
        parts.append(text[offset:])
        text = "".join(parts)
    text = re.sub(r"\^\s*\{([+-]?\d+|[a-z])\}", r"^\1", text)
    text = text.replace("√", "sqrt")
    return re.sub(r"\s+", "", text)


def structural_features(text):
    value = normalize_search(text)
    terms = Counter()
    for kind, pattern in (
        ("segment", r"\\overline\s*\{"), ("ray", r"\\overrightarrow\s*\{"),
        ("line", r"\\overleftrightarrow\s*\{"), ("vector", r"\\vec\s*\{"),
    ):
        if re.search(pattern, text):
            terms["geometry_object:" + kind] = 1
    for kind, present in (
        ("radical", "sqrt" in value), ("fraction", "/" in value),
        ("quadratic", bool(re.search(r"[a-z]\^2", value))),
        ("symbolic_exponent", bool(re.search(r"\^[a-z]", value))),
        ("inequality", bool(re.search(r"[<>≤≥]", value))),
        ("equality", "=" in value), ("parallel", "∥" in value),
        ("perpendicular", "⊥" in value),
    ):
        if present:
            terms["math_structure:" + kind] = 2
    return terms
