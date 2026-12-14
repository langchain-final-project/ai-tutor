"""Question objects, goals and mathematical structure used by bank retrieval.

These are explicit, inspectable curriculum cues, not a probability model or a
solver. Unknown/compound questions retain several scopes. No filename or folder
grade is an input, and no problem-bank topic is invented.
"""

from dataclasses import dataclass
from functools import lru_cache
import re

from .classification_math import normalize_search
from .question_intent import has_trig_functions, intent_scope, question_parts, requested_target


STATISTICS = (1, 2, "08")
INEQUALITIES = (2, 1, "03")
SYSTEMS = (2, 1, "04")
POLYNOMIALS = (2, 1, "02")
FACTORIZATION = (3, 1, "02")
TRIANGLES = (2, 2, "06")
SIMILARITY = (2, 2, "07")
PYTHAGORAS = (2, 2, "08")
CIRCLES = (3, 2, "06")
TRIGONOMETRY = (3, 2, "05")
QUADRATIC_FUNCTIONS = (3, 1, "04")
PROBABILITY = (2, 2, "09")
REFERENCE_CONCEPTS = {
    "common_factor": re.compile(r"공통\s*인수|인수.{0,24}공통|공통.{0,12}인수"),
    "remainder": re.compile(r"(?:나누|나눈|나눌|나눴|몫).{0,80}나머지|나머지.{0,80}(?:나누|나눈|나눌|나눴|몫)|일의\s*자리|주기", re.S),
    "rate_application": re.compile(r"기본\s*요금|초과\s*요금|상수도|수도\s*요금"),
    "reciprocal": re.compile(r"역수"),
    "area_optimization": re.compile(r"넓이.{0,40}(?:최대|최소|최댓|최솟)|(?:최대|최소)의?\s*넓이", re.S),
    "probability_target": re.compile(r"확률\s*(?:을|은|의\s*값을)?\s*(?:구|얼마|몇|[?？])"),
    "solution_count": re.compile(r"(?:순서쌍|해|실근|근)\s*(?:\([^()]{1,60}\))?\s*(?:의)?\s*개수"),
    "distinct_roots": re.compile(r"서로\s*다른\s*두\s*(?:실)?근|두\s*(?:실)?근.{0,12}서로\s*다른"),
    "word_comparison": re.compile(r"(?:무게|길이|금액|가격).{0,120}보다\s*(?:더\s*)?(?:작|크|무겁|가볍)", re.S),
    "simultaneous_solutions": re.compile(r"(?:연립(?:일차)?방정식|방정식.{0,120}(?:모두|동시에)).{0,120}(?:해|순서쌍).{0,80}개수", re.S),
    "fractional_part": re.compile(r"(?:정수|소수)\s*부[분分]"),
    "quadrant": re.compile(r"사분면"),
    "inverse_proportion": re.compile(r"반비례|y\s*=.{0,40}/\s*(?:\(?x\)?)"),
    "cuboid_surface_path": re.compile(r"직육면체.{0,300}(?:최단|최소).{0,12}(?:거리|길이)", re.S),
    "capacity_system": re.compile(r"책꽂이|서로다른.*두께|두께.*책"),
}


def statistical_forms(text):
    return frozenset(kind for kind, pattern in (
        ("table", r"도수분포표|도수분표표|상대도수(?:의)?분포표"),
        ("histogram", r"히스토그램"), ("polygon", r"도수분포다각형"),
        ("relative_graph", r"상대도수(?:의)?분포(?:를나타낸)?그래프"),
        ("stem_leaf", r"줄기와잎"),
    ) if re.search(pattern, text))


@dataclass(frozen=True)
class ProblemProfile:
    scopes: tuple = ()
    concepts: frozenset = frozenset()
    forms: frozenset = frozenset()
    target: str | None = None
    task: str | None = None
    reasons: tuple = ()
    confirmed_visuals: bool = False
    missing_visuals: bool = False
    compound: bool = False
    primary_scope: tuple | None = None
    ambiguous_math_layout: bool = False

    def as_dict(self):
        return {"scope_candidates": [dict(grade=g, semester=s, unit_code=u) for g, s, u in self.scopes],
                "concepts": sorted(self.concepts), "representations": sorted(self.forms),
                "target": self.target, "task": self.task, "reasons": list(self.reasons),
                "confirmed_visuals": self.confirmed_visuals, "missing_visuals": self.missing_visuals,
                "compound": self.compound, "primary_scope": list(self.primary_scope) if self.primary_scope else None,
                "ambiguous_math_layout": self.ambiguous_math_layout}


