"""Select fraction originals for the existing tutor call without another model call."""

import re


_FRAC = re.compile(r'\\(?:dfrac|tfrac|frac)(?![A-Za-z])')
_SIMPLE = re.compile(r'[+-]?(?:\d+(?:\.\d+)?|[A-Za-z])\Z')


def normalize_geometry_notation(text):
    """Only canonicalize an unambiguous named-angle equality, never inequalities."""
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
    """A routing decision, never a change to a student's mathematical expression."""
    for line in lines:
        state = line.get('state') if isinstance(line, dict) else line.state
        if state == 'deleted':
            continue
        text = line.get('text', '') if isinstance(line, dict) else line.text
        # A detached denominator (e.g. OCR rows "14 x 9", "/2") has lost
        # its fraction bar relationship even though the denominator is simple.
        if re.match(r'^\s*(?:/|÷|／)\s*\S', text) or re.search(r'\S\s*[/／]\s*$', text):
            return True
        for match in _FRAC.finditer(text):
            numerator, end = _argument(text, match.end())
            denominator, end = _argument(text, end)
            if numerator is None or denominator is None:
                return True
            if not _SIMPLE.fullmatch(re.sub(r'\s+', '', denominator)):
                return True
            # A legacy adapter may put an omitted denominator factor immediately
            # after a fraction. The original decides whether it belongs inside.
            if re.match(r'\s*(?:[([{]|[A-Za-z])', text[end:]):
                return True
        # Older plain-text adapters are still accepted. Their ambiguous grouping
        # must be read from the image rather than repaired by string substitution.
        if re.search(r'/\s*(?:[({\[]|[A-Za-z0-9]+\s*(?:\(|\^|[A-Za-z]))', text):
            return True
    return False


def fraction_page_ids(pages, steps):
    """Match OCR rows to their pages; unbound legacy rows need all originals."""
    selected = set()
    for step in steps:
        if not needs_original_review(step):
            continue
        matching = {page['id'] for page in pages
                    if step.get('id', '').startswith('ink-' + page['id'] + '-')}
        selected.update(matching or {page['id'] for page in pages})
    return selected


def needs_original_review(step):
    """Fractions and confusable geometry notation share the existing image call."""
    if step.get('state') == 'deleted':
        return False
    return needs_fraction_review([step]) or bool(re.search(
        r'\\(?:angle|cong|sqrt)\b|∠|≅|√|(?<![A-Za-z])<\s*[A-Z]{3}\b|\b[A-Z]{2}\s*[=+]|\b[A-Z]{2}\s*$',
        step.get('text', '')))
