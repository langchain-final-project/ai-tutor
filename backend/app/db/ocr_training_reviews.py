"""수정 후 확인 완료한 자료의 자동 수집·집계. 학습·모델 교체는 실행하지 않는다."""

from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path, PureWindowsPath
import re
import unicodedata

from .submissions import get_submission
from app.tutor.unit_type_matcher import canonical, template

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
MANIFEST_RELATIVE = Path('data/finetune/experiments/m1_shared_v2/manifest.json')


def default_manifest():
    candidate = ROOT / MANIFEST_RELATIVE
    # beta Git worktree는 기본 작업 폴더의 공통 검수 분할을 사용한다.
    marker = ROOT / '.git'
    if not candidate.is_file() and marker.is_file():
        gitdir = Path(marker.read_text(encoding='utf-8').strip().split('gitdir: ', 1)[1])
        if not gitdir.is_absolute():
            gitdir = ROOT / gitdir
        common_file = gitdir / 'commondir'
        if common_file.is_file():
            common = (gitdir / common_file.read_text(encoding='utf-8').strip()).resolve()
            shared = common.parent / MANIFEST_RELATIVE
            if shared.is_file():
                candidate = shared
    return candidate


DEFAULT_MANIFEST = default_manifest()


def ensure_training_review_schema(connection):
    schema = (ROOT / 'backend/migrations/011_ocr_training_reviews.sqlite.sql').read_text(encoding='utf-8')
    for statement in schema.split(';'):
        if statement.strip():
            connection.execute(statement)


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def filename_alias(filename):
    name = unicodedata.normalize('NFKC', PureWindowsPath(filename).stem).casefold()
    name = re.sub(r'^0[1-6](?=[^\d])', '', name)
    return re.sub(r'(?<=[_-])\d+$', lambda match: str(int(match.group())), name)


@lru_cache(maxsize=8)
def _manifest_samples(path, modified):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    return data['samples']


def manifest_samples(path=DEFAULT_MANIFEST):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('평가 전용 문제의 분할 manifest를 찾지 못했습니다. 서버 설정을 확인해 주세요.')
    return _manifest_samples(str(path), path.stat().st_mtime_ns)


def reserved_shapes(manifest):
    """이름을 바꾼 재촬영본도 평가 문제와 같은 본문 형태이면 보수적으로 제외한다."""
    shapes = set()
    for sample in manifest_samples(manifest):
        if sample['split'] == 'train':
            continue
        for parent in Path(manifest).resolve().parents:
            label = parent / sample['label']
            if label.is_file():
                raw = label.read_text(encoding='utf-8-sig')
                if '[본문과 선택지]' in raw:
                    body = raw.split('[본문과 선택지]', 1)[1].split('[표]', 1)[0].strip()
                    if body:
                        shapes.add(template(body))
                break
    return shapes


def source_row(connection, submission_id, owner_id):
    current = get_submission(connection, submission_id=submission_id, owner_id=owner_id)
    cursor = connection.execute('''SELECT v.id AS input_version_id,v.version_number,v.origin,v.confirmed_at,
        v.content_text,o.ocr_text,o.status AS ocr_status,o.raw_response_json,
        p.original_filename,p.image_sha256
        FROM problem_input_versions v
        JOIN problem_submissions s ON s.id=v.submission_id
        JOIN uploaded_problems p ON p.id=s.uploaded_problem_id
        JOIN problem_ocr_results o ON o.id=v.source_ocr_result_id
        WHERE s.id=? AND s.owner_id=?
        AND v.id=(SELECT latest.id FROM problem_input_versions latest WHERE latest.submission_id=s.id
                  ORDER BY latest.version_number DESC LIMIT 1)''', (submission_id, owner_id))
    row = cursor.fetchone()
    if row is None:
        return current, None
    return current, dict(zip([v[0] for v in cursor.description], row))


def eligibility(row, samples, group_key='', reserved=frozenset()):
    reasons = []
    if row is None:
        return ['사진과 연결된 OCR 수정본이 필요합니다.'], None, ''
    if not row['confirmed_at']:
        reasons.append('수정한 문제 내용의 확인 완료가 필요합니다.')
    if row['origin'] != 'student' or canonical(row['content_text']) == canonical(row['ocr_text']):
        reasons.append('OCR과 다른 내용으로 수정하고 확인 완료한 문제만 자동 수집합니다.')
    if row['ocr_status'] == 'failed':
        reasons.append('실패한 OCR 결과는 학습 후보로 수집하지 않습니다.')
    alias = filename_alias(row['original_filename'])
    source_matches = [s for s in samples if s.get('image_sha256') == row['image_sha256'] or filename_alias(s['label']) == alias]
    matched = source_matches + [s for s in samples if s['sample_id'] == group_key or s['group_id'] == group_key]
    if any(s['split'] != 'train' for s in matched):
        reasons.append('검증·최종 시험·제외용 문제 또는 같은 그룹은 학습 수집 대상에서 제외합니다.')
    if template(row['content_text']) in reserved:
        reasons.append('평가 전용 문제와 본문·수식 형태가 같아 학습 수집에서 제외합니다.')
    known_groups = {s['group_id'] for s in source_matches}
    suggested = next(iter(known_groups)) if len(known_groups) == 1 else ''
    raw = json.loads(row['raw_response_json']) if row['raw_response_json'] else {}
    region = raw.get('selected_region')
    if isinstance(region, dict) and region.get('image_size'):
        width, height = region['image_size']
        if region.get('bbox') == [0, 0, width, height]:
            region = None
    context = digest(json.dumps({'image_sha256': row['image_sha256'],
        'selected_region': region, 'rotation_ccw': raw.get('rotation_ccw', 0)}, sort_keys=True))
    return reasons, context, suggested