@lru_cache(maxsize=512)
def analyze_question(text):
    main, confirmed = question_parts(text)
    main = re.sub(r"^\s*\d{1,3}(?:[.)][ \t]+|\s*\n+)", "", main)
    body, visual = normalize_search(main), normalize_search(confirmed)
    full = normalize_search(text)
    context = body + "\n" + visual
    forms = statistical_forms(context)
    concepts, scopes, reasons = set(), [], []
    target = requested_target(text)
    task = None

    def add(scope, reason):
        if scope not in scopes:
            scopes.append(scope)
            reasons.append(reason)

    if re.search(r"설명.*(?:옳|틀|바르)|(?:옳|틀|바르).*설명", body):
        task = "judge_statement"
    if re.search(r"(?:전체학생(?:의수|수)?|전체도수|전체인원|학생(?:수)?은모두)[^?？]{0,12}(?:몇명|얼마|구하|구하여|구해)", body):
        target = "전체도수"
    elif re.search(r"반지름(?:의)?길이(?:를|는|를각각)?(?:구|얼마|[?？])", body):
        target = "반지름"
    elif re.search(r"(?:길이|거리)(?:의)?(?:값|범위|최솟값)?(?:을|를|는|은)?(?:구|얼마|[?？])", body):
        target = "길이"
    elif re.search(r"(?:상수|계수|미지수)[a-zαβ](?:의)?값", body):
        target = "매개변수"
    elif re.search(r"(?:식의값|다음식의값|[a-zαβ]+의값)(?:을|은|를|는)?(?:구|얼마|[?？])", body):
        target = "식의값"
    elif re.search(r"각.*크기|∠[A-Za-z]+의크기", body):
        target = "각도"
    if re.search(r"(?<![A-Z])[A-Z]{2}(?:[+\-][A-Z]{2})+(?:의)?값(?:을|은|이|는)?(?:구|얼마|[?？])", body):
        target = "길이"
    if re.search(r"(?:값의|거리의|길이의)?범위를구|최대(?!공약수).*몇|최소(?!공배수).*몇", body):
        task = "find_range"
    if re.search(r"증명하|증명하여|증명하는방법|증명방법", body):
        task = "prove"
    elif re.search(r"넓이.{0,40}(?:최대|최소|최댓|최솟)|(?:최대|최소)의?넓이", body):
        task, target = "optimize", "넓이"
        concepts.add("area_optimization")
    elif re.search(r"(?:길이|거리).{0,16}(?:최소|최대|최솟|최댓)|(?:최소|최대)의?(?:길이|거리)", body):
        task, target = "optimize", "길이"
    if re.search(r"확률(?:을|은|의값을)?(?:구|얼마|몇|[?？])", body):
        task, target = "probability", "확률"
        concepts.add("probability_target")
        add(PROBABILITY, "최종 질문은 사건이 일어날 확률을 구하는 것입니다.")
    elif re.search(r"(?:순서쌍|해|실근|근)(?:\([^()]{1,60}\))?(?:의)?개수(?:를|는|가|는모두)?(?:구|얼마|몇|[?？])", body):
        task, target = "count_solutions", "해의개수"
        concepts.add("solution_count")
        if body.count("=") >= 2 and re.search(r"모두만족|동시에만족|연립", body):
            concepts.add("simultaneous_solutions")
        if re.search(r"자연수|정수|\\mathbb\{[NZ]\}", main):
            concepts.add("integer_domain")
    if "역수" in body:
        concepts.add("reciprocal")
        add((1, 1, "02"), "두 수의 역수 관계를 판별하는 조건입니다.")
    if "이차방정식" in body and re.search(r"서로다른두.{0,8}(?:근|가질|갖)", body):
        concepts.add("distinct_roots")
    if "부등식" in body and re.search(r"(?:자연수|정수)(?:인해|해|가|는|의해).*?(?:\d+개|개수)|해의개수가", body):
        concepts.add("integer_solution_count")
    if re.search(r"옳은|옳지않은|바른|틀린", body) and task is None:
        task = "judge_statement"
    if re.search(r"(?:사용한|사용하여|관한|대한)?식으로나타|등식으로나타", body):
        task = "represent_equality" if "등식으로나타" in body else "represent_expression"
        concepts.add(task)
    if re.search(r"넓이.*(?:몇배|넓이의비|넓이비)", body):
        target = "넓이비"
        concepts.add("area_ratio")
    if forms:
        concepts.add("statistics")
        add(STATISTICS, "본문 또는 확인된 조건의 통계 자료 형태를 확인했습니다.")

    # A radius or the circle at a solid's base is not evidence of a tangent
    # problem. Keep the search open for volume, similarity and rate problems.
    solid = re.search(r"원기둥|원뿔|각기둥|각뿔|육면체|회전체|입체도형|반구|쇠공|구의(?:부피|겉넓이|반지름)", context)
    plane_circle = re.search(r"외접원|내접원|접선|현의|원주각|단면이호", context)
    sector = re.search(r"부채꼴|호의길이|중심각", body)
    geometry = bool(solid or plane_circle or sector or re.search(r"삼각형|사각형|다각형|△|∠|거울", context))
    circle_cue = sector or re.search(r"원[OＯ]|원에|원과|원의|원이|원은|원을|두원|지름", context)
    circle = bool(plane_circle or (circle_cue and not solid))
    trig = "삼각비" in body or has_trig_functions(main)
    primary_function = bool(re.search(r"일차함수|이차함수", body))
    if trig and task != "probability" and re.search(
        r"(?:(?:sin|cos|tan)(?:\{?[A-Za-zα-ωΑ-Ω]\}?|\([^()]+\)|\\(?:theta|alpha|beta))|삼각비)(?:의)?값(?:을|은|이|는)?(?:구|얼마|[?？])", body
    ):
        target = "삼각비의값"
    # Comparison words can express a mathematical condition without '<'.
    # A coin is an object here, not evidence of a random experiment.
    word_comparison = bool(not geometry and re.search(r"무게|길이|금액|가격", body)
                           and re.search(r"보다(?:더)?(?:작|크|무겁|가볍)|합은.{0,36}보다", body)
                           and target != "확률" and not primary_function)
    formula_body = re.sub(r"(?<=\d)(?:cm|mm|km|kg|ml|m|g)(?:\^[23])?", "", body)
    product_body = re.sub(r"sqrt|sin|cos|tan", "", formula_body)
    polynomial = bool(re.search(r"(?<![A-Za-z0-9])[a-z]\^(?:\{?[2-9]|[1-9]\d)|(?<![A-Za-z0-9])[a-z]{2,3}(?![A-Za-z])|(?<![A-Za-z0-9])[a-z]\*[a-z](?![A-Za-z])", product_body))
    inequalities = bool(re.search(r"부등식|부등호", body))
    transformed_comparison = bool(
        not geometry and not trig and not primary_function and re.search(r"[<>≤≥]", full)
        and len(set(re.findall(r"(?<![A-Za-z])[a-z](?![A-Za-z])", re.sub(r"sqrt|sin|cos|tan", "", full)))) >= 2
        and re.search(r"[a-z][*/][a-z]|\d+[a-z]|[a-z]{2}[<>≤≥]|[+\-]\d*[a-z]", full)
    )
    symbolic_bounds = not geometry and not trig and not primary_function and bool(re.search(r"[<>≤≥]", body)) and bool(re.search(r"[a-z]", formula_body))
    if inequalities or transformed_comparison or symbolic_bounds or word_comparison:
        concepts.add("inequality")
        if word_comparison:
            concepts.add("word_comparison")
            if target is None:
                target = "대소관계"
        if (transformed_comparison and re.search(r"옳|바른|대소|성질", body)) or "성질" in body:
            concepts.add("inequality_properties")
        if "연속하는" in body:
            concepts.add("consecutive_integers")
        if len(set(re.findall(r"(?<![A-Za-z])[a-z](?![A-Za-z])", formula_body))) >= 2 and re.search(r"각각|순서쌍", body):
            concepts.add("multiple_bounds")
        add(INEQUALITIES, "문자식의 부등 관계와 연산에 따른 변화 조건을 확인했습니다.")
    bounded_application = bool(
        not geometry and not forms and (task == "find_range" or re.search(r"보다더|채.{0,10}걸리지|최대|최소", body))
        and re.search(r"요금|하루|일보다|읽|쪽|거리|속력|개수|자연수|정수", body)
    )
    if bounded_application:
        concepts.add("inequality")
        add(INEQUALITIES, "응용 조건이 등식의 값 하나가 아닌 범위를 제한합니다.")

    # A coefficient/product/range in the premises must not replace the task.
    # Preserve explicit composite tasks, such as inequalities in square roots.
    explicit_other = bool(re.search(r"이차방정식|함수|연립|삼각비|부등식|인수분해|곱셈공식|지수법칙", body)) or trig
    if not explicit_other and not geometry and not forms:
        strong_scope = None
        if re.search(r"공약수|공배수|합성수|소수는(?:모두)?몇|소수인것", body):
            concepts.add("number_theory")
            strong_scope = (1, 1, "01")
        elif "사분면" in body and "점" in body and re.search(r"사분면(?:에있는점|에속|인가|인지)|어느사분면|제몇사분면", body):
            concepts.add("quadrant")
            strong_scope = (1, 1, "04")
        elif "일차방정식" in body and re.search(r"되기|되는|되도록", body):
            concepts.add("linear_equation_condition")
            strong_scope = (1, 1, "03")
        elif task in {"represent_expression", "represent_equality"} and not polynomial and not re.search(r"[A-Z]\([^()]*\)|새로운|기호|약속|정의", main):
            concepts.add("elementary_representation")
            strong_scope = (1, 1, "03")
        elif re.search(r"제곱근|무리수|sqrt|루트", context) and "방정식" not in body:
            concepts.add("radical")
            strong_scope = (3, 1, "01")
        if strong_scope:
            scopes.clear()
            reasons.clear()
            concepts.difference_update({"inequality", "inequality_properties", "multiple_bounds"})
            add(strong_scope, "질문에서 다루는 명시적인 수학 대상을 우선 비교합니다.")
    if re.search(r"(?:정수|소수)부분", body):
        concepts.add("fractional_part")
    if "반비례" in body:
        concepts.add("inverse_proportion")
    elif "정비례" in body:
        concepts.add("direct_proportion")
    if "radical" in concepts and not re.search(r"/|frac", body):
        concepts.add("no_denominator")
    if "외접원" in context:
        concepts.add("circumcircle")
    if "내접원" in context:
        concepts.add("incircle")
    if re.search(r"시속|속력", body) and re.search(r"왕복|같은길|올라.*내려", body) and not explicit_other:
        concepts.add("round_trip")
        add((1, 1, "03"), "왕복의 거리·속력·전체 시간 관계를 비교합니다.")
    if re.search(r"교점|교선", body) and re.search(r"개수", body) and re.search(r"각뿔|각기둥|입체도형", body):
        concepts.add("spatial_incidence")
        add((1, 2, "05"), "입체도형의 교점·교선 개수를 묻는 질문입니다.")
    if geometry and "직육면체" in body and re.search(r"최단|최소거리|최소길이", body):
        concepts.add("cuboid_surface_path")
        task, target = "optimize", "길이"
        add(PYTHAGORAS, "직육면체 겉면의 최단거리를 전개도에서 비교합니다.")
    assignments = re.findall(r"(?<![A-Za-z])([a-z])=([+-]?\d+(?:\.\d+)?)(?![\d./])(?=$|[,，가-힣])", body)
    if len(assignments) >= 2 and not re.search(r"/|frac", body):
        concepts.add("numeric_assignments_without_fractions")
    if re.search(r"(?:[a-z]|\d+)\^\d+.*(?:다른모양|몇번|나타나는|나타난다)", body):
        concepts.add("exponents")
        add(POLYNOMIALS, "거듭제곱의 밑과 지수 표현을 비교합니다.")

    # Monetary/rate applications require at least two named unknowns and
    # repeated numerical observations, not merely the phrase 'a, b의 값'.
    named_pair = re.search(r"[abxy](?:원|명|개)?[,，와과][abxy](?:원|명|개)?", body)
    rate_application = bool(
        not geometry and named_pair and re.search(r"요금|가격|농도|소금물|무게|학생수", body)
        and len(re.findall(r"\d+(?:\.\d+)?(?:원|명|개|g|kg|m\^?3|%)", body)) >= 2
    )
    capacity_system = bool(re.search(r"책꽂이|용량", body) and len(re.findall(r"[A-Z]권", main)) >= 4
                           and re.search(r"가득|같은양|같은용량", body))
    tiled_system = geometry and "타일" in body and "둘레" in body and target == "넓이"
    if "연립방정식" in body or "연립일차방정식" in body or rate_application or capacity_system or tiled_system:
        concepts.add("linear_system")
        add(SYSTEMS, "두 미지수와 여러 관측 조건을 함께 사용하는 구조입니다.")
        if rate_application:
            concepts.add("rate_application")
        if capacity_system:
            concepts.add("capacity_system")
            if (1, 1, "03") in scopes:
                scopes.remove((1, 1, "03"))

    if geometry:
        concepts.add("geometry")
        if "닮음" in context or "닮은" in context:
            concepts.add("explicit_similarity")
        if re.search(r"삼각형|△", context) and re.search(r"하나로정해|작도.*조건", body):
            concepts.add("triangle_determination")
            task, target = "determine_triangle", None
            add((1, 2, "05"), "삼각형이 하나로 정해지는 조건을 비교합니다.")
        for cue, pattern in (("centroid", r"무게중심"), ("midpoint", r"중점"),
                             ("parallel", r"평행|∥")):
            if re.search(pattern, context):
                concepts.add(cue)
        if re.search(r"이등변|정삼각형|([A-Z])[A-Z]=\1[A-Z]|[A-Z]([A-Z])=[A-Z]\2", context):
            concepts.add("equal_sides")
        if re.search(r"사각형|□", context):
            concepts.add("quadrilateral")
        if re.search(r"높이가같|높이는같|높이.*서로같", context):
            concepts.add("equal_heights")
        if re.search(r"각.{0,24}(?:비는|비가|비율)|\d+:\d+", context):
            concepts.add("angle_ratio")
    if trig:
        concepts.add("trigonometry")
        add(TRIGONOMETRY, "삼각비 또는 삼각함수 기호를 본문에서 확인했습니다.")
        if not re.search(r"방정식|함수|확률", body) and re.search(r"(?:sin|cos|tan).*의값", body):
            target = "삼각비의값"
    if circle and geometry and not forms:
        concepts.add("circle")
        if sector and not re.search(r"원주각|접선|접점|현|외접", body):
            add((1, 2, "06"), "부채꼴의 호·넓이 관계를 확인했습니다.")
        elif re.search(r"내접원|외심|내심", body) and not re.search(r"원주각|두원|외접원", body):
            add(TRIANGLES, "삼각형의 내심·외심 조건을 확인했습니다.")
            add(CIRCLES, "원과 접선 성질을 함께 비교합니다.")
        else:
            add(CIRCLES, "원의 접선·현·외접 관계를 확인했습니다.")
    if geometry and re.search(r"닮음|(?:[2-9]|이|삼|사|오|육)등분|중선|무게중심|(?:평행|∥).*(?:넓이|길이).*(?:비|몇배)", context):
        concepts.add("similarity")
        add(SIMILARITY, "삼각형의 중선·분할·닮음 관계를 확인했습니다.")
    if geometry and re.search(r"삼각형|△", context) and len(re.findall(r"(?<![A-Z])[A-Z]{2}=\d", context)) >= 3:
        add(PYTHAGORAS, "삼각형의 여러 변 길이가 주어져 높이·선분 계산 후보도 비교합니다.")
    if geometry and "중점" in context and re.search(r"/|비|∥|평행", context):
        concepts.add("similarity")
        add(SIMILARITY, "중점과 선분의 비를 함께 사용하는 조건입니다.")
    if geometry and (("중점" in context and "대각선" in context)
                     or (re.search(r"평행|∥", context) and target in {"길이", "넓이", "넓이비"})):
        concepts.add("similarity")
        add(SIMILARITY, "중점 연결 또는 평행선의 선분·넓이 관계를 비교합니다.")
    if geometry and re.search(r"삼각형|△", context) and "내접" in context and re.search(r"정사각형|직사각형", context):
        concepts.add("similarity")
        add(SIMILARITY, "삼각형에 내접한 사각형과 선분 길이 관계를 함께 비교합니다.")
    if geometry and "거울" in body:
        concepts.add("similarity")
        add(SIMILARITY, "거울의 상과 관찰점을 잇는 닮음 관계를 비교합니다.")
    if geometry and target == "넓이비":
        concepts.add("similarity")
        add(SIMILARITY, "도형의 넓이 비와 변의 변화 관계를 비교합니다.")
        if "%" in body:
            concepts.add("side_percent_change")
    if geometry and "수선의발" in body and target == "각도":
        concepts.add("cyclic_feet")
        add(CIRCLES, "수선의 발과 원주각을 이용하는 각도 관계도 비교합니다.")
    if geometry and "area_optimization" in concepts:
        add(QUADRATIC_FUNCTIONS, "도형의 넓이를 최대로 또는 최소로 만드는 함수 활용 후보도 비교합니다.")
    if geometry and re.search(r"피타고라스|직각(?:이등변)?삼각형|∠[A-Z]+=(?:90|90°)", context):
        concepts.add("pythagoras")
        add(PYTHAGORAS, "직각삼각형의 길이 관계를 확인했습니다.")
    if geometry and not scopes and re.search(r"이등변|정삼각형|내각|외각|삼각형|△", context):
        add(TRIANGLES, "삼각형의 성질과 길이·각 관계를 비교합니다.")
        add((1, 2, "06"), "기본 평면도형의 성질도 함께 비교합니다.")

    if "공통인수" in body or re.search(r"인수.*공통|인수분해|곱셈공식", body):
        concepts.add("factorization")
        if "공통" in body:
            concepts.add("common_factor")
        add(FACTORIZATION, "인수·곱셈 공식의 관계를 확인했습니다.")
    elif (not geometry and polynomial
          and not re.search(r"함수|그래프|y=|이차방정식|차수|동류항|계수의뜻|상수항", body)
          and not concepts.intersection({"linear_system", "inequality", "number_theory", "quadrant", "radical", "linear_equation_condition", "elementary_representation"})
          and not ("절댓값" in body and not re.search(r"[a-z]\^[2-9]", body))):
        concepts.add("polynomial")
        add(POLYNOMIALS, "다항식 계산·대입 구조를 확인했습니다.")
        add(FACTORIZATION, "고차식의 변형·인수 관계도 함께 비교합니다.")
    if not geometry and re.search(r"지수법칙|\^[a-z]|거듭제곱", body) and not re.search(r"차수|이차방정식|이차함수", body):
        concepts.add("exponents")
        add(POLYNOMIALS, "문자가 포함된 지수 또는 지수법칙을 확인했습니다.")
    if REFERENCE_CONCEPTS["remainder"].search(main):
        concepts.add("remainder")

    graph = bool(re.search(r"그래프|좌표평면|[xy]축|직선y=|포물선", context))
    compound_graph = graph and geometry and re.search(r"넓이(?:가|의차가|의합이)|넓이가", context) and target == "좌표"
    if compound_graph:
        concepts.add("graph_area")
        add((3, 1, "03"), "도형의 넓이 조건에서 방정식을 세우는 응용 구조입니다.")
        add((2, 1, "05"), "직선의 식과 좌표 조건도 함께 비교합니다.")

    base = intent_scope(text)
    explicit_task = bool(re.search(r"이차함수|이차방정식|연립(?:일차)?방정식|일차부등식|일차함수|삼각비", body))
    # A printed task is evidence; incidental roots or a number line are not
    # allowed to discard the stronger mathematical structure above.
    if base and (explicit_task or trig or not (concepts & {"inequality", "circle", "similarity", "polynomial", "factorization", "graph_area"})):
        add(base, "본문에 명시된 단원 개념을 확인했습니다.")
    if not scopes and not geometry and re.search(r"제곱근|실수|sqrt|루트", body):
        concepts.add("radical")
        add((3, 1, "01"), "독립된 실수·제곱근 계산 조건을 확인했습니다.")
    visual_reference = bool(re.search(r"(?:오른쪽|왼쪽|다음|아래).*?(?:그림|그래프|표)|그림에서", body))
    missing_visuals = bool(visual_reference and not visual and not forms and
                          not re.search(r"[0-9]|삼각형|사각형|원기둥|수직선|y=|x=|AB=|AC=", body))
    if visual_reference and not visual and primary_function and task == "judge_statement":
        missing_visuals = True
    ambiguous_layout = bool(sum(bool(re.search(r"\|[^|]*[a-z][^|]*\|", line)) for line in main.splitlines()) >= 2
                            and not re.search(r"\\begin\{(?:[pbvV]?matrix|array)\}", main))
    return ProblemProfile(tuple(scopes), frozenset(concepts), forms, target, task,
                          tuple(reasons), bool(visual), missing_visuals, len(scopes) > 1,
                          base if explicit_task else None, ambiguous_layout)


