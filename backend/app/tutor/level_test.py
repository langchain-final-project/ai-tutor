# 보충 학습 정책과 분리한 레벨 테스트의 교육과정과 회차 선택

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from . import level_test_supply as supply


SIZE = 10
FIRST_QUOTAS = {"current": 4, "core": 3, "prerequisite": 3}  # 첫 회차는 현재 단원·핵심·선수 개념의 균형 확보
NEXT_QUOTAS = {"review": 4, "explore": 3, "challenge": 3}  # 후속 회차는 오답 복습과 새 유형 탐색·난이도 도전 병행
CURRICULUM_VERSION = "didgo-major-units-v1"
POLICY_VERSION = "level-test-v1"


@dataclass(frozen=True)
class MajorUnit:
    id: str
    grade: int
    semester: int
    name: str
    codes: tuple[str, ...]

    @property
    def label(self):
        return f"중{self.grade}-{self.semester} {self.name}"

    @property
    def units(self):
        return tuple((self.grade, self.semester, code) for code in self.codes)


MAJOR_UNITS = (
    MajorUnit("m1-s1-numbers", 1, 1, "수와 계산", ("01", "02")),
    MajorUnit("m1-s1-expressions", 1, 1, "문자와 식", ("03",)),
    MajorUnit("m1-s1-coordinates", 1, 1, "좌표평면과 그래프", ("04",)),
    MajorUnit("m1-s2-geometry", 1, 2, "기본 도형", ("05",)),
    MajorUnit("m1-s2-plane", 1, 2, "평면도형", ("06",)),
    MajorUnit("m1-s2-solid", 1, 2, "입체도형", ("07",)),
    MajorUnit("m1-s2-statistics", 1, 2, "통계", ("08",)),
    MajorUnit("m2-s1-numbers", 2, 1, "수와 계산", ("01", "02")),
    MajorUnit("m2-s1-equations", 2, 1, "부등식과 연립방정식", ("03", "04")),
    MajorUnit("m2-s1-functions", 2, 1, "일차함수", ("05",)),
    MajorUnit("m2-s2-shapes", 2, 2, "도형의 성질", ("06",)),
    MajorUnit("m2-s2-similarity", 2, 2, "도형의 닮음과 피타고라스 정리", ("07", "08")),
    MajorUnit("m2-s2-probability", 2, 2, "확률", ("09",)),
    MajorUnit("m3-s1-real", 3, 1, "실수와 그 연산", ("01",)),
    MajorUnit("m3-s1-equations", 3, 1, "인수분해와 이차방정식", ("02", "03")),
    MajorUnit("m3-s1-functions", 3, 1, "이차함수", ("04",)),
    MajorUnit("m3-s2-trigonometry", 3, 2, "삼각비", ("05",)),
    MajorUnit("m3-s2-circles", 3, 2, "원의 성질", ("06",)),
    MajorUnit("m3-s2-statistics", 3, 2, "통계", ("07",)),
)


def resolve_scope(unit_id, *, selected_unit_ids=None):
    # 누적 범위와 직접 선택하는 이후 단원에 같은 기준 자료 적용
    by_id = {unit.id: unit for unit in MAJOR_UNITS}
    if unit_id not in by_id:
        raise ValueError("현재 대단원을 선택해 주세요.")
    current = by_id[unit_id]
    if selected_unit_ids is None:
        mode = "cumulative"
        chosen = MAJOR_UNITS[:MAJOR_UNITS.index(current) + 1]
    else:
        selected = set(selected_unit_ids)
        if not selected or unit_id not in selected or selected - by_id.keys():
            raise ValueError("출제할 대단원을 확인해 주세요.")
        mode = "selected"
        chosen = tuple(unit for unit in MAJOR_UNITS if unit.id in selected)
    return {
        "mode": mode,
        "curriculum_version": CURRICULUM_VERSION,
        "unit_id": unit_id,
        "label": f"{chosen[0].label}부터 {current.label}까지" if mode == "cumulative" and len(chosen) > 1 else current.label,
        "major_unit_ids": [unit.id for unit in chosen],
        "units": [list(unit) for major in chosen for unit in major.units],
        "current_units": [list(unit) for unit in current.units],
    }


def _in_scope(items, scope):
    allowed = {tuple(unit) for unit in scope["units"]}
    return [item for item in items if tuple(item["unit"]) in allowed]


def fresh_items(items, seen):
    ids = {item["id"] for item in seen}  # 다른 ID로 등록된 동일 수식까지 걸러내기 위해 내용 지문도 사용
    keys = {supply.item_key(item) for item in seen}
    return [item for item in items if item["id"] not in ids and supply.item_key(item) not in keys]


def _stable(seed, item):
    return sha256(f"{seed}:{item['id']}".encode()).hexdigest()


def _baseline(item):
    # 첫 회차의 기본·중간 문항은 검수된 문제은행 1~2단계에서 선택
    return item.get("difficulty", {}).get("level") in (1, 2)


def scope_options(items, seen=(), owner_id=""):
    options = []
    for major in MAJOR_UNITS:
        scope = resolve_scope(major.id)
        available = len(first_items(items, scope, seen, f"{owner_id}:{major.id}")) == SIZE
        options.append({"id": major.id, "label": major.label, "grade": major.grade,
                        "semester": major.semester, "available": available})
    return options


def _concept_ids(item):
    return {concept["concept_id"] for concept in item["concepts"]}


