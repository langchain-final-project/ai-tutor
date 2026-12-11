"""Offline inconsistency detection. A clean report never certifies a model reading."""

import ast
from fractions import Fraction
import json
import math
import re


def parse_reading(value):
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("그림 판독은 JSON 객체여야 합니다.")
    if "text" in value and "visual_facts" not in value:
        return parse_reading(value["text"])
    return value


def polynomial_formula(text):
    """Canonicalize small polynomial formulas without eval/exec or symbolic code parsing.

    Return None for unsupported notation; never treat an unparsed formula as a match.
    Coefficients are exact rational numbers and variable names remain symbolic.
    """
    if not isinstance(text, str) or len(text) > 300:
        return None
    text = text.translate(str.maketrans({"²": "^2", "³": "^3", "−": "-", "×": "*", "·": "*"}))
    for wrapper in (r"\(", r"\)", r"\[", r"\]", "$", r"\left", r"\right", " "):
        text = text.replace(wrapper, "")
    for _ in range(4):
        text, count = re.subn(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", text)
        if not count:
            break
    text = re.sub(r"\s+", "", text).replace("{", "(").replace("}", ")")
    if text.count("=") != 1:
        return None
    lhs, rhs = text.split("=")
    if not re.fullmatch(r"[A-Za-z]", lhs) or not re.fullmatch(r"[A-Za-z0-9.+*/^()\-]+", rhs):
        return None
    rhs = re.sub(r"(?<=[0-9)])(?=[A-Za-z(])", "*", rhs)
    rhs = re.sub(r"(?<=[A-Za-z])(?=\()", "*", rhs).replace("^", "**")

    def checked(poly):
        poly = {k: v for k, v in poly.items() if v}
        if len(poly) > 64 or any(sum(n for _, n in k) > 8 or abs(v) > 10**12 for k, v in poly.items()):
            raise ValueError("polynomial limit")
        return poly

    def add(a, b, sign=1):
        out = dict(a)
        for k, v in b.items():
            out[k] = out.get(k, Fraction(0)) + sign*v
        return checked(out)

    def multiply(a, b):
        out = {}
        for ka, va in a.items():
            for kb, vb in b.items():
                powers = dict(ka)
                for name, exponent in kb:
                    powers[name] = powers.get(name, 0) + exponent
                key = tuple(sorted(powers.items()))
                out[key] = out.get(key, Fraction(0)) + va*vb
        return checked(out)

    def visit(node, depth=0):
        if depth > 20:
            raise ValueError("expression depth")
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if not math.isfinite(node.value) or abs(node.value) > 10**9:
                raise ValueError("number limit")
            return checked({(): Fraction(str(node.value))})
        if isinstance(node, ast.Name) and re.fullmatch(r"[A-Za-z]", node.id):
            return {((node.id, 1),): Fraction(1)}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand, depth+1)
            return value if isinstance(node.op, ast.UAdd) else {k: -v for k, v in value.items()}
        if isinstance(node, ast.BinOp):
            a, b = visit(node.left, depth+1), visit(node.right, depth+1)
            if isinstance(node.op, ast.Add):
                return add(a, b)
            if isinstance(node.op, ast.Sub):
                return add(a, b, -1)
            if isinstance(node.op, ast.Mult):
                return multiply(a, b)
            if isinstance(node.op, ast.Div) and set(b) == {()} and b[()]:
                return checked({k: v/b[()] for k, v in a.items()})
            if isinstance(node.op, ast.Pow) and set(b).issubset({()}):
                exponent = b.get((), Fraction(0))
                if exponent.denominator != 1 or not 0 <= exponent <= 8:
                    raise ValueError("power limit")
                result = {(): Fraction(1)}
                for _ in range(int(exponent)):
                    result = multiply(result, a)
                return result
        raise ValueError("unsupported expression")
    try:
        return lhs, visit(ast.parse(rhs, mode="eval").body)
    except (SyntaxError, ValueError, TypeError, OverflowError, ZeroDivisionError, RecursionError):
        return None


RELATIONS = {"parallel", "perpendicular", "equal_lengths", "midpoint", "trisection",
             "angle_bisector", "circle_tangent", "incircle", "circumcircle", "rectangle", "square",
             "point_on_circle", "point_on_segment", "intersection", "collinear"}


