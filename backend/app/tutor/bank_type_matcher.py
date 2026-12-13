"""전체 문제은행 검색 → 기존 유형 비교 알고리즘으로 후보 재정렬. CPU 전용."""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from threading import RLock

from app.db.student_store import bank_connection, is_postgres

from .algebra_practice import read_algebra_practice
from .basic_text_extensions import read_basic_text
from .concept_decisions import read_concept_decision
from .coordinate_problem import COORDINATE_TYPES, COORDINATE_UNIT
from .core_207_text import read_core_207_text
from .core_m1 import read_core_m1
from .core_m2 import read_core_m2
from .geometry_problem import read_geometry
from .graph_curves import read_curve_drawing
from .graph_drawing import read_graph_drawing
from .linear_function import FORMULA_SLOPE_TYPE, PARALLEL_TYPES, read_graph_problem
from .linear_inequality import INEQUALITY_UNIT, read_linear_inequality
from .linear_system import LinearSystem
from .linear_transform import NEW_TRANSFORM_TYPES, read_linear_transform
from .number_properties import read_number_property
from .polynomial_classification import read_polynomial_classification
from .probability import read_probability
from .proportion_type_focus import APPLICATION_TYPES, PROPORTION_UNIT, read_proportion_focus
from .quadratic import QUADRATIC_FACTOR_TYPE, read_quadratic
from .quadratic_function_practice import read_quadratic_function_practice
from .quadratic_kind import read_quadratic_kind
from .quadratic_methods import read_quadratic_method
from .radical_position import read_radical_position
from .radical_practice import read_radical_practice
from .rational_order import NUMERIC_ORDER_TYPES, read_order_problem
from .rational_type_focus import (
    arithmetic_profile,
    rational_focus,
    suspect_rational_label,
)
from .recurring_decimal import read_recurring_decimal, read_recurring_notation
from .statistics_drawing import read_statistics_drawing
from .statistics_practice import read_statistics
from .triangle_construction import read_triangle_construction
from .question_intent import (
    compatible_relation_type, intent_scope, question_parts, relation_choice_kind, requested_target, target_priority,
)
from .classification_math import normalize_search
from .classification_semantics import (
    analyze_question, topic_evidence, reference_label_issues, REFERENCE_CONCEPTS,
    unestablished_type_conditions,
)
from app.ocr.body_quality import missing_question_stem
from .unit_type_matcher import (
    MIN_SIMILARITY,
    SEARCH_SCOPE,
    VERSION,
    UnitTypeMatcher,
    canonical,
    equation_focus,
    stem,
    template,
)


def query_text(text):
    text = re.sub(r"</?(?:table|tbody|thead|tr|td|th|p|br|div|span)\b[^>]*>", " ", text, flags=re.I)
    return normalize_search(text).lower()


def _legacy_requested_scope(text):
    if scope := intent_scope(text):
        return scope
    body = canonical(stem(text))
    if (re.search(r'사분면|(?:[xy]축|원점)에대하여(?:서로)?대칭', body)
            and '점' in body and not re.search(r'함수|그래프|직선|포물선', body)):
        return COORDINATE_UNIT
    for pattern, key in (
        (r"이차방정식", (3, 1, "03")), (r"연립(?:일차)?방정식", (2, 1, "04")),
        (r"일차부등식", INEQUALITY_UNIT),
        (r"제곱근|실수의|\\sqrt|√|루트", (3, 1, "01")), (r"이차함수", (3, 1, "04")),
        (r"일차함수", (2, 1, "05")), (r"소인수분해|최대공약수|최소공배수", (1, 1, "01")),
        (r"피타고라스", (2, 2, "08")), (r"삼각비", (3, 2, "05")),
        (r"확률", (2, 2, "09")), (r"일차방정식|일차식|항등식", (1, 1, "03")),
    ):
        if re.search(pattern, body):
            return key
    if read_proportion_focus(text):
        return PROPORTION_UNIT
    # 요구 문장이 같더라도 선택지의 수 자체에 제곱근이 있으면
    # 중1 유리수 비교 규칙으로 범위를 좁히지 않는다.
    if re.search(r"대소관계|대소비교", body) and re.search(r"\\sqrt|√", text):
        return (3, 1, "01")
    # 숫자 계산과 문자식 계산을 같은 연산 기호만으로 묶지 않는다.
    without_commands = re.sub(r"\\[A-Za-z]+", "", stem(text))
    variables = re.search(r"[a-z]", without_commands)
    nonlinear = re.search(r"[a-z]\s*\^\s*\{?\s*(?:[2-9]|\d{2,})|[a-z]{2,}", without_commands)
    rational_context = re.search(r"절댓값|수직선|역수", body) or (not variables and re.search(r"정수|유리수|양수|음수", body))
    if rational_context and not re.search(r"방정식|함수|다항식|일차식|좌표평면", body):
        return (1, 1, "02")
    if variables and not nonlinear and not re.search(r"함수|좌표|그래프|다항식|단항식|부등식|제곱", body):
        if re.search(r"방정식|등식|대입|식의값", body) or (re.search(r"계산|값을구|값은", body) and re.search(r"[a-z]\s*(?:=|[+\-])|\d\s*[a-z]", without_commands)):
            return (1, 1, "03")
    return None


