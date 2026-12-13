"""Qwen chat adapter for the common math teaching policy."""

from .teaching_policy import TEACHING_VERSION, build_text_messages

QWEN_PROMPT_VERSION = f"didgo-tutor-qwen3vl-4b-{TEACHING_VERSION}"


def build_qwen_messages(problem, context, action):
    return build_text_messages(problem, context, action)
