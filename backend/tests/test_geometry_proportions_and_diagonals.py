"""Exercise the new exact verifiers and their ordinary student learning flow."""

from collections import Counter
from pathlib import Path

import pytest
from app.tutor.geometry_diagonals import QUADRILATERAL_DIAGONALS
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_problem import prepare_geometry, read_geometry
from app.tutor.geometry_similarity_measures import SIMILAR_AREA, SIMILAR_CONE_VOLUME
from app.tutor.geometry_tangent_lengths import TANGENT_LENGTHS
from app.tutor.learning_catalog import load_catalog
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, turn
from test_tutor_238_learning_flow import _check_cycle

learner = _learner_fixture

_ASSETS = Path(__file__).resolve().parents[2] / 'data' / 'problem_bank' / 'geometry_assets'
_AREA = ('다음 그림의 △ABC에서 ∠ABD=∠ACB이고 AB=5cm, AD=3cm이다. '
         '△ABD의 넓이가 18cm²일 때 △DBC의 넓이를 구하여라.')
_CONE = ('다음 그림과 같이 원뿔 모양의 그릇에 40mL의 물을 넣었더니 높이의 1/2까지 찼다. '
         '가득 채우려면 몇 mL의 물을 더 넣어야 하는지 구하여라.')
_TANGENT = ('다음 그림에서 PA와 PB는 원 O의 접선이고 두 점 A, B는 접점이다. '
            'OB=4cm, PC=6cm일 때 PA의 길이를 구하여라.')
_DIAGONALS = ('다음 보기에서 두 대각선의 길이가 같은 사각형을 모두 골라라. '
              '[보기] ㄱ. 평행사변형 ㄴ. 등변사다리꼴 ㄷ. 마름모 ㄹ. 직사각형 ㅁ. 정사각형')


def _measure_work(problem):
    answer = problem.answer()
    ratio = ':'.join(map(str, problem.measure_ratio))
    measure = '넓이' if problem.type_code == SIMILAR_AREA else '부피'
    final = f'{answer.numerator}:{answer.denominator}' if len(problem.goals) == 2 else str(answer)
    return f'{measure}비={ratio}', final


def _tangent_work(problem):
    work = []
    first, second = problem.tangents
    radius = problem.radii[0]
    hyp = problem.hypotenuse
    if problem.gap:
        pc, oc = (''.join(sorted(point + problem.gap)) for point in (problem.external, problem.center))
        work.append(f'{hyp}={pc}+{oc}')
    work.extend((f'{first}={second}', f'{first}²+{radius}²={hyp}²'))
    answer = ', '.join(f'{alias or goal}={spelling(problem._arithmetic(goal))}' for alias, goal in problem.goals)
    return *work, answer


def _diagonal_work(problem):
    if not problem.required:
        return '등변사다리꼴은 수직이 아니다', problem.result[0]
    chosen = ('평행사변형', '직사각형', '마름모', '정사각형') if problem.count else problem.result
    return (*(f'{shape}: {"·".join(sorted(problem.required))}' for shape in chosen), ', '.join(map(str, problem.result)))


def test_geometry_expansion_has_five_distinct_originals_and_complete_independent_solutions():
    catalog, error = load_catalog()
    assert error is None
    work_for = {SIMILAR_AREA: _measure_work, SIMILAR_CONE_VOLUME: _measure_work,
                TANGENT_LENGTHS: _tangent_work, QUADRILATERAL_DIAGONALS: _diagonal_work}
    selected = [item for item in catalog if item['type_code'] in work_for]
    assert Counter(item['type_code'] for item in selected) == dict.fromkeys(work_for, 5)
    assert len({item['source_id'] for item in selected}) == 20
    for item in selected:
        problem = read_geometry(item['target_text'])
        has_image = problem.type_code != QUADRILATERAL_DIAGONALS
        assert bool(item.get('geometry_image')) is has_image
        resolved = set()
        lines = work_for[problem.type_code](problem)
        for line in lines:
            verdict = problem.check_step(line, resolved, require_reasoning=True)
            assert verdict[0], (item, line, verdict)
        assert verdict[1], (item, lines, verdict)


