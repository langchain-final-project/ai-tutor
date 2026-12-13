"""Administrator views and corrections; student input versions stay intact."""

import json
from copy import deepcopy

from app.admin_ocr_document import editing_document
from app.admin_ocr_sections import FULL_SCOPE, recognized_sections
from app.db.student_store import PostgresStore
from app.db.submissions import get_uploaded_photo


_REVIEW_QUERY = """
WITH versions AS (
    SELECT s.id, s.owner_id, s.created_at, p.original_filename, student.name AS student_name,
           candidate.classification_status AS candidate_status,
           type_match.result_json AS type_match_json,
           original.content_text AS recognized_equation,
           current.content_text AS confirmed_equation,
           current.version_number, current.confirmed_at,
           original.source_ocr_result_id AS selected_ocr_result_id,
           latest_ocr.id AS last_ocr_result_id,
           CASE WHEN original.id IS NULL AND latest_ocr.status = 'failed' THEN 'failed' ELSE 'pending' END AS status,
           correction.content_text AS admin_corrected_text,
           COALESCE(correction.revision, 0) AS admin_revision,
           correction.corrected_at AS admin_corrected_at,
           reviewer.name AS admin_corrected_by,
           CASE WHEN correction.revision IS NULL
                     OR correction.source_input_version_id = current.id
                     OR (correction.source_input_version_id IS NULL AND current.id IS NULL)
                 THEN 0 ELSE 1 END AS admin_correction_stale,
           CASE WHEN original.id IS NULL OR current.id IS NULL THEN NULL
                WHEN original.content_text = current.content_text THEN 0 ELSE 1 END AS is_modified,
           CASE WHEN EXISTS (
               SELECT 1 FROM problem_input_versions edited
               WHERE edited.submission_id = s.id AND edited.origin = 'student'
           ) THEN 1 ELSE 0 END AS has_student_edit
    FROM problem_submissions s
    JOIN uploaded_problems p ON p.id = s.uploaded_problem_id
    LEFT JOIN problem_bank_candidates candidate ON candidate.submission_id = s.id
    LEFT JOIN users student ON student.id = s.owner_id
    LEFT JOIN problem_ocr_results latest_ocr ON latest_ocr.id = (
        SELECT MAX(attempt.id) FROM problem_ocr_results attempt WHERE attempt.uploaded_problem_id = p.id
    )
    LEFT JOIN problem_input_versions original ON original.submission_id = s.id
        AND original.origin = 'ocr' AND original.version_number = 1
    LEFT JOIN problem_input_versions current ON current.submission_id = s.id
        AND current.version_number = (
            SELECT MAX(v.version_number) FROM problem_input_versions v WHERE v.submission_id = s.id
        )
    LEFT JOIN problem_input_type_matches type_match ON type_match.id = (
        SELECT MAX(m.id) FROM problem_input_type_matches m WHERE m.input_version_id = current.id
    )
    LEFT JOIN admin_ocr_corrections correction ON correction.submission_id = s.id
        AND correction.revision = (
            SELECT MAX(c.revision) FROM admin_ocr_corrections c WHERE c.submission_id = s.id
        )
    LEFT JOIN users reviewer ON reviewer.id = correction.reviewer_id
    WHERE s.input_kind = 'photo'
)
"""


def _review(row):
    result = dict(row)
    stored_match = result.pop('type_match_json', None)
    result['type_match'] = (
        json.loads(stored_match) if isinstance(stored_match, str) else stored_match
    ) if result['confirmed_at'] else None
    result['review_id'] = str(result.pop('id'))
    result['is_modified'] = None if result['is_modified'] is None else bool(result['is_modified'])
    result['has_student_edit'] = bool(result['has_student_edit'])
    result['status'] = result.get('status', 'pending')
    result['failure_code'] = 'ocr_failed' if result['status'] == 'failed' else None
    result.pop('selected_ocr_result_id', None)
    result.pop('last_ocr_result_id', None)
    result['admin_correction_stale'] = bool(result['admin_correction_stale'])
    result.pop('owner_id', None)
    return result


