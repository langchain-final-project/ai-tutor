from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.learning_catalog import _numbered_answer, load_catalog, problem_key
from app.tutor.problem_target import prepare_target
from app.tutor.statistics_visual import (
    FREQUENCY_POLYGON, HISTOGRAM, STATISTICS_VISUAL_TYPES, STEM_LEAF,
    matches_statistics_visual_answer, prepare_statistics_visual, read_statistics_visual,
)
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


TUTOR = Path(__file__).resolve().parents[1] / 'app/tutor'
MANIFEST = json.loads((TUTOR / 'visual_curated_statistics.json').read_text(encoding='utf-8'))
WORK = {
    '97464': ('줄기 2의 잎=2,5,6,9,9', '2,5,6,9,9'),
    '97341': ('줄기별 잎의 개수=6,8,5,3', '7'),
    '97356': ('그림의 줄기=3,4,5', '3,4,5'),
    '97382': ('3+5+7+5+2=22',),
    '97387': ('조건에 맞는 자료=84,88,92,96', '4명'),
    '09744': ('3+5+7+6+4+3=28',),
    '94512': ('7/40*100=17.5%',),
    '09769': ('19/40*100=47.5%',),
    '09735': ('계급별 도수=2,13,24,17,4', '145cm 이상 155cm 미만,24명'),
    '10679': ('5+10+6+4=25',),
    '87144': ('15/25*100=60%',),
    '09843': ('부분 도수=10', '전체 도수=30', '33%'),
    '87162': ('8/25*100=32%',),
    '97178': ('상위 학생 수=20', '위에서부터 계급별 도수=1,7,12', '8편'),
    '04380': ('650-640=10',),
    '87213': ('계급별 상대도수 차=-0.05,0,0.1,-0.1,0.05', '70~80,90~100'),
    '96895': ('1학년 2반의 비율=0.18', '1학년 전체의 비율=0.30', '1학년 전체'),
    '09942': ('A반의 이상 누적 상대도수=1,0.94,0.8,0.6,0.26,0.06',
              'B반의 이상 누적 상대도수=1,0.98,0.92,0.82,0.60,0.20', 'B반'),
    '81235': ('A반의 이상 누적 상대도수=1,0.9,0.7,0.4,0.2',
              'B반의 이상 누적 상대도수=1,0.92,0.74,0.50,0.20', 'B반'),
    '87214': ('57/0.38=150',),
}