@lru_cache(maxsize=8192)
def topic_evidence(profile, name, scope=None):
    """Compatibility and an ordinal priority; neither is a correctness chance."""
    name = normalize_search(name)
    reasons, priority = [], 0
    if "triangle_determination" in profile.concepts and re.search(r"삼각형이하나로|삼각형이정해", name):
        priority += 4
    if "inverse_proportion" in profile.concepts:
        if re.search(r"정비례|y=ax", name):
            return False, -1, ["반비례 조건과 정비례 유형을 구분합니다."]
        if re.search(r"반비례|y=a/x", name):
            priority += 3
    if "direct_proportion" in profile.concepts and re.search(r"반비례|y=a/x", name):
        return False, -1, ["정비례 조건과 반비례 유형을 구분합니다."]
    if "quadrant" in profile.concepts:
        if "사분면" in name:
            priority += 3
        elif re.search(r"그래프|대칭", name):
            return False, -1, ["사분면 판별과 함수 그래프·대칭을 구분합니다."]
    if "number_theory" in profile.concepts and re.search(r"공약수|공배수", name):
        priority += 2
    if "linear_equation_condition" in profile.concepts and re.search(r"일차방정식.*(?:조건|되기|되는)", name):
        priority += 3
    if "numeric_assignments_without_fractions" in profile.concepts and re.search(r"주어진값이분수", name):
        return False, -1, ["주어진 문자 값에 없는 분수 조건을 추가하지 않습니다."]
    if "integer_solution_count" in profile.concepts:
        if re.search(r"해의개수.*주어진|자연수인해의개수", name):
            priority += 4
        elif re.search(r"계수가.*(?:분수|소수)|괄호가있는|간단한일차부등식", name):
            return False, -1, ["해의 개수 조건을 단순한 계수별 부등식 풀이로 대체하지 않습니다."]
    if "fractional_part" in profile.concepts and re.search(r"(?:정수|정부|소수)부분", name):
        priority += 4
    if "no_denominator" in profile.concepts and re.search(r"분모|유리화", name):
        return False, -1, ["분모가 없는 근호 계산을 분모의 유리화로 분류하지 않습니다."]
    if "elementary_representation" in profile.concepts:
        if profile.task == "represent_equality" and re.search(r"등식|방정식세우기", name):
            priority += 4
        elif profile.task == "represent_expression" and re.search(r"수량을식으로|문자.*식으로|문자를사용", name):
            priority += 4
        else:
            return False, -1, ["수량을 식·등식으로 나타내는 질문과 식을 풀거나 값을 구하는 질문을 구분합니다."]
    if "round_trip" in profile.concepts and re.search(r"속력|거리|왕복", name):
        priority += 3
    if "spatial_incidence" in profile.concepts and re.search(r"교점|교선|점,?선,?면", name):
        priority += 4
    if "cuboid_surface_path" in profile.concepts:
        if re.search(r"회전체|원기둥|원뿔|구의", name):
            return False, -1, ["직육면체의 겉면과 회전체를 구분합니다."]
        if re.search(r"직육면체|최단거리|최단길이", name):
            priority += 3
    if "circumcircle" in profile.concepts and "incircle" not in profile.concepts and re.search(r"내접원|내심", name):
        return False, -1, ["외접원과 내접원은 서로 다른 조건입니다."]
    if "circumcircle" in profile.concepts and "quadrilateral" not in profile.concepts and "사각형" in name:
        return False, -1, ["삼각형의 외접원과 원에 접하는 사각형을 구분합니다."]
    if "geometry" in profile.concepts and "centroid" not in profile.concepts and "무게중심" in name:
        return False, -1, ["문제에서 확인되지 않은 무게중심을 가정하지 않습니다."]
    if "cyclic_feet" in profile.concepts and re.search(r"원주각|한원|내접.*각", name):
        priority += 3
    if profile.target == "넓이비" and re.search(r"넓이.*비|닮음비", name):
        priority += 4
        if "삼각형" in name and "사각형" not in name:
            priority += 1
        if "quadrilateral" not in profile.concepts and "사각형내" in name:
            return False, -1, ["삼각형의 변 변화에 사각형 내부 조건을 가정하지 않습니다."]
    if profile.target in {"넓이", "넓이비"} and re.search(r"길이구하기|반지름구하기", name):
        return False, -1, ["주어진 길이와 최종 질문의 넓이를 구분합니다."]
    if "geometry" in profile.concepts and "circle" not in profile.concepts and re.search(r"원과접선|원의|원주각|중심각|히포크라테스|반원", name):
        return False, -1, ["확인되지 않은 원·접선 조건을 도형에 추가하지 않습니다."]
    if profile.task != "prove" and profile.target and re.fullmatch(r"(?:피타고라스|바스카라|유클리드)의방법|.*정리의증명", name):
        return False, -1, ["값을 계산하는 문제와 정리의 증명 방법을 구분합니다."]
    if "reciprocal" in profile.concepts and not re.search(r"역수|나눗셈|곱셈", name):
        return False, -1, ["역수 판별을 수의 대소 비교나 덧셈 유형으로 대체하지 않습니다."]
    if "distinct_roots" in profile.concepts:
        if "중근" in name:
            return False, -1, ["서로 다른 두 근 조건은 중근 조건과 다릅니다."]
        if re.search(r"근을가질조건|근을갖|근의개수|두근.*조건", name):
            priority += 3
            reasons.append("서로 다른 두 근의 존재 조건을 비교합니다.")
    if profile.target == "삼각비의값":
        if re.search(r"각의크기구하기|변의길이|높이구하기|넓이", name):
            return False, -1, ["삼각비의 값을 구하는 질문과 각·길이를 구하는 질문이 다릅니다."]
        if re.search(r"삼각비의값|삼각비.*식의계산", name):
            priority += 3
            reasons.append("각의 크기가 아니라 삼각비의 값을 구하는 질문입니다.")
    if profile.task == "count_solutions":
        if re.search(r"식의값|대입하여계산", name):
            return False, -1, ["조건을 만족하는 해의 개수와 식의 값 계산을 구분합니다."]
        if "simultaneous_solutions" in profile.concepts and re.search(r"부등식|일차방정식", name) and "연립" not in name:
            return False, -1, ["여러 등식을 동시에 만족하는 해와 한 부등식·일차방정식의 해를 구분합니다."]
        if "integer_domain" not in profile.concepts and re.search(r"자연수,?정수조건|자연수일때|정수인해", name):
            return False, -1, ["문제에서 확인되지 않은 자연수·정수 조건을 가정하지 않습니다."]
        if re.search(r"해의개수|근의개수|조건을만족하는", name):
            priority += 3
    if "word_comparison" in profile.concepts and profile.target == "대소관계":
        if re.search(r"최대개수|최소개수|최소시간|값의범위|평균|요금|입장료|속력", name):
            return False, -1, ["대소 관계 판별을 최대 개수나 값의 범위를 구하는 유형으로 바꾸지 않습니다."]
    if "word_comparison" in profile.concepts and re.search(r"부등식의성질|문장을부등식|수에대한.*활용", name):
        priority += 2
        reasons.append("무게·수량의 대소 조건을 비교하는 문제입니다.")
    if profile.task == "optimize":
        if "무게중심" in name and "centroid" not in profile.concepts:
            return False, -1, ["넓이 최적화 문제에 확인되지 않은 무게중심 조건을 가정하지 않습니다."]
        if re.search(r"최대|최소|최댓|최솟", name):
            priority += 3
        elif scope == QUADRATIC_FUNCTIONS and "활용" in name:
            priority += 2
        if re.search(r"되기위한.*변|변의.*범위", name) and profile.target == "길이":
            return False, -1, ["길이의 최솟값과 삼각형이 성립하는 변의 범위를 구분합니다."]
    if profile.target == "확률" and re.search(r"확률", name):
        priority += 3
        reasons.append("최종 질문인 확률 계산을 반영했습니다.")
    if profile.task == "judge_statement" and scope == profile.primary_scope and scope == (2, 1, "05"):
        if re.search(r"그래프.*부호|그래프의성질", name):
            priority += 2
        elif re.search(r"그래프의평행|평행한그래프", name):
            # Parallelism must be established from confirmed conditions before
            # using a parallel-line calculation type for a statement judgement.
            priority -= 1
    if scope and scope == profile.primary_scope:
        priority += 2
        reasons.append("본문에 명시된 핵심 단원을 우선 반영했습니다.")
    forms = statistical_forms(name)
    if profile.forms and forms and not profile.forms.intersection(forms):
        return False, -1, ["문제에 명시된 통계 자료 형태와 다른 유형입니다."]
    if profile.forms.intersection(forms):
        priority += 2
        reasons.append("문제에 명시된 통계 자료 형태가 일치합니다.")
    if profile.target == "전체도수" and re.search(r"전체도수사이의관계|전체도수구하기|상대도수의이해", name):
        priority += 4
        reasons.append("전체 도수를 구하는 질문과 일치합니다.")
    if profile.task == "judge_statement" and profile.forms and "종합" in name:
        priority += 1
    if "inequality_properties" in profile.concepts and "부등식의성질" in name:
        priority += 3
        reasons.append("부등호의 성질과 문자식의 대소 관계를 비교합니다.")
    if "consecutive_integers" in profile.concepts and re.search(r"연속하는.*부등식", name):
        priority += 4
        reasons.append("연속하는 정수의 범위 조건을 반영했습니다.")
    if "multiple_bounds" in profile.concepts and re.search(r"부등식.*문자2개", name):
        priority += 3
        reasons.append("두 문자 각각의 범위를 함께 구하는 조건입니다.")
    if "linear_system" in profile.concepts and re.search(r"연립|물건구입|비율|요금", name):
        priority += 1
        if "연립방정식세우기" in name:
            priority += 2
    if profile.concepts & {"similarity", "circle", "pythagoras"} and re.search(r"직선,?반직선,?선분의이해|직선의위치관계", name):
        return False, -1, ["선분 기호의 뜻보다 도형의 길이·관계를 묻는 문제입니다."]
    if "similarity" in profile.concepts and re.search(r"중점.*삼등분|삼등분.*중점|중선|무게중심|닮음|선분의.*비", name):
        priority += 2
        reasons.append("도형의 분할·닮음 관계를 반영했습니다.")
    if "circle" in profile.concepts and re.search(r"접선|내접|외접|원의|현의|원주각", name):
        priority += 1
    if "factorization" in profile.concepts and re.search(r"인수|곱셈공식", name):
        priority += 2
    if "common_factor" in profile.concepts and re.search(r"공통인수|인수로갖|인수.*같|인수가주어", name):
        priority += 3
    if "polynomial" in profile.concepts and re.search(r"다항식|곱셈공식|식의값|대입", name):
        priority += 1
    if "exponents" in profile.concepts and re.search(r"지수법칙|거듭제곱", name):
        priority += 2
    if profile.target == "식의값":
        if re.search(r"식의값|대입|조건을변형", name):
            priority += 2
        elif re.search(r"계수구하기|항,?계수|차수|해의뜻", name):
            return False, -1, ["주어진 식의 값과 계수·용어를 묻는 유형이 다릅니다."]
    if profile.target == "매개변수" and re.search(r"계수|미지수|상수", name):
        priority += 1
    if profile.target == "길이" and "둘레" in name:
        return False, -1, ["한 선분의 길이와 도형 전체 둘레를 구분합니다."]
    if profile.target == "길이" and profile.task != "find_range" and re.search(r"되기위한.*(?:길이|변).*범위", name):
        return False, -1, ["주어진 선분의 길이 계산과 삼각형이 성립하는 변의 범위를 구분합니다."]
    if "geometry" in profile.concepts and "circle" not in profile.concepts and re.search(r"내접원|외접원|내심|외심", name):
        return False, -1, ["확인된 조건에 없는 내접원·외접원 성질을 가정하지 않습니다."]
    if profile.target == "길이" and re.search(r"넓이|부피", name) and not re.search(r"길이|변의|높이|반지름", name):
        return False, -1, ["길이를 구하는 질문에 넓이·부피 유형을 적용하지 않습니다."]
    if profile.target == "각도":
        if re.search(r"각의크기|내각|외각|동위각|엇각|원주각|중심각", name):
            priority += 2
        elif re.search(r"변의길이|넓이|부피", name):
            return False, -1, ["각의 크기를 묻는 질문과 길이·넓이 유형이 다릅니다."]
    if profile.target in {"넓이", "부피", "둘레", "좌표", "기울기", "중앙값", "최빈값"}:
        other_target = requested_target(name)
        if other_target and other_target != profile.target:
            return False, -1, ["유형명에서 구하는 값과 실제 질문에서 구하는 값이 다릅니다."]
        if profile.target in name or (profile.target == "좌표" and re.search(r"교점|그래프.*점|점.*그래프", name)):
            priority += 1
            reasons.append("문제에서 구하는 대상과 일치합니다.")
    if profile.task == "find_range" and re.search(r"부등식|범위|최대|최소", name):
        priority += 1
    return True, priority, reasons


