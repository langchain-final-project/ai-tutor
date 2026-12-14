"""Publish-ready bank and generated items for a ten-question level test.

The regular tutor and its remediation provider retain their own policies.
Only this adapter exposes an approved answer, full solution and concepts
together to the level-test planner.
"""

from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3

from app.db.student_store import bank_connection, query_all
from app.tutor import diagnostic, learning_catalog as catalog
from app.tutor.diagnostic_answers import IncompleteAnswer, answer_notation, is_final_number, copied_numeric_notation
from app.tutor.linear_inequality import LinearInequality, read_inequality_step
from app.tutor.linear_system import LinearSystem
from app.tutor.problem_target import prepare_target
from app.tutor.step_verifier import expression_value, normalize_math_text


_BANK_REVIEW = Path(__file__).with_name("level_test_bank_review.json")
_COUNT = re.compile(r"\s*(?:개|가지)$")
_COUNT_QUESTION = re.compile(r"개수|몇\s*(?:개|가지)")
_LABEL = re.compile(r"^([A-Za-z]|□)\s*=\s*(.+)$")
_RIGHT_LABEL = re.compile(r"^(.+?)\s*=\s*([A-Za-z]|□)$")
_NUMBER_SEPARATOR = re.compile(r"[\s,;]+")
_MATH_LINE = re.compile(r"^[0-9A-Za-z+\-*/=<>^.,:()\[\]{}\s\\]+$")
_ENDINGS = re.compile(r"\s*(?:입니다|이에요|예요|이다)\.?$")
_ANSWER_PREFIX = re.compile(r"^(?:∴\s*|(?:정답|답)\s*(?:은|는|[:=])\s*)")
_LABEL_PAIR = re.compile(r"^([xy])\s*=\s*(.+?)\s*[,;]\s*([xy])\s*=\s*(.+)$")
_RELATION = re.compile(r"<=|>=|<|>|≤|≥|\\(?:leq?|geq?)(?![A-Za-z])")
_SIMPLE_PAIR = re.compile(r"^(?:[A-Z]\s*)?\(\s*(.+?)\s*,\s*(.+?)\s*\)$")
_SAFE_OUTPUT = re.compile(r"<\s*/?\s*[A-Za-z]+(?:\s[^>]*|)\s*>")
_TRAILING_BREAK = re.compile(r"\\\\(?=\s*(?:\$|\\[\])]|$))")
_EXPECTED_FAILURES = (ArithmeticError, KeyError, TypeError, ValueError)
_LOG = logging.getLogger(__name__)
ANSWER_VERSION = 'level-test-exact-v3-notation'


def _normalize_answer(value):
    value = answer_notation(value)
    value = _ANSWER_PREFIX.sub("", _ENDINGS.sub("", value)).strip()
    value = value.lstrip("∴ ")
    value = _TRAILING_BREAK.sub("", value)
    return normalize_math_text(value).strip().rstrip("。").strip()


def _number(value):
    pair = expression_value(value, "")
    if pair[0]:
        raise ValueError("Not a number")
    return pair[1]


def _final_number(value):
    if re.fullmatch(r"[+\-]?\d+\s*\^\s*(?:[+\-]?\d+|\{[+\-]?\d+\})", value.strip()):
        raise IncompleteAnswer('Evaluate the power before submitting the answer')
    number = _number(value)
    if not is_final_number(value):
        raise IncompleteAnswer('Finish the calculation before submitting the answer')
    return number


def _labelled_number(value, label, number=_number):
    match = _LABEL.fullmatch(value)
    reverse = _RIGHT_LABEL.fullmatch(value) if not match else None
    if match:
        return match[1].lower(), number(match[2])
    if reverse:
        return reverse[2].lower(), number(reverse[1])
    return label, number(value)


def _point(value, number=_number):
    if assignment := _LABEL_PAIR.fullmatch(value):
        if assignment[1] == assignment[3]:
            raise ValueError("Coordinates must label x and y once")
        components = {assignment[1]: number(assignment[2]), assignment[3]: number(assignment[4])}
        return components["x"], components["y"]
    if parentheses := _SIMPLE_PAIR.fullmatch(value):
        return number(parentheses[1]), number(parentheses[2])
    pair = value.split(",")
    if len(pair) == 2:
        return tuple(map(number, pair))
    raise ValueError("Could not read a coordinate pair")


