"""Drawing source code is model-generated geometry, never a transcription."""

import re


DRAWING_CODE = re.compile(
    r'\\(?:begin\s*\{(?:tikzpicture|picture|pspicture|asy)\}|draw\b|path\b|addplot\b)'
    r'|<(?:svg|canvas)\b', re.IGNORECASE)


def has_drawing_code(text):
    return bool(DRAWING_CODE.search(text or ''))
