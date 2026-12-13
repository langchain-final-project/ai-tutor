"""Compatibility entry point: all activities use the unified learning cycle."""
from app.db.solution_records import solution_connection
from app.db import learning_paths


def open_review(database, *, path_id, owner_id, expected_revision, bank_database):
    with solution_connection(database, write=True) as connection:
        learning_paths.unify_review_policy(connection)
        return learning_paths.advance(connection, path_id=path_id, owner_id=owner_id,
            expected_revision=expected_revision, bank_database=bank_database)