def _read_rows(connection, sql, parameters):
    cursor = connection.execute(sql, parameters)
    try:
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        cursor.close()


def list_ocr_reviews(connection, *, modified=None, cursor=None, page_size, status=None,
                     q='', date_from=None, date_until=None, sort='newest', candidate_status=None):
    conditions, parameters = [], []
    if candidate_status is not None:
        conditions.append('candidate_status = ?')
        parameters.append(candidate_status)
    if status is not None:
        conditions.append('status = ?')
        parameters.append(status)
    if modified is not None:
        conditions.append('is_modified = ?')
        parameters.append(int(modified))
    if q.strip():
        # Treat SQL LIKE metacharacters as literal name characters.
        escaped = q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        conditions.append("LOWER(student_name) LIKE LOWER(?) ESCAPE '\\'")
        parameters.append('%' + escaped + '%')
    if date_from is not None:
        conditions.append('created_at >= ?')
        parameters.append(date_from)
    if date_until is not None:
        conditions.append('created_at < ?')
        parameters.append(date_until)
    if sort not in ('newest', 'oldest'):
        raise ValueError('정렬 조건을 확인해 주세요.')
    def where_clause():
        return ' WHERE ' + ' AND '.join(conditions) if conditions else ''
    if cursor is not None:
        anchor_where = where_clause() + (' AND ' if conditions else ' WHERE ') + 'id = ?'
        anchor = _read_rows(connection,
            _REVIEW_QUERY + ' SELECT id, created_at FROM versions' + anchor_where, (*parameters, cursor))
        if not anchor:
            raise ValueError('목록이 변경되었습니다. 검색 조건을 다시 적용해 주세요.')
        comparison = '<' if sort == 'newest' else '>'
        conditions.append(f'(created_at {comparison} ? OR (created_at = ? AND id {comparison} ?))')
        parameters.extend((anchor[0]['created_at'], anchor[0]['created_at'], cursor))
    direction = 'DESC' if sort == 'newest' else 'ASC'
    rows = _read_rows(connection,
        _REVIEW_QUERY + ' SELECT * FROM versions' + where_clause()
        + f' ORDER BY created_at {direction}, id {direction} LIMIT ?',
        (*parameters, page_size + 1),
    )
    items = [_review(row) for row in rows[:page_size]]
    return {'items': items, 'next_cursor': items[-1]['review_id'] if len(rows) > page_size else None}


def _model_attempts(ocr_result_id, raw, stored_status):
    hybrid = raw.get('hybrid_transcription') or {}
    records = [(name, hybrid[name]) for name in ('qwen', 'omniedu') if isinstance(hybrid.get(name), dict)]
    if not records:
        records = [('qwen' if raw.get('trained_transcription') else 'ocr', {
            'status': raw.get('status', stored_status), 'transcription': raw.get('trained_transcription'),
            'regions': raw.get('regions', []), 'issues': raw.get('issues', []),
            'text': raw.get('raw_text') or raw.get('text'),
        })]
    result = []
    for provider, record in records:
        regions = record.get('regions') or []
        transcript = record.get('transcription') or {}
        text = transcript.get('raw_text') or record.get('text') or '\n'.join(
            region.get('text', '') for region in regions)
        status = record.get('status') or (
            'needs_review' if isinstance(transcript.get('sections'), dict) and transcript.get('format_valid') is not False else stored_status)
        result.append({'ocr_result_id': ocr_result_id, 'provider': provider,
            'model': record.get('model') or provider,
            'status': 'completed' if status in ('needs_review', 'completed') else 'failed',
            'finish_reasons': list(dict.fromkeys(r['finish_reason'] for r in regions if r.get('finish_reason'))),
            'issues': record.get('issues') or [], 'text': text[:24000]})
    return result


