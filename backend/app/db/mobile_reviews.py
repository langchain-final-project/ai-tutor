"""Read-only view of the shared learning path for existing mobile clients."""

from app.db import learning_paths as paths
from app.db.solution_records import ConflictError

POLICY = 'mobile-review-1-3-7-v3'
_VERIFIED_CODES = {'independent_pass', 'review_pass'}


def _verified(activity):
    return (
        activity['status'] == 'completed'
        and (
            (activity['outcome'].get('code') in _VERIFIED_CODES
             and activity['outcome'].get('independent_verified') is True)
            or (activity['mode'] == 'review'
                and activity['outcome'].get('code') == 'review_assisted_complete'
                and activity['outcome'].get('verified_complete') is True)
        )
    )


def view(path, history):
    maximum = len(paths.REVIEW_INTERVALS)
    completed = path['review_count'] >= maximum
    last = next((item for item in reversed(history) if _verified(item)), None)
    statuses = {'review_due': 'review_due', 'review': 'review_active'}
    return {
        'status': 'completed' if completed else statuses.get(path['phase'], 'learning'),
        'review_count': path['review_count'],
        'due_at': None if completed else path['review_due_at'],
        'pending_session_id': None,
        'last_completed_session_id': last['session_id'] if last else None,
        'completed_at': last['completed_at'] if completed and last else None,
        'policy_version': POLICY,
        'max_reviews': maximum,
    }


def adopt(connection, *, path_id, owner_id, bank_database):
    path = paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database)
    if path['status'] == 'source_changed':
        raise ConflictError('원본 문제가 변경되어 새 학습 경로에서 시작해야 해요.')
    return path


def finish(connection, *, path_id, owner_id, expected_revision, expected_session_id, bank_database):
    path = paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database)
    from app.tutor.review_planner import POLICY
    if path['policy_version'] == POLICY and expected_revision <= path['revision'] and any(
        item['session_id'] == expected_session_id and item['status'] == 'completed' and item['outcome'].get('review_passed') is True
        for item in path['history']
    ):
        return path  # Acknowledge the saved completion; never advance a second time.
    if expected_revision <= path['revision'] and any(
        item['session_id'] == expected_session_id and _verified(item) for item in path['history']
    ):
        return path
    raise ConflictError('도움 없이 푼 현재 풀이가 확인되면 복습이 자동으로 예약돼요.')