def reference_label_issues(row):
    """Flag reference-label conflicts without modifying the bank or labels."""
    from .rational_type_focus import suspect_rational_label
    issues = []
    if suspect_rational_label(row):
        issues.append("arithmetic_label_conflict")
    primary, _ = question_parts(row["question_text"])
    source_forms = statistical_forms(normalize_search(primary))
    label_forms = statistical_forms(normalize_search(row["source_topic_name"]))
    if source_forms and label_forms:
        if not source_forms.intersection(label_forms):
            issues.append("representation_label_conflict")
        elif len(source_forms) > 1:
            issues.append("mixed_representations")
    return issues


def unestablished_type_conditions(profile, name):
    """Reasons to keep a related type provisional, not to assume its premises.

    A property might follow from the diagram. Until the supplied context or a
    verifier establishes it, lexical similarity alone cannot establish it.
    """
    name = normalize_search(name)
    missing = []
    if "geometry" in profile.concepts:
        for pattern, required, label in (
            (r"비가주어진경우", {"angle_ratio"}, "각의 비"),
            (r"이등변삼각형", {"equal_sides"}, "이등변 조건"),
            (r"높이가같은", {"equal_heights", "parallel"}, "같은 높이 조건"),
            (r"평행사변형|마름모|정사각형이되는", {"quadrilateral"}, "사각형 조건"),
            (r"중선|중점", {"midpoint", "centroid"}, "중점·중선 조건"),
        ):
            if re.search(pattern, name) and not profile.concepts.intersection(required):
                missing.append(label)
        if "side_percent_change" in profile.concepts and "explicit_similarity" not in profile.concepts and re.search(r"닮은|닮음비", name):
            missing.append("두 변이 서로 다른 비율로 변할 때 닮음이 성립하는 근거")
    return missing