def requested_scope(text):
    profile = analyze_question(text)
    if profile.scopes:
        return profile.scopes[0] if len(profile.scopes) == 1 else None
    return _legacy_requested_scope(text)


def question_focus(text):
    if drawing := (read_triangle_construction(text) or read_radical_position(text) or read_curve_drawing(text)
                   or read_graph_drawing(text) or read_statistics_drawing(text)):
        return drawing.type_code, '문제에서 그래프나 표에 나타낼 대상을 확인했어요.'
    if extension := read_basic_text(text):
        return extension.type_code, '문제에서 주어진 수나 길이 조건과 풀이 목표를 확인했어요.'
    if decision := read_concept_decision(text):
        return decision.type_code, '판단에 필요한 식과 조건을 확인했어요.'
    if core := (read_core_207_text(text) or read_quadratic_kind(text) or read_core_m1(text) or read_core_m2(text)
                or read_polynomial_classification(text)):
        return core.type_code, '문제에서 요구하는 표현이나 판단을 확인했어요.'
    if probability := read_probability(text):
        return probability.type_code, '확인한 시행과 조건에서 경우의 수·확률 유형을 찾았어요.'
    if parabola := read_quadratic_function_practice(text):
        return parabola.type_code, '이차함수의 식과 구해야 할 값을 확인했어요.'
    if radical := read_radical_practice(text):
        return radical.type_code, '근호가 붙은 식과 풀이 목표로 유형을 찾았어요.'
    if statistics := read_statistics(text):
        return statistics.type_code, '자료와 구해야 할 통계량을 확인했어요.'
    if geometry := read_geometry(text):
        return geometry.type_code, '확인한 도형 조건과 풀이 목표로 유형을 찾았어요.'
    if recurring := read_recurring_decimal(text):
        return recurring.type_code, '확인한 순환마디와 분수 변환 요구로 유형을 찾았어요.'
    if notation := read_recurring_notation(text):
        return notation.type_code, '순환하는 소수를 순환마디로 표시하는 유형이에요.'
    if properties := read_number_property(text):
        return properties.type_code, '주어진 자연수와 약수·소인수 조건으로 유형을 찾았어요.'
    if method := read_quadratic_method(text):
        return method.type_code, '이차방정식의 형태와 요구한 풀이 방법을 확인했어요.'
    if algebra := read_algebra_practice(text):
        return algebra.type_code, '식의 연산과 문제에서 요구하는 정리 형태를 확인했어요.'
    if (quadratic := read_quadratic(text)) and (quadratic.type_code == QUADRATIC_FACTOR_TYPE or quadratic.factoring_required):
        return quadratic.type_code, '확인한 이차식과 인수분해 요구로 유형을 찾았어요.'
    if (graph := read_graph_problem(text)) and (isinstance(graph, LinearSystem) or graph.type_code in (
            PARALLEL_TYPES | {FORMULA_SLOPE_TYPE} | COORDINATE_TYPES.keys())):
        return graph.type_code, '확인한 수식·좌표와 문제에서 요구한 결과가 이 유형과 일치합니다.'
    if (transform := read_linear_transform(text)) and transform.type_code in NEW_TRANSFORM_TYPES:
        return transform.type_code, '주어진 조건을 등식으로 옮겨 미지수를 구하는 유형이에요.'
    if (order := read_order_problem(text)) and order.type_code in NUMERIC_ORDER_TYPES:
        return order.type_code, '수의 범위와 문제에서 요구하는 답으로 유형을 찾았어요.'
    if proportion := read_proportion_focus(text):
        return proportion.type_code, proportion.reason
    explicit = requested_scope(text)
    if explicit in {None, INEQUALITY_UNIT} and (problem := read_linear_inequality(text)):
        return problem.type_code, "확인한 일차부등식에서 계수와 괄호 표기를 비교했어요."
    if explicit == (1, 1, "02"):
        return rational_focus(text)
    if explicit is not None and explicit != (1, 1, "03"):
        return None, None
    if explicit == (1, 1, "03"):
        return equation_focus(text)
    without_commands = re.sub(r"\\[A-Za-z]+", "", text)
    if re.search(r"[a-zA-Z]\s*\^\s*\{?\s*(?:[2-9]|\d{2,})|[a-z]{2,}|다항식|단항식", without_commands):
        # 기존 일차식 규칙을 이차식·단항식의 곱셈에 강제로 적용하지 않는다.
        return None, None
    if re.search(r"[a-zA-Z]", without_commands):
        return equation_focus(text)
    code, reason = rational_focus(text)
    return (code, reason) if code else equation_focus(text)


