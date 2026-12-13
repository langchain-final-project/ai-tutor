"""Prepare images outside transactions and open one owned, due review attempt."""
from app.db.solution_records import ConflictError, solution_connection
from app.db import tutor_sessions, learning_paths as paths, help_reviews
from app.tutor.review_planner import POLICY


def open_review(database, *, path_id, owner_id, expected_revision, bank_database):
    with solution_connection(database) as connection:
        path = paths._owned(connection, path_id, owner_id)
        current = paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database)
        if not is_current_source(connection, path, owner_id):
            raise ConflictError('원본 문제가 바뀌어 복습을 새로 확인해야 해요.')
        if current['active_session_id']:
            return current
        if path['revision'] != expected_revision or not current['next_action']['available']:
            raise ConflictError(current['next_action']['reason'])
        source = tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id)
        item = help_reviews._candidate(connection, path, source, owner_id, bank_database)
        goal = current['review_goal']
    content = r2_asset = package = None
    if item['kind'] == 'bank':
        from app.tutor.bank_assets import question_image
        from app.student_photo_r2 import R2PhotoStore
        from app.ocr.problem_package import build_problem_package
        content = question_image(item['question_id'])
        store = R2PhotoStore.from_env()
        r2_asset = store.put(content, 'image/png') if store else None
        result = {'status': 'needs_review', 'text': item['question_text'], 'rotation_ccw': 0, 'issues': [],
            'bank_reference': {'source_session_id': path['source_session_id'], 'question_id': item['question_id'],
                              'type_code': path['type_code'], 'type_name': path['type_name'], 'source': 'problem_bank_label'}}
        package = build_problem_package(content, result, package_id=f'help-review-{path_id}-{item["question_id"]}')
        package.update(origin='problem_bank', bank_reference=result['bank_reference'])
        result['problem_package'] = package
    with solution_connection(database, write=True) as connection:
        path = paths._owned(connection, path_id, owner_id)
        if not is_current_source(connection, path, owner_id):
            raise ConflictError('원본 문제가 바뀌어 복습을 새로 확인해야 해요.')
        current = paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database)
        if current['active_session_id']:
            return current
        if path['revision'] != expected_revision or not current['next_action']['available']:
            raise ConflictError('복습 상태가 변경됐어요. 목록을 다시 확인해 주세요.')
        # Another tab may have practiced the prepared item during image loading.
        chosen = help_reviews._candidate(connection, path, tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id), owner_id, bank_database)
        if not chosen or chosen.get('question_id', chosen.get('id')) != item.get('question_id', item.get('id')):
            raise ConflictError('새 복습 문항을 다시 확인해 주세요.')
        from app.db.submissions import create_photo_submission, create_initial_input_version, record_ocr_attempt, create_text_submission, confirm_input_version
        if item['kind'] == 'bank':
            submitted = create_photo_submission(connection, owner_id=owner_id,
                original_filename=f'help-review-{path_id}-{path["review_count"]+1}-{item["question_id"]}',
                mime_type='image/png', image_content=content, r2_asset=r2_asset)
            ocr_id = record_ocr_attempt(connection, submission_id=submitted['submission_id'], owner_id=owner_id,
                model_name='problem-bank-labels', pipeline_version=POLICY, result=result)
            create_initial_input_version(connection, submission_id=submitted['submission_id'], owner_id=owner_id, ocr_result_id=ocr_id)
            target = item['question_text']
            question_id = item['question_id']
        else:
            target = item['target_text']
            submitted = create_text_submission(connection, owner_id=owner_id, content_text=target)
            question_id = item['source_question_id']
        confirm_input_version(connection, submission_id=submitted['submission_id'], owner_id=owner_id, expected_version_number=1)
        cursor = connection.execute('''INSERT INTO learning_activities
            (path_id,catalog_item_id,source_question_id,question_text,target_text,mode,is_new_question,selection_reason,outcome_json)
            VALUES(?,?,?,?,?,'review',1,?,?)''', (path_id, item.get('id') or 'bank:' + question_id, question_id,
            item.get('question_text', target), target, goal['description'], paths._json({'code': 'pending'})))
        activity_id = cursor.lastrowid
        context = {'path_id': path_id, 'activity_id': activity_id, 'mode': 'review', 'type_code': path['type_code'],
                   'type_name': path['type_name'], 'review_policy': POLICY, 'review_goal': goal,
                   'review_round': path['review_count'] + 1}
        session = tutor_sessions.create(connection, owner_id=owner_id, submission_id=submitted['submission_id'],
            expected_input_version_number=1, target_text=target, learning_context=context,
            bank_practice=item['kind'] == 'bank', geometry_image=item.get('geometry_image'), bank_database=bank_database)
        connection.execute('UPDATE learning_activities SET session_id=? WHERE id=?', (session['id'], activity_id))
        connection.execute("UPDATE learning_paths SET phase='review',current_activity_id=?,revision=revision+1,updated_at=? WHERE id=?",
            (activity_id, paths._stamp(paths._now()), path_id))
        return paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database)


def is_current_source(connection, path, owner_id):
    return tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id)['is_current']
