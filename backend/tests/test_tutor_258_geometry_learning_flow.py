"""확인한 원본 사진에서 풀이 교정, 새 문제의 독립 풀이와 복습까지 확인한다."""

from pathlib import Path

import pytest

from app.tutor.geometry_circle import CIRCLE_EQUAL_CHORDS
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_solids import PYRAMID_AREA
from app.db.tutor_sessions import _prepared_type_reference
from app.tutor.geometry_three_parallels import THREE_PARALLELS
from app.tutor.problem_target import prepare_session_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, turn
from test_tutor_238_learning_flow import _check_cycle


_ASSETS = Path(__file__).resolve().parents[2] / 'data/problem_bank/geometry_assets'


def _pyramid_work(problem):
    area = spelling(problem.bindings['S'])
    return (f'겉넓이=밑넓이+밑면의둘레*옆면의높이/2={area}',)


def _chord_work(problem):
    roles = problem.chord_relation.roles
    given = {roles[side]: side for side in sorted(problem.given_names) if side in roles}
    goal_role = roles[problem.target]
    if goal_role in given:
        work = given[goal_role]
    elif goal_role == 'H' and 'W' in given:
        work = f"{given['W']}/2"
    else:
        assert goal_role == 'W'
        work = f"2*√({given['R']}^2-{given['D']}^2)"
    return (f'{problem.target}={work}={spelling(problem.answer)}',)


def _parallel_work(problem):
    first = next(pair for pair in problem.corresponding if problem.goal in pair)
    second = next(pair for pair in problem.corresponding if pair != first)
    return (f'{first[0]}:{second[0]}={first[1]}:{second[1]}',
            f'{problem.goal}={problem.facts.values[problem.goal]}')


PHOTO_CASES = (
    (PYRAMID_AREA, 'M1_2_07_00041_94816.png', '다음 그림과 같은 정사각뿔의 겉넓이를 구하여라.',
     '밑면의 한 변의 길이는 5 cm이고, 옆면 삼각형의 높이는 8 cm이다.',
     '겉넓이=5*5+4*5*8=185', ('겉넓이=5*5+4*(5*8/2)=105',), _pyramid_work),
    (CIRCLE_EQUAL_CHORDS, 'M3_2_06_00044_13705.png', '다음 그림의 원 O에서 현 CD의 길이를 구하여라.',
     '현 AB와 현 CD가 있다. M은 현 AB 위에 있다. N은 현 CD 위에 있다. OM⊥AB. ON⊥CD. OM=ON. AB=6 cm.',
     'CD=12', ('CD=AB=6',), _chord_work),
    (THREE_PARALLELS, 'M2_2_07_00041_38311.png', '다음 그림에서 직선 l∥m∥n일 때 EF의 길이를 구하여라.',
     '평행선 l,m,n과 두 직선의 교점은 각각 A-B-C와 D-E-F이다. AB=10 cm. BC=6 cm. DE=12 cm.',
     'AB:BC=EF:DE', ('AB:BC=DE:EF', 'EF=6*12/10=7.2'), _parallel_work),
)


def test_confirmed_geometry_can_refine_the_topic_without_discarding_explicit_choices():
    code, _, body, notes, *_ = PHOTO_CASES[0]
    target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    prior = {'selected_type': {'source_topic_code': '7206051'}}
    problem = dict(input_kind='photo', target_text=target, source_text=target, target_confirmed=True,
                   visual_context={'confirmed_conditions': notes}, type_match=prior)
    prepared = prepare_session_target(problem)
    reference = _prepared_type_reference(prepared, problem)
    assert reference['method'] == 'verified_geometry'
    assert reference['selected_type']['source_topic_code'] == code
    for extra in ({'target_confirmed': False}, {'visual_context': {}}, {'bank_reference': {'type_code': '7206051'}},
                  {'type_match': dict(prior, method='manual')}, {'type_match': dict(prior, crosscheck={'status': 'conflict'})}):
        candidate = dict(problem, **extra)
        assert _prepared_type_reference(prepared, candidate) == candidate['type_match']


@pytest.mark.parametrize(('code', 'file', 'body', 'notes', 'wrong', 'work', 'work_for'), PHOTO_CASES,
                         ids=[row[0] for row in PHOTO_CASES])
def test_new_original_geometry_photo_requires_confirmation_and_reaches_review(
        learner, approved_visual_type, code, file, body, notes, wrong, work, work_for):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, file, body, content=(_ASSETS / file).read_bytes())
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    pending, _ = turn(client, incomplete['id'], lines=work)
    assert pending['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not pending['state']['independent_verified']
    target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    unconfirmed = prepare_session_target(dict(incomplete, target_text=target))
    assert unconfirmed.problem is None and unconfirmed.clarification
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, target, version)
    assert source['type_match']['selected_type']['source_topic_code'] == code
    _check_cycle(client, clock, source, code, wrong, work, work_for)
