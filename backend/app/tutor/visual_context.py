"""원본 영역과 학생이 확인한 조건을 튜터 요청에 연결한다."""

import re


VISUAL_CONDITIONS_HEADING = '[사진에서 확인한 조건]'
_VISUAL_REFERENCE = re.compile(r'(?:다음|아래|위|오른쪽|왼쪽)\s*(?:의\s*)?(그림|도형|그래프|수직선|표)|'
                               r'(그림|도형|그래프|수직선|표)\s*(?:에서|를\s*보고|와\s*같이)')


def visual_region_kinds(submission):
    hybrid = submission.get('hybrid_transcription') or {}
    if hybrid.get('pipeline') == 'qwen-terra':
        records = (hybrid.get('terra') or {}).get('regions', [])
        kinds = {record['kind'] for record in records if record.get('kind') in {'figure', 'graph'}}
        table = (hybrid.get('merged_sections') or {}).get('[표]', '').strip()
        if table and table not in {'없음', '없음.', '해당 없음', '해당 없음.'}:
            kinds.add('table')
        return kinds
    layout = (submission.get('layout_detection') or {}).get('layout') or {}
    return {region['kind'] for region in layout.get('regions', [])
            if isinstance(region, dict) and region.get('kind') in {'figure', 'graph', 'table'}}


def visual_context(submission, text):
    if submission.get('input_kind') != 'photo':
        return None
    _, _, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    notes = notes.strip()
    selection = submission.get('visual_selection') or {}
    sections = selection.get('sections') or {}
    chosen = []
    for key, heading in (('table', '[표]'), ('visual', '[그림에 표시된 정보]')):
        value = sections.get(heading, '').strip()
        if key in selection.get('choices', {}) and value and value not in {'없음', '없음.', '해당 없음', '해당 없음.'}:
            chosen.append(heading + '\n' + value)
    if chosen:
        notes = '\n\n'.join(([notes] if notes else []) + chosen)
    visual_kinds = visual_region_kinds(submission)
    match = _VISUAL_REFERENCE.search(text)
    # A detector's formula-box candidate is not a geometric premise. Respect
    # semantic OCR evidence without dropping explicit references or reviewed notes.
    package = submission.get('problem_package') or {}
    assessment = package.get('visual_content_assessment') or {}
    routing = package.get('visual_routing') or {}
    text_only = (assessment.get('content_type') == 'text_only'
                 and assessment.get('vision_input_required') is False
                 and package.get('vision_input_required') is False)
    text_only = text_only or (routing.get('status') == 'ready'
                              and routing.get('method') == 'terra_container_routing'
                              and routing.get('groups') == [])
    if routing.get('status') == 'ready' and routing.get('groups'):
        text_only = False  # Conflicting observations cannot discard known visual groups.
    if not notes and not match and text_only:
        return None
    # 정제한 표가 본문에 있는 경우에는 본문이 바로 학생이 확인한 자료다.
    if not notes and re.search(r'<table\b[^>]*>.+?</table>', text, re.S | re.I):
        return None
    if notes or match or visual_kinds:
        detected_kind = {'table': '표', 'graph': '그래프'}.get(next(iter(visual_kinds))) if len(visual_kinds) == 1 else None
        kind = (next(part for part in match.groups() if part) if match else detected_kind) or '그림·표'
        return {'kind': kind, 'confirmed_conditions': notes[:24000] if chosen else notes[:2000]}
    return None


def visual_confirmation_question(context):
    kind = context['kind']
    if kind == '표':
        return '원본 표를 열어 구하는 값에 필요한 행·열 제목과 칸의 값을 확인해 주세요.'
    if kind in {'그래프', '수직선'}:
        return '원본을 열어 축의 눈금과 구하는 데 필요한 점의 좌표나 위치를 확인해 주세요.'
    return '원본 사진을 열어 문제에 필요한 점 이름, 각도, 길이, 또는 그림에 표시된 관계를 확인해 주세요.'
