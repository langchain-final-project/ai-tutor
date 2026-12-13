"""새 유형의 풀이 검증, 새 문제 선택, 무힌트 풀이와 복습을 학생 API에서 확인한다."""

from datetime import timedelta

import pytest

from app.tutor.geometry_circle import CIRCLE_CYCLIC_EXTERIOR
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_solids import CYLINDER_AREA, PRISM_AREA, PYRAMID_VOLUME
from app.tutor.geometry_triangles import MIDPOINT_PARALLEL
from app.tutor.geometry_trig import TRIG_FROM_RATIO
from app.tutor.number_theory import _prime_product
from app.tutor.problem_target import prepare_session_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


def _check_cycle(client, clock, source, code, wrong, correct_work, work_for):
    result, _ = turn(client, source['id'], lines=(wrong,))
    feedback = result['events'][-1]['response']['verification']
    assert feedback['first_error_step_id'] == 'line-1', feedback
    assert not result['state']['solved']
    corrected, _ = turn(client, source['id'], lines=correct_work)
    assert corrected['state']['solved'], corrected['events'][-1]['response']

    path = start(client, source)
    assert path['type']['code'] == code
    tried = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        item = path['history'][-1]
        assert path['phase'] == phase and item['is_new_question']
        assert item['source_question_id'] not in tried
        tried.add(item['source_question_id'])
        session_url = f"/tutor-sessions/{path['active_session_id']}"
        attempt = client.get(session_url).json()
        if attempt.get('geometry_image'):
            diagram = client.get(f'{session_url}/geometry-image')
            assert diagram.status_code == 200 and diagram.headers['content-type'] == 'image/png'
        checked = prepare_session_target(attempt)
        assert checked.learning_type_code == code, checked
        result, _ = turn(client, attempt['id'], lines=work_for(checked.problem))
        assert result['state']['solved'] and not result['state']['assisted'], result['events'][-1]['response']
        assert result['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert path['review_count'] == 1 and path['history'][-1]['outcome']['code'] == 'review_pass'


def _ratio_work(problem):
    given, = problem.given_names
    angle = given[-1]
    sine, cosine, tangent = (name + angle for name in ('sin', 'cos', 'tan'))
    if given == tangent:
        proof = (f'{cosine}²=1/(1+{tangent}²)', f'{sine}={tangent}*{cosine}')
    else:
        remaining = cosine if given == sine else sine
        proof = (f'{remaining}²=1-{given}²', f'{tangent}={sine}/{cosine}')
    return (*proof, *(f'{target}={spelling(answer)}' for target, answer in zip(problem.targets, problem.expected)))


def test_trig_ratio_photo_uses_verified_right_angle_and_reaches_fresh_review(learner, approved_visual_type):
    _, app, client, _, clock = learner
    body = '직각삼각형 ABC에서 sin B=5/13일 때, tan(90°-B)의 값을 구하여라.'
    endpoint, version = _upload_with_transcription(app, client, 'M3_2_05_00044_41912.png', body)
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    result, _ = turn(client, incomplete['id'], lines=('12/5',))
    assert result['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not result['state']['independent_verified']
    approved_visual_type(TRIG_FROM_RATIO)
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n∠C=90°.', version)
    _check_cycle(client, clock, source, TRIG_FROM_RATIO, 'tan B=12/5',
                 ('cos B²=1-sin B²', 'tan B=sin B/cos B', 'tan(90°-B)=12/5'), _ratio_work)


def _solid_work(problem):
    return tuple(f'{goal}={problem.formulas[goal][0]}={spelling(problem.bindings[goal])}' for goal in problem.goals)


def _midpoint_work(problem):
    (_, target), = problem.goals
    answer, = problem.expected
    for outer, half in problem._half_segments():
        if target == outer:
            return (f'{outer}=2*{half}={answer}',)
        if target == half:
            return (f'{half}={outer}/2={answer}',)
    raise AssertionError(problem.goals)


def _exterior_work(problem):
    relation = problem.angle_relation
    basis = relation.other if relation.other in problem.given_names else f'180-{relation.adjacent}'
    return (f'{problem.target}={basis}={spelling(problem.answer)}°',)


PHOTO_CASES = (
    (PRISM_AREA, 'M1_2_07_00043_12575.png', '다음 그림의 삼각기둥의 겉넓이를 구하여라.',
     '밑면은 직각삼각형이고 직각을 이루는 두 변의 길이는 5 cm, 12 cm이다. '
     '밑면의 빗변의 길이는 13 cm이고, 삼각기둥의 높이는 10 cm이다.',
     '겉넓이=밑넓이+밑면의둘레*높이', ('겉넓이=2*밑넓이+밑면의둘레*높이=360cm²',), _solid_work),
    (CYLINDER_AREA, 'M1_2_07_00043_12648.png', '다음 그림의 원기둥의 겉넓이를 구하여라.',
     '원기둥의 밑면의 반지름은 4 cm이고 높이는 7 cm이다.',
     '겉넓이=2*π*반지름*높이', ('겉넓이=2*π*4²+2*π*4*7=88π cm²',), _solid_work),
    (PYRAMID_VOLUME, 'M1_2_07_00043_13010.png', '다음 그림의 사각뿔의 부피를 구하여라.',
     '밑면은 한 변의 길이가 3 cm인 정사각형이고, 각뿔의 높이는 5 cm이다.',
     '부피=밑넓이*높이', ('부피=밑넓이*높이/3=15cm³',), _solid_work),
    (MIDPOINT_PARALLEL, 'M2_2_07_00041_38335.png', '다음 그림의 △ABC에서 x의 값을 구하여라.',
     'M은 AB의 중점이고 N은 AC 위에 있다. MN∥BC, MN=5cm, AC=8cm, AN=x.',
     'x=2*AC', ('x=AC/2=4',), _midpoint_work),
    (CIRCLE_CYCLIC_EXTERIOR, 'M3_2_06_00044_44506.png', '다음 그림에서 (1) ∠DCE의 크기를 구하여라.',
     '사각형 ABCD가 원에 내접한다. B-C-E는 순서대로 일직선 위에 있다. ∠BAD=110°, ∠ABC=80°.',
     '∠DCE=∠ABC', ('∠DCE=∠BAD=110°',), _exterior_work),
)


@pytest.mark.parametrize(('code', 'file', 'body', 'notes', 'wrong', 'work', 'work_for'), PHOTO_CASES,
                         ids=[row[0] for row in PHOTO_CASES])
def test_new_geometry_photo_checks_conditions_and_reaches_fresh_review(
        learner, approved_visual_type, code, file, body, notes, wrong, work, work_for):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, file, body, legacy_thumbnail=True)
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    missing, _ = turn(client, incomplete['id'], intent='hint')
    assert missing['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not missing['state']['independent_verified']
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}', version)
    _check_cycle(client, clock, source, code, wrong, work, work_for)


def _perfect_square_work(problem):
    support = ','.join(map(str, problem.odd_prime_factors)) or '없음'
    return (f'{problem.basis}={_prime_product(problem.basis)}', f'홀수 지수의 소인수={support}', str(problem.answer))


def _dice_work(problem):
    outcomes = sorted(problem.favorable)
    if len(problem.devices) == 1:
        listed = '{' + ','.join(str(outcome[0]) for outcome in outcomes) + '}'
    else:
        listed = ','.join('(' + ','.join(map(str, outcome)) + ')' for outcome in outcomes)
    return listed, f'{problem.answer}가지'


@pytest.mark.parametrize(('code', 'body', 'wrong', 'work', 'work_for'), (
    ('7101008', '108에 가장 작은 자연수를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. 곱해야 할 수를 구하여라.',
     '108=2²×3²', ('108=2²×3³', '홀수 지수의 소인수=3', '3'), _perfect_square_work),
    ('8209009', '서로 다른 공정한 주사위 두 개를 던질 때, 나온 눈의 합이 3 또는 11인 경우의 수를 구하여라.',
     '3가지', ('(1,2),(2,1),(5,6),(6,5)', '4가지'), _dice_work),
))
def test_new_calculation_uses_verified_work_and_fresh_review(learner, code, body, wrong, work, work_for):
    _, _, client, _, clock = learner
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, work, work_for)
