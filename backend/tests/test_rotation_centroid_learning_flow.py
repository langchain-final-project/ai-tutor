"""Check original rotation/centroid problems and their student learning cycles."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor import geometry_centroid, geometry_rotation
from app.tutor.geometry_assets import geometry_image
from app.tutor.problem_target import prepare_session_target
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, turn
from test_tutor_238_learning_flow import _check_cycle


_ROOT = Path(__file__).resolve().parents[2]
_ASSETS = _ROOT / 'data/problem_bank/geometry_assets'
_TUTOR = _ROOT / 'backend/app/tutor'
_WORK = {
    '44353': ('한 변을 축으로 돌리면 원기둥이다.',),
    '44354': ('지름을 축으로 돌리면 구이다.',),
    '25636': ('직각을 이루는 변을 축으로 돌리면 원뿔이 된다.',),
    '25637': ('두 밑변에 수직인 변을 축으로 돌리면 원뿔대이다.',),
    '38237': ('회전축은 변 BC이다. 두 밑변에 수직인 변을 축으로 하면 원뿔대이다.',),
    '48030': ('AG:GD=2:1', 'GD=AG/2=5'),
    '48051': ('BM=AC/2=12', 'BG=2*BM/3=8'),
    '48032': ('CM=AB/2=9', 'CG=2*CM/3=6'),
    '44911': ('CD=AB/2=6', 'CG=2*CD/3=4'),
    '48328': ('AD=3*GD=12', 'BG=2*GE=10'),
}


@pytest.mark.parametrize(('family', 'reader', 'matches'), (
    ('rotation', geometry_rotation.prepare_rotation, geometry_rotation.matches_catalog_answer),
    ('centroid', geometry_centroid.prepare_centroid, geometry_centroid.matches_catalog_answer),
))
def test_five_verified_originals_have_bank_answers_and_independent_reasoning(family, reader, matches):
    entries = json.loads((_TUTOR / f'geometry_curated_{family}.json').read_text(encoding='utf-8'))
    assert len(entries) == 5
    sources, images, keys = set(), set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            question_id = entry['question_id']
            row = bank.execute('''SELECT q.source_id,q.source_topic_code,q.question_text,q.answer,q.question_type
                FROM questions q WHERE q.id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (question_id,)).fetchone()
            assert row['source_topic_code'] == entry['type_code'] and row['question_type'] == '단답형'
            assert row['source_id'] not in sources and entry['image_sha256'] not in images
            sources.add(row['source_id'])
            images.add(entry['image_sha256'])
            assert sha256(canonical(row['question_text']).encode()).hexdigest() == entry['source_text_sha256']
            assert sha256(canonical(row['answer']).encode()).hexdigest() == entry['source_answer_sha256']
            assert geometry_image(question_id, entry['image_sha256'])
            body, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
            problem, clarification = reader(body, notes)
            assert clarification is None and problem.type_code == entry['type_code']
            assert matches(problem, row['answer'])
            assert problem.key not in keys
            keys.add(problem.key)
            resolved = set()
            work = _WORK[row['source_id'].split('_')[1]]
            for index, line in enumerate(work):
                assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, index == len(work) - 1)


def _rotation_work(problem):
    axis_rule = {
        'side': '한 변', 'diameter': '지름', 'leg': '직각을 이루는 변', 'perpendicular': '두 밑변에 수직인 변',
    }[problem.role]
    prefix = f'회전축은 변 {problem.axis}이다. ' if problem.asks_axis else ''
    return (f'{prefix}{axis_rule}을 축으로 돌리면 {problem.solid}이다.',)


def _centroid_work(problem):
    work = []
    known = set(problem.given)
    for median, hypotenuse in problem.hypotenuses:
        if median not in known:
            work.append(f'{median}={hypotenuse}/2={problem.facts.values[median]}')
            known.add(median)
    for goal in problem.goals:
        group = next(group for group in problem.relations if goal in dict(group))
        given, weight = next((label, weight) for label, weight in group if label in known)
        ratio = Fraction(dict(group)[goal], weight)
        work.append(f'{goal}={given}*({ratio})={problem.facts.values[goal]}')
    return tuple(work)


PHOTO_CASES = (
    (geometry_rotation.ROTATION_SOLID, 'M1_2_07_00043_25636.png',
     '다음 평면도형을 직선 l을 회전축으로 하여 1회전 시킬 때, 생기는 입체도형은 무엇인가?',
     '직각삼각형 ABC이고 ∠B=90°이다. 회전축 l은 변 BC와 일치한다.',
     '원기둥', _WORK['25636'], _rotation_work),
    (geometry_centroid.TRIANGLE_CENTROID, 'M2_2_07_00043_48030.png',
     '다음 그림에서 점 G는 삼각형 ABC의 무게중심이고, AG=10 cm일 때, GD의 길이를 구하여라.',
     '점 D는 변 BC의 중점이고, A-G-D는 순서대로 일직선 위에 있다.',
     'GD=2*AG=20', _WORK['48030'], _centroid_work),
)


@pytest.mark.parametrize(('code', 'file', 'body', 'notes', 'wrong', 'work', 'work_for'), PHOTO_CASES,
                         ids=[row[0] for row in PHOTO_CASES])
def test_new_original_photo_needs_confirmation_and_reaches_review(
        learner, approved_visual_type, code, file, body, notes, wrong, work, work_for):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, file, body, content=(_ASSETS / file).read_bytes(),
                                                   legacy_thumbnail=True)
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


def test_rotation_rejects_unknown_or_mistaken_axis_and_accepts_named_diameter():
    _, _, body, notes, _, _, _ = PHOTO_CASES[0]
    assert geometry_rotation.prepare_rotation(body, '')[0] is None
    assert geometry_rotation.prepare_rotation(body, notes.replace('변 BC', '변 AC'))[0] is None
    assert geometry_rotation.prepare_rotation(body, notes + ' 회전축은 변 AB이다.')[0] is None
    problem, _ = geometry_rotation.prepare_rotation(body, notes)
    assert problem.check_step('원뿔이다.', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('빗변을 축으로 돌리면 원뿔이다.', set())[:2] == (False, False)
    body = '반원 ABC에서 지름 AC를 회전축으로 하여 1회전시키면 생기는 입체도형은 무엇인가?'
    problem, _ = geometry_rotation.prepare_rotation(body)
    assert problem.check_step('지름 AC를 축으로 돌리면 구가 된다.', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('반지름 AC를 축으로 돌리면 구가 된다.', set())[:2] == (False, False)
    assert geometry_rotation.prepare_rotation(body.replace('지름', '반지름'))[0] is None


def test_centroid_rejects_unconfirmed_median_reversed_ratio_and_bare_answer():
    _, _, body, notes, _, _, _ = PHOTO_CASES[1]
    assert geometry_centroid.prepare_centroid(body, '')[0] is None
    assert geometry_centroid.prepare_centroid(body, notes.replace('A-G-D', 'G-A-D'))[0] is None
    assert geometry_centroid.prepare_centroid(body, notes + ' 점 D는 변 AB 위에 있다.')[0] is None
    problem, _ = geometry_centroid.prepare_centroid(body, notes)
    assert problem.check_step('AG:GD=1:2', set())[:2] == (False, False)
    assert problem.check_step('5', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('GD=5*1=5', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('GD=AG/2=5', set(), require_reasoning=True)[:2] == (True, True)