def _prerequisites(current):
    targets = set().union(*(_concept_ids(item) for item in current))
    sources = set()
    modules = {supply.diagnostic.module_for(item["type_code"]) for item in current}
    for module in modules - {None}:
        try:
            graph = module.load_graph()
        except (OSError, ValueError, TypeError, KeyError):
            continue
        for edge in graph.get("edges", ()):
            relation = edge.get("kind") or edge.get("relation") or ""
            if edge.get("to") in targets and (relation in {"prerequisite", "foundation", "used_by"}
                                                 or relation.startswith("supports_")):
                sources.add(edge["from"])
    return sources


def first_items(items, scope, seen, seed):
    allowed = [item for item in _in_scope(items, scope) if _baseline(item)]
    current_keys = {tuple(unit) for unit in scope["current_units"]}
    if not any(tuple(item["unit"]) in current_keys for item in allowed):
        return []
    candidates = fresh_items(allowed, seen)
    current = [item for item in candidates if tuple(item["unit"]) in current_keys]
    if not current or len({item["type_code"] for item in candidates}) < SIZE:  # 첫 회차에서 같은 유형을 반복해 열 문항을 채우는 현상 방지
        return []
    prerequisites = _prerequisites([item for item in allowed if tuple(item["unit"]) in current_keys])
    pools = {
        "current": current,
        "prerequisite": [item for item in candidates if _concept_ids(item) & prerequisites],
        "core": candidates,
    }
    placed, used_ids, used_keys, types, units = [], set(), set(), set(), Counter()

    def take(group, total):
        pool = pools[group]
        for _ in range(total):
            eligible = [item for item in pool if item["id"] not in used_ids and item["type_code"] not in types
                        and supply.item_key(item) not in used_keys]
            if not eligible:
                break
            def ranking(item):
                unit = tuple(item["unit"])
                return (group == "core" and unit in current_keys, units[unit],
                        item["difficulty"]["level"] != 2, _stable(seed, item))
            item = min(eligible, key=ranking)
            used_ids.add(item["id"])
            used_keys.add(supply.item_key(item))
            types.add(item["type_code"])
            units[tuple(item["unit"])] += 1
            placed.append((item, group))

    take("current", min(FIRST_QUOTAS["current"], SIZE))
    take("prerequisite", min(FIRST_QUOTAS["prerequisite"], SIZE - len(placed)))
    take("core", SIZE - len(placed))
    return sorted(placed, key=lambda pair: _stable(seed, pair[0]))


def _latest_evidence(rounds, scope):
    status, occurrences = {}, Counter()
    allowed = {tuple(unit) for unit in scope["units"]}
    for record in rounds:
        for item in record["items"]:
            if tuple(item["unit"]) not in allowed:
                continue
            code = item["type_code"]
            occurrences[code] += 1
            judgement = record["judgements"][item["id"]]
            if judgement != "pending":  # 판정 대기 중인 답안은 직전 확정 결과 유지
                status.pop(code, None)  # 동일 유형을 맨 뒤에 다시 넣어 최근 판정 순서 보존
                status[code] = (item, judgement)
    return status, occurrences


def following_items(items, scope, rounds, seen, seed, bank_database):
    # 요청 그룹마다 문항 생성을 먼저 시도하고 실패 시 검산한 문제은행 문항 사용
    scoped = _in_scope(items, scope)
    current, occurrences = _latest_evidence(rounds, scope)
    by_code = {}
    for item in sorted(scoped, key=lambda item: (_stable(seed, item))):
        by_code.setdefault(item["type_code"], []).append(item)
    anchors = {
        "review": [item for item, result in reversed(list(current.values())) if result in ("incorrect", "unanswered")],
        "challenge": [item for item, result in reversed(list(current.values())) if result == "correct"],
        "explore": [group[0] for _, group in sorted(by_code.items(), key=lambda pair: (occurrences[pair[0]], pair[0]))],
    }
    placed, types, totals, failed = [], Counter(), Counter(), set()
    seen = list(seen)

    def take(group, unique):
        for anchor in anchors[group]:
            code = anchor["type_code"]
            if (unique and types[code]) or (group, code) in failed:
                continue
            candidate = supply.generate_candidate(anchor, group, seen, f"{seed}:{group}:{len(placed)}:{code}", bank_database)
            if candidate is None:
                bank = [item for item in fresh_items(by_code.get(code, ()), seen)
                        if supply.eligible_difficulty(item, anchor, group)]
                if group == "review" and not bank:
                    bank = fresh_items(by_code.get(code, ()), seen)
                    reason = "review_unrated"
                else:
                    reason = group
                candidate = bank[0] if bank else None
            else:
                reason = group
            if candidate is None:
                failed.add((group, code))
                continue
            if not _in_scope((candidate,), scope) or candidate["type_code"] != code or not fresh_items((candidate,), seen):
                failed.add((group, code))
                continue
            placed.append((candidate, reason))
            seen.append(candidate)
            types[code] += 1
            totals[group] += 1
            return True
        return False

    for group, quota in NEXT_QUOTAS.items():
        for _ in range(min(quota, SIZE - len(placed))):
            if not take(group, True):
                break
    for unique in (True, False):  # 새 유형이 부족할 때만 같은 유형의 다른 문항 허용
        while len(placed) < SIZE:
            # 원래 배정량 대비 부족한 비율이 가장 큰 가용 그룹에 우선 재배분
            order = sorted((group for group, quota in NEXT_QUOTAS.items() if quota > 0),
                           key=lambda group: totals[group] / NEXT_QUOTAS[group])
            if not any(take(group, unique) for group in order):
                break
    return sorted(placed, key=lambda pair: _stable(seed, pair[0]))
