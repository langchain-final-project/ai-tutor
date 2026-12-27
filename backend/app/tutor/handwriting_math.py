# 추가 모델 호출 없이 기존 튜터 요청에 넣을 분수 원본 선택

import re


_FRAC = re.compile(r'\\(?:dfrac|tfrac|frac)(?![A-Za-z])')
_SIMPLE = re.compile(r'[+-]?(?:\d+(?:\.\d+)?|[A-Za-z])\Z')


def normalize_geometry_notation(text):
    # 명확한 각 이름의 등식만 표준화하고 부등식은 유지
    angle = r'(?:<|∠)\s*[A-Z]{3}'
    value = r'[+-]?\d+(?:\.\d+)?(?:\s*(?:°|도))?'
    if re.fullmatch(rf'\s*{angle}(?:\s*=\s*(?:{angle}|{value}))+\s*', text):
        return re.sub(r'(?:<|∠)\s*([A-Z]{3})', lambda m: r'\angle ' + m[1], text)
    return text


def _argument(text, position):
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text):
        return None, position
    if text[position] != '{':
        return text[position], position + 1
    start, depth = position + 1, 1
    for end in range(start, len(text)):
        if text[end] == '{': depth += 1
        elif text[end] == '}': depth -= 1
        if not depth:
            return text[start:end], end + 1
    return None, len(text)


def needs_fraction_review(lines):
    # 학생 수식 변경 없이 처리 경로만 결정
    for line in lines:
        state = line.get('state') if isinstance(line, dict) else line.state
        if state == 'deleted':
            continue
        text = line.get('text', '') if isinstance(line, dict) else line.text
        # OCR에서 ‘14 x 9’와 ‘/2’가 분리되면 단순한 분모도 분수선의 범위 확인 필요
        if re.match(r'^\s*(?:/|÷|／)\s*\S', text) or re.search(r'\S\s*[/／]\s*$', text):
            return True
        for match in _FRAC.finditer(text):
            numerator, end = _argument(text, match.end())
            denominator, end = _argument(text, end)
            if numerator is None or denominator is None:
                return True
            if not _SIMPLE.fullmatch(re.sub(r'\s+', '', denominator)):
                return True
            # 기존 변환기에서 분모의 인수가 분수 뒤로 빠진 경우 원본에서 포함 범위 확인
            if re.match(r'\s*(?:[([{]|[A-Za-z])', text[end:]):
                return True
        # 기존 평문 입력의 모호한 묶음은 문자열 치환 대신 이미지에서 확인
        if re.search(r'/\s*(?:[({\[]|[A-Za-z0-9]+\s*(?:\(|\^|[A-Za-z]))', text):
            return True
    return False


def fraction_page_ids(pages, steps):
    # OCR 줄과 원본 페이지 연결, 페이지 정보가 없는 기존 줄에는 전체 원본 필요
    selected = set()
    for step in steps:
        if not needs_original_review(step):
            continue
        matching = {page['id'] for page in pages
                    if step.get('id', '').startswith('ink-' + page['id'] + '-')}
        selected.update(matching or {page['id'] for page in pages})
    return selected


def needs_original_review(step):
    # 분수와 혼동하기 쉬운 도형 표기를 기존 이미지 요청에 함께 전달
    if step.get('state') == 'deleted':
        return False
    return needs_fraction_review([step]) or bool(re.search(
        r'\\(?:angle|cong|sqrt)\b|∠|≅|√|(?<![A-Za-z])<\s*[A-Z]{3}\b|\b[A-Z]{2}\s*[=+]|\b[A-Z]{2}\s*$',
        step.get('text', '')))
