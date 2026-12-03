"""Text operations for already normalized arithmetic formulas."""

import re

MATH_SPAN = re.compile(r'\$([^$]+)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]', re.S)


def top_level_separators(text, separators, *, balanced=False):
    depth = 0
    for index, char in enumerate(text):
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
        elif char in separators and not depth:
            yield index
        if balanced and depth < 0:
            raise ValueError('Unbalanced expression')
    if balanced and depth:
        raise ValueError('Unbalanced expression')


def split_top_level(text, separators):
    parts, start = [], 0
    for index in top_level_separators(text, separators):
        parts.append(text[start:index])
        start = index + 1
    return [*parts, text[start:]]


def unwrap_parentheses(text):
    while text.startswith('(') and text.endswith(')'):
        depth = 0
        for index, char in enumerate(text):
            depth += (char == '(') - (char == ')')
            if depth == 0:
                break
        if depth or index != len(text) - 1:
            break
        text = text[1:-1]
    return text