def get_ocr_review_detail(connection, review_id):
    rows = _read_rows(connection, _REVIEW_QUERY + ' SELECT * FROM versions WHERE id = ?', (review_id,))
    if not rows:
        raise LookupError('검토할 사진 문제가 없습니다.')
    row = rows[0]
    result = _review(row)
    attempts = _read_rows(connection, '''
        SELECT o.id, o.model_name, o.model_version, o.pipeline_version, o.status,
               o.ocr_text, o.equation_latex, o.figure_text, o.raw_response_json,
               o.error_message, o.created_at
        FROM problem_submissions s
        JOIN problem_ocr_results o ON o.uploaded_problem_id = s.uploaded_problem_id
        WHERE s.id = ? ORDER BY o.created_at, o.id
    ''', (review_id,))
    student_source_id = row['selected_ocr_result_id']
    source_id = student_source_id or (
        row['last_ocr_result_id'] if row['recognized_equation'] is None else None
    )
    selected = next((attempt for attempt in attempts if attempt['id'] == source_id), None)
    raw = json.loads(selected['raw_response_json'] or '{}') if selected else {}
    result['recognized_sections'] = recognized_sections(raw, row['recognized_equation'])
    result['reviewed_sections'] = None
    result['reviewed_sample'] = None
    result['ocr_training_available'] = False
    result['ocr_model_attempts'] = [
        model for attempt in attempts[-20:]
        for model in _model_attempts(
            attempt['id'], json.loads(attempt['raw_response_json'] or '{}'), attempt['status'])
    ]
    if result['status'] == 'failed':
        reasons = {reason for attempt in result['ocr_model_attempts'] if attempt['ocr_result_id'] == source_id
                   for reason in attempt['finish_reasons']}
        result['failure_code'] = ('both_models_failed' if (raw.get('hybrid_transcription') or {}).get('status') == 'failed'
                                  else 'repetition' if 'repetition' in reasons
                                  else 'output_truncated' if 'length' in reasons else 'ocr_failed')

    for attempt in attempts:
        attempt['id'] = str(attempt['id'])
    result['ocr_source'] = selected
    result['ocr_source_is_student_basis'] = bool(student_source_id and selected)
    result['ocr_attempts'] = attempts
    result['ocr_document'] = editing_document(selected) if selected else {
        'schema_version': 'ocr-document-v1', 'body': '', 'blocks': [],
    }
    history = _read_rows(connection, '''
        SELECT c.revision, c.content_text, c.corrected_at, reviewer.name AS corrected_by,
               d.source_ocr_result_id, d.document_json
        FROM admin_ocr_corrections c
        LEFT JOIN admin_ocr_documents d ON d.submission_id = c.submission_id AND d.revision = c.revision
        LEFT JOIN users reviewer ON reviewer.id = c.reviewer_id
        WHERE c.submission_id = ? ORDER BY c.revision DESC
    ''', (review_id,))
    for row in history:
        row['document'] = json.loads(row.pop('document_json')) if row.get('document_json') else None
        row.pop('document_json', None)
        if row['source_ocr_result_id'] is not None:
            row['source_ocr_result_id'] = str(row['source_ocr_result_id'])
    result['admin_correction_history'] = history
    result['admin_correction_document'] = history[0]['document'] if history else None
    result['admin_ocr_source_stale'] = bool(history and history[0]['document'] is not None
        and history[0]['source_ocr_result_id'] != (selected['id'] if selected else None))

    # Before the explicit v2 migration (and in SQLite previews), comparison still works.
    if isinstance(connection, PostgresStore):
        ready = connection.execute("""SELECT 1 FROM information_schema.columns
            WHERE table_schema='didgo_app' AND table_name='ocr_training_samples'
              AND column_name='reviewed_sections'""").fetchone()
        if ready:
            result['ocr_training_available'] = True
            saved = _read_rows(connection, """
                SELECT t.id, t.status, t.target_scope, t.reviewed_sections, t.final_text
                FROM ocr_training_samples t
                JOIN problem_input_versions v ON v.id = t.source_input_version_id
                WHERE t.submission_id = ? AND v.version_number = ?
                ORDER BY CASE WHEN t.target_scope = 'hybrid_full_transcription' THEN 0 ELSE 1 END,
                         t.reviewed_at DESC, t.id DESC LIMIT 1
            """, (review_id, row["version_number"]))
            if saved:
                snapshot = saved[0]
                result["reviewed_sample"] = {"sample_id": str(snapshot["id"]),
                    "status": snapshot["status"], "target_scope": snapshot["target_scope"]}
                if snapshot["target_scope"] == FULL_SCOPE:
                    payload = snapshot["reviewed_sections"]
                    result["reviewed_sections"] = json.loads(payload) if isinstance(payload, str) else payload
                else:
                    result["reviewed_body"] = snapshot["final_text"]
    return result


