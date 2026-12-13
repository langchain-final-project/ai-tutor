"""학생 API의 오답 판정부터 독립 풀이와 복습 기록까지 확인한다."""

from collections import Counter
from datetime import timedelta

import pytest
from app.db.student_store import bank_connection
from app.tutor import learning_catalog as catalog
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_plane import PlaneProblem
from app.tutor.geometry_pythagorean import RightTriangleChoices
from app.tutor.problem_target import prepare_target
from app.tutor.radical_practice import RadicalPractice
from test_core_222_algebra import ALGEBRA_222_CASES, algebra_222_work
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture

_CASES = (
    *ALGEBRA_222_CASES,
    ('7101022', '두 자연수의 최소공배수가 12일 때, 공배수 중 50 이하인 것의 개수를 구하여라.',
     '5개', 'common_multiples_answer_changed'),
    ('8105019', ('일차함수 $y=2x+3$의 그래프를 $y$축의 방향으로 $a$만큼 평행이동하면 점 $(2,11)$을 지난다. '
                 '이때 $a$의 값을 구하여라.'), '2*2+3-a=11', 'core207_wrong_answer'),
    ('9101010', r'다음을 계산하여라. $\sqrt{(-8)^2}-(\sqrt{3})^2$', '-11', 'radical_value_changed'),
    ('9101057', r'다음 식을 전개하여라. $\sqrt{7}(\sqrt{3}-\sqrt{7})$', '√21-√7', 'radical_value_changed'),
    ('7206003', '십육각형의 한 꼭짓점에서 그을 수 있는 대각선의 개수를 구하여라.',
     '1', 'geometry_plane_calculation_changed'),
    ('7206005', '대각선의 개수가 77개인 다각형을 구하여라.', '1', 'geometry_plane_calculation_changed'),
    ('7206018', '내각의 크기의 합이 2520°인 다각형의 변의 개수를 구하여라.',
     '1', 'geometry_plane_calculation_changed'),
    ('7206025', '정십이각형의 한 외각의 크기를 구하여라.', '1', 'geometry_plane_calculation_changed'),
    ('7206042', '반지름의 길이가 11cm인 원의 넓이를 구하여라.', '1', 'geometry_plane_calculation_changed'),
    ('7206045', '반지름의 길이가 10cm이고 호의 길이가 6πcm인 부채꼴의 넓이를 구하여라.',
     '1', 'geometry_plane_calculation_changed'),
    ('8208014', '다음 중 직각삼각형이 되는 것을 모두 골라라. ㄱ. 3, 4, 5; ㄴ. 4, 6, 8; ㄷ. 1, √2, √3',
     'ㄴ', 'pythagorean_choices_changed'),
)

_BANK_WORK = {
    '42268': ('공배수=24n', '4개'),
    '42269': ('18의 배수:36,54', '54'),
    '60961': ('공배수=15n', '6개'),
    '62778': ('공배수=20n', '20,40,60,80'),
    '00995': ('공배수=26n', '7개'),
    '46493': ('3+2+a=7', 'a=2'),
    '37977': ('(-2)*(-1)+3=a', 'a=5'),
    '46491': ('2*2-1+a=5', 'a=2'),
    '30988': ('3*2-b-2=-3', 'b=7'),
    '30963': ('2/3*6-8+a=-1', 'a=3'),
}


def _plane_work(problem):
    formulas = {}
    for stage, pairs in problem.proofs:
        left, right = pairs[0]
        formulas.setdefault(stage, f'{left}={right}')
    answer = dict(problem.facts)[problem.goal]
    if problem.polygon_name:
        prefix = '정' if problem.regular_name else ''
        answer = f'{prefix}{answer}각형'
    return (*formulas.values(), answer)


