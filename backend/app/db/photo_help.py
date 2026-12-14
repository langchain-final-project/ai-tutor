"""Reserve, reuse and record photo help for an authorized source revision."""

from contextlib import closing
from hashlib import sha256
import json
import time
from uuid import uuid4

from app.db.student_store import query_all, query_one


# SOL may spend up to 180 seconds each on input counting and generation.
# Allow a further minute for slot acquisition, image loading and persistence.
# A failed request releases the lease immediately. Expiry recovers abandoned work.
EXPLANATION_LEASE_SECONDS = 2 * 180 + 60


def ensure_schema(connection):
    with closing(connection.execute("""
        CREATE TABLE IF NOT EXISTS problem_photo_help (
            submission_id BIGINT NOT NULL REFERENCES problem_submissions(id),
            revision_key TEXT NOT NULL,
            input_version_number BIGINT NOT NULL CHECK (input_version_number >= 0),
            target_choice_id TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('hint', 'explain')),
            lease_token TEXT NOT NULL,
            lease_expires_at BIGINT NOT NULL,
            message TEXT,
            PRIMARY KEY (submission_id, revision_key, target_choice_id, mode)
        )
    """)):
        pass


def reserve(connection, *, submission_id, revision, version, choice, mode, cache_variant=None):
    """The caller authorizes the source and holds the existing record write lock."""
    source_digest = sha256(json.dumps(revision, sort_keys=True, default=str).encode()).hexdigest()
    revision_key = f'{source_digest}:{cache_variant}' if cache_variant else source_digest
    key = (submission_id, revision_key, choice or '', mode)
    previous = query_one(connection, '''SELECT message,lease_expires_at FROM problem_photo_help
        WHERE submission_id=? AND revision_key=? AND target_choice_id=? AND mode=?''', key)
    now = int(time.time())
    if previous and previous['message'] is not None:
        return None, previous['message']
    if previous and previous['lease_expires_at'] > now:
        return None, None
    lease = uuid4().hex
    lease_seconds = EXPLANATION_LEASE_SECONDS if mode == 'explain' else 120
    with closing(connection.execute('''INSERT INTO problem_photo_help
        (submission_id,revision_key,target_choice_id,mode,input_version_number,lease_token,lease_expires_at)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT (submission_id,revision_key,target_choice_id,mode) DO UPDATE SET
        lease_token=excluded.lease_token,lease_expires_at=excluded.lease_expires_at''',
        (*key, version or 0, lease, now + lease_seconds))):
        pass
    return (*key, lease), None


def finish(connection, reservation, message):
    with closing(connection.execute('''UPDATE problem_photo_help SET message=?
        WHERE submission_id=? AND revision_key=? AND target_choice_id=? AND mode=?
        AND lease_token=? AND message IS NULL''', (message, *reservation))) as cursor:
        return cursor.rowcount == 1


def release(connection, reservation):
    with closing(connection.execute('''DELETE FROM problem_photo_help
        WHERE submission_id=? AND revision_key=? AND target_choice_id=? AND mode=?
        AND lease_token=? AND message IS NULL''', reservation)):
        pass


def session_counts(connection, session_ids):
    """Count deliveries for an already owner-checked page in one round trip."""
    if not session_ids:
        return {}
    placeholders = ','.join('?' for _ in session_ids)
    rows = query_all(connection, f"""
        SELECT t.id, COUNT(CASE WHEN h.mode='hint' THEN 1 END) AS hints,
            COUNT(DISTINCT CASE WHEN h.mode='explain' THEN SUBSTR(h.revision_key,1,64) || ':' || h.target_choice_id END) AS explanations
        FROM tutor_sessions t LEFT JOIN problem_photo_help h ON h.submission_id=t.submission_id
            AND h.message IS NOT NULL
            AND ((h.target_choice_id='' AND h.input_version_number<=CAST(json_extract(t.problem_json,'$.input_version_number') AS BIGINT))
              OR (h.target_choice_id=COALESCE(json_extract(t.problem_json,'$.target_choice_id'),'')
                  AND h.input_version_number=CAST(json_extract(t.problem_json,'$.input_version_number') AS BIGINT)))
        WHERE t.id IN ({placeholders}) GROUP BY t.id""", session_ids)
    return {row['id']: row for row in rows}


def apply_assistance(connection, problem, state, *, counts=None):
    """Merge successful deliveries once per state, including pre-OCR whole-photo help."""
    if problem.get('input_kind') != 'photo' or problem.get('attempt_mode', 'practice') != 'practice':
        return state
    number = problem['input_version_number']
    # Every variant shares the original 64-character source digest. A regenerated
    # explanation for the same source and choice must not increment assistance.
    counts = counts or query_one(connection, '''SELECT
        COUNT(CASE WHEN mode='hint' THEN 1 END) AS hints,
        COUNT(DISTINCT CASE WHEN mode='explain' THEN SUBSTR(revision_key, 1, 64) || ':' || target_choice_id END) AS explanations
        FROM problem_photo_help WHERE submission_id=? AND message IS NOT NULL
        AND ((target_choice_id='' AND input_version_number<=?)
          OR (target_choice_id=? AND input_version_number=?))''',
        (problem['submission_id'], number, problem.get('target_choice_id') or '', number))
    hints, explanations = counts['hints'], counts['explanations']
    new_hints = hints - state.get('photo_hint_count', 0)
    if new_hints <= 0 and explanations <= state.get('photo_explanations_viewed', 0):
        return state
    help_level = max(state['help_level'], 3 if explanations else 1)
    return {**state, 'assisted': True, 'independent_verified': False, 'needs_independent_check': True,
            'photo_hint_count': hints, 'photo_explanations_viewed': explanations,
            'hint_count': state['hint_count'] + max(0, new_hints), 'help_level': help_level,
            'max_help_level': max(state['max_help_level'], help_level),
            'learning_status': 'solved_with_help' if state['solved'] else state['learning_status']}
