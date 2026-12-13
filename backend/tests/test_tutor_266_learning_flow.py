"""Check the new extremum and spread work through the shared learning cycle."""

import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_centroid import TRIANGLE_CENTROID
from app.tutor.geometry_rotation import ROTATION_SOLID
from app.tutor.graph_drawing import AXIS_PARALLEL_LINE
from app.tutor.learning_catalog import CatalogSelection, DEFAULT_BANK, _curated_target, concept_cards, load_catalog, problem_key
from app.tutor.linear_context import LINEAR_CONTEXT_TYPES
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.quadratic_function_practice import GLOBAL_EXTREMA, _vertex_text, read_quadratic_function_practice
from app.tutor.statistics_practice import SPREAD_COMPARISON, read_statistics
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_learning_paths import learner, new_tutor
from test_tutor_238_learning_flow import _check_cycle


def _extremum_work(problem):
    a = problem.coefficients[2]
    h, k = problem.answer
    labels, needs_axis = problem.shape
    finite = '최솟값' if a > 0 else '최댓값'
    claims = [f'{label}={k}' if label == finite else f'{label}=없다' for label in labels]
    if needs_axis:
        claims.append(f'x={h}')
    return (f'y={_vertex_text(a, h, k)}', ','.join(claims))


def _spread_work(problem):
    return (*(f'{name}의 분산={variance}' for name, variance in problem.variances.items()),
            f'답={",".join(problem.answer)}')


@pytest.mark.parametrize(('code', 'body', 'wrong', 'work', 'work_for'), (
    (GLOBAL_EXTREMA, '이차함수 y=2x^2+4x+1의 최댓값과 최솟값을 각각 구하여라.',
     '최댓값=-1', ('y=2(x+1)^2-1', '최댓값=없다, 최솟값=-1'), _extremum_work),
    (SPREAD_COMPARISON, '다음 자료에서 분산이 가장 작은 집단을 구하여라.\nA: 0,4,8\nB: 8,9,10\nC: 3,5,7',
     'A의 분산=4', ('A의 분산=32/3', 'B의 표준편차=√(2/3)', 'C의 분산=8/3', 'B'), _spread_work),
))
def test_new_comparison_types_finish_independent_work_and_review(learner, code, body, wrong, work, work_for):
    _, _, client, _, clock = learner
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, work, work_for)


def test_extremum_needs_global_domain_and_checks_the_direction_and_vertex():
    assert read_quadratic_function_practice('0≤x≤4에서 이차함수 y=x²-6x+9의 최댓값을 구하여라.') is None
    problem = read_quadratic_function_practice('이차함수 y=-(x-2)^2+4의 최댓값과 최솟값을 각각 구하여라.')
    resolved = set()
    assert problem.check_step('위로 열린다', resolved)[:2] == (False, False)
    assert problem.check_step('최댓값=4,최솟값=4', resolved)[:2] == (False, False)
    assert problem.check_step('최댓값=4,최솟값=없다', resolved, require_reasoning=True)[2].endswith('_reasoning_required')
    assert problem.check_step('위로 볼록이다', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=2', resolved, require_reasoning=True)[:2] == (True, True)


def test_spread_uses_checked_group_values_and_does_not_guess_missing_observations():
    body = '다음 자료에서 분산이 가장 작은 집단을 구하여라.'
    assert read_statistics(f'{body}\nA: 2,4,?\nB: 2,2,2') is None
    assert read_statistics(f'{body}\n분산:\nA: -1\nB: 4') is None
    documented = '표준편차:\nA: √3\nB: 2'
    source = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{documented}'
    photo = dict(input_kind='photo', target_text=source, source_text=source, target_confirmed=True)
    assert prepare_session_target(photo).problem is None
    photo['visual_context'] = {'confirmed_conditions': documented}
    checked = prepare_session_target(photo)
    assert checked.learning_type_code == SPREAD_COMPARISON
    assert checked.problem.answer == ('A',)
    assert checked.problem.check_step('A', set(), require_reasoning=True)[2] == 'spread_reasoning_required'
    assert checked.problem.check_step('B의 표준편차=√3', set())[:2] == (False, False)


def test_axis_reference_requires_the_same_source_and_a_matching_solution():
    manifest = Path(__file__).resolve().parents[1] / 'app/tutor/learning_curated_axis_parallel.json'
    entry = json.loads(manifest.read_text())[0]
    with bank_connection(DEFAULT_BANK) as bank:
        row = bank.execute('SELECT * FROM questions WHERE id=?', (entry['question_id'],)).fetchone()
    assert _curated_target(row, entry) == entry['target_text']
    assert _curated_target(row, dict(entry, verified_model_answer='y=4/3')) is None
    assert _curated_target(row, dict(entry, source_answer_sha256='0' * 64)) is None
    assert _curated_target(row, dict(entry, source_model_answer_filename='다른_원본_A.json')) is None


def test_eight_types_have_five_distinct_originals_and_four_fresh_alternatives():
    items, error = load_catalog()
    assert error is None
    types = {*LINEAR_CONTEXT_TYPES, AXIS_PARALLEL_LINE, GLOBAL_EXTREMA, SPREAD_COMPARISON, ROTATION_SOLID, TRIANGLE_CENTROID}
    for code in types:
        stock = [item for item in items
                 if item['type_code'] == code and item.get('source_kind') != 'authored']
        assert len(stock) == len({item['source_id'] for item in stock}) == 5, code
        keys = {problem_key(item['target_text']) for item in stock}
        assert len(keys) == 5 and None not in keys and concept_cards(code), code
        assert all(bool(item.get('geometry_image')) is (code in {ROTATION_SOLID, TRIANGLE_CENTROID}) for item in stock)
        for source in stock:
            used = []
            for _ in range(4):
                item, fresh, _ = CatalogSelection(stock, used_ids=used).choose(
                    type_code=code, source_text=source['source_question_text'], source_target=source['target_text'], mode='independent',
                )
                assert fresh and item['source_id'] != source['source_id'], source['source_question_id']
                used.append(item['id'])