def _values(value, number=_number):
    if value in {"없음", "없다", "∅", "{}"}:
        return []
    value = re.sub(r"\s*(?:와|과|또는|그리고)\s*", ",", value.strip("{}[]"))
    parts = value.split(",") if "," in value else _NUMBER_SEPARATOR.split(value.strip())
    return [number(part) for part in parts]


def _grader(item, *, number=_number):
    """Derive a safe mathematical comparison from the vetted canonical answer."""
    official = _normalize_answer(item["expected_answer"])
    if not official:
        raise ValueError("Missing approved answer")
    if _RELATION.search(official):
        variables = set(re.findall(r"(?<!\\)[A-Za-z]", official))
        if len(variables) == 1:
            variable = next(iter(variables))
        else:
            prepared = prepare_target(item["target_text"])
            if not isinstance(prepared.problem, LinearInequality):
                raise ValueError("No verified inequality reader")
            variable = prepared.problem.variable
        return lambda value: read_inequality_step(value, variable).solution
    if _LABEL_PAIR.fullmatch(official) or _SIMPLE_PAIR.fullmatch(official):
        return lambda value: _point(value, number)
    if "," in official:
        ordered = bool(re.search(r"차례|순서|나열|좌표", item["question_text"]))
        return (lambda value: tuple(_values(value, number))) if ordered else (lambda value: Counter(_values(value, number)))
    if _COUNT.search(official) or _COUNT_QUESTION.search(item["question_text"]):
        return lambda value: number(_COUNT.sub("", value))
    if labelled := _LABEL.fullmatch(official):
        label = labelled[1].lower()
        try:
            _number(labelled[2])
        except _EXPECTED_FAILURES:
            variables = set(re.findall(r"[A-Za-z]", labelled[2]))
            if len(variables) != 1:
                raise
            variable = next(iter(variables))
            return lambda value: _expression(value, variable, label)
        return lambda value: _labelled_number(value, label, number)
    variables = set(re.findall(r"[A-Za-z]", official))
    if len(variables) == 1:
        variable = next(iter(variables))
        return lambda value: _expression(value, variable)
    return number


def _expression(value, variable, label=None):
    if assignment := _LABEL.fullmatch(value):
        if assignment[1].lower() != label:
            raise ValueError("Unexpected expression label")
        value = assignment[2]
    return expression_value(value, variable)


def judge(item, answer):
    """Keep blanks, exact differences and undecidable responses distinct."""
    if isinstance(answer, str) and not answer.strip():
        return "unanswered"
    try:
        compare = _grader(item)
        expected = compare(_normalize_answer(item["expected_answer"]))
        normalized = _normalize_answer(answer)
        def submitted_number(value):
            # Keep division distinct from fraction notation, including inside a pair.
            if re.search(r"÷|\\div\b", answer):
                raise IncompleteAnswer("Evaluate the division before submitting the answer")
            return _final_number(value)

        actual = _grader(item, number=submitted_number)(normalized)
        if is_final_number(normalized):
            # Only inspect a standalone mathematical source. Normalizing an entire
            # word problem (for example a list before a LaTeX fraction) as an
            # answer would incorrectly hide otherwise valid reviewed questions.
            raw_source = re.sub(r'^(?:다음을\s*)?계산(?:하시오|하여라|하세요)[.:]?\s*', '', item['target_text'].strip())
            if _MATH_LINE.fullmatch(raw_source):
                try:
                    source = _normalize_answer(raw_source)
                except _EXPECTED_FAILURES:
                    source = ''
                if copied_numeric_notation(normalized, source, _normalize_answer(item['expected_answer'])):
                    return "incorrect"
    except IncompleteAnswer:
        return "incorrect"
    except _EXPECTED_FAILURES + (AttributeError,):
        return "pending"
    except Exception:
        _LOG.exception("Level-test grader failed for %s", item.get("id"))
        return "pending"
    return "correct" if actual == expected else "incorrect"


def item_key(item):
    """Deduplicate normalized math shared with the existing tutor catalog."""
    return diagnostic.fingerprint(item)


@lru_cache(maxsize=1)
def _reviewed_rows():
    return json.loads(_BANK_REVIEW.read_text(encoding="utf-8"))