def test_area_uses_a_confirmed_point_and_rejects_length_ratio_or_unit():
    assert prepare_geometry(_AREA)[0] is None
    assert prepare_geometry(_AREA, 'D가 BC 위에 있다.')[0] is None
    verified, _ = prepare_geometry(_AREA, '점 D는 변 AC 위에 있다.')
    assert verified.type_code == SIMILAR_AREA
    assert verified.check_step('넓이비=5:3', set())[:2] == (False, False)
    assert verified.check_step('32m²', set())[:2] == (False, False)
    assert verified.check_step('32cm²', set(), require_reasoning=True)[2] == 'similar_measure_reasoning_required'
    assert verified.check_step('△DBC=18*(5²-3²)/3²', set(), require_reasoning=True)[:2] == (True, True)


def test_cone_checks_apex_direction_cubing_and_additional_volume():
    assert prepare_geometry(_CONE)[0] is None
    assert prepare_geometry(_CONE, '물이 꼭짓점에서부터 차 있는지 모른다.')[0] is None
    verified, _ = prepare_geometry(_CONE, '물이 원뿔의 꼭짓점에서부터 차 있다.')
    assert verified.type_code == SIMILAR_CONE_VOLUME
    assert verified.check_step('부피비=1:4', set())[2] == 'similar_measure_wrong_power'
    assert verified.check_step('320mL', set())[:2] == (False, False)
    assert verified.check_step('280L', set())[:2] == (False, False)
    assert verified.check_step('추가량=40*(2³-1³)/1³', set(), require_reasoning=True)[:2] == (True, True)
    assert verified.check_step('추가량=40*(2³-1)', set(), require_reasoning=True)[:2] == (True, True)
    multiple, _ = prepare_geometry('원뿔 모양의 그릇에 높이의 반까지 물을 부었다. 가득 채우려면 몇 배를 더 부어야 하는지 구하여라.',
                                  '물이 원뿔의 꼭짓점에서부터 차 있다.')
    assert multiple.check_step('7', set(), require_reasoning=True)[2] == 'similar_measure_reasoning_required'


def test_two_tangents_check_both_roles_without_using_unconfirmed_intersection():
    assert prepare_geometry(_TANGENT)[0] is None
    assert prepare_geometry(_TANGENT, 'C-P-O는 순서대로 일직선이다. 점 C는 원 O 위에 있다.')[0] is None
    verified, _ = prepare_geometry(_TANGENT, 'P-C-O는 순서대로 일직선이다. 점 C는 원 O 위에 있다.')
    assert verified.type_code == TANGENT_LENGTHS
    assert verified.check_step('OP=6cm', set())[:2] == (False, False)
    assert verified.check_step('∠APO=90°', set())[:2] == (False, False)
    assert verified.check_step('PA=PB', set(), require_reasoning=True)[:2] == (True, False)
    assert verified.check_step('PA=2√21cm', set(), require_reasoning=True)[2] == 'tangent_lengths_reasoning_required'


@pytest.mark.parametrize(('code', 'filename', 'body', 'notes', 'wrong', 'work_for'), (
    (SIMILAR_AREA, 'M2_2_07_00043_48119.png', _AREA, '점 D는 변 AC 위에 있다.', '넓이비=5:3', _measure_work),
    (SIMILAR_CONE_VOLUME, 'M2_2_07_00041_39110.png', _CONE, '물이 원뿔의 꼭짓점에서부터 차 있다.', '부피비=1:4', _measure_work),
    (TANGENT_LENGTHS, 'M3_2_06_00044_42791.png', _TANGENT, 'P-C-O는 순서대로 일직선이다. 점 C는 원 O 위에 있다.',
     '∠APO=90', _tangent_work),
))
def test_verified_photo_reaches_fresh_independent_attempt_and_review(
        learner, approved_visual_type, code, filename, body, notes, wrong, work_for):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, filename, body, content=(_ASSETS / filename).read_bytes())
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    missing, _ = turn(client, incomplete['id'], intent='hint')
    assert missing['events'][-1]['response']['action'] == 'ask_confirmation'
    target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, target, version)
    _check_cycle(client, clock, source, code, wrong, work_for(read_geometry(target)), work_for)


def test_diagonal_reasoning_reaches_independent_and_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, _DIAGONALS)
    _check_cycle(client, clock, source, QUADRILATERAL_DIAGONALS, '평행사변형',
                 _diagonal_work(read_geometry(_DIAGONALS)), _diagonal_work)