def _right_triangle_work(problem):
    work = []
    for label, candidate in problem.choices:
        a, b, c = candidate.sides
        short_squares = a.polynomial[0] + b.polynomial[0]
        relation = '=' if short_squares == c.polynomial[0] else '<' if short_squares < c.polynomial[0] else '>'
        work.append(f'{label}: ({a.text})^2+({b.text})^2{relation}({c.text})^2')
    return (*work, ','.join(sorted(problem.answer)) or '없음')


def _work(problem, source_id=None):
    if source_id and problem.type_code in {'7101022', '8105019'}:
        return _BANK_WORK[source_id.rsplit('_', 1)[-1].removesuffix('.png')]
    if isinstance(problem, PlaneProblem):
        return _plane_work(problem)
    if isinstance(problem, RightTriangleChoices):
        return _right_triangle_work(problem)
    if isinstance(problem, RadicalPractice):
        answer = spelling(dict(problem.exact))
        return f'{problem.expression}={answer}', answer
    if problem.type_code == '7101022':
        return '공배수=12n', '4개'
    if problem.type_code == '8105019':
        return '2*2+3+a=11', 'a=4'
    return algebra_222_work(problem)


def test_each_new_type_has_five_distinct_eligible_originals_with_verified_answers():
    items, error = catalog.load_catalog()
    assert error is None
    codes = {code for code, *_ in _CASES}
    selected = [item for item in items
                if item['type_code'] in codes and item.get('source_kind') != 'authored']
    assert len(codes) == 15
    assert Counter(item['type_code'] for item in selected) == dict.fromkeys(codes, 5)
    assert len({item['source_id'] for item in selected}) == len(selected) == 75
    assert len({catalog.problem_key(item['target_text']) for item in selected}) == len(selected)
    with bank_connection(catalog.DEFAULT_BANK) as bank:
        for item in selected:
            row = bank.execute(
                catalog._TEXT_SCOPE + ' AND q.id=?', (item['source_question_id'],),
            ).fetchone()
            assert row and row['source_id'] == item['source_id'] and row['source_topic_code'] == item['type_code']
            assert 'answer' not in item and 'expected_answer' not in item
            target = item['target_text']
            problem = prepare_target(target).problem
            assert problem.type_code == item['type_code']
            *evidence, answer = _work(problem, item['source_question_id'])
            assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False)
            resolved = set()
            assert all(problem.check_step(line, resolved, require_reasoning=True)[0] for line in evidence)
            assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('code', 'target', 'wrong', 'reason'), _CASES, ids=[case[0] for case in _CASES])
def test_new_type_reaches_independent_work_and_review(learner, code, target, wrong, reason):
    _, _, client, _, clock = learner
    source = new_tutor(client, target)
    failed, _ = turn(client, source['id'], lines=(wrong,))
    verdict = failed['events'][-1]['response']['verification']
    assert verdict['first_error_step_id'] == 'line-1' and verdict['steps'][0]['reason_code'] == reason
    assert not failed['state']['solved']
    assert failed['events'][-1]['response']['action'] == 'retry'
    assert not failed['state']['assisted'] and failed['state']['hint_count'] == 0
    fixed, _ = turn(client, source['id'], lines=_work(prepare_target(target).problem))
    # 오답을 스스로 고친 경우에는 힌트를 받은 것으로 기록하지 않는다.
    assert fixed['state']['solved'] and not fixed['state']['assisted']
    assert fixed['state']['hint_count'] == 0

    path = start(client, source)
    assert path['type']['code'] == code
    signatures = {catalog.problem_key(target)}
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        activity = path['history'][-1]
        assert path['phase'] == phase and activity['is_new_question']
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        key = catalog.problem_key(attempt['target_text'])
        assert key not in signatures
        signatures.add(key)
        problem = prepare_target(attempt['target_text']).problem
        assert problem.type_code == code
        work = _work(problem, activity['source_question_id'])
        if phase == 'independent':
            bare, _ = turn(client, attempt['id'], lines=work[-1:])
            assert not bare['state']['independent_verified']
        result, _ = turn(client, attempt['id'], lines=work)
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