def body_conditions_from_text(text):
    """Conservative explicit formula/number extraction, before answer choices.

    Unsupported notation is left for review; this does not replace text OCR.
    """
    text = re.split(r"①|보기|\[사진에서 확인한 조건\]", text or "", maxsplit=1)[0]
    values = []
    spans = re.findall(r"\\\((.*?)\\\)|\\\[(.*?)\\\]|\$([^$]+)\$", text, re.DOTALL)
    candidates = [next(v for v in match if v) for match in spans if any(match)]
    candidates += re.findall(r"y\s*=\s*[-+A-Za-z0-9²³^*/().{}\s]+", text)
    for candidate in candidates:
        # A surrounding Korean sentence is never interpreted as an equation.
        if polynomial_formula(candidate) is not None and candidate not in values:
            values.append(candidate)
    facts = [{"kind": "graph_equation", "target": f"body-graph-{i+1}", "value": v} for i, v in enumerate(values)]
    for number in re.findall(r"학생\s*(\d{1,6})\s*명", text):
        facts.append({"kind": "population_size", "target": "학생", "value": number})
    # Only explicit equalities, not geometry inferred from the sentence or shape.
    plain = re.sub(r"\\overline\{([A-Z]{2})\}", r"\1", text)
    plain = re.sub(r"\\angle\s*", "∠", plain)
    number_pattern = r"([-+]?\d{1,12}(?:\.\d{1,8})?)"
    for target, number in re.findall(r"∠\s*([A-Z]{3})\s*=\s*" + number_pattern, plain):
        facts.append({"kind": "angle_measure", "target": target, "value": number, "unit": "degree"})
    for labels, number in re.findall(r"(?<![A-Za-z])((?:[A-Z]{2}\s*=\s*)+)" + number_pattern, plain):
        for target in re.findall(r"[A-Z]{2}", labels):
            facts.append({"kind": "segment_length", "target": target, "value": number})
    return facts