def collected_groups(connection, *, manifest=DEFAULT_MANIFEST, include_used=False):
    # 최신 버전에서 승인됐고 아직 학습에 사용하지 않은 그룹만 센다.
    cursor = connection.execute('''SELECT r.id AS review_id,v.id AS input_version_id,s.id AS submission_id,
        r.problem_group_key,r.body_sha256,r.image_context_sha256,
        v.origin,v.confirmed_at,v.content_text,o.ocr_text,o.status AS ocr_status,o.raw_response_json,
        p.original_filename,p.image_sha256
        FROM ocr_training_reviews r JOIN problem_input_versions v ON v.id=r.input_version_id
        JOIN problem_submissions s ON s.id=v.submission_id
        JOIN uploaded_problems p ON p.id=s.uploaded_problem_id
        JOIN problem_ocr_results o ON o.id=v.source_ocr_result_id
        WHERE r.status='approved' AND (? OR r.used_in_training_at IS NULL)
        AND v.confirmed_at IS NOT NULL AND v.origin='student'
        AND NOT EXISTS (SELECT 1 FROM problem_input_versions newer
                        WHERE newer.submission_id=v.submission_id AND newer.version_number>v.version_number)''',(int(include_used),))
    samples = manifest_samples(manifest)
    reserved = reserved_shapes(manifest)
    parents, signatures, eligible = {}, {}, []

    def find(key):
        parents.setdefault(key, key)
        if parents[key] != key:
            parents[key] = find(parents[key])
        return parents[key]
    columns = [column[0] for column in cursor.description]
    for values in cursor.fetchall():
        row = dict(zip(columns, values))
        reasons, context, _ = eligibility(row, samples, row['problem_group_key'], reserved)
        if not reasons and context == row['image_context_sha256'] and digest(row['content_text']) == row['body_sha256']:
            eligible.append(row)
            group = row['problem_group_key']
            find(group)
            for signature in (('photo', context), ('body_shape', template(row['content_text']))):
                if signature in signatures:
                    parents[find(group)] = find(signatures[signature])
                else:
                    signatures[signature] = group
    groups = {}
    for row in eligible:
        groups.setdefault(find(row['problem_group_key']),[]).append(row)
    return sorted(groups.values(),key=lambda members:min(r['review_id'] for r in members))


def progress(connection, threshold=10, *, manifest=DEFAULT_MANIFEST):
    count = len(collected_groups(connection,manifest=manifest))
    from .ocr_auto_training import summary
    automation = summary(connection)
    return {'target_scope': 'qwen_body_equations_choices', 'approved_problem_count': count, 'collected_problem_count': count,
            'threshold': threshold, 'remaining': max(0, threshold-count),
            'ready_for_training_review': count >= threshold, 'automatic_training_enabled': automation['enabled'],
            'automation': automation}


def review_state(connection, submission_id, owner_id, *, threshold=10, manifest=DEFAULT_MANIFEST):
    _, row = source_row(connection, submission_id, owner_id)
    reserved = reserved_shapes(manifest)
    reasons, context, suggested = eligibility(row, manifest_samples(manifest), reserved=reserved)
    approval = None
    if row:
        found = connection.execute('''SELECT status,problem_group_key,reviewed_at,body_sha256,image_context_sha256
            FROM ocr_training_reviews WHERE input_version_id=?''', (row['input_version_id'],)).fetchone()
        if found:
            approval = dict(zip(('status','problem_group_key','reviewed_at','body_sha256','image_context_sha256'), found))
            reasons, context, suggested = eligibility(row, manifest_samples(manifest), approval['problem_group_key'], reserved)
            if approval['body_sha256'] != digest(row['content_text']) or approval['image_context_sha256'] != context:
                reasons.append('승인한 본문 또는 사진 범위가 변경되어 재검수가 필요합니다.')
    return {'submission_id': submission_id, 'input_version_number': row['version_number'] if row else None,
            'eligible': not reasons, 'reasons': reasons, 'suggested_group_key': suggested,
            'status': approval['status'] if approval and not reasons else 'not_approved',
            'problem_group_key': approval['problem_group_key'] if approval else suggested,
            'reviewed_at': approval['reviewed_at'] if approval else None, 'progress': progress(connection, threshold, manifest=manifest)}


