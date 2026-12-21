# 입력 전사 출처와 수학적 정오·화면 입력 방식 구분

from typing import Literal


StepSource = Literal['handwriting', 'photo', 'keyboard', 'corrected']


def is_ocr_step(step, mode):
    # 구버전 요청은 입력 방식만 기록하고 교정한 페이지는 키보드로 표시
    if step.get('source') is not None:
        return step['source'] in {'photo', 'handwriting'}
    return mode == 'handwriting'


def original_steps(steps, mode):
    # 업로드 사진과 필기 패드는 독립적인 입력
    # 노트가 첨부되어도 사진 텍스트와 무관한 펜 획의 비교 방지
    return [step for step in steps if is_ocr_step(step, mode)
            and step.get('source') != 'photo' and not step['id'].startswith('ink-image-')]


SOURCE_GUIDANCE = (
    "각 줄의 source를 우선하세요. keyboard와 corrected는 학생이 직접 입력하거나 확인한 글이며 "
    "사진과 달라도 OCR 후보로 제외하지 마세요. 확인은 수학적 정답을 뜻하지 않습니다. "
    "handwriting은 필기 판독, photo는 별도 풀이 사진 판독입니다. 확인이 필요한 글자는 추측하지 마세요."
)
