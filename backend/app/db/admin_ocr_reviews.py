"""Read-only administrator views of photo submissions and input versions."""

from app.db.submissions import get_uploaded_photo


_REVIEW_QUERY = """
WITH versions AS (
    SELECT s.id, s.owner_id, s.created_at, p.original_filename, student.name AS student_name,
           original.content_text AS recognized_equation,
           current.content_text AS confirmed_equation,
           current.version_number, current.confirmed_at,
           CASE WHEN original.id IS NULL OR current.id IS NULL THEN NULL
                WHEN original.content_text = current.content_text THEN 0 ELSE 1 END AS is_modified,
           CASE WHEN EXISTS (
               SELECT 1 FROM problem_input_versions edited
               WHERE edited.submission_id = s.id AND edited.origin = 'student'
           ) THEN 1 ELSE 0 END AS has_student_edit
    FROM problem_submissions s
    JOIN uploaded_problems p ON p.id = s.uploaded_problem_id
    LEFT JOIN users student ON student.id = s.owner_id
    LEFT JOIN problem_input_versions original ON original.submission_id = s.id
        AND original.origin = 'ocr' AND original.version_number = 1
    LEFT JOIN problem_input_versions current ON current.submission_id = s.id
        AND current.version_number = (
            SELECT MAX(v.version_number) FROM problem_input_versions v WHERE v.submission_id = s.id
        )
    WHERE s.input_kind = 'photo'
)
"""


def _review(row):
    result = dict(row)
    result['review_id'] = str(result.pop('id'))
    result['is_modified'] = None if result['is_modified'] is None else bool(result['is_modified'])
    result['has_student_edit'] = bool(result['has_student_edit'])
    result['status'] = 'pending'
    result['failure_code'] = None
    result.pop('owner_id', None)
    return result


def _read_rows(connection, sql, parameters):
    cursor = connection.execute(sql, parameters)
    try:
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        cursor.close()


def list_ocr_reviews(connection, *, modified=None, cursor=None, page_size,
                     q='', date_from=None, date_until=None, sort='newest'):
    conditions, parameters = [], []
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


def get_ocr_review_detail(connection, review_id):
    rows = _read_rows(connection, _REVIEW_QUERY + ' SELECT * FROM versions WHERE id = ?', (review_id,))
    if not rows:
        raise LookupError('검토할 사진 문제가 없습니다.')
    return _review(rows[0])


def get_ocr_review_photo(connection, review_id):
    rows = _read_rows(connection,
        "SELECT owner_id FROM problem_submissions WHERE id = ? AND input_kind = 'photo'", (review_id,),
    )
    if not rows:
        raise LookupError('검토할 사진 문제가 없습니다.')
    return get_uploaded_photo(connection, submission_id=review_id, owner_id=rows[0]['owner_id'])
