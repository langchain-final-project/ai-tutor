"""유형 후보와 선택을 확인된 학생 입력 버전에 연결해 보관한다."""

import hashlib
import json
from pathlib import Path


SCOPE_KEY = "middle1-semester1-unit03"


def ensure_type_match_schema(connection):
    schema = (Path(__file__).resolve().parents[2] / "migrations/007_problem_input_type_matches.sqlite.sql").read_text(encoding="utf-8")
    for statement in schema.split(";"):
        if statement.strip():
            connection.execute(statement)


def load_type_match(connection, input_version_id, *, scope_key=None):
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='problem_input_type_matches'").fetchone():
        return None
    sql = "SELECT result_json FROM problem_input_type_matches WHERE input_version_id=?"
    parameters = [input_version_id]
    if scope_key is not None:
        sql += " AND scope_key=?"
        parameters.append(scope_key)
    row = connection.execute(sql + " ORDER BY id DESC LIMIT 1", parameters).fetchone()
    return json.loads(row[0]) if row else None


def save_type_match(connection, latest, result):
    result = {**result, "input_version_number": latest["version_number"]}
    scope = result.get("scope") or {}
    grade, semester, unit = scope.get("grade"), scope.get("semester"), scope.get("unit_code")
    key = f"middle{grade}-semester{semester}-unit{unit}" if grade in {1, 2, 3} and semester in {1, 2} and isinstance(unit, str) and unit.isdigit() else "problem-bank-all"
    connection.execute(
        "INSERT INTO problem_input_type_matches(input_version_id,scope_key,input_sha256,result_json) VALUES(?,?,?,?)",
        (latest["id"], key, hashlib.sha256(latest["content_text"].encode()).hexdigest(),
         json.dumps(result, ensure_ascii=False, allow_nan=False)),
    )
    return result


def load_type_matches(connection, input_version_ids):
    """Read the newest classification per input in one history-page query."""
    ids = tuple(set(input_version_ids))
    if not ids or not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='problem_input_type_matches'").fetchone():
        return {}
    placeholders = ','.join('?' for _ in ids)
    rows = connection.execute(f'''SELECT input_version_id,result_json FROM problem_input_type_matches
        WHERE id IN (SELECT MAX(id) FROM problem_input_type_matches
                     WHERE input_version_id IN ({placeholders}) GROUP BY input_version_id)''', ids).fetchall()
    return {row[0]: json.loads(row[1]) for row in rows}
