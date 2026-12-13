"""Recognize explicit help without treating every confirmation question as help."""

import re


def asks_for_help(text):
    compact = re.sub(r"\s+", "", text or "")
    if re.search(r"\b(?:help me|give me a hint|explain why)\b", text or "", re.I):
        return True
    if (re.search(r"맞는지|맞나요|맞죠|옳|타당|해도되|써도되", compact)
            and not re.search(r"어떻게|어떡|왜|모르|힌트|도움|다음|설명", compact)):
        return False
    return bool(re.search(
        r"모르겠|모르[겠는니]|기억이?안|생각이?안|막혔|막혀|도와|도움|힌트|"
        r"알려(?:줘|주|줄)|설명(?:해|좀|부탁)|어떻게|어떡|왜(?!냐하면)|"
        r"뭘해야|무엇을해야|다음(?:은|엔|에|단계).{0,12}(?:뭐|무엇)|"
        r"(?:공식|방법).{0,10}(?:뭐|무엇)", compact))


def current_request_text(request, state):
    old = {step["id"]: step for step in state.get("last_steps", [])}
    text = request.get("student_text", "")
    if text == state.get('last_student_text', ''):
        text = ''
    current = [text]
    for step in request.get("steps", []):
        previous = old.get(step["id"])
        if (step.get("state") == "active" and not step["id"].startswith("ink-image-")
                and (previous is None or previous.get("text") != step.get("text"))):
            current.append(step.get("text", ""))
    return "\n".join(current)


def asks_for_confirmation(text):
    compact = re.sub(r"\s+", "", text or "")
    return (bool(re.search(r"맞는지|맞나요|맞죠|맞습니까|맞을까요|옳|타당|해도되|써도되|괜찮나요", compact))
            and not asks_for_help(text))


def submit_requests_help(request, previous_state):
    """A repeated submit may still be waiting for its first usable hint."""
    if request.get('intent') != 'submit':
        return False
    if asks_for_help(current_request_text(request, previous_state)):
        return True
    if not asks_for_help(request.get('student_text', '')):
        return False
    # The editor may retain the old question while the student adds a step.
    # Retry only an unanswered request. Explicit hint/more_help is always fresh.
    return not previous_state.get('hint_count')