def validate_visual_reading(problem, reading=None, *, image_manifest=None):
    """Retain raw facts, report issues, and leave all visual premises unverified."""
    issues = []

    def issue(code, message, *, index=None, details=None, severity="review"):
        entry = {"code": code, "severity": severity, "message": message}
        if index is not None:
            entry["fact_index"] = index
        if details is not None:
            entry["details"] = details
        issues.append(entry)

    try:
        value = parse_reading(reading if reading is not None else problem)
    except (ValueError, TypeError, KeyError, IndexError):
        issue("invalid_reading_json", "그림 판독 JSON을 읽지 못했습니다.", severity="error")
        value = {}
    facts = value.get("visual_facts")
    if not isinstance(facts, list):
        issue("invalid_facts", "visual_facts는 목록이어야 합니다.", severity="error")
        facts = []
    if reading is not None:
        if value.get("body_facts") != [] or value.get("question_target", "missing") is not None:
            issue("crop_scope_violation", "그림 단독 판독에 본문 또는 질문 조건이 섞였습니다.", severity="error")
    if not facts and value.get('content_type') != 'text_only':
        issue("no_visual_facts", "그림 조건이 없습니다. 조건 누락 여부를 확인하세요.")
    if value.get('content_type') == 'text_only' and facts:
        issue('content_type_conflict', '글만 있는 영역이라는 판독과 그림 조건이 서로 다릅니다.', severity='error')
    if value.get("unreadable") or value.get("visual_reading_uncertainties"):
        issue("unreadable_information", "모델이 읽지 못하거나 확정하지 못한 정보가 있습니다.")
    body = problem.get("body_facts", []) if isinstance(problem, dict) else []
    if not isinstance(body, list):
        body = []
    body = [f for f in body if isinstance(f, dict)]
    known_images = {r["image_id"]: r for r in (image_manifest or {}).get("images", [])}
    formulas = [polynomial_formula(f.get("value")) for f in body if f.get("kind") == "graph_equation"]
    formulas = [f for f in formulas if f is not None]
    populations = {int(f["value"]) for f in body if f.get("kind") == "population_size"
                   and re.fullmatch(r"[0-9]{1,6}", str(f.get("value", "")))}
    required = {"asset_id", "kind", "target", "value", "unit", "status", "evidence"}
    for index, fact in enumerate(facts):
        if not isinstance(fact, dict):
            issue("invalid_fact", "조건 항목이 객체가 아닙니다.", index=index, severity="error")
            continue
        missing = sorted(required - set(fact))
        wrong = [k for k in ("asset_id", "kind", "target", "evidence") if not isinstance(fact.get(k), str)]
        wrong += [k for k in ("value", "unit") if fact.get(k) is not None and not isinstance(fact[k], str)]
        if missing or wrong or fact.get("status") not in ("candidate", "uncertain"):
            issue("invalid_fact_schema", "조건 필드와 자료형을 확인하세요.", index=index,
                  details={"missing": missing, "wrong_types": wrong}, severity="error")
            continue
        if fact.get("status") == "uncertain":
            issue("uncertain_fact", "미확정 조건을 풀이 전제로 사용하지 마세요.", index=index)
        region = fact.get("evidence_region")
        grounded = False
        if region is not None:
            box = region.get("bbox") if isinstance(region, dict) else None
            grounded = (isinstance(box, list) and len(box) == 4
                        and all(type(v) in (int, float) and math.isfinite(v) for v in box)
                        and 0 <= box[0] < box[2] <= 1000 and 0 <= box[1] < box[3] <= 1000)
            if known_images:
                grounded = grounded and region.get("image_id") in known_images
            else:
                grounded = grounded and isinstance(region.get("image_id"), str)
            if not grounded:
                issue("invalid_evidence_region", "근거 이미지 또는 위치가 유효하지 않습니다.", index=index)
        if fact.get("kind") in RELATIONS and not grounded:
            issue("relation_needs_grounding", "관계의 근거 위치가 없습니다. 표식과 연결을 원본에서 확인하세요.", index=index)
        if fact.get("kind") == "graph_equation" and formulas:
            current = polynomial_formula(fact.get("value"))
            if current is None:
                issue("formula_not_comparable", "함수식을 안전하게 비교하지 못했습니다.", index=index)
            elif not any(current == expected for expected in formulas):
                issue("formula_conflict", "그림의 함수식이 본문의 함수식과 다릅니다. 대상 곡선과 계수를 확인하세요.", index=index,
                      details={"visual_formula": fact.get("value"), "comparison": "polynomial_identity",
                               "body_formulas": [f.get("value") for f in body if f.get("kind") == "graph_equation"]})
        if fact.get("kind") == "scatter_points":
            try:
                points = json.loads(fact.get("value", ""))
                if (not isinstance(points, list) or len(points) > 2000
                        or any(not isinstance(p, list) or len(p) != 2
                               or any(type(v) not in (int, float) or not math.isfinite(v) for v in p) for p in points)):
                    raise ValueError("invalid points")
                if len(populations) == 1 and len(points) != next(iter(populations)):
                    issue("scatter_count_conflict", "좌표 개수가 본문의 조사 인원과 다릅니다.", index=index,
                          details={"expected": next(iter(populations)), "observed": len(points)})
                if len({tuple(p) for p in points}) != len(points):
                    issue("duplicate_coordinates", "중복 좌표가 있습니다. 실제 겹친 점인지 중복 판독인지 확인하세요.", index=index)
            except (ValueError, TypeError):
                issue("invalid_scatter_points", "산점도 좌표 목록을 읽지 못했습니다.", index=index, severity="error")
        if fact.get("kind") in {"angle_measure", "segment_length"}:
            target = fact.get("target")
            if isinstance(target, str):
                target = re.sub(r"^(?:∠|\\angle)\s*", "", target.strip())
            size = 3 if fact["kind"] == "angle_measure" else 2
            if isinstance(target, str) and re.fullmatch(r"[A-Z]{%d}" % size, target):
                for given in body:
                    label = given.get("target")
                    if (given.get("kind") == fact["kind"] and isinstance(label, str)
                            and target in {label, label[::-1]}):
                        a, b = str(given.get("value")), str(fact.get("value"))
                        if not all(re.fullmatch(r"[-+]?\d{1,12}(?:\.\d{1,8})?", v) for v in (a, b)):
                            continue
                        def unit(value):
                            return "degree" if value in ("°", "도", "degree", "degrees") else value
                        if given.get("unit") and fact.get("unit") and unit(given["unit"]) != unit(fact["unit"]):
                            continue
                        try:
                            if Fraction(a) != Fraction(b):
                                issue("numeric_condition_conflict", "같은 대상의 본문과 그림 수치가 다릅니다.", index=index,
                                      details={"target": target, "body": given.get("value"), "visual": fact.get("value")})
                        except (ValueError, ZeroDivisionError):
                            pass
    return {"schema_version": "visual-validation-v1", "status": "needs_review" if issues else "no_rule_conflict_detected",
            "issues": issues, "fact_count": len(facts), "api_calls": 0,
            "content_accuracy_verified": False, "requires_visual_review": True,
            "solver_ready": False, "auto_approved_fact_indices": []}