class BankTypeMatcher:
    def __init__(self, rows):
        if not rows:
            raise ValueError("검색할 문제은행 문항이 없습니다.")
        self.rows = []
        self.invalid_metadata_count = 0
        for row in rows:
            expected = f"{row['grade'] + 6}{row['semester']}{row['unit_code']}"
            if not row["source_topic_code"].startswith(expected):
                self.invalid_metadata_count += 1
                continue
            self.rows.append(row)
        if not self.rows:
            raise ValueError("학년·학기·단원과 유형 코드가 일치하는 문항이 없습니다.")
        self.catalog = {row["source_topic_code"]: row["source_topic_name"] for row in self.rows}
        self.scopes, self.unit_counts = {}, Counter()
        self.exact, self.by_code = defaultdict(list), defaultdict(list)
        self.concept_references = {key: [] for key in REFERENCE_CONCEPTS}
        for index, row in enumerate(self.rows):
            scope = {key: row[key] for key in ("grade", "semester", "unit_code", "unit_name")}
            self.scopes[row["source_topic_code"]] = scope
            self.unit_counts[self.scope_key(scope)] += 1
            self.exact[canonical(row["question_text"])].append(index)
            self.by_code[row["source_topic_code"]].append(index)
            reference_text = normalize_search(row["question_text"])
            for concept, pattern in REFERENCE_CONCEPTS.items():
                if pattern.search(reference_text):
                    self.concept_references[concept].append(index)
        self.data_version = hashlib.sha256(json.dumps(self.rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        self.lock = RLock()
        self.search = sqlite3.connect(":memory:", check_same_thread=False)
        try:
            self.search.execute("CREATE VIRTUAL TABLE docs USING fts5(body, topic, shape, scope UNINDEXED, tokenize='trigram')")
            self.search.executemany("INSERT INTO docs(rowid,body,topic,shape,scope) VALUES(?,?,?,?,?)", (
                (index + 1, query_text(row["question_text"] + "\n" + (row.get("figure_text") or "")),
                 query_text(row["source_topic_name"]), template(normalize_search(row["question_text"])).lower(),
                 f"{row['grade']}:{row['semester']}:{row['unit_code']}")
                for index, row in enumerate(self.rows)
            ))
            self.search.execute("CREATE VIRTUAL TABLE vocabulary USING fts5vocab(docs,'row')")
            self.search.commit()
        except Exception:
            self.search.close()
            raise

    @staticmethod
    def scope_key(scope):
        return scope["grade"], scope["semester"], scope["unit_code"]

    @classmethod
    def load(cls, path):
        with bank_connection(path) as connection:
            # 정답·해설 열은 검색 입력이나 결과에 포함하지 않는다.
            if is_postgres(path):
                has_units = connection.execute("SELECT to_regclass('public.units')").fetchone()[0]
            else:
                has_units = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='units'").fetchone()
            unit_column = ",u.unit_name" if has_units else ""
            unit_join = " JOIN units u USING(grade,semester,unit_code)" if has_units else ""
            rows = [dict(row) for row in connection.execute(
                "SELECT q.id,q.question_text,q.figure_text,q.source_topic_code,t.source_topic_name,"
                "q.grade,q.semester,q.unit_code" + unit_column +
                " FROM questions q JOIN topics t USING(source_topic_code)" + unit_join + " ORDER BY q.id"
            )]
            for row in rows:
                if not has_units:
                    row["unit_name"] = {"02": "정수와 유리수", "03": "문자와 식"}.get(row["unit_code"], "단원 " + row["unit_code"])
        return cls(rows)

    def _retrieve(self, text, focus, requested=None):
        primary, confirmed = question_parts(text)
        # Retrieve by the task first. A rare noun inside an answer choice must
        # not evict all questions about the actual mathematical relation.
        search_text = primary + "\n" + confirmed
        substance = re.sub(r"다음|중|옳지않은|옳은|것은|것을|모두|고르면|바른|계산하여라|[\W_]", "", primary)
        if len(substance) < 3:
            # With a generic stem, choices contain the actual comparison.
            search_text = text
        value = query_text(search_text)
        shaped = template(normalize_search(search_text)).lower()
        terms = sorted({value[index:index+3] for index in range(len(value)-2)} |
                       {shaped[index:index+3] for index in range(len(shaped)-2)})
        terms = [term for term in terms if re.search(r"[가-힣A-Za-z0-9]", term)][:800]
        if not terms:
            return []
        with self.lock:
            frequencies = dict(self.search.execute(
                "SELECT term,doc FROM vocabulary WHERE term IN (" + ",".join("?" for _ in terms) + ")", terms
            ))
            terms = sorted((term for term in terms if term in frequencies), key=lambda term: (frequencies[term], term))[:48]
            if not terms:
                return []
            expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
            scopes = (requested,) if requested and isinstance(requested[0], int) else (requested or ())
            scope_values = [":".join(map(str, scope)) for scope in scopes]
            scope_sql = " AND scope IN (" + ",".join("?" for _ in scope_values) + ")" if scope_values else ""
            indices = [row[0] - 1 for row in self.search.execute(
                "SELECT rowid FROM docs WHERE docs MATCH ?" + scope_sql +
                " ORDER BY bm25(docs,1.0,0.7,0.4),rowid LIMIT 180", (expression, *scope_values)
            )]
        # 명시적인 요구가 있으면 해당 유형의 실제 참고 문항도 함께 비교한다.
        if focus in self.by_code:
            indices.extend(self.by_code[focus][:20])
        profile = analyze_question(text)
        preferred = []
        for code, name in self.catalog.items():
            if scopes and self.scope_key(self.scopes[code]) not in scopes:
                continue
            allowed, priority, _ = topic_evidence(profile, name, self.scope_key(self.scopes[code]))
            if allowed and priority > 0:
                preferred.append((priority, code))
        for _, code in sorted(preferred, key=lambda item: (-item[0], item[1]))[:8]:
            indices.extend(self.by_code[code][:12])
        for concept in profile.concepts.intersection(REFERENCE_CONCEPTS):
            supporting = [index for index in self.concept_references[concept]
                          if not scopes or self.scope_key(self.rows[index]) in scopes]
            indices.extend(supporting[:24])
        return list(dict.fromkeys(indices))

    def predict(self, text, *, has_visuals=False, excluded_templates=frozenset(), minimum_similarity=MIN_SIMILARITY):
        result = {"classifier_version": VERSION, "data_version": self.data_version, "scope": dict(SEARCH_SCOPE),
                  "bank_question_count": len(self.rows), "bank_type_count": len(self.catalog),
                  "searched_bank_question_count": len(self.rows), "searched_bank_type_count": len(self.catalog),
                  "status": "needs_review", "method": "retrieval", "selected_type": None,
                  "matched_question_id": None, "candidates": [], "reasons": [], "auto_select_allowed": False}
        if not text.strip() or re.search(r"\[UNREADABLE\]|\[판독\s*불가\]", text, re.I):
            result["reasons"] = ["문제 내용과 판독하지 못한 부분을 먼저 확인해 주세요."]
            return result
        if re.fullmatch(r"다음(?:네|4)항목으로출력하고마치세요[.!]?", canonical(text)):
            result["input_quality"] = {"status": "invalid", "reason": "ocr_instruction_echo"}
            result["reasons"] = ["OCR이 문제 본문 대신 출력 지시문을 반환해 유형을 분류하지 않았습니다."]
            return result
        if missing_question_stem(text):
            result["reasons"] = ["문제 본문이 누락되고 선택지만 남아 있어 유형을 선택하지 않았습니다."]
            return result
        if len(text) > 16000:
            result["reasons"] = ["문제 한 개의 본문과 수식을 넣어 주세요."]
            return result
        substance = re.sub(r"다음(?:을|의)?|중|옳지않은|옳은|것은|것을|모두|고르면|구하여라|구하시오|계산하여라|계산하시오|알맞은|보기|[\W_]", "", canonical(text))
        if not substance or not re.search(r"[가-힣A-Za-z0-9]", substance):
            result["reasons"] = ["계산할 식이나 문제의 조건이 필요합니다."]
            return result
        profile = analyze_question(text)
        result["question_profile"] = profile.as_dict()
        main, _ = question_parts(text)
        primary = re.sub(r"^\s*\d{1,3}(?:[.)][ \t]+|\s*\n+)", "", main)
        empty_choices = bool(re.search(r"[①②③④⑤]", text) and
                             not re.search(r"[^\s①②③④⑤.,]", re.split(r"[①②③④⑤]", text, maxsplit=1)[1]))
        missing_choice_figures = empty_choices and bool(re.search(r"도형|다각형|그림|그래프|표", primary))
        missing_expression = (bool(re.search(r"계산하|계산하여|계산해", primary)) and
                              not re.search(r"[0-9A-Za-z]|sqrt|√", primary))
        missing_equations = bool(re.search(r"다음\s*(?:연립|이차|일차)?방정식", primary) and "=" not in canonical(primary))
        if (empty_choices and not missing_choice_figures) or missing_expression or missing_equations:
            result["input_quality"] = {"status": "incomplete", "reason": "missing_choices" if empty_choices else "missing_equations" if missing_equations else "missing_expression"}
            result["reasons"] = ["선택지 또는 계산할 식이 빠져 있어 문제 내용을 먼저 확인해야 합니다."]
            return result
        result["score_interpretation"] = "문자·수식 유사도이며 유형 정답 확률이 아닙니다."
        exact = [index for index in self.exact.get(canonical(text), []) if template(self.rows[index]["question_text"]) not in excluded_templates]
        proportion = (None if profile.task in {"represent_expression", "represent_equality"}
                      else read_proportion_focus(text))
        label_conflict = bool(proportion and proportion.type_code and exact and any(
            self.rows[index]["source_topic_code"] != proportion.type_code for index in exact))
        if label_conflict:
            exact = []
        focus, reason = question_focus(text)
        requested = requested_scope(text)
        scope_candidates = profile.scopes or ((requested,) if requested else ())
        if focus in self.scopes and scope_candidates and self.scope_key(self.scopes[focus]) not in scope_candidates:
            focus, reason = None, None
        if focus in self.catalog and not topic_evidence(profile, self.catalog[focus], self.scope_key(self.scopes[focus]))[0]:
            focus, reason = None, None
        relation_kind = relation_choice_kind(text) if requested == PROPORTION_UNIT else None
        if exact and requested == COORDINATE_UNIT:
            requested = None
        if not exact and not scope_candidates and focus in self.scopes:
            # 요구를 통해 단원을 찾았다면 보조 후보도 동일 범위에서 검색한다.
            # 본문에 '유리수'가 없는 대소 비교 등에서도 다른 학년이 섞이지 않는다.
            requested = self.scope_key(self.scopes[focus])
            scope_candidates = (requested,)
        indices = exact or self._retrieve(text, focus, scope_candidates)
        if scope_candidates and not exact:
            indices = [index for index in indices if self.scope_key(self.rows[index]) in scope_candidates]
        if proportion:
            compatible = {proportion.type_code} if proportion.type_code else APPLICATION_TYPES
            indices = [index for index in indices if self.rows[index]["source_topic_code"] in compatible]
        if relation_kind:
            indices = [index for index in indices if compatible_relation_type(
                relation_kind, self.rows[index]["source_topic_code"], self.rows[index]["source_topic_name"])]
        label_issues = {index: reference_label_issues(self.rows[index]) for index in indices}
        filtered = [index for index, issues in label_issues.items() if any(issue.endswith("conflict") for issue in issues)]
        incompatible = [index for index in indices if not topic_evidence(profile, self.rows[index]["source_topic_name"], self.scope_key(self.rows[index]))[0]]
        if not exact:
            rejected = set(filtered) | set(incompatible)
            indices = [index for index in indices if index not in rejected]
        indices = [index for index in indices if template(self.rows[index]["question_text"]) not in excluded_templates]
        if not indices:
            result["reasons"] = ["문제은행에서 비교 가능한 문항을 찾지 못했습니다. 본문·수식 또는 문제은행 유형 자료를 확인해 주세요."]
            if requested:
                result["status"] = "unsupported"
            result["coverage"] = {"status": "no_compatible_reference", "topic_invented": False,
                                  "filtered_label_conflicts": len(filtered), "incompatible_references": len(incompatible)}
            return result
        document_priorities = defaultdict(int)
        for concept in profile.concepts.intersection(REFERENCE_CONCEPTS):
            support = set(self.concept_references[concept])
            supported_codes = {self.rows[index]["source_topic_code"] for index in indices if index in support}
            for code in supported_codes:
                document_priorities[code] += 2
        document_priorities = {code: min(2, value) for code, value in document_priorities.items()}
        reranker = UnitTypeMatcher([self.rows[index] for index in indices], scope=SEARCH_SCOPE,
                                  focus_selector=lambda _text: (focus, reason), extra_features=True,
                                  type_priority=lambda code: target_priority(text, self.catalog[code])
                                  + topic_evidence(profile, self.catalog[code], self.scope_key(self.scopes[code]))[1]
                                  + document_priorities.get(code, 0))
        ranked = reranker.predict(text, has_visuals=has_visuals, minimum_similarity=minimum_similarity)
        result.update(ranked, classifier_version=VERSION, data_version=self.data_version,
                      searched_bank_question_count=len(self.rows), searched_bank_type_count=len(self.catalog),
                      retrieval_candidate_count=len(indices), auto_select_allowed=True)
        if not exact:
            result["candidates"] = [candidate for candidate in result["candidates"]
                if candidate["source_topic_code"] == focus or candidate["score"] >= max(MIN_SIMILARITY, minimum_similarity)
                or (profile.scopes and candidate.get("semantic_priority", 0) >= 2)]
            if not result["candidates"]:
                result.update(status="needs_review", selected_type=None, matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = ["해당 단원에서 질문의 조건에 맞는 참고 유형을 충분한 근거로 찾지 못했습니다."]
                if len(scope_candidates) == 1:
                    recognized = next((scope for scope in self.scopes.values() if self.scope_key(scope) == scope_candidates[0]), None)
                    if recognized:
                        result["scope"] = dict(recognized)
        for candidate in result["candidates"]:
            candidate["scope"] = dict(self.scopes[candidate["source_topic_code"]])
            allowed, priority, evidence = topic_evidence(profile, candidate["source_topic_name"], self.scope_key(candidate["scope"]))
            candidate["semantic_compatible"] = allowed
            candidate["semantic_reasons"] = evidence
            if document_priorities.get(candidate["source_topic_code"], 0):
                candidate["semantic_reasons"] = evidence + ["질문의 핵심 개념을 다루는 실제 참고 문항을 함께 비교했습니다."]
            candidate["reasons"] = candidate["semantic_reasons"] + candidate["reasons"]
            required_goals = profile.concepts.intersection({
                "reciprocal", "area_optimization", "probability_target", "solution_count", "distinct_roots", "word_comparison", "simultaneous_solutions",
                "fractional_part", "quadrant", "inverse_proportion", "cuboid_surface_path",
                "capacity_system",
            })
            # Topic-wide support alone can rank a type whose nearest references
            # ask a different question. Check the references actually displayed.
            reference_texts = [normalize_search(ref["question_text"]) for ref in candidate["reference_questions"]]
            candidate["task_evidence"] = {
                "required": sorted(required_goals),
                "supported": sorted(concept for concept in required_goals if any(
                    REFERENCE_CONCEPTS[concept].search(ref) for ref in reference_texts)),
                "jointly_supported": not required_goals or any(all(
                    REFERENCE_CONCEPTS[concept].search(ref) for concept in required_goals) for ref in reference_texts),
            }
        if result["candidates"]:
            result["scope"] = dict(result["candidates"][0]["scope"])
            key = self.scope_key(result["scope"])
            result["bank_question_count"] = self.unit_counts[key]
            result["bank_type_count"] = sum(self.scope_key(scope) == key for scope in self.scopes.values())
            if not exact and result["candidates"][0]["score"] < MIN_SIMILARITY and focus != result["candidates"][0]["source_topic_code"]:
                result["auto_select_allowed"] = False
                result["reasons"] = ["참고 후보는 있지만 유사도가 낮아 유형 자동 선택을 보류했습니다."]
            if exact and len({self.scope_key(self.rows[index]) for index in exact}) > 1:
                result.update(status="candidates", selected_type=None, matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = ["같은 본문이 여러 학년·단원에 있습니다. 조건이나 그림 확인이 필요합니다."]
            elif exact and len({self.rows[index]["source_topic_code"] for index in exact}) > 1:
                result.update(status="candidates", selected_type=None, matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = ["같은 본문에 서로 다른 문제은행 유형이 등록되어 있어 유형 확인이 필요합니다."]
            elif (not exact and not focus and len(result["candidates"]) > 1
                  and result["candidates"][0].get("semantic_priority", 0) == result["candidates"][1].get("semantic_priority", 0)
                  and result["candidates"][0]["score"] - result["candidates"][1]["score"] < 0.03):
                result["auto_select_allowed"] = False
                result["reasons"] = ["서로 다른 유형의 유사도가 비슷해 자동 선택을 보류했습니다."]
        body = canonical(stem(text))
        gaps = []
        if "역수" in body and not any("역수" in name for name in self.catalog.values()):
            gaps.append("문제은행에 역수를 명시한 유형명이 없어 유형 확인이 필요합니다.")
        if result["candidates"] and not focus and result["scope"] == {"grade": 1, "semester": 1, "unit_code": "02", "unit_name": "정수와 유리수"}:
            name = result["candidates"][0]["source_topic_name"]
            multiplying = bool(arithmetic_profile(text)["ops"] & {"*", "/"} or re.search(r"곱이|곱을|나눈", body))
            if multiplying and not re.search(r"곱|나눗셈|혼합|분배|계산순서|계산기호", canonical(name)):
                gaps.append("곱셈·나눗셈 조건과 추천 유형이 맞지 않아 자동 선택을 보류했습니다.")
            elif multiplying and result["candidates"][0]["source_topic_code"] == "7102029":
                gaps.append("곱셈·나눗셈 문제를 덧셈·뺄셈 유형으로 확정할 수 없습니다. 문제은행 유형 보강이 필요합니다.")
        if gaps or (exact and filtered):
            result.update(status="candidates" if result["candidates"] else "needs_review", selected_type=None, matched_question_id=None, auto_select_allowed=False)
            result["reasons"] = gaps or ["본문은 일치하지만 문제은행의 유형명과 연산이 다를 수 있어 유형 라벨 확인이 필요합니다."]
        if label_conflict or (proportion and proportion.type_code is None):
            result.update(status="candidates" if result["candidates"] else "needs_review",
                          selected_type=None, matched_question_id=None, auto_select_allowed=False)
            result["reasons"] = ["같은 본문의 문제은행 유형과 수학적 관계가 달라 유형 라벨 확인이 필요합니다."
                                 if label_conflict else proportion.reason]
        if relation_kind:
            concept = "정비례" if relation_kind == "direct" else "반비례"
            covered = any(re.search(concept + r".*(?:뜻|의미|판별)", name) for name in self.catalog.values())
            if not covered:
                result.update(status="candidates" if result["candidates"] else "needs_review",
                              selected_type=None, matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = [concept + " 관계를 판별하는 세부 유형이 문제은행에 없어 같은 단원의 관련 후보만 표시했습니다."]
        if result["candidates"] and not exact and not focus:
            name = result["candidates"][0]["source_topic_name"]
            primary, _ = question_parts(text)
            target = requested_target(text)
            wrong_quantity = (
                target is not None and not target_priority(text, name)
                and re.search(r"기울기|넓이|부피|둘레|좌표|중앙값|최빈값", name)
            )
            unsupported_gradient = "기울기" in name and "기울기" not in canonical(primary)
            if wrong_quantity or unsupported_gradient:
                result.update(status="candidates", selected_type=None,
                              matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = ["같은 단원의 후보지만 문제에서 구하는 값과 세부 유형이 일치하는지 확인이 필요합니다."]
        result["reference_quality"] = {"suspect_labels_filtered": 0 if exact else len(filtered),
                                       "invalid_scope_metadata_excluded": self.invalid_metadata_count,
                                       "mixed_representation_references": sum("mixed_representations" in value for value in label_issues.values()),
                                       "source_labels_semantically_verified": False}
        missing_concepts = [concept for concept in sorted(profile.concepts.intersection(REFERENCE_CONCEPTS))
                            if not any(not scope_candidates or self.scope_key(self.rows[index]) in scope_candidates
                                       for index in self.concept_references[concept])]
        result["coverage"] = {"status": "related_candidates" if result["candidates"] else "no_compatible_reference",
                              "topic_invented": False, "incompatible_references": len(incompatible),
                              "missing_reference_concepts": missing_concepts,
                              "missing_topic_concepts": ["reciprocal"] if "reciprocal" in profile.concepts and not any("역수" in name for name in self.catalog.values()) else []}
        # Apply the same checks to rule-prioritized and exact candidates too.
        if result["candidates"]:
            first = result["candidates"][0]
            unsupported_goals = sorted(set(first["task_evidence"]["required"]) - set(first["task_evidence"]["supported"]))
            result["coverage"]["missing_task_reference_concepts"] = unsupported_goals
            hold = None
            unestablished = unestablished_type_conditions(profile, first["source_topic_name"])
            first["unestablished_conditions"] = unestablished
            if not first["semantic_compatible"]:
                hold = "추천 유형이 문제의 대상·질문 목적과 일치하지 않습니다."
            elif unestablished:
                hold = "세부 유형의 필수 조건(" + ", ".join(unestablished) + ")을 확인하지 못해 자동 선택을 보류했습니다."
            elif profile.missing_visuals or missing_choice_figures:
                hold = "본문만으로 필요한 그림 조건을 구분하기 어려워, 선택한 그림·표 조건 확인이 필요합니다."
            elif profile.ambiguous_math_layout:
                hold = "배열형 수식이 여러 줄의 텍스트로 읽혔어요. 수식의 행·열 관계를 확인해 주세요."
            elif missing_concepts:
                hold = "핵심 조건을 다루는 참고 문항이 해당 단원에서 확인되지 않아 관련 후보만 표시했습니다."
            elif unsupported_goals:
                hold = "가장 가까운 참고 문항이 최종 질문의 목적까지 다루는지 확인되지 않아 자동 선택을 보류했습니다."
            elif not first["task_evidence"]["jointly_supported"]:
                hold = "여러 핵심 조건을 한꺼번에 다루는 참고 문항이 확인되지 않아 자동 선택을 보류했습니다."
            elif profile.task == "count_solutions" and not profile.scopes and not exact:
                hold = "해의 개수를 묻지만 방정식의 단원·구조를 확정하기 어려워 참고 후보만 표시했습니다."
            elif "geometry" in profile.concepts and profile.target == "길이" and not exact and not focus and first.get("semantic_priority", 0) <= 2 and first["score"] < 0.20:
                hold = "도형 단원은 관련되지만 선분의 조건을 대조할 근거가 부족해 자동 선택을 보류했습니다."
            elif not exact and not focus and first["score"] < (0.12 if first.get("semantic_priority", 0) >= 2 else 0.20):
                hold = "후보는 있지만 자동 선택에 필요한 문항 유사도 근거가 부족합니다."
            if hold:
                result.update(status="candidates", selected_type=None, matched_question_id=None, auto_select_allowed=False)
                result["reasons"] = list(dict.fromkeys(gaps + [hold]))
            result["selection_evidence"] = {"kind": "exact" if exact else "rule" if focus else "structured" if first.get("semantic_priority", 0) else "lexical",
                                            "similarity": first["score"], "semantic_priority": first.get("semantic_priority", 0),
                                            "rule_reason": reason,
                                            "probability_calibrated": False}
        return result
