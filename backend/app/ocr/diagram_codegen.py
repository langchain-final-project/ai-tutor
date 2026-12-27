# 도형 생성 코드는 모델이 구성한 기하 정보로 사진 전사와 구분

import re


DRAWING_CODE = re.compile(
    r'\\(?:begin\s*\{(?:tikzpicture|picture|pspicture|asy)\}|draw\b|path\b|addplot\b)'
    r'|<(?:svg|canvas)\b', re.IGNORECASE)


def has_drawing_code(text):
    return bool(DRAWING_CODE.search(text or ''))
