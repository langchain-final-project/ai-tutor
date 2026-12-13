"""Recognize tasks inside one exercise without splitting its learning session."""

import re


_NUMBERED = str.maketrans({chr(0x2474 + index): f'({index + 1})' for index in range(20)})
_MARKER = re.compile(r'(?<![A-Za-z0-9\\])\((\d{1,2}|[가나다라마바사아자차카타파하]|[a-z])\)')
_QUESTION = re.compile(r'[?？]|구하|구해|찾으|찾아|얼마|몇|고르|나타내|증명하|풀어|풀으|계산하|'
                       r'설명하|설명해|비교하|판단하|그리|그려|완성하|쓰시오|적으시오|무엇')
_TASK_HEADER = re.compile(r'(?:다음|각각|물음).*(?:풀어|풀으|계산하|구하|구해|답하|답해|나타내)')


def item_parts(text, items):
    """Only remove leading labels belonging to this exercise. Preserve factors like (2)*3."""
    labels = {item['label']: item['id'] for item in items}
    if not labels:
        return [(None, text)]
    text = text.translate(_NUMBERED)
    markers = [m for m in _MARKER.finditer(text)
               if m[0] in labels and (not m.start() or text[m.start()-1] in ' \n\t,;')
               and not re.match(r'\s*(?:[+*/=^×÷]|의|에서|에|과|와)', text[m.end():])]
    if not markers:
        return [(None, text)]
    head = text[:markers[0].start()].strip()
    result = [(None, head)] if head else []
    for i, m in enumerate(markers):
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        result.append((labels[m[0]], text[m.end():end].strip(' \t\n,:;')))
    return result


def question_items(text):
    """Return only a sequential set of explicit tasks, never a list of conditions/options."""
    if not isinstance(text, str) or len(text) > 24000:
        return []
    text = text.translate(_NUMBERED)
    markers = [match for match in _MARKER.finditer(text)
               if not re.match(r'의|에서|에|과|와', text[match.end():])]
    if not 2 <= len(markers) <= 20:
        return []
    labels = [match[1] for match in markers]
    if all(label.isdigit() for label in labels):
        if [int(label) for label in labels] != list(range(1, len(labels) + 1)):
            return []
    elif labels != list('가나다라마바사아자차카타파하')[:len(labels)] and labels != list('abcdefghijklmnopqrstuvwxyz')[:len(labels)]:
        return []
    prefix = text[:markers[0].start()].strip()
    if re.search(r'다음\s*중|옳은\s*(?:것|설명)|옳지\s*않은|알맞은\s*것|바른\s*것', prefix):
        return []
    shared_task = bool(_TASK_HEADER.search(prefix)) and not re.search(r'조건|성립|만족', prefix)
    items = []
    for index, match in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        body = text[match.end():end].strip()
        if not body or len(body) > 6000 or body.startswith((',', '，', '에', '와', '과')):
            return []
        if not _QUESTION.search(body):
            expression = re.search(r'=|[+*/÷×^\-]|\\frac|[A-Za-z]\s*\(', body)
            if not (shared_task and expression and not re.search(r'[가-힣]', body)):
                return []
        items.append({'id': f'item-{index + 1}', 'label': f'({match[1]})', 'question_text': body})
    return items
