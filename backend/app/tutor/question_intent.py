"""Curriculum cues from the question stem, separately from answer choices.

Only strong textual/math cues constrain a unit. A generic diagram or a variable
alone does not determine a grade. Unknown questions retain the wider search.
"""

import re

from .unit_type_matcher import canonical, stem
from .visual_context import VISUAL_CONDITIONS_HEADING


def question_parts(text):
    body, _, confirmed = text.partition(VISUAL_CONDITIONS_HEADING)
    # A labelled statement list is answer material, just like circled choices.
    # Keep it in the original text for comparison, not in the task's stem.
    main = re.split(r"(?m)^\s*(?:\[보기\]|<보기>|【보기】|보기\s*:)\s*", stem(body), maxsplit=1)[0]
    return main, confirmed


def has_trig_functions(text):
    """Read function tokens before whitespace removal joins sin and its argument."""
    return bool(re.search(
        r"(?<![A-Za-z])\\?(?:sin|cos|tan)"
        r"(?=\s|[({\\]|[xyzA-Zα-ωΑ-Ω](?![A-Za-z])|$)", text,
    ))


def intent_scope(text):
    main, confirmed = question_parts(text)
    body = canonical(main).lower()
    visual = canonical(confirmed).lower()

    # Explicit tasks outrank incidental symbols, e.g. a quadratic equation
    # whose coefficients contain square roots is still an equation problem.
    for pattern, scope in (
        (r"이차함수", (3, 1, "04")),
        (r"이차방정식", (3, 1, "03")),
        (r"연립(?:일차)?방정식", (2, 1, "04")),
        (r"일차부등식", (2, 1, "03")),
        (r"일차함수", (2, 1, "05")),
        (r"삼각비|(?<![a-z])(?:sin|cos|tan)(?![a-z])", (3, 2, "05")),
        (r"분산|표준편차|산포도|상관관계|산점도|중앙값|최빈값", (3, 2, "07")),
        (r"히스토그램|도수분포|줄기와잎", (1, 2, "08")),
        (r"순환소수|순환마디", (2, 1, "01")),
        (r"인수분해|곱셈공식", (3, 1, "02")),
    ):
        if re.search(pattern, body):
            return scope

    if has_trig_functions(main):
        return (3, 2, "05")

    # These ask to identify a relation; geometry in a choice is irrelevant to
    # the unit. This is distinct from constructing an application equation.
    if re.search(r"정비례|반비례", body):
        return (1, 1, "04")
    if "x" in body and "y" in body and re.search(r"관계|비례", body):
        from .proportion_type_focus import _table_kind
        if _table_kind(main + "\n" + confirmed) in {"direct", "inverse"}:
            return (1, 1, "04")

    graph_context = bool(re.search(r"그래프|기울기|절편|[xy]축|포물선", body + visual))
    squared_x = bool(re.search(r"x\^\{?2", body + visual))
    if squared_x and re.search(r"방정식|(?:의|인|두|한)근|해를|풀어", body):
        return (3, 1, "03")
    if graph_context:
        if squared_x and re.search(r"y=|f\(x\)=|포물선", body + visual):
            return (3, 1, "04")
        if re.search(r"y=(?:\\frac\{[^{}]+\}\{x\}|[^가-힣=;]+/x)", body + visual):
            return (1, 1, "04")
        # Coordinates alone belong to the coordinates unit. Straight-line
        # equations, gradients and intersections provide the additional cue.
        if re.search(r"직선|기울기|절편|y=[^가-힣=;]*x", body + visual):
            return (2, 1, "05")
    return None


def relation_choice_kind(text):
    main, _ = question_parts(text)
    body = canonical(main)
    if not re.search(r"[①②③④⑤]|\\textcircled", text) or "그래프" in body:
        return None
    if "정비례" in body and "반비례" not in body:
        return "direct"
    if "반비례" in body and "정비례" not in body:
        return "inverse"
    return None


def compatible_relation_type(kind, code, name):
    value = canonical(name).lower()
    if kind == "direct":
        return code != "7104038" and not re.search(r"반비례|y=a/x", value)
    if kind == "inverse":
        return code != "7104024" and not re.search(r"정비례|y=ax", value)
    return True


def requested_target(text):
    main, _ = question_parts(text)
    body = canonical(main)
    if re.search(r"구하고|다음물음|각각구", body):
        return None
    matches = list(re.finditer(
        r"(중앙값|최빈값|기울기|넓이|부피|둘레|좌표)(?:의)?(?:값|크기)?(?:를|을|는|은)?(?=구|얼마|[?？])",
        body,
    ))
    return matches[-1][1] if matches else None


def target_priority(text, name):
    target = requested_target(text)
    if target == "좌표":
        return int(bool(re.search(r"좌표|교점|그래프.*점|점.*그래프", name)))
    return int(bool(target and target in name))
