"""정수·유리수 문제의 요구와 연산 형태를 읽는다. 계산하거나 답을 생성하지 않는다."""

import re


def arithmetic_profile(text):
    text = text.replace("²", "^2").replace("³", "^3")
    fraction = bool(re.search(r"\\(?:dfrac|tfrac|frac)|\d\s*/\s*\d", text))
    decimal = bool(re.search(r"\d+\.\d+", text))
    text = re.sub(r"\\(?:left|right|mathrm|text|displaystyle)\b", "", text)
    text = re.sub(r"\\(?:dfrac|tfrac|frac)\s*(?:\{[^{}]*\}|\d)\s*(?:\{[^{}]*\}|\d)", "F", text)
    text = re.sub(r"\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?", "F", text)
    # 분수의 가로줄과 나눗셈 기호를 구분한다. 나눗셈을 먼저 /로 바꾸면
    # 8÷2까지 분수 한 개로 지워져 연산 종류를 잃는다.
    for old, new in ((r"\times", "*"), (r"\cdot", "*"), ("×", "*"), (r"\div", "/"), ("÷", "/"), ("−", "-"), ("‒", "-")):
        text = text.replace(old, new)
    ops = set()
    for part in re.split(r"[①②③④⑤]", text):
        previous = None
        for token in re.findall(r"[A-Za-z]|\d+(?:\.\d+)?|[가-힣]+|[,;:\n]|[(){}+*/^=\-]", part):
            if re.fullmatch(r"[가-힣]+|[,;:\n]", token):
                previous = None
                continue
            if token in "*/":
                ops.add(token)
            elif token in "+-" and previous and (previous in ")}" or re.fullmatch(r"[A-Za-z]|\d+(?:\.\d+)?", previous)):
                ops.add(token)
            previous = token
    return {"ops": ops, "fraction": fraction, "decimal": decimal, "power": "^" in text}


def rational_focus(text):
    from .unit_type_matcher import canonical, stem

    body, full = canonical(stem(text)), canonical(text)
    profile = arithmetic_profile(text)
    ops = profile["ops"]
    code, reason = None, None
    if "역수" in body:
        return None, None
    if "부호" in body and ("사용하여" in body or "나타" in body):
        code, reason = "7102001", "수량을 양·음의 부호로 나타내는 요구입니다."
    elif "수직선" in body:
        if "같은거리" in body:
            code = "7102007"
        elif "덧셈" in body or "덧셈식" in body:
            code = "7102019"
        else:
            code = "7102006"
        reason = "수직선에서 점에 대응하는 수 또는 관계를 읽는 요구입니다."
    elif "절댓값" in body or re.search(r"\|[^|]+\|", body):
        if "정수" in body and ("만족" in body or "개수" in body):
            code = "7102012"
        elif "같" in body and "반대" in body:
            code = "7102011"
        elif "성질" in body or "가장" in body or "옳" in body:
            code = "7102010"
        elif not ops and ("구하" in body or "구하여" in body):
            code = "7102009"
        reason = "절댓값을 다루는 요구와 조건을 구분했습니다."
    elif "대소관계" in body:
        code = "7102014" if "세수" in body or "세개" in body else "7102013"
        reason = "유리수 사이의 대소 관계를 비교하는 요구입니다."
    elif "사이" in body and "정수" in body and ("개수" in body or "몇개" in body):
        code, reason = "7102016", "주어진 범위에 속하는 정수의 개수를 묻습니다."
    elif "유리수" in full and "정수" in full and ("설명" in body or "고르" in body or "분류" in body):
        code, reason = "7102003", "정수·유리수·양수·음수의 분류를 비교합니다."
    elif "보다" in full and "만큼" in full:
        code, reason = "7102025", "어떤 수보다 주어진 만큼 큰 수 또는 작은 수를 구합니다."
    elif "□" in full and ("안" in body or "알맞" in body) and ops <= {"+", "-"}:
        code, reason = "7102026", "덧셈·뺄셈 관계에서 빈칸의 수를 묻습니다."
    elif "곱셈" in body and re.search(r"법칙|계산방법|계산과정", body):
        code, reason = "7102036", "곱셈의 계산 법칙을 묻는 요구입니다."
    elif re.search(r"법칙|계산방법", body) and "분배법칙" not in body and arithmetic_profile(stem(text))["ops"] == {"*"}:
        code, reason = "7102036", "법칙을 묻는 요구와 본문 계산 과정의 곱셈 연산을 함께 확인했습니다."
    elif "덧셈" in body and re.search(r"교환법칙|결합법칙", body):
        code, reason = "7102028", "덧셈의 교환법칙 또는 결합법칙을 묻습니다."
    elif "분배법칙" in body or "계산순서" in body:
        code, reason = "7102049", "분배법칙 또는 계산 순서를 다룹니다."
    elif "정의" in body and ("기호" in body or "계산" in body or "°" in body):
        code, reason = "7102052", "새롭게 정의한 계산 기호를 다룹니다."
    elif "규칙" in body:
        code, reason = "7102053", "규칙이 있는 유리수 계산을 다룹니다."
    elif "바르게" in body and "계산" in body and ops <= {"+", "-"}:
        code, reason = "7102027", "잘못한 계산과 바른 덧셈·뺄셈을 비교합니다."
    elif re.search(r"계산|값|결과", body):
        if profile["power"]:
            code = "7102037" if ops == {"*"} else "7102048"
        elif ops == {"*", "/"}:
            code = "7102042"
        elif ops == {"*"} and (profile["fraction"] or profile["decimal"]):
            code = "7102035"
        elif ops & {"*", "/"} and ops & {"+", "-"}:
            code = "7102047"
        elif ops == {"+"}:
            code = "7102020" if profile["fraction"] or profile["decimal"] else "7102018"
        elif ops == {"-"}:
            code = "7102023" if profile["fraction"] or profile["decimal"] else "7102022"
        elif ops == {"+", "-"}:
            code = "7102029"
        reason = "원래 수식의 연산 종류와 분수·소수·거듭제곱 표현을 비교했습니다." if code else None
    if code and not reason:
        reason = "문제가 요구하는 내용과 계산 형태를 비교했습니다."
    return code, reason


def arithmetic_features(text):
    profile = arithmetic_profile(text)
    terms = {}
    for op in profile["ops"]:
        terms["math_operation:" + op] = 3
    for key in ("fraction", "decimal", "power"):
        if profile[key]:
            terms["math_form:" + key] = 2
    return terms


def suspect_rational_label(row):
    """유형명과 연산이 뚜렷하게 다른 참고 문항을 표시한다. 원본은 변경하지 않는다."""
    if row["source_topic_code"] != "7102029":
        return False
    text = row["question_text"]
    profile = arithmetic_profile(text)
    return bool(profile["ops"] & {"*", "/"} or profile["power"] or re.search(r"역수|곱셈|나눗셈|곱이|새로운계산", text))
