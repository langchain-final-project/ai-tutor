"""차수·동류항·중첩 괄호·부등식의 새 유형을 검증한다."""

import json
from collections import Counter

import pytest
from app.tutor import learning_catalog as catalog
from app.tutor.algebra_practice import (
    NESTED_BRACKETS,
    AlgebraPractice,
    _signed_addends,
    _spelling,
    _value,
    read_algebra_practice,
)
from app.tutor.core_m2 import (
    AFFINE_INEQUALITY_ORDER,
    AffineInequalityProperty,
    read_core_m2,
)
from app.tutor.linear_inequality import _REVERSED
from app.tutor.polynomial_classification import (
    _LABELS,
    LIKE_TERMS,
    POLYNOMIAL_DEGREE,
    DegreeProblem,
    read_polynomial_classification,
)

ALGEBRA_222_CASES = (
    (POLYNOMIAL_DEGREE, '다항식 $3x^3-4x+5$의 차수를 구하여라.', '2', 'polynomial_degree_answer'),
    (LIKE_TERMS, '다음 중 $-2a^2$와 동류항인 것을 모두 골라라. $3a^2,2a,4a^3,-a^2$',
     '2a,4a^3', 'polynomial_like_term_answer'),
    (NESTED_BRACKETS, '안쪽 괄호부터 풀어서 다음 식을 간단히 하여라. $3x-[2x-(x-4)]$',
     '4x-4', 'algebra_distribution_error'),
    (AFFINE_INEQUALITY_ORDER, r'부등식 $-4x+3>-4y+3$이 성립할 때, 빈칸에 알맞은 부등호를 써넣어라. $x \square y$',
     'x>y', 'inequality_property_direction'),
)


def _degree_work(problem):
    if problem.goal == 'choice':
        proof = []
        for label, entry in zip(_LABELS, problem.entries):
            degree = problem._number(entry)
            reason = '분모에 문자가 있다' if entry[1] else '차수가 없다' if degree is None else f'차수={degree}'
            proof.append(f'{label}: {reason}')
        return (*proof, ','.join(sorted(problem.answer)) or '없음')
    terms, _ = problem.entries[0]
    key, value = max(terms, key=lambda item: sum(power for _, power in item[0]))
    answer = str(problem.answer)
    if problem.goal == 'degree_and_linear':
        answer += ', 일차식이다' if problem.answer == 1 else ', 일차식이 아니다'
    return f'최고차항={_spelling({key: value})}', answer


def _algebra_work(problem):
    expanded = []
    for sign, expression in _signed_addends(problem.expression):
        terms, _ = _value(expression)
        expanded.append(_spelling({key: sign * value for key, value in terms.items()}))
    return '+'.join(expanded).replace('+-', '-'), _spelling(dict(problem.terms))


def _inequality_work(problem):
    target = f'{problem.left}{problem.relation}{problem.right}'
    if problem.multiplier == 1:
        operation = f'양변에 {abs(problem.offset)}을 ' + ('더하면' if problem.offset > 0 else '빼면')
    elif problem.offset == 0:
        operation = f'양변에 {problem.multiplier}을 곱하면'
    else:
        a, b = problem.variables
        scale, _ = problem.given_pair
        operation = f'{scale}*{a}{problem.given_relation}{scale}*{b}'
        if problem.target_pair == (scale, 0):
            relation = problem.given_relation if scale > 0 else _REVERSED[problem.given_relation]
            operation = f'{a}{relation}{b}'
    return operation, target


def _like_terms_work(problem):
    def text(terms):
        return ','.join(_spelling({key: coefficient}) for key, coefficient in sorted(terms))

    if problem.reference is not None:
        letters = _spelling({problem.reference: 1}) if problem.reference else '상수'
        return f'문자 부분={letters}', str(len(problem.answer)) if problem.count else text(problem.answer)
    groups = sorted(problem.answer, key=lambda group: sorted(group))
    proof = []
    for group in groups:
        letters = next(iter(group))[0]
        label = _spelling({letters: 1}) if letters else '상수'
        proof.append(f'{label}항: {text(group)}')
    return (*proof, ';'.join(map(text, groups)))


def algebra_222_work(problem):
    if isinstance(problem, DegreeProblem):
        return _degree_work(problem)
    if isinstance(problem, AlgebraPractice):
        return _algebra_work(problem)
    if isinstance(problem, AffineInequalityProperty):
        return _inequality_work(problem)
    assert problem.type_code == LIKE_TERMS
    return _like_terms_work(problem)