def get_ocr_review_photo(connection, review_id):
    rows = _read_rows(connection,
        "SELECT owner_id FROM problem_submissions WHERE id = ? AND input_kind = 'photo'", (review_id,),
    )
    if not rows:
        raise LookupError('검토할 사진 문제가 없습니다.')
    return get_uploaded_photo(connection, submission_id=review_id, owner_id=rows[0]['owner_id'])


class AdminCorrectionConflict(ValueError):
    pass


def save_ocr_correction(connection, *, review_id, content_text, reviewer_id,
                        expected_version_number, expected_admin_revision,
                        correction_document=None, expected_ocr_result_id=None):
    """Call inside a write transaction; append a revision without changing student data."""
    current = get_ocr_review_detail(connection, review_id)
    if (current['version_number'] != expected_version_number
            or current['admin_revision'] != expected_admin_revision):
        raise AdminCorrectionConflict('학생 입력 또는 관리자 수정본이 변경되었습니다. 최신 내용을 다시 확인해 주세요.')
    source_id = current['ocr_source']['id'] if current['ocr_source'] else None
    if correction_document is not None and source_id != expected_ocr_result_id:
        raise AdminCorrectionConflict('기준 OCR 결과가 변경되었습니다. 최신 AI 인식 결과를 다시 확인해 주세요.')
    if correction_document is None and current['admin_correction_document'] is not None:
        if current['admin_ocr_source_stale']:
            raise AdminCorrectionConflict('기준 OCR이 변경되었습니다. 전체 교정 문서를 다시 확인해 주세요.')
        # An older text-only client must not silently discard a newer admin's
        # table/figure/graph corrections. Preserve those blocks in the revision.
        correction_document = deepcopy(current['admin_correction_document'])
        correction_document['body'] = content_text
    if not content_text.strip():
        raise ValueError('수정할 문제 내용을 입력해 주세요.')
    source = _read_rows(connection,
        'SELECT id FROM problem_input_versions WHERE submission_id = ? AND version_number = ?',
        (review_id, expected_version_number)) if expected_version_number is not None else []
    cursor = connection.execute('''
        INSERT INTO admin_ocr_corrections (
            submission_id, revision, source_input_version_id, content_text, reviewer_id
        ) VALUES (?, ?, ?, ?, ?)
    ''', (review_id, expected_admin_revision + 1, source[0]['id'] if source else None,
          content_text, reviewer_id))
    cursor.close()
    if correction_document is not None:
        cursor = connection.execute('''
            INSERT INTO admin_ocr_documents (submission_id, revision, source_ocr_result_id, document_json)
            VALUES (?, ?, ?, ?)
        ''', (review_id, expected_admin_revision + 1, source_id,
              json.dumps(correction_document, ensure_ascii=False, allow_nan=False)))
        cursor.close()
    return get_ocr_review_detail(connection, review_id)
