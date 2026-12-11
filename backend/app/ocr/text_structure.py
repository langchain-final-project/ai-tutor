"""Keep literal OCR blanks and transition labels, without inventing missing links."""

import re


VISUAL_HINT = re.compile(r'\[그림(?:\s*[:：][^\]\r\n]{0,100})?\]|그림|그래프|수직선|작도|쌓|회전체|입체도형|정육면체|산점도|방향에서\s*본')


def read_text_structure(text, *, source='qwen_transcription'):
    blanks = [{'text': m[0], 'span': [m.start(), m.end()], 'kind': 'intentional_blank'}
              for m in re.finditer(r'(?:□|\\(?:square|Box)\b)(?!\s*[A-Z]{3,4}(?![A-Za-z]))|\[빈칸\]', text)]
    references = []
    for match in re.finditer(r'\(([가-힣])\)\s*[:：]\s*(\d{1,3})\s*(?:→|->)\s*(\d{1,3})', text):
        start, end = int(match[2]), int(match[3])
        if not 1 <= start < end <= 100:
            continue
        references.append({'label': match[1], 'from_step': start, 'to_step': end,
                           'source_text': match[0], 'source': source,
                           'content_accuracy_verified': False})
    warnings = []
    labels = set(re.findall(r'\(([가나])\)', text))
    if labels and re.search(r'계산\s*과정|계산\s*법칙', text) and labels - {r['label'] for r in references}:
        warnings.append({'code': 'step_reference_unresolved',
                         'message': '(가)·(나)가 가리키는 계산 단계의 연결을 원본에서 확인해 주세요.'})
    return {'schema_version': 'ocr-text-structure-v1', 'intentional_blanks': blanks,
            'step_references': references, 'has_visual_hint': bool(VISUAL_HINT.search(text)),
            'warnings': warnings, 'content_accuracy_verified': False}


def needs_visual_reading(result, package):
    # A missing label is not proof that no drawing exists: keep detector and
    # semantic hints as independent reasons for one conservative visual review.
    routing = package.get('visual_routing')
    if routing is not None and routing.get('status') == 'ready':
        if routing['groups']:
            return True
        if routing.get('method') == 'terra_container_routing':
            return False
    structure = read_text_structure(result.get('text', ''))
    return (any(v['kind'] in {'figure', 'graph'} for v in package.get('visuals', []))
            or structure['has_visual_hint'] or bool(structure['warnings']))