def _read(text):
    return read_polynomial_classification(text) or read_core_m2(text) or read_algebra_practice(text)


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'reason'), ALGEBRA_222_CASES)
def test_core_222_algebra_checks_first_mistake_and_requires_reasoning(code, prompt, wrong, reason):
    problem = _read(prompt)
    assert problem.type_code == code
    assert problem.check_step(wrong, set())[:3] == (False, False, reason)
    work = algebra_222_work(problem)
    assert problem.check_step(work[-1], set(), require_reasoning=True)[:2] == (True, False)
    resolved = set()
    assert all(problem.check_step(step, resolved, require_reasoning=True)[0] for step in work[:-1])
    assert problem.check_step(work[-1], resolved, require_reasoning=True)[:2] == (True, True)


def test_algebra_222_manifest_originals_are_distinct_and_allow_independent_reasoning():
    manifest = catalog.CURATED_DATA.with_name('learning_curated_core_222_algebra.json')
    entries = json.loads(manifest.read_text(encoding='utf-8'))
    keys, source_ids = set(), set()
    counts = Counter()
    with catalog.bank_connection(catalog.DEFAULT_BANK) as db:
        for entry in entries:
            row = db.execute(catalog._TEXT_SCOPE + ' AND q.id=?', (entry['question_id'],)).fetchone()
            assert row['source_topic_code'] == entry['type_code']
            assert catalog._matches_source_answer(row, entry)
            assert catalog._source_digest(row['question_text']) == entry['source_text_sha256']
            assert row['source_id'] not in source_ids
            source_ids.add(row['source_id'])
            problem = _read(entry['target_text'])
            assert problem.type_code == entry['type_code'] and problem.key not in keys
            keys.add(problem.key)
            counts[problem.type_code] += 1
            resolved = set()
            *proof, answer = algebra_222_work(problem)
            assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False), row['id']
            assert all(problem.check_step(step, resolved, require_reasoning=True)[0] for step in proof), row['id']
            assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True), row['id']
    assert counts == dict.fromkeys((case[0] for case in ALGEBRA_222_CASES), 5)


def test_nested_brackets_keeps_explicit_sibling_route_and_rejects_bare_equality_as_evidence():
    expression = '3x-[2x-(x-4)]'
    assert read_algebra_practice(expression) is None
    legacy = read_algebra_practice(f'다항식의 덧셈과 뺄셈으로 다음 식을 간단히 하여라. ${expression}$')
    assert legacy.type_code == '8102027'
    nested = read_algebra_practice(f'안쪽 괄호부터 풀어서 다음 식을 간단히 하여라. ${expression}$')
    assert nested.check_step(f'{expression}=2x-4', set(), require_reasoning=True)[:2] == (True, False)


def test_degree_checks_highest_term_after_cancellation_and_affine_inequality_preserves_boundary():
    degree = _read('다항식 $x^3+2x- x^3$의 차수를 구하여라.')
    assert degree.check_step('최고차항=x^3', set())[0] is False
    assert degree.answer == 1
    order = _read(r'$-3a+2\leq-3b+2$일 때, a와 b의 대소 관계를 부등호를 사용하여 나타내어라.')
    assert order.check_step('a>b', set())[0] is False
    assert order.check_step('b<=a', set())[:2] == (True, True)


def test_classification_reads_original_choice_labels_and_heading_first_questions():
    choices = _read('다음 보기 중 일차식인 것을 모두 골라라. ㉠ $a$ ㉡ $x^2-1$ ㉢ $3/x$ ㉣ $x/3$')
    assert choices.answer == {'ㄱ', 'ㄹ'}
    groups = _read('다음 식에서 동류항을 말하여라. $12x-6y-4y-5x$')
    assert groups.check_step('12x와 -5x, -6y와 -4y', set())[:2] == (True, True)


def test_classification_counts_repeated_terms_and_can_verify_the_zero_polynomial():
    prefix = '다음 중 $-2x$와 동류항인 것의 개수를 구하여라. '
    repeated = _read(prefix + '$x,x,2y$')
    assert repeated.key != _read(prefix + '$x,2y$').key
    assert repeated.check_step('1개', set())[0] is False
    assert repeated.check_step('2개', set())[:2] == (True, True)

    zero = _read('다항식 $x-x$의 차수를 구하여라.')
    resolved = set()
    assert zero.check_step('차수 없음', resolved, require_reasoning=True)[:2] == (True, False)
    assert zero.check_step('정리한 식=x', resolved, require_reasoning=True)[:2] == (False, False)
    assert zero.check_step('정리한 식=0', resolved, require_reasoning=True)[:2] == (True, False)
    assert zero.check_step('차수 없음', resolved, require_reasoning=True)[:2] == (True, True)
    assert _read('다항식 $x/x$의 차수를 구하여라.') is None
