"""원본·정답과 검증용 조건을 대조하고 독립 풀이의 근거를 확인한다."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pytest
from app.db.student_store import bank_connection
from app.tutor.learning_catalog import _first_numbered_answer, _numbered_answer
from app.tutor.problem_target import prepare_target
from app.tutor.quadratic_function_practice import (
    QUADRATIC_FUNCTION_TYPES,
    matches_quadratic_function_answer,
    read_quadratic_function_practice,
)
from app.tutor.radical_practice import (
    RADICAL_TYPES,
    matches_radical_answer,
    read_radical_practice,
)
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical

DATA = Path(__file__).parents[1] / 'app' / 'tutor'


@pytest.mark.parametrize(('name', 'types', 'read', 'matches'), [
    ('radical', RADICAL_TYPES, read_radical_practice, matches_radical_answer),
    ('quadratic_function', QUADRATIC_FUNCTION_TYPES, read_quadratic_function_practice, matches_quadratic_function_answer),
])
def test_bank_originals_have_exact_answers_and_distinct_problem_keys(name, types, read, matches):
    entries = json.loads((DATA / f'learning_curated_{name}.json').read_text(encoding='utf-8'))
    if name == 'radical':
        for family in ('core_m3', 'core_222_radical'):
            extra = json.loads((DATA / f'learning_curated_{family}.json').read_text(encoding='utf-8'))
            entries.extend(entry for entry in extra if entry['type_code'] in types)
    if name == 'quadratic_function':
        extra = json.loads((DATA / 'learning_curated_extrema_spread.json').read_text(encoding='utf-8'))
        entries.extend(entry for entry in extra if entry['type_code'] in types)
    counts = Counter(entry['type_code'] for entry in entries)
    assert counts.keys() == types.keys() and min(counts.values()) >= 5
    sources, signatures = set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            row = bank.execute('''SELECT * FROM questions q WHERE id=? AND figure_text IS NULL
                AND NOT EXISTS(SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''',
                (entry['question_id'],)).fetchone()
            assert row and row['source_topic_code'] == entry['type_code']
            assert row['question_type'] == '단답형' and row['subquestion_number'] is None
            assert row['source_id'] not in sources
            sources.add(row['source_id'])
            for column, digest in [('question_text', 'source_text_sha256'), ('answer', 'source_answer_sha256')]:
                assert sha256(canonical(row[column]).encode()).hexdigest() == entry[digest]
            answer = row['answer']
            if number := entry.get('subquestion'):
                answer = _numbered_answer(answer, number) or _first_numbered_answer(answer, number)
            problem = read(entry['target_text'])
            assert problem is not None and problem.type_code == entry['type_code']
            assert problem.key not in signatures
            signatures.add(problem.key)
            assert answer and matches(problem, answer), entry['question_id']


@pytest.mark.parametrize(('target', 'code', 'wrong', 'proof'), [
    ('72의 제곱근을 모두 구하여라.', '9101002', 'x=6', ('x^2=72', 'x=±6√2')),
    (r'다음 수를 근호를 사용하지 않고 나타내어라. $\sqrt{(-3)^2}$', '9101005', '√((-3)^2)=-3', ('√((-3)^2)=3',)),
    (r'다음 두 수의 대소 관계를 부등호로 나타내어라. $-\sqrt{5},\sqrt{8}$', '9101021', '5<8', ('-√5<0<√8',)),
    (r'다음 수 중 무리수의 개수를 구하여라. $2,\sqrt{7},\pi$', '9101026',
     '무리수: 2, π', ('무리수:√7,π', '2개')),
    (r'다음을 $a\sqrt{b}$의 꼴로 나타내어라. $\sqrt{108}$', '9101040', '√108=3√3', ('√108=√(36*3)=6√3',)),
    (r'다음 수의 분모를 유리화하여라. $\frac{2}{\sqrt{3}}$', '9101044', '2/√3=2√3/2', ('2/√3=2√3/3',)),
    (r'다음 식을 간단히 하여라. $2\sqrt{3}\times\sqrt{8}\div\sqrt{2}$', '9101046',
     '2√3*√8/√2=2√3', ('2√3*√8/√2=4√3',)),
    (r'다음 식을 간단히 하여라. $4\sqrt{3}+3\sqrt{3}-6\sqrt{3}$', '9101052',
     '4√3+3√3-6√3=√10', ('4√3+3√3-6√3=√3',)),
    (r'다음을 계산하여라. $\sqrt{(-8)^2}-(\sqrt{3})^2$', '9101010',
     '√((-8)^2)-(√3)^2=-11', ('√((-8)^2)-(√3)^2=8-3=5',)),
    (r'다음 식을 전개하여라. $\sqrt{7}(\sqrt{3}-\sqrt{7})$', '9101057',
     '√7(√3-√7)=√21-√7', ('√7(√3-√7)=√7*√3-√7*√7', '√21-7')),
])
def test_radical_first_error_and_exact_alternative_work(target, code, wrong, proof):
    problem = read_radical_practice(target)
    assert problem and problem.type_code == code
    assert problem.check_step(wrong, set(), require_reasoning=True)[:2] == (False, False)
    resolved = set()
    for step in proof[:-1]:
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(proof[-1], resolved, require_reasoning=True)[:2] == (True, True)


def test_square_root_calculation_accepts_verified_partial_steps():
    problem = read_radical_practice(r'다음을 계산하여라. $\sqrt{(-8)^2}-(\sqrt{3})^2$')
    resolved = set()
    assert problem.check_step('8-3=5', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('√((-8)^2)=-8', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('√((-8)^2)=8', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(√3)^2=3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('8-3=5', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('target', 'code', 'wrong', 'proof'), [
    ('이차함수 y=3x^2에서 x의 값이 2에서 4로 증가할 때, y의 값의 증가량을 구하여라.', '9104004',
     'f(4)-f(2)=60', ('f(4)=48', 'f(2)=12', '48-12=36')),
    ('이차함수 y=a(x-2)^2의 그래프가 점 (1,2)를 지날 때, 상수 a의 값을 구하여라.', '9104007',
     '2=a(1+2)^2', ('2=a(1-2)^2', 'a=2')),
    ('이차함수 y=3x^2의 그래프를 x축의 방향으로 2만큼, y축의 방향으로 5만큼 평행이동한 포물선의 식을 구하여라.',
     '9104024', 'y=3(x+2)^2+5', ('(2,5)', 'y=3(x-2)^2+5')),
    ('이차함수 y=2x^2+8x+5를 y=a(x-p)^2+q의 꼴로 나타내어라.', '9104035',
     'y=2(x+2)^2+5', ('y=2(x^2+4x)+5=2(x+2)^2-3',)),
    ('이차함수 y=-x^2+6x+12의 그래프의 축의 방정식을 구하여라.', '9104036',
     'x=-3', ('x=-6/(-2)=3',)),
    ('이차함수 y=-2x^2-8x+5의 그래프에서 꼭짓점의 좌표를 구하여라.', '9104037',
     'x=2', ('y=-2(x+2)^2+13', '(-2,13)')),
    ('이차함수 y=-x^2+6x+12의 그래프에서 x의 값이 증가할 때, y의 값이 감소하는 x의 값의 범위를 구하여라.',
     '9104039', 'x<3', ('x=-6/(-2)=3', 'x>3')),
    ('꼭짓점의 좌표가 (0,2)이고, 점 (2,-1)을 지나는 이차함수의 식을 구하여라.', '9104041',
     'y=(3/4)x^2+2', ('y=ax^2+2', '-1=4a+2', 'y=-(3/4)x^2+2')),
])
def test_parabola_first_error_and_exact_alternative_work(target, code, wrong, proof):
    problem = read_quadratic_function_practice(target)
    assert problem and problem.type_code == code
    assert problem.check_step(wrong, set(), require_reasoning=True)[:2] == (False, False)
    resolved = set()
    for step in proof[:-1]:
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(proof[-1], resolved, require_reasoning=True)[:2] == (True, True)


def test_correct_result_needs_specific_reasoning_in_both_families():
    principal = read_radical_practice(r'다음 수를 근호를 사용하지 않고 나타내어라. $\sqrt{25}$')
    assert principal.check_step('5', set(), require_reasoning=True)[:2] == (True, False)
    assert principal.check_step('2+3=5', set(), require_reasoning=True)[:2] == (True, False)
    assert principal.check_step('±5', set(), require_reasoning=True)[:2] == (False, False)
    parabola = read_quadratic_function_practice('이차함수 y=3x^2에서 x의 값이 2에서 4로 증가할 때, y의 값의 증가량을 구하여라.')
    resolved = set()
    assert parabola.check_step('36', resolved, require_reasoning=True)[:2] == (True, False)
    assert parabola.check_step('f(4)=48', resolved, require_reasoning=True)[:2] == (True, False)
    assert parabola.check_step('36', resolved, require_reasoning=True)[:2] == (True, False)
    assert parabola.check_step('f(4)-f(2)=36', resolved, require_reasoning=True)[:2] == (True, True)


def test_graph_conditions_and_invalid_real_roots_remain_unverified():
    assert read_radical_practice('-6의 제곱근을 구하여라.') is None
    assert read_radical_practice('다음 수직선에서 √2의 위치를 구하여라.') is None
    assert read_quadratic_function_practice('이차함수 그래프를 보고 꼭짓점의 좌표를 구하여라.') is None
    assert read_quadratic_function_practice('포물선 y=x^2+3x+2의 그래프를 그려라.') is None


@pytest.mark.parametrize(('target', 'good', 'wrong'), [
    ('9의 양의 제곱근을 구하여라.', '3', '±3'),
    ('다음 수의 음의 제곱근을 구하여라. 9', '-3', '3'),
    ('제곱하면 9이 되는 수를 모두 구하여라.', '±3', '4'),
])
def test_only_requested_square_root_signs_are_accepted(target, good, wrong):
    problem = read_radical_practice(target)
    assert problem and problem.type_code == '9101002'
    assert problem.check_step(wrong, set(), require_reasoning=True)[:2] == (False, False)
    resolved = set()
    assert problem.check_step('x^2=9=3^2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(good, resolved, require_reasoning=True)[:2] == (True, True)


def test_same_sign_root_comparison_still_requires_comparison_evidence():
    problem = read_radical_practice(r'다음 두 수의 대소 관계를 비교하여라. $\sqrt{5},\sqrt{8}$')
    assert problem is not None
    resolved = set()
    for step in ('0<√5', '0<√8', '√5<√8', '5<8'):
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('√5<√8', resolved, require_reasoning=True)[:2] == (True, True)


def test_radical_comparison_needs_a_comparison_operator():
    problem = read_radical_practice('다음 두 수의 대소 관계를 비교하여라. $√5,√8$')
    assert problem is not None
    with pytest.raises(ValueError, match='Expected a comparison'):
        problem.check_step('√5,√8', set())


@pytest.mark.parametrize(('reader', 'target'), [
    (read_radical_practice, r'다음을 $a\sqrt{b}$의 꼴로 나타내어라.(1) $\sqrt{12}$ (2) $\sqrt{20}$'),
    (read_radical_practice, r'다음을 $a\sqrt{b}$의 꼴로 나타내어라. $\sqrt{2}+\sqrt{3}$'),
    (read_radical_practice, r'다음 수를 근호를 사용하지 않고 나타내어라. $\sqrt{2}$'),
    (read_radical_practice, '두 자리의 짝수인 자연수 x에 대하여 √x가 무리수가 되는 x의 개수를 구하여라.'),
    (read_quadratic_function_practice, '다음 이차함수의 꼭짓점을 구하여라. (1) y=x²-2x+1 (2) y=x²+4x+1'),
    (read_quadratic_function_practice, '이차함수 y=3x+5에서 x의 값이 2에서 4로 증가할 때, y의 값의 증가량을 구하여라.'),
    (read_quadratic_function_practice, '포물선 y=ax²의 그래프가 점 (1,0)을 지날 때 a의 값을 구하여라.'),
    (read_quadratic_function_practice, '이차함수 y=ax²의 그래프가 점 (1,2)와 (2,0)을 지날 때 a의 값을 구하여라.'),
    (read_quadratic_function_practice, '이차함수 f(x)=x²+ax에서 f(1)=2, f(2)=8일 때, a의 값을 구하여라.'),
    (read_quadratic_function_practice, '이차함수 y=x²-2x의 그래프에서 x의 값이 증가할 때, y의 값이 감소하지 않는 x의 값의 범위를 구하여라.'),
])
def test_incompatible_or_multi_problem_prompts_are_not_reduced_to_one_assumption(reader, target):
    assert reader(target) is None


@pytest.mark.parametrize('target', [
    ('이차함수 y=-2x²의 그래프를 x축의 방향으로 2만큼, y축의 방향으로 -5만큼 '
     '평행이동한 후 x축에 대하여 대칭이동한 그래프의 식을 구하여라.'),
    '이차함수 y=2(x+3)²-5의 그래프를 y축에 대하여 대칭이동한 그래프가 점 (4,k)를 지날 때 k의 값을 구하여라.',
    ('이차함수 y=x²의 그래프를 x축의 방향으로 2만큼, y축의 방향으로 5만큼 '
     '평행이동한 그래프가 점 (4,k)를 지날 때 k의 값을 구하여라.'),
    ('이차함수 y=x²의 그래프를 x축의 방향으로 2만큼, y축의 방향으로 5만큼 평행이동한 뒤 '
     'x축의 방향으로 1만큼 더 평행이동한 그래프의 식을 구하여라.'),
])
def test_unhandled_graph_transformations_do_not_credit_the_original_formula(target):
    prepared = prepare_target(target)
    assert prepared.problem is None
    assert prepared.analysis['status'] == 'open_problem'


def test_axis_proof_needs_original_coefficients():
    problem = read_quadratic_function_practice('이차함수 y=-x²+6x+12의 그래프의 축의 방정식을 구하여라.')
    assert problem is not None
    assert problem.check_step('x=9/3=3', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=-b/(2a)=3', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step(r'x=\frac{-6}{-2}=3', set(), require_reasoning=True)[:2] == (True, True)
    zero_axis = read_quadratic_function_practice('이차함수 y=x²+5의 그래프의 축의 방정식을 구하여라.')
    assert zero_axis.check_step('x=b/(2a)=0', set(), require_reasoning=True)[:2] == (False, False)


def test_general_axis_formula_and_symbolic_repetition_do_not_return_an_answer():
    axis = read_quadratic_function_practice('이차함수 y=-x²+6x+12의 그래프의 축의 방정식을 구하여라.')
    assert axis is not None
    assert axis.check_step('x=-b/(2a)', set(), require_reasoning=False)[:2] == (True, False)
    delta = read_quadratic_function_practice('이차함수 y=3x^2에서 x의 값이 2에서 4로 증가할 때, y의 값의 증가량을 구하여라.')
    assert delta is not None
    assert delta.check_step('f(4)-f(2)=f(4)-f(2)', set(), require_reasoning=True)[:2] == (True, False)


def test_numeric_lines_do_not_complete_a_formula_question():
    problem = read_quadratic_function_practice('꼭짓점의 좌표가 (0,2)이고, 점 (2,0)을 지나는 이차함수의 식을 구하여라.')
    assert problem is not None
    resolved = set()
    assert problem.check_step('f(0)-f(2)=2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('y=-x^2/2+2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('0=4a+2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('y=-x^2/2+2', resolved, require_reasoning=True)[:2] == (True, True)


def test_completion_proof_needs_a_real_change_from_the_expanded_polynomial():
    problem = read_quadratic_function_practice('이차함수 y=2x^2+8x+5를 y=a(x-p)^2+q의 꼴로 나타내어라.')
    assert problem is not None
    assert problem.check_step('y=2(x+2)^2-3+0=2(x+2)^2-3', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('y=2(x^2+4x)+5=2(x+2)^2-3', set(), require_reasoning=True)[:2] == (True, True)


def test_fractional_coefficient_and_parentheses_are_valid_vertex_form():
    problem = read_quadratic_function_practice('이차함수 y=-(1/4)x^2+x+1을 y=a(x-p)^2+q의 꼴로 나타내어라.')
    assert problem is not None
    for result in ('(-1/4)(x-2)^2+2', '-(1/4)(x-2)^2+2'):
        assert problem.check_step('y=-(1/4)x^2+x+1=' + result, set(), require_reasoning=True)[:2] == (True, True)


def test_vertex_proof_uses_both_the_given_point_and_the_axis():
    problem = read_quadratic_function_practice(
        '이차함수 y=-3x^2+k*x-2의 그래프가 점 (-1,-11)을 지날 때, 꼭짓점의 좌표를 구하여라.'
    )
    assert problem is not None
    resolved = set()
    assert problem.check_step('x=-b/(2a)=1', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(1,1)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('-11=-3*(-1)^2+k*(-1)-2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(1,1)', resolved, require_reasoning=True)[:2] == (True, True)


def test_contradictory_alternate_bank_answers_are_not_accepted():
    radical = read_radical_practice(r'다음 수를 근호를 사용하지 않고 나타내어라. $\sqrt{4}$')
    assert radical is not None
    assert not matches_radical_answer(radical, '$2$ 또는 $3$')
    parabola = read_quadratic_function_practice('꼭짓점의 좌표가 (2,-3)이고, 점 (3,-1)을 지나는 이차함수의 식을 구하여라.')
    assert parabola is not None
    assert matches_quadratic_function_answer(parabola, r'\(y=2(x-2)^2-3 \text{ 또는 } y=2x^2-8x+5\)')
    assert not matches_quadratic_function_answer(parabola, r'\(y=2(x-2)^2-3 \text{ 또는 } y=2x^2-8x+9\)')