def approve(connection, submission_id, owner_id, *, expected_version, group_key, review_confirmed,
            threshold=10, manifest=DEFAULT_MANIFEST):
    if not review_confirmed:
        raise ValueError('원본과 전체 본문·수식·선택지를 검수하고 문제 그룹 및 학습용 사용을 확인해 주세요.')
    group_key = unicodedata.normalize('NFKC', group_key).strip().casefold()
    if not 1 <= len(group_key) <= 160:
        raise ValueError('원본문제 그룹 번호를 입력해 주세요.')
    _, row = source_row(connection, submission_id, owner_id)
    if row is None or row['version_number'] != expected_version:
        raise ValueError('문제 내용이 변경되었습니다. 최신 버전을 다시 확인해 주세요.')
    reasons, context, suggested = eligibility(row, manifest_samples(manifest), group_key, reserved_shapes(manifest))
    if reasons:
        raise ValueError(' '.join(reasons))
    if suggested and group_key != suggested:
        raise ValueError(f'기존 데이터에 등록된 원본문제 그룹 {suggested}을 사용해 주세요.')
    existing = connection.execute('SELECT problem_group_key FROM ocr_training_reviews WHERE image_context_sha256=? LIMIT 1', (context,)).fetchone()
    if existing and existing[0] != group_key:
        raise ValueError(f'같은 사진 범위는 이미 {existing[0]} 그룹으로 등록되어 있습니다.')
    connection.execute('''INSERT INTO ocr_training_reviews
        (input_version_id,problem_group_key,reviewer_id,status,body_sha256,image_context_sha256)
        VALUES(?,?,?,'approved',?,?)
        ON CONFLICT(input_version_id) DO UPDATE SET status='approved',reviewer_id=excluded.reviewer_id,
        body_sha256=excluded.body_sha256,image_context_sha256=excluded.image_context_sha256,
        reviewed_at=CASE WHEN ocr_training_reviews.status='approved' THEN ocr_training_reviews.reviewed_at
                         ELSE excluded.reviewed_at END''',
        (row['input_version_id'], group_key, owner_id, digest(row['content_text']), context))
    return review_state(connection, submission_id, owner_id, threshold=threshold, manifest=manifest)


def revoke(connection, submission_id, owner_id, *, expected_version, threshold=10, manifest=DEFAULT_MANIFEST):
    _, row = source_row(connection, submission_id, owner_id)
    if row is None or row['version_number'] != expected_version:
        raise ValueError('최신 문제 버전을 다시 확인해 주세요.')
    connection.execute("UPDATE ocr_training_reviews SET status='revoked',reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE input_version_id=?", (row['input_version_id'],))
    return review_state(connection, submission_id, owner_id, threshold=threshold, manifest=manifest)


def collect_confirmed(connection, submission_id, owner_id, *, expected_version, threshold=10, manifest=DEFAULT_MANIFEST):
    _, row = source_row(connection, submission_id, owner_id)
    if row is None or row['version_number'] != expected_version:
        return
    reasons, context, known_group = eligibility(row, manifest_samples(manifest), reserved=reserved_shapes(manifest))
    if reasons:
        return
    previous = connection.execute('SELECT status FROM ocr_training_reviews WHERE input_version_id=?', (row['input_version_id'],)).fetchone()
    if previous and previous[0] == 'revoked':
        return
    existing = connection.execute('SELECT problem_group_key FROM ocr_training_reviews WHERE image_context_sha256=? LIMIT 1', (context,)).fetchone()
    group = known_group or (existing[0] if existing else 'auto-body:' + digest(template(row['content_text'])))
    approve(connection, submission_id, owner_id, expected_version=expected_version,
            group_key=group, review_confirmed=True, threshold=threshold, manifest=manifest)


def try_collect_confirmed(connection, submission_id, owner_id, *, expected_version, threshold=10, manifest=DEFAULT_MANIFEST):
    # 수집 설정 오류가 학생의 본문 수정·확인 저장을 취소하지 않도록 격리한다.
    connection.execute('SAVEPOINT ocr_collection')
    try:
        collect_confirmed(connection, submission_id, owner_id, expected_version=expected_version, threshold=threshold, manifest=manifest)
    except Exception:
        connection.execute('ROLLBACK TO SAVEPOINT ocr_collection')
        logger.exception('OCR 자동 수집 실패: submission_id=%s', submission_id)
    finally:
        connection.execute('RELEASE SAVEPOINT ocr_collection')


def collect_existing_confirmed(connection, *, threshold=10, manifest=DEFAULT_MANIFEST):
    rows = connection.execute('''SELECT s.id,s.owner_id,v.version_number FROM problem_submissions s
        JOIN problem_input_versions v ON v.submission_id=s.id
        WHERE s.input_kind='photo' AND v.origin='student' AND v.confirmed_at IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM problem_input_versions n WHERE n.submission_id=s.id AND n.version_number>v.version_number)''').fetchall()
    for sid, owner, version in rows:
        try_collect_confirmed(connection, sid, owner, expected_version=version, threshold=threshold, manifest=manifest)
