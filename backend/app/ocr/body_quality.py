# 원문 수정이나 풀이 없이 문제 본문 누락 여부 점검

import re


CHOICE = re.compile(r"[①②③④⑤]|\\textcircled\s*\{[1-5]\}")


def missing_question_stem(body: str) -> bool:
    # 번호와 선택지만 남은 경우 본문 누락으로 분류. 단독 수식과 짧은 질문은 허용
    match = CHOICE.search(body)
    if match is None:
        return False
    prefix = body[:match.start()].strip()
    prefix = re.sub(r"^\s*\d{1,3}[.)]?(?=\s|$)", "", prefix).strip()
    prefix = re.sub(r"[\(（]?\s*정답\s*\d+\s*개\s*[\)）]?", "", prefix)
    prefix = re.sub(r"\[(?:UNREADABLE|판독\s*불가)\]", "", prefix, flags=re.I)
    prefix = prefix.strip(" \n\r\t.:：?$\\()[]{}")
    return not prefix or bool(re.fullmatch(r'(?:문제|본문|문제\s*본문)(?:\s*[:：]?\s*\d{1,3})?', prefix))


def transcription_warnings(body):
    # 숫자 보정이나 선택지 풀이 없이 구조상 검토할 지점만 표시
    from .checks import text_issues
    warnings = []
    labels = [str("①②③④⑤".index(m[0]) + 1) if m[0] in "①②③④⑤" else m[1] for m in re.finditer(
        r"[①②③④⑤]|\\textcircled\s*\{([1-5])\}", body)]
    if len(labels) != len(set(labels)):
        warnings.append({"code": "duplicate_choice_labels", "message": "선택지 번호가 중복됐어요. 원본의 번호와 수식을 확인해 주세요."})
    if any("괄호" in issue for issue in text_issues(body)):
        warnings.append({"code": "math_syntax", "message": "수식의 괄호·분수·근호 범위를 원본과 비교해 주세요."})
    if re.search(r"\[UNREADABLE\]|\[판독\s*불가\]", body, re.I):
        warnings.append({"code": "body_unreadable", "message": "본문의 판독하지 못한 정보를 확인해 주세요."})
    return warnings
