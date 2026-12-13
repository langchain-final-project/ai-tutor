"""Final-answer presentation rules, separate from mathematical equivalence."""

from copy import deepcopy
from fractions import Fraction
from math import gcd
import re

FRACTION_REASON = 'final_fraction_not_reduced'
FRACTION_MESSAGE = '값은 맞지만 최종 답의 분수가 기약분수가 아니에요. 분자와 분모를 같은 수로 나누어 더 이상 약분되지 않는 형태로 적어 주세요.'
FRACTION_SUGGESTION = '값은 맞아요. 최종 답의 분수를 약분하면 더 간단하게 쓸 수 있어요.'
_REDUCED_FRACTION_REQUEST = re.compile(
    r'(?:기약\s*분수|가장\s*간단한\s*분수)(?:의\s*형태)?\s*(?:로|여야|이어야)')
_LATEX_FRACTION = re.compile(
    r'\\(?:dfrac|tfrac|frac)\s*(?:\{\s*([+-]?\d{1,32})\s*\}|(\d))'
    r'\s*(?:\{\s*([+-]?\d{1,32})\s*\}|(\d))')
_FRACTION = re.compile(r'(?<![\d./])([+-]?\d{1,32})\s*/\s*([+-]?\d{1,32})(?![\d./])')


def requires_reduced_fraction(problem):
    texts = [problem.get('target_text'), problem.get('target_input_text')]
    if not problem.get('target_choice_id'):
        texts.append(problem.get('source_text'))
    return any(_REDUCED_FRACTION_REQUEST.search(text) for text in texts if text)


def numeric_final_value(text):
    """Exact numeric answer only. Units and symbolic answers keep their own policy."""
    if not isinstance(text, str) or len(text) > 512:
        return None
    value = text.replace('−', '-').replace('⁄', '/')
    value = re.sub(r'\\[()[\]]|\$', '', value)
    value = re.sub(r'\\(?:left|right)\b', '', value)
    value = re.sub(r'^\s*(?:정답|답)\s*(?:은|는|[:：])\s*', '', value)
    value = _LATEX_FRACTION.sub(lambda m: f'({m[1] or m[2]}/{m[3] or m[4]})', value)
    sides = value.split('=')
    if len(sides) > 1 and re.fullmatch(r'\s*[A-Za-z가-힣_][A-Za-z가-힣_\s]{0,40}', sides[0]):
        sides = sides[1:]
    values = []
    try:
        for side in sides:
            side = re.sub(r'\s+', '', side)
            for _ in range(8):
                if side.startswith('(') and side.endswith(')'):
                    side = side[1:-1]
            if not re.fullmatch(r'[+-]?(?:\d{1,32}(?:\.\d{1,32})?|\.\d{1,32})(?:/[+-]?\d{1,32})?', side):
                return None
            values.append(Fraction(side))
    except (ValueError, ZeroDivisionError):
        return None
    return values[0] if values and len(set(values)) == 1 else None


def correct_equivalent_visual_final(review, expected_answer, texts):
    """Correct a representation mismatch, never a wrong calculation or unknown row."""
    expected = numeric_final_value(expected_answer)
    if expected is None:
        return review, []
    corrected, rows = [], []
    for row in review.steps:
        if (row.role == 'final_answer' and row.judgement == 'incorrect' and not row.superseded_by_step_id
                and numeric_final_value(texts.get(row.step_id, '')) == expected):
            corrected.append(row.step_id)
            row = row.model_copy(update={'judgement': 'correct',
                                         'reason': '분수와 소수의 표기는 다르지만 값이 같습니다.'})
        rows.append(row)
    if not corrected:
        return review, []
    incorrect = [row for row in rows if row.judgement == 'incorrect' and not row.superseded_by_step_id]
    return review.model_copy(update={
        'steps': rows, 'judgement': 'incorrect' if incorrect else 'undetermined' if any(
            row.judgement == 'undetermined' and row.role not in {'question', 'ocr_candidate'} for row in rows) else 'correct',
        'first_error_step_id': incorrect[0].step_id if incorrect else None,
    }), corrected


def final_fraction_issues(text):
    """Inspect answer values only; 4/8 = 1/2 is an acceptable reduction chain."""
    if not isinstance(text, str) or len(text) > 10000:
        return []
    text = text.replace('−', '-').replace('⁄', '/')
    issues = []
    for clause in re.split(r'[,，;；\n]', text):
        answer = clause.rsplit('=', 1)[-1]
        answer = _LATEX_FRACTION.sub(lambda m: f'({m[1] or m[2]}/{m[3] or m[4]})', answer)
        for match in _FRACTION.finditer(answer):
            numerator, denominator = int(match[1]), int(match[2])
            # A zero denominator is a mathematical error, not a format error.
            if denominator and gcd(abs(numerator), abs(denominator)) > 1:
                issues.append({'fraction': match[0], 'common_factor': gcd(abs(numerator), abs(denominator))})
    return issues


def check_verified_final_fraction(verification, *, required):
    """Report a presentation issue separately from the mathematical value."""
    if verification.get('judgement') != 'correct' or verification.get('completion') != 'complete':
        return verification, None
    rows = [row for row in verification.get('steps', [])
            if row.get('state') != 'deleted' and not row.get('skipped')
            and row.get('reason_code') != 'verified_auxiliary_calculation']
    if not rows:
        return verification, None
    final = rows[-1]
    issues = final_fraction_issues(final.get('text', ''))
    if not issues:
        return verification, None
    feedback = {'scope': 'final_fraction_form_only', 'verified': True, 'valid': False, 'required': required,
                'value_judgement': 'correct', 'step_id': final['step_id'], 'issues': issues}
    if not required:
        return verification, feedback
    checked = deepcopy(verification)
    row = next(row for row in checked['steps'] if row['step_id'] == final['step_id'])
    row.update(judgement='incorrect', value_judgement='correct', reason_code=FRACTION_REASON, reason=FRACTION_MESSAGE)
    checked.update(judgement='incorrect', value_judgement='correct', completion='incomplete',
                   reason_code=FRACTION_REASON, reason=FRACTION_MESSAGE,
                   first_error_step_id=final['step_id'], first_observed_error_step_id=final['step_id'],
                   valid_prefix_until_step_id=rows[-2]['step_id'] if len(rows) > 1 else None)
    return checked, feedback


def check_visual_final_fraction(review, current, texts, *, required):
    """Keep the raw AI result separate; enforce format on the current final row."""
    finals = [row for row in current.steps if row.role == 'final_answer' and row.judgement == 'correct']
    if current.judgement != 'correct' or not finals:
        return review, None
    final = finals[-1]
    issues = final_fraction_issues(texts.get(final.step_id, ''))
    if not issues:
        return review, None
    feedback = {'scope': 'final_fraction_form_only', 'verified': True, 'valid': False, 'required': required,
                'value_judgement': 'ai_review_correct', 'step_id': final.step_id, 'issues': issues}
    if not required:
        return review, feedback
    rows = [row.model_copy(update={'judgement': 'incorrect', 'reason': FRACTION_MESSAGE})
            if row.step_id == final.step_id else row for row in review.steps]
    checked = review.model_copy(update={'steps': rows, 'judgement': 'incorrect',
                                       'completion': 'incomplete', 'first_error_step_id': final.step_id})
    return checked, feedback
