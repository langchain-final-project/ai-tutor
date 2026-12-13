"""Detect missing question stems without solving or rewriting the transcription."""

import re


CHOICE = re.compile(r"[①②③④⑤]|\\textcircled\s*\{[1-5]\}")


def missing_question_stem(body: str) -> bool:
    """A question number followed only by choices is not a complete problem.

    Standalone formulas, short questions and erroneous answer choices remain valid
    transcription targets. This deliberately does not guess semantic correctness.
    """
    match = CHOICE.search(body)
    if match is None:
        return False
    prefix = body[:match.start()].strip()
    prefix = re.sub(r"^\s*\d{1,3}[.)]?(?=\s|$)", "", prefix).strip()
    prefix = re.sub(r"[\(（]?\s*정답\s*\d+\s*개\s*[\)）]?", "", prefix)
    prefix = re.sub(r"\[(?:UNREADABLE|판독\s*불가)\]", "", prefix, flags=re.I)
    prefix = prefix.strip(" \n\r\t.:：?$\\()[]{}")
    return not prefix or bool(re.fullmatch(r'(?:문제|본문|문제\s*본문)(?:\s*[:：]?\s*\d{1,3})?', prefix))


def transcription_warnings(body):
    """Structural review flags only; never repair a number or solve an option."""
    from .checks import text_issues
    warnings = []
    labels = [str("①②③④⑤".index(m[0]) + 1) if m[0] in "①②③④⑤" else m[1] for m in re.finditer(
        r"[①②③④⑤]|\\textcircled\s*\{([1-5])\}", body)]
    if len(labels) != len(set(labels)):
        warnings.append({"code": "duplicate_choice_labels", "message": "선택지 번호가 중복됐어요. 원본의 번호와 수식을 확인해 주세요."})
    if any("괄호" in issue for issue in text_issues(body)):
        warnings.append({"code": "math_syntax", "message": "수식의 괄호·분수·근호 범위를 원본과 비교해 주세요."})
    if re.search(r"\[UNREADABLE\]|\[판독\s*불가\]", body, re.I):
        warnings.append({"code": "body_unreadable", "message": "본문의 판독하지 못한 정보를 확인해 주세요."})
    return warnings
