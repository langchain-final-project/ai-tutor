# 공통 수학 지도 정책을 적용하는 Qwen 대화 연결부

from .teaching_policy import TEACHING_VERSION, build_text_messages

QWEN_PROMPT_VERSION = f"didgo-tutor-qwen3vl-4b-{TEACHING_VERSION}"


def build_qwen_messages(problem, context, action):
    return build_text_messages(problem, context, action)