def _review_hash(row):
    reviewed = (row["question_text"], row["answer"], row["answer_text"])
    return hashlib.sha256(json.dumps(reviewed, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@lru_cache(maxsize=1)
def _curated_entries():
    grouped = defaultdict(list)
    paths = (catalog.CURATED_DATA, *catalog.TEXT_CURATED_DATA)
    for _, _, entry in catalog._optional_manifests(paths):
        if (isinstance(entry, dict) and "question_id" in entry
                and not entry.get("subquestion") and not entry.get("source_choice")):
            grouped[entry["question_id"]].append(entry)
    return grouped


def _reviewed_target(row):
    entries = _curated_entries().get(row["id"], ())
    for entry in entries:
        try:
            single = {row["id"]: row}
            if catalog._matched_bank_row(single, entry):
                if target := catalog._curated_target(row, entry):
                    return target
        except _EXPECTED_FAILURES:
            continue
    return row["question_text"]


def _bank_concepts(row):
    root = Path(os.getenv("DIDGO_CONCEPT_BANK_DIR", str(catalog.DEFAULT_CONCEPTS))).resolve()
    _, by_id, mapping, overrides = catalog._concept_index(root)
    unit = row["grade"], row["semester"], row["unit_code"]
    override = overrides.get(row["id"])
    if override is not None:
        ids = override.get("concept_ids", ())
    else:
        ids = mapping.get((*unit, row["source_topic_code"]), {}).get("concept_ids", ())
    return [
        {key: by_id[ident][1][key] for key in ("concept_id", "title", "definition", "rules") if key in by_id[ident][1]}
        for ident in ids
    ]


def _bank_material(row, review):
    # Additional reviewed pilot rows pin the question, answer and
    # explanation together, so an edit cannot silently bypass this gate.
    if row["review_status"] != "verified" and review.get(row["id"]) != _review_hash(row):
        return None
    if _SAFE_OUTPUT.search(row["question_text"]) or _SAFE_OUTPUT.search(row["answer_text"]):
        return None
    question, answer, explanation = (row[key].strip() for key in ("question_text", "answer", "answer_text"))
    if not all((question, answer, explanation)) or re.sub(r"[\s$]", "", explanation) == re.sub(r"[\s$]", "", answer):
        return None
    concepts = _bank_concepts(row)
    if not concepts:
        return None
    item = {
        "id": row["id"],
        "version": _review_hash(row),
        "source": "bank",
        "source_question_text": question,
        "unit": [row["grade"], row["semester"], row["unit_code"]],
        "type_code": row["source_topic_code"],
        "type_name": row["source_topic_name"],
        "target_text": _reviewed_target(row),
        "question_text": question,
        "expected_answer": answer,
        "solution_steps": [explanation],
        "concepts": concepts,
        "difficulty": {"basis": "bank_source_level", "level": row["source_difficulty"]},
    }
    from .diagnostic_generation import attach
    return attach(item) if judge(item, answer) == "correct" else None


def bank_candidates(bank_database):
    """Only issue standalone DB questions with pinned, reviewed full explanations."""
    review = _reviewed_rows()
    marks = ",".join("?" for _ in review)
    with bank_connection(bank_database) as connection:
        rows = query_all(connection, f"""
            SELECT id, grade, semester, unit_code, source_topic_code, source_topic_name,
                   source_difficulty, question_text, answer, answer_text, review_status,
                   figure_text, subquestion_number, question_type
            FROM questions AS question
            WHERE (review_status='verified' OR id IN ({marks}))
              AND question_type='단답형' AND subquestion_number IS NULL
              AND COALESCE(TRIM(figure_text), '')=''
              AND answer IS NOT NULL AND TRIM(answer)<>'' AND TRIM(answer_text)<>''
              AND NOT EXISTS (SELECT 1 FROM benchmark_items WHERE question_id=question.id)
            ORDER BY id
        """, tuple(review))
    result = []
    for row in rows:
        try:
            if item := _bank_material(row, review):
                result.append(item)
        except _EXPECTED_FAILURES:
            _LOG.warning("Level-test bank item did not pass validation: %s", row["id"])
    return tuple(result)


def practice_bank_items(bank_database):
    try:
        return bank_candidates(bank_database)
    except (OSError, sqlite3.Error):
        _LOG.warning("Level-test practice bank unavailable", exc_info=True)
        return ()


def practice_bank_item(bank, origin, level, used, concept_ids):
    seen_ids = {item['id'] for item in used}
    seen_keys = {item_key(item) for item in used}
    for candidate in bank:
        if (candidate['type_code'] != origin['type_code'] or candidate['unit'] != origin['unit']
                or candidate['id'] in seen_ids or item_key(candidate) in seen_keys):
            continue
        mapped = [card['concept_id'] for card in candidate['concepts']]
        if concept_ids & set(mapped):
            return {**candidate, 'concept_ids': mapped, 'level_test_bank': True,
                'diagnostic_difficulty': {'requested_level': level, 'effective_level': None,
                                          'basis': 'approved_level_test_bank'}}
    return None


def eligible_difficulty(item, anchor, intent):
    """An uncalibrated bank grade can guide matching, not prove an increase."""
    if intent == "explore":
        return True
    if anchor is None or item["type_code"] != anchor["type_code"]:
        return False
    requested, actual = anchor.get("difficulty", {}), item.get("difficulty", {})
    boundary, level = requested.get("level"), actual.get("level")
    if boundary is None or level is None or requested.get("basis") != actual.get("basis"):
        return False
    if intent == "review":
        return boundary == level
    return intent == "challenge" and actual.get("basis") == "verified_bank_level" and level > boundary


def _display_step(step):
    if _MATH_LINE.fullmatch(step) and re.search(r"[=^<>]", step):
        return f"${step}$"
    return step


def _generated_material(candidate, anchor, intent):
    metadata = candidate.get("adaptive", {})
    difficulty = candidate.get("diagnostic_difficulty", {})
    level = difficulty.get("effective_level")
    if difficulty.get("basis") != "validated_template_profile" or level is None:
        return None
    if (intent == "challenge" and level <= 1) or (intent == "review" and level != 1):
        return None
    prepared = prepare_target(candidate["target_text"])
    answer = metadata.get("expected_answer")
    if isinstance(prepared.problem, LinearSystem):
        answer = ", ".join(f"{variable}={value}" for variable, value in zip("xy", prepared.problem.answers))
    if not isinstance(answer, str) or not answer.strip():
        return None
    steps = metadata.get("example_solution", ())
    if (not isinstance(steps, (list, tuple)) or not steps
            or any(not isinstance(step, str) or not step.strip() or step.startswith("@drawing") for step in steps)):
        return None
    if len(steps) == 1 and _normalize_answer(steps[0]) == _normalize_answer(answer):
        return None
    concepts = catalog.concept_cards(candidate["type_code"])
    if not concepts or candidate["type_code"] != anchor["type_code"] or tuple(candidate["unit"]) != tuple(anchor["unit"]):
        return None
    item = {
        "id": candidate["id"],
        "version": item_key(candidate),
        "source": "generated",
        "unit": list(candidate["unit"]),
        "type_code": candidate["type_code"],
        "type_name": candidate["type_name"],
        "target_text": candidate["target_text"],
        "question_text": candidate["question_text"],
        "expected_answer": answer,
        "solution_steps": [_display_step(step) for step in steps],
        "concepts": concepts,
        "difficulty": {"basis": "validated_template_profile", "level": level, "relative_to": anchor["id"]},
        "diagnostic_difficulty": difficulty,
    }
    # Snapshot the generated item's actual verified conditions, rather than
    # sending all generated exam items back to a generic level-one seed.
    from .diagnostic_generation import inherit_generated
    if binding := inherit_generated(candidate, anchor):
        item['generation_binding'] = binding
    return item if judge(item, answer) == "correct" else None


def generate_candidate(anchor, intent, used, seed, bank_database):
    """Try the teammate's generator; let the caller pick an approved DB fallback."""
    try:
        if diagnostic.module_for(anchor["type_code"]) is None:
            return None
        candidate = diagnostic.supply(
            anchor, 2 if intent == "challenge" else 1, used, seed, bank_database, allow_bank_fallback=False,
        )
        if candidate is None or candidate.get("id") in {item["id"] for item in used}:
            return None
        if item_key(candidate) in {item_key(item) for item in used}:
            return None
        return _generated_material(candidate, anchor, intent)
    except _EXPECTED_FAILURES + (OSError, AttributeError):
        _LOG.warning("No usable level-test generation for %s (%s)", anchor.get("type_code"), intent, exc_info=True)
        return None
