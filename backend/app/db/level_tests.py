# 서버에서 레벨테스트 회차, 작성 중인 답안과 결과 관리

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3
from uuid import uuid4

from app.db import diagnostics
from app.db.solution_records import ConflictError
from app.db.student_store import PostgresStore, query_all, query_one
from app.tutor import level_test as policy
from app.tutor import level_test_supply as supply


_INLINE_MATH = re.compile(r"(?<![\\$])\$(?!\$)([^$\n]+)(?<!\\)\$(?!\$)")
_MATH_LIST_GAP = re.compile(r"(?<=\S)[ \t]{3,}(?=\S)")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS level_test_progress (
    owner_id TEXT PRIMARY KEY,
    unit_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS level_test_rounds (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    series_id TEXT NOT NULL,
    parent_id TEXT UNIQUE,
    state TEXT NOT NULL,
    created_at TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    UNIQUE (owner_id, request_id)
);
CREATE INDEX IF NOT EXISTS level_test_owner_history ON level_test_rounds(owner_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS level_test_one_active ON level_test_rounds(owner_id) WHERE state='in_progress';
CREATE TABLE IF NOT EXISTS level_test_round_requests (
    owner_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    round_id TEXT NOT NULL REFERENCES level_test_rounds(id) ON DELETE CASCADE,
    request_kind TEXT NOT NULL CHECK (request_kind IN ('start','next')),
    PRIMARY KEY (owner_id, request_id)
);
"""
_REASONS = {
    "current": "현재 대단원",
    "core": "누적 핵심 유형",
    "prerequisite": "선수 유형",
    "review": "오답 유형 재확인",
    "review_unrated": "같은 유형 추가 연습",
    "explore": "범위 추가 확인",
    "challenge": "정답 유형 도전",
}


class SupplyUnavailable(ValueError):
    # 한 회차를 채울 만큼 검증된 문항이 부족한 경우
    pass


def migrate(connection):
    for statement in _SCHEMA.split(";"):
        if statement.strip():
            with closing(connection.execute(statement)):
                pass


def link_submitted_evidence(connection):
    # 기존 제출 회차의 판정을 유지하고 진단 기록이 없는 회차만 한 번 연결
    rows = query_all(connection, """SELECT rounds.owner_id,rounds.snapshot_json
        FROM level_test_rounds AS rounds
        LEFT JOIN diagnostic_assessments AS assessments ON assessments.id=rounds.id
        WHERE rounds.state='submitted' AND assessments.id IS NULL
        ORDER BY rounds.created_at,rounds.id""")
    for row in rows:
        diagnostics.register_level_test(connection, owner_id=row['owner_id'], round_state=_state(row))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _state(row):
    return json.loads(row["snapshot_json"]) if row else None


def _owned(connection, owner_id, round_id):
    row = query_one(connection, "SELECT snapshot_json FROM level_test_rounds WHERE id=? AND owner_id=?",
                    (round_id, owner_id))
    if row is None:
        raise LookupError("레벨테스트를 찾을 수 없어요.")
    return _state(row)


def _list(connection, owner_id):
    return [_state(row) for row in query_all(connection,
        "SELECT snapshot_json FROM level_test_rounds WHERE owner_id=? ORDER BY created_at, id", (owner_id,))]


def _table_exists(connection, name):
    if isinstance(connection, PostgresStore):
        return query_one(connection, "SELECT to_regclass(?) AS relation", (name,))["relation"] is not None
    return query_one(connection, "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)) is not None


def exposed_items(connection, owner_id):
    # 제출 전이라도 학생이 본 레벨테스트 문항은 보충 문제 후보에서 제외
    if not _table_exists(connection, "level_test_rounds"):
        return []
    return [item for record in _list(connection, owner_id) for item in record["items"]]


def _remediation_items(connection, owner_id):
    if not _table_exists(connection, "diagnostic_assessments"):
        return []
    rows = query_all(connection, "SELECT state_json FROM diagnostic_assessments WHERE owner_id=?", (owner_id,))
    return [item for row in rows for item in json.loads(row["state_json"]).get("used", ())]


def _seen_items(connection, owner_id, rounds):
    return [item for record in rounds for item in record["items"]] + _remediation_items(connection, owner_id)


def _summary(state, remediation=None):
    return {
        "id": state["id"],
        "number": state["number"],
        "state": state["state"],
        "unit_id": state["scope"]["unit_id"],
        "scope_label": state["scope"]["label"],
        "answered_count": sum(bool(answer["answer"].strip()) for answer in state["answers"].values()),
        "created_at": state["created_at"],
        "submitted_at": state.get("submitted_at"),
        "score": state.get("score"),
        "remediation": remediation,
    }


def _display_question(text):
    # TeX에서 연속 공백이 사라져 목록 항목이 붙는 현상 방지
    return _INLINE_MATH.sub(lambda match: "$" + _MATH_LIST_GAP.sub(r"\\quad ", match[1]) + "$", text)


def _public(state, remediation=None):
    submitted = state["state"] == "submitted"
    items = []
    for item in state["items"]:
        ident = item["id"]
        info = {
            "id": ident,
            "question_text": _display_question(item["question_text"]),
            "image_url": f"/level-tests/{state['id']}/items/{ident}/image" if item.get("geometry_image") else None,
            **state["answers"][ident],
        }
        # 제출 전 정답과 해설 노출을 막기 위해 서버에서 공개 항목 구분
        if submitted:
            info.update(
                type_name=item["type_name"],
                judgement=state["judgements"][ident],
                expected_answer=item["expected_answer"],
                solution_steps=item["solution_steps"],
                concepts=[{
                    "concept_id": card["concept_id"],
                    "title": card["title"],
                    "definition": card.get("definition", ""),
                    "rules": card.get("rules") or [],
                } for card in item["concepts"]],
                reason=_REASONS[state["reasons"][ident]],
            )
        items.append(info)
    return {**_summary(state, remediation), "items": items}


def _round_response(connection, owner_id, state):
    remediation = None
    if state['state'] == 'submitted':
        remediation = diagnostics.level_test_remediation(connection, owner_id, state['id'])
    return _public(state, remediation)


def _bank(bank_database):
    try:
        return supply.bank_candidates(bank_database)
    except (OSError, sqlite3.Error) as error:
        raise SupplyUnavailable("문제은행을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.") from error


def dashboard(connection, *, owner_id, bank_database):
    rounds = list(reversed(_list(connection, owner_id)))
    progress = query_one(connection, "SELECT unit_id FROM level_test_progress WHERE owner_id=?", (owner_id,))
    try:
        options = policy.scope_options(_bank(bank_database), _seen_items(connection, owner_id, rounds), owner_id)
    except SupplyUnavailable:
        options = policy.scope_options(())
    active = next((record for record in rounds if record["state"] == "in_progress"), None)
    remediations = diagnostics.level_test_remediations(connection, owner_id) if any(
        record['state'] == 'submitted' for record in rounds) else {}
    return {
        "scope_options": options,
        "current_unit_id": progress["unit_id"] if progress else None,
        "active_round": _summary(active) if active else None,
        "results": [_summary(record, remediations.get(record['id']))
                    for record in rounds if record["state"] == "submitted"],
    }


def snapshot(connection, *, owner_id, round_id):
    return _round_response(connection, owner_id, _owned(connection, owner_id, round_id))


def _create(connection, owner_id, request_id, scope, chosen, parent=None):
    if len(chosen) != policy.SIZE:
        raise SupplyUnavailable("이 범위에서 검수된 새 문제 10개를 아직 준비하지 못했어요. 잠시 후 다시 시도해 주세요.")
    ident = str(uuid4())
    items = [item for item, _ in chosen]
    state = {
        "id": ident,
        "series_id": parent["series_id"] if parent else ident,
        "number": parent["number"] + 1 if parent else 1,
        "state": "in_progress",
        "created_at": _now(),
        "scope": scope,
        "policy_version": policy.POLICY_VERSION,
        "target_quotas": policy.NEXT_QUOTAS if parent else policy.FIRST_QUOTAS,
        "items": items,
        "reasons": {item["id"]: reason for item, reason in chosen},
        "answers": {item["id"]: {"answer": "", "version": 0} for item in items},
    }
    with closing(connection.execute(
        """INSERT INTO level_test_rounds(id,owner_id,request_id,series_id,parent_id,state,created_at,snapshot_json)
           VALUES(?,?,?,?,?,?,?,?)""",
        (ident, owner_id, request_id, state["series_id"], parent["id"] if parent else None,
         state["state"], state["created_at"], _json(state)),
    )):
        pass
    return _public(state)


def _requested_round(connection, owner_id, request_id):
    return query_one(connection, """
        SELECT r.parent_id,r.snapshot_json,
               CASE WHEN r.parent_id IS NULL THEN 'start' ELSE 'next' END AS request_kind
        FROM level_test_rounds AS r
        WHERE r.owner_id=? AND r.request_id=?
        UNION ALL
        SELECT r.parent_id,r.snapshot_json,req.request_kind
        FROM level_test_round_requests AS req
        JOIN level_test_rounds AS r ON r.id=req.round_id AND r.owner_id=req.owner_id
        WHERE req.owner_id=? AND req.request_id=?
        """, (owner_id, request_id, owner_id, request_id))


def _remember_request(connection, owner_id, request_id, round_id, kind):
    with closing(connection.execute(
        "INSERT INTO level_test_round_requests(owner_id,request_id,round_id,request_kind) VALUES(?,?,?,?)",
        (owner_id, request_id, round_id, kind),
    )):
        pass


def start(connection, *, owner_id, unit_id, request_id, bank_database):
    scope = policy.resolve_scope(unit_id)
    row = _requested_round(connection, owner_id, request_id)
    if row:
        state = _state(row)
        if row["request_kind"] != "start" or state["scope"]["unit_id"] != unit_id:
            raise ConflictError("같은 요청으로 다른 시험을 시작할 수 없어요.")
        return _round_response(connection, owner_id, state)
    rounds = _list(connection, owner_id)
    # 다른 기기에서 시험을 시작해도 같은 단원의 진행 중인 회차와 답안 재사용
    if active := next((record for record in rounds if record["state"] == "in_progress"), None):
        if active["scope"]["unit_id"] != unit_id:
            raise ConflictError("진행 중인 레벨테스트를 먼저 완료해 주세요.")
        _remember_request(connection, owner_id, request_id, active["id"], "start")
        return _public(active)
    seen = _seen_items(connection, owner_id, rounds)
    chosen = policy.first_items(_bank(bank_database), scope, seen, f"{owner_id}:{unit_id}")
    result = _create(connection, owner_id, request_id, scope, chosen)
    with closing(connection.execute(
        """INSERT INTO level_test_progress(owner_id,unit_id) VALUES(?,?)
           ON CONFLICT(owner_id) DO UPDATE SET unit_id=excluded.unit_id""", (owner_id, unit_id))):
        pass
    return result


def next_context(connection, *, owner_id, round_id, request_id):
    parent = _owned(connection, owner_id, round_id)
    if parent["state"] != "submitted":
        raise ConflictError("현재 시험을 제출한 뒤 다음 문제를 받을 수 있어요.")
    requested = _requested_round(connection, owner_id, request_id)
    if requested:
        if requested["request_kind"] != "next" or requested["parent_id"] != round_id:
            raise ConflictError("같은 요청으로 다른 회차를 만들 수 없어요.")
        return {"existing": _round_response(connection, owner_id, _state(requested)), "known_request": True}
    row = query_one(connection, "SELECT snapshot_json FROM level_test_rounds WHERE owner_id=? AND parent_id=?",
                    (owner_id, round_id))
    if row:
        return {"existing": _round_response(connection, owner_id, _state(row))}
    rounds = _list(connection, owner_id)
    if any(record["state"] == "in_progress" for record in rounds):
        raise ConflictError("진행 중인 레벨테스트를 먼저 완료해 주세요.")
    history = [record for record in rounds if record["series_id"] == parent["series_id"] and record["state"] == "submitted"]
    seen = _seen_items(connection, owner_id, rounds)
    return {"parent": parent, "history": history, "seen": seen}


def choose_next(context, bank_database):
    parent = context["parent"]
    return policy.following_items(_bank(bank_database), parent["scope"], context["history"], context["seen"],
                                  parent["id"], bank_database)


def next_round(connection, *, owner_id, round_id, request_id, chosen):
    context = next_context(connection, owner_id=owner_id, round_id=round_id, request_id=request_id)
    if existing := context.get("existing"):
        if not context.get("known_request"):
            _remember_request(connection, owner_id, request_id, existing["id"], "next")
        return existing
    parent = context["parent"]
    items = [item for item, _ in chosen]
    # 문항 생성 중 다른 화면에서 열어 본 문제가 있는지 저장 직전에 재확인
    if len(policy.fresh_items(items, context["seen"])) != len(items):
        raise ConflictError("새 문항을 준비하는 동안 다른 문제를 열었어요. 다시 시도해 주세요.")
    return _create(connection, owner_id, request_id, parent["scope"], chosen, parent)


def _save(connection, owner_id, state):
    with closing(connection.execute(
        "UPDATE level_test_rounds SET state=?,snapshot_json=? WHERE id=? AND owner_id=?",
        (state["state"], _json(state), state["id"], owner_id),
    )):
        pass


def _put(state, item_id, answer, expected_version):
    saved = state["answers"].get(item_id)
    if saved is None:
        raise LookupError("이 회차에 없는 문항이에요.")
    if saved["answer"] == answer:  # 응답 유실 후 같은 답을 다시 보내도 버전 유지
        return
    if saved["version"] != expected_version:  # 다른 기기에서 먼저 수정한 답 보호
        raise ConflictError("다른 기기에서 답안이 바뀌었어요. 저장된 답을 확인하고 다시 시도해 주세요.")
    saved.update(answer=answer, version=saved["version"] + 1)


def save_answer(connection, *, owner_id, round_id, item_id, answer, expected_version):
    state = _owned(connection, owner_id, round_id)
    if state["state"] != "in_progress":
        raise ConflictError("이미 제출한 회차예요.")
    _put(state, item_id, answer, expected_version)
    _save(connection, owner_id, state)
    return _public(state)


def submit(connection, *, owner_id, round_id, request_id, answers):
    state = _owned(connection, owner_id, round_id)
    if len({entry["item_id"] for entry in answers}) != len(answers):
        raise ValueError("같은 문항의 답안이 중복되었어요.")
    # 제출이 끝난 회차는 재채점 없이 기존 결과를 돌려주고 답안 변경은 거부
    if state["state"] == "submitted":
        if state["submit_request"]["id"] == request_id and state["submit_request"]["answers"] != answers:
            raise ConflictError("이미 처리한 제출 요청의 답안을 바꿀 수 없어요.")
        if any(state["answers"].get(entry["item_id"], {}).get("answer") != entry["answer"]
               for entry in answers):
            raise ConflictError("다른 기기에서 다른 답안으로 이미 제출했어요. 제출 결과를 확인해 주세요.")
        return _round_response(connection, owner_id, state)
    for answer in answers:
        _put(state, **answer)  # 한 문항이라도 충돌하면 채점과 회차 저장 전 중단
    judgements = {item["id"]: supply.judge(item, state["answers"][item["id"]]["answer"]) for item in state["items"]}
    tally = Counter(judgements.values())
    state.update(
        state="submitted",
        submitted_at=_now(),
        judgements=judgements,
        # 미응답은 오답 수에 포함하고 판정 보류는 별도 집계
        score={"correct": tally["correct"], "incorrect": tally["incorrect"] + tally["unanswered"],
               "unanswered": tally["unanswered"], "pending": tally["pending"], "total": len(judgements)},
        submit_request={"id": request_id, "answers": answers},
    )
    # 시험 결과와 추천 연습의 근거를 같은 트랜잭션에서 저장해 누락 방지
    _save(connection, owner_id, state)
    remediation = diagnostics.register_level_test(connection, owner_id=owner_id, round_state=state)
    return _public(state, remediation)


def image(connection, *, owner_id, round_id, item_id):
    from app.tutor.geometry_assets import geometry_image

    state = _owned(connection, owner_id, round_id)
    item = next((item for item in state["items"] if item["id"] == item_id), None)
    if not item or not (asset := item.get("geometry_image")):
        raise LookupError("이 문항의 그림을 찾을 수 없어요.")
    try:
        return geometry_image(asset["question_id"], asset["sha256"])
    except (OSError, ValueError, KeyError) as error:
        raise LookupError("이 문항의 그림을 읽을 수 없어요.") from error
