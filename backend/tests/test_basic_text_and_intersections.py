"""Focused coverage for the new exact reasoning and figure-confirmation paths."""

import re
from collections import Counter
from pathlib import Path

import pytest
from app.tutor.basic_text_extensions import REAL_ORDER, read_basic_text
from app.tutor.geometry_intersections import INTERSECTIONS
from app.tutor.geometry_problem import prepare_geometry
from app.tutor.learning_catalog import load_catalog
from app.tutor.rectangle_area import RECTANGLE_AREA
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, turn
from test_tutor_238_learning_flow import _check_cycle

learner = _learner_fixture


REAL_BODY = '다음 세 수 A=3, B=√7, C=√10의 대소 관계를 나타내어라.'
AREA_BODY = '넓이가 28m²인 직사각형 모양의 정원의 가로의 길이가 세로의 길이보다 3m 더 길다. 이 정원의 둘레의 길이를 구하여라.'
FIGURE_BODY = '아래 그림과 같은 입체도형에서 두 면 ABCD와 BFGC가 만나서 생기는 교선을 구하여라.'
FIGURE_NOTES = '면 ABCD와 면 BFGC가 표시되어 있다.'


def test_real_order_checks_both_pair_proofs_exactly():
    problem = read_basic_text(REAL_BODY)
    resolved = set()
    assert problem.check_step('A<B<C', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('B<A<C', resolved, require_reasoning=True)[2] == 'real_order_reasoning_required'
    assert problem.check_step('A-B<3>0', resolved, require_reasoning=True)[:2] == (True, False)
    assert not resolved
    assert problem.check_step('0<3-√7=A-B', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('A-C=3-√10<0', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('C>A>B', resolved, require_reasoning=True)[:2] == (True, True)


def test_rectangle_requires_area_model_and_physical_root_in_independent_mode():
    problem = read_basic_text(AREA_BODY)
    resolved = set()
    assert problem.check_step('22 m', resolved, require_reasoning=True)[2] == 'rectangle_reasoning_required'
    assert problem.check_step('22 m²', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('x(x+2)=28', resolved, require_reasoning=True)[2] == 'rectangle_model'
    assert problem.check_step('세로를 x로 놓는다', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('가로=x+3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x(x+3)=28', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('둘레=22', resolved, require_reasoning=True)[2] == 'rectangle_reasoning_required'
    assert problem.check_step('답: x=-7', resolved, require_reasoning=True)[2] == 'rectangle_physical_root'
    assert problem.check_step('x=-7 또는 x=4', resolved, require_reasoning=True)[2] == 'rectangle_root_candidates'
    assert problem.check_step('0<x<7', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('7*4=28m²', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('둘레=2*(4+7)=22', resolved, require_reasoning=True)[:2] == (True, True)


def test_intersections_use_only_the_checked_boundaries():
    assert prepare_geometry(FIGURE_BODY)[1]
    assert prepare_geometry(FIGURE_BODY, '면 ABDC와 면 BFGC가 표시되어 있다.')[1]
    assert prepare_geometry(FIGURE_BODY.replace('ABCD', 'ABBC'), FIGURE_NOTES)[1]
    problem, clarification = prepare_geometry(FIGURE_BODY, '면 BCDA와 면 C G F B가 표시되어 있다.')
    assert problem and not clarification
    assert problem.check_step('선분 AB', set())[:2] == (False, False)
    assert problem.check_step('선분 CB', set(), require_reasoning=True)[2] == 'intersection_reasoning_required'
    assert problem.check_step('면 BFGC와 면 ABCD의 공통 모서리=CB', set(), require_reasoning=True)[:2] == (True, True)
    count, _ = prepare_geometry('아래 입체도형에서 교선의 개수를 구하여라.', '입체도형은 오각뿔이다.')
    assert count.check_step('10', set(), require_reasoning=True)[2] == 'intersection_reasoning_required'
    assert count.check_step('교선=5+5=10', set(), require_reasoning=True)[:2] == (True, True)
    assert prepare_geometry('직육면체에서 교점의 개수와 교선의 개수의 합을 구하여라.')[0] is None
    assert prepare_geometry('직육면체에 구멍을 뚫어 만든 입체도형의 교선의 개수를 구하여라.')[0] is None


def _real_work(problem):
    answer = re.search('[ABCabc][<=>][ABCabc][<=>][ABCabc]', problem.help({'steps': []}, 'answer'))[0]
    left, middle, right = answer[::2]
    return f'{left}-{middle}{answer[1]}0', f'{middle}-{right}{answer[3]}0', answer


def _area_work(problem):
    model = problem.models[0]
    left, right = (f'(({scale})x+({offset}))' for scale, offset in (model.short, model.long))
    goals = {'long': '가로', 'short': '세로', 'gap': '차', 'perimeter': '둘레'}
    return f'{left}*{right}={problem.area}', f'x={problem.short}', *(
        f'{goals[goal]}={problem.values[goal]}' for goal in problem.goals)


def _intersection_work(problem):
    if problem.entities:
        first, second = problem.entities
        word = '공통점' if len(problem.answer[0]) == 1 else '공통모서리'
        return (f'{first}와 {second}의 {word}={problem.answer[0]}',)
    names = {'P': '교점', 'E': '교선'}
    return tuple(f'{names[goal]}={problem._count_formula(goal)}={answer}'
                 for goal, answer in zip(problem.goals, problem.answer))


def test_new_bank_types_have_distinct_verified_sources():
    catalog, error = load_catalog()
    assert error is None
    codes = {INTERSECTIONS, REAL_ORDER, RECTANGLE_AREA}
    items = [item for item in catalog if item['type_code'] in codes]
    counts = Counter(item['type_code'] for item in items)
    assert counts.keys() == codes and min(counts.values()) >= 5
    assert len({item['source_id'] for item in items}) == len(items)
    assert all(bool(item.get('geometry_image')) == (item['type_code'] == INTERSECTIONS) for item in items)


@pytest.mark.parametrize(('code', 'body', 'wrong', 'proof', 'work_for'), (
    (REAL_ORDER, REAL_BODY, 'A<B<C', ('B-A<0', 'A-C<0', 'B<A<C'), _real_work),
    (RECTANGLE_AREA, AREA_BODY, 'x(x+2)=28', ('x(x+3)=28', 'x=4', '둘레=22'), _area_work),
))
def test_new_text_reasoning_reaches_independent_and_review(learner, code, body, wrong, proof, work_for):
    _, _, client, _, clock = learner
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, proof, work_for)


def test_intersection_photo_confirms_and_reaches_independent_and_review(learner, approved_visual_type):
    _, app, client, _, clock = learner
    filename = 'M1_2_05_00041_96066.png'
    assets = Path(__file__).resolve().parents[2] / 'data' / 'problem_bank' / 'geometry_assets'
    endpoint, version = _upload_with_transcription(
        app, client, filename, FIGURE_BODY, content=(assets / filename).read_bytes(), legacy_thumbnail=True)
    incomplete, version = _confirm_and_start(client, endpoint, FIGURE_BODY, version)
    missing, _ = turn(client, incomplete['id'], intent='hint')
    assert missing['events'][-1]['response']['action'] == 'ask_confirmation'
    approved_visual_type(INTERSECTIONS)
    source, _ = _confirm_and_start(client, endpoint, f'{FIGURE_BODY}\n{VISUAL_CONDITIONS_HEADING}\n{FIGURE_NOTES}', version)
    _check_cycle(client, clock, source, INTERSECTIONS, '선분 CD', ('선분 BC',), _intersection_work)
