"""Verify exact number-line placement through the student learning flow."""

import json
from pathlib import Path

import pytest
from app.tutor.geometry_exact import spelling
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.radical_position import (
    RADICAL_POSITION,
    prepare_radical_position_photo,
    read_radical_position,
)
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import turn
from test_tutor_238_learning_flow import _check_cycle

learner = _learner_fixture

DIRECT = '한 변의 길이가 1인 정사각형의 대각선 길이만큼 기준점 0에서 왼쪽으로 이동한 점 A를 수직선에 표시하여라.'
PHOTO_BODY = (r'다음 그림은 한 변의 길이가 $1$ 인 정사각형을 수직선 위에 그린 것이다. '
              r'$ \overline{AB}=\overline{AP} $ 이고 점 $ P $ 의 좌표가 $3$ 일 때, 점 $ A $ 의 좌표를 구하여라.')
PHOTO_NOTES = '점 A는 점 P의 왼쪽에 있다. 선분 AB는 정사각형의 대각선이다.'
PHOTO_ASSET = Path(__file__).resolve().parents[2] / 'data/problem_bank/geometry_assets/M3_1_01_00043_64021.png'


def _drawing(**payload):
    return '@drawing ' + json.dumps({'kind': 'radical_position', **payload}, ensure_ascii=False)


def _work(problem):
    first, second = problem.legs
    diagram = _drawing(origin=str(problem.origin), direction=problem.direction, distance=spelling(problem.distance))
    return f'{problem.measure_name}²=({first})²+({second})²', diagram


def test_radical_position_rates_origin_distance_direction_and_evidence_separately():
    problem = read_radical_position(DIRECT)
    assert problem.drawing == {'kind': 'radical_position', 'labels': ['A'], 'x_min': -12, 'x_max': 12}
    assert problem.check_step(_drawing(origin='0'), set())[:2] == (True, False)
    assert problem.check_step(_drawing(origin='1'), set())[2] == 'radical_position_origin'
    assert problem.check_step(_drawing(origin='0', distance='1.41421356'), set())[2] == 'radical_position_distance'
    assert problem.check_step(_drawing(origin='0', distance='√3'), set())[2] == 'radical_position_distance'
    assert problem.check_step(_drawing(origin='0', distance='√2', direction='right'), set())[2] == 'radical_position_direction'
    equivalent = _drawing(origin='0', distance='√(8)/2', direction='left')
    resolved = set()
    assert problem.check_step(equivalent, resolved, require_reasoning=True)[2] == 'drawing_reason_needed'
    assert problem.check_step('대각선²=1²', resolved)[2] == 'radical_position_proof'
    assert problem.check_step('대각선=√(1²+1²)=√2', resolved)[:2] == (True, False)
    assert problem.check_step(equivalent, resolved, require_reasoning=True)[:2] == (True, True)
    with pytest.raises(ValueError):
        problem.check_step('@drawing {"kind":"radical_position","origin":"0","origin":"1"}', set())


def test_radical_photo_needs_confirmed_direction_and_diagonal():
    incomplete = prepare_radical_position_photo(PHOTO_BODY, '')
    assert incomplete[0] is None and incomplete[1]
    assert prepare_radical_position_photo(PHOTO_BODY, 'P가 A 옆에 있는 것 같다.')[0] is None
    problem, question = prepare_radical_position_photo(PHOTO_BODY, PHOTO_NOTES)
    assert question is None and spelling(problem.position) == '3-√2'
    assert read_radical_position(f'{PHOTO_BODY}\n{VISUAL_CONDITIONS_HEADING}\n{PHOTO_NOTES}').key == problem.key
    assert read_radical_position('정사각형의 둘레를 구하여라.') is None
    assert read_radical_position(DIRECT + ' 점 A는 정수이다.') is None


def test_exact_radical_placement_from_unequal_perpendicular_lengths():
    problem = read_radical_position('직각변의 길이가 1과 2인 직각삼각형의 빗변 길이만큼 기준점 4에서 왼쪽으로 이동한 점 Q를 수직선에 표시하여라.')
    assert spelling(problem.position) == '4-√5'
    drawing = _drawing(origin='4', direction='left', distance='√5')
    resolved = set()
    assert problem.check_step('빗변²=2×1²', resolved)[2] == 'radical_position_proof'
    assert problem.check_step('빗변²=2²+1²=5', resolved)[:2] == (True, False)
    assert problem.check_step(drawing, resolved, require_reasoning=True)[:2] == (True, True)


def test_radical_catalog_preserves_one_original_and_four_independent_examples():
    items, error = load_catalog()
    assert error is None
    stock = [item for item in items if item['type_code'] == RADICAL_POSITION]
    assert len(stock) == len({item['source_id'] for item in stock}) == len({problem_key(item['target_text']) for item in stock}) == 5
    original, = (item for item in stock if item.get('source_kind') != 'authored')
    assert original['geometry_image']['question_id'] == PHOTO_ASSET.name


def test_radical_photo_uses_one_trusted_original_through_no_hint_work_and_review(learner, approved_visual_type):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, PHOTO_ASSET.name, PHOTO_BODY, content=PHOTO_ASSET.read_bytes())
    incomplete, version = _confirm_and_start(client, endpoint, PHOTO_BODY, version)
    missing, _ = turn(client, incomplete['id'], intent='hint')
    assert missing['events'][-1]['response']['action'] == 'ask_confirmation'
    approved_visual_type(RADICAL_POSITION)
    confirmed, _ = _confirm_and_start(client, endpoint, f'{PHOTO_BODY}\n{VISUAL_CONDITIONS_HEADING}\n{PHOTO_NOTES}', version)
    assert confirmed['target_selection']['drawing']['kind'] == 'radical_position'
    problem = read_radical_position(f'{PHOTO_BODY}\n{VISUAL_CONDITIONS_HEADING}\n{PHOTO_NOTES}')
    _check_cycle(client, clock, confirmed, RADICAL_POSITION, _drawing(origin='3', direction='right', distance='√2'),
                 _work(problem), _work)