def test_visual_statistics_originals_keep_their_hashes_and_distinct_sources():
    items, error = load_catalog()
    assert error is None
    stock = [item for item in items if item['type_code'] in STATISTICS_VISUAL_TYPES]
    assert Counter(item['type_code'] for item in stock) == dict.fromkeys(STATISTICS_VISUAL_TYPES, 5)
    assert len({item['source_id'] for item in stock}) == len({problem_key(item['target_text']) for item in stock}) == 20
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in MANIFEST:
            question_id = entry['question_id']
            row = bank.execute('''SELECT q.source_topic_code,q.question_text,q.answer,q.question_type
                FROM questions q WHERE q.id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (question_id,)).fetchone()
            assert row['source_topic_code'] == entry['type_code']
            assert row['question_type'] == '단답형'
            assert sha256(canonical(row['question_text']).encode()).hexdigest() == entry['source_text_sha256']
            assert sha256(canonical(row['answer']).encode()).hexdigest() == entry['source_answer_sha256']
            assert geometry_image(question_id, entry['image_sha256'])
            problem = read_statistics_visual(entry['target_text'])
            answer = _numbered_answer(row['answer'], entry['subquestion']) if 'subquestion' in entry else row['answer']
            assert matches_statistics_visual_answer(problem, answer)


@pytest.mark.parametrize('entry', MANIFEST, ids=[entry['question_id'] for entry in MANIFEST])
def test_visual_statistics_checks_the_uploaded_graph_data_and_reasoning(entry):
    problem = read_statistics_visual(entry['target_text'])
    assert problem is not None and problem.type_code == entry['type_code']
    wrong = {'name': '확인못한집단', 'classes': '0~1', 'class_count': '0~1,1'}.get(problem.kind, '99999')
    assert problem.check_step(wrong, set())[:2] == (False, False)
    steps = WORK[entry['question_id'].rsplit('_', 1)[1].split('.')[0]]
    resolved = set()
    for index, step in enumerate(steps):
        outcome = problem.check_step(step, resolved, require_reasoning=True)
        assert outcome[:2] == (True, index == len(steps) - 1), (step, outcome)


def test_stem_leaf_preserves_repeated_leaves_and_requires_the_selected_stem():
    problem, explanation = prepare_statistics_visual('줄기와 잎 그림에서 줄기가 2인 잎을 모두 써라.', '1 | 0 2\n2 | 1 5 5')
    assert explanation is None and problem.type_code == STEM_LEAF
    assert problem.check_step('1,5', set())[:2] == (False, False)
    assert problem.check_step('1,5,5', set(), require_reasoning=True)[2] == 'visual_statistics_reasoning_required'
    seen = set()
    assert problem.check_step('줄기 2의 잎=1,5,5', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('1,5,5', seen, require_reasoning=True)[:2] == (True, True)


def test_confirmed_empty_stems_and_no_matching_observations_are_valid():
    body = '줄기와 잎 그림에서 4보다 높은 점수를 받은 학생은 모두 몇 명인가?'
    problem, explanation = prepare_statistics_visual(body, '줄기 단위: 1\n1 | 1 3\n2 | 없음\n3 | 5')
    assert explanation is None and problem.answer == 0
    seen = set()
    assert problem.check_step('조건에 맞는 자료=없음', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('0명', seen, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('body', 'notes'), (
    ('히스토그램에서 전체 학생 수를 구하여라.', ''),
    ('히스토그램에서 전체 학생 수를 구하여라.', '0~2 | 3\n4~6 | 4'),
    ('히스토그램에서 전체 학생 수를 구하여라.', '0~2 | 3\n2~5 | 4'),
    ('히스토그램에서 전체 학생 수를 구하여라.', '0~2 | 3\n2~4 | 3인지 확인'),
    ('학생 10명의 히스토그램에서 전체 학생 수를 구하여라.', '0~2 | 3\n2~4 | 4'),
    ('도수분포다각형의 16 이상을 전체의 몇 %인지 구하여라.', '계급값 | 도수\n15 | 3\n25 | 4'),
    ('히스토그램에서 3 미만인 학생은 전체의 몇 %인가?', '0~2 | 3\n2~4 | 4'),
    ('줄기와 잎 그림에서 줄기가 2인 잎을 모두 써라.', '1 | 0 2\n2 | 150\n3 | 1 2'),
    ('다음 상대도수 그래프에서 A반과 B반 중 어느 반의 성적이 더 좋은가?',
     '계급 | A반 | B반\n20~30 | .5 | .2\n30~40 | .1 | .4\n40~50 | .4 | .4'),
    ('다음 상대도수 그래프에서 A반과 B반 중 어느 반의 성적이 더 좋은가?',
     '계급 | A반 | A반\n20~30 | 0.5 | 0.2\n30~40 | 0.5 | 0.8'),
))
def test_visual_statistics_defers_missing_or_inconsistent_confirmed_data(body, notes):
    problem, explanation = prepare_statistics_visual(body, notes)
    assert problem is None and explanation


def test_reading_does_not_capture_ordinary_tables_or_graph_generation():
    assert prepare_statistics_visual('도수분포표에서 이 계급의 상대도수를 구하여라.') == (None, None)
    assert prepare_statistics_visual('도수분포표를 보고 히스토그램을 그려라.') == (None, None)
    assert prepare_statistics_visual('히스토그램을 도수분포다각형으로 나타내어라.') == (None, None)


def test_visual_reader_leaves_unrelated_math_to_the_original_registry():
    ambiguous = r'다음 식을 풀어라. $1\frac{1}{2}x=3$'
    assert prepare_statistics_visual(ambiguous) == (None, None)
    assert prepare_target(ambiguous).analysis['status'] == 'open_problem'
    malformed = r'다음 히스토그램에서 $1\frac{1}{2}$ 이상의 학생은 몇 명인가?'
    assert prepare_statistics_visual(malformed)[1]


def test_direct_chart_uses_only_explicit_rows_in_the_problem_text():
    text = '히스토그램에서 전체 학생 수를 구하여라.\n0~2 | 3\n2~4 | 4'
    result = prepare_target(f'{text}\n{VISUAL_CONDITIONS_HEADING}\n0~2 | 9\n2~4 | 4')
    assert result.problem.answer == 7 and result.verification_target == text
    assert problem_key(result.verification_target) == result.problem.key


def test_frequency_polygon_reconstructs_intervals_from_confirmed_centers():
    prompt = '다음 도수분포다각형에서 기록이 12 이상 14 미만인 사람은 몇 명인가?'
    polygon, _ = prepare_statistics_visual(prompt, '계급의 크기: 2\n계급값 | 도수\n11 | 4\n13 | 8\n15 | 3')
    histogram, _ = prepare_statistics_visual(prompt.replace('도수분포다각형', '히스토그램'), '10~12 | 4\n12~14 | 8\n14~16 | 3')
    assert polygon.type_code == FREQUENCY_POLYGON and histogram.type_code == HISTOGRAM
    assert polygon.answer == histogram.answer == 8
    assert polygon.check_step('선택한 계급의 도수=4', set())[:2] == (False, False)
