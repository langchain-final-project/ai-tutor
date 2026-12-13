"""곱셈공식과 통계의 풀이 판정부터 독립 풀이·복습까지 확인한다."""

from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.tutor import learning_catalog
from app.tutor.algebra_practice import _spelling
from app.tutor.learning_catalog import concept_cards, load_catalog, problem_key
from app.tutor.polynomial_expansion import (
    BINOMIAL_SQUARE, CONJUGATE_PRODUCT, LINEAR_PRODUCT, POLYNOMIAL_EXPANSION_TYPES,
)
from app.tutor.problem_target import prepare_session_target
from app.tutor.statistics_practice import REPRESENTATIVE_VALUE
from app.tutor.statistics_visual import (
    FREQUENCY_POLYGON, HISTOGRAM, RELATIVE_DISTRIBUTION, STATISTICS_VISUAL_TYPES, STEM_LEAF,
)
from app.tutor.type_fallback import verified_text_type
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, new_tutor, turn
from test_tutor_238_learning_flow import _check_cycle


VISUAL_CASES = (
    (STEM_LEAF, 'M1_2_08_00042_97372.png',
     '다음 줄기와 잎 그림에서 던지기 기록이 가장 좋은 학생과 가장 나쁜 학생의 기록의 차를 구하여라.',
     '줄기와 잎\n줄기 단위: 10\n1 | 0 2 4 5\n2 | 1 4 5 6 8 9\n3 | 2 3 5 6 8\n4 | 0 1 5',
     '45-11=34', ('45-10=35',)),
    (HISTOGRAM, 'M1_2_08_00043_09744.png', None, None,
     '3+5+7+6+4+2=27', ('3+5+7+6+4+3=28',)),
    (FREQUENCY_POLYGON, 'M1_2_08_00042_04151.png',
     '다음 도수분포다각형에서 팔 길이가 60cm 이상 62cm 미만인 사람은 몇 명인가?',
     '도수분포다각형\n계급의 크기: 2\n계급값 | 도수\n51 | 4\n53 | 8\n55 | 16\n57 | 38\n59 | 32\n61 | 14\n63 | 8',
     '선택한 계급의 도수=32', ('선택한 계급의 도수=14', '14명')),
    (RELATIVE_DISTRIBUTION, 'M1_2_08_00041_96895.png', None, None, '1학년 2반',
     ('1학년 2반의 비율=0.18', '1학년 전체의 비율=0.30', '1학년 전체')),
)


def _interval(bounds):
    return f'{bounds[0]}~{bounds[1]}'


def _visual_work(problem):
    answer = problem.answer
    if problem.kind == 'classes':
        answer = ','.join(map(_interval, answer))
    elif problem.kind == 'class_count':
        bounds, count = answer
        answer = f'{_interval(bounds)},{count}'
    elif problem.kind in {'list', 'series'}:
        answer = ','.join(map(str, answer))
    evidence = tuple(f'{label}={",".join(map(str, values)) if isinstance(values, tuple) else values}'
                     for label, _, values in problem.facts)
    return (*evidence, f'답={answer}')


@pytest.mark.parametrize(('code', 'expression', 'wrong', 'answer'), (
    (BINOMIAL_SQUARE, '(x-3)^2', 'x^2+6x+9', 'x^2-6x+9'),
    (CONJUGATE_PRODUCT, '(2x+3)(2x-3)', '4x^2+9', '4x^2-9'),
    (LINEAR_PRODUCT, '(2x-1)(3x+5)', '6x^2+13x-5', '6x^2+7x-5'),
))
def test_polynomial_expansion_uses_the_same_learning_cycle(learner, code, expression, wrong, answer):
    _, _, client, _, clock = learner
    source = new_tutor(client, f'다음 식을 전개하여라. ${expression}$')
    assert source['type_match']['method'] == 'confirmed_problem_rule'
    assert source['type_match']['selected_type']['source_topic_code'] == code

    def work_for(problem):
        original = problem.source_text.split('$')[1]
        return (f'{original}={_spelling(dict(problem.terms))}',)

    _check_cycle(client, clock, source, code, wrong, (f'{expression}={answer}',), work_for)


def test_missing_bank_type_requires_a_verified_authored_exercise_in_the_same_unit(tmp_path, monkeypatch):
    path = tmp_path / 'exercises.json'
    monkeypatch.setattr(learning_catalog, 'AUTHORED_DATA', path)
    monkeypatch.setattr(learning_catalog, 'AUTHORED_EXPANSIONS', ())
    scope = {'grade': 3, 'semester': 1, 'unit_code': '02', 'unit_name': '다항식의 곱셈과 인수분해'}
    bank = SimpleNamespace(catalog={'9102028': '인수분해'}, scopes={'9102028': scope})
    current = {'input_kind': 'text', 'latest_input': {
        'content_text': '다음 식을 전개하여라. $(x-3)^2$', 'confirmed_at': True}}
    entry = {'id': f'didgo-authored-{BINOMIAL_SQUARE}-01', 'type_code': BINOMIAL_SQUARE,
             'target_text': '다음 식을 전개하여라. $(x+4)^2$', 'expected_answer': 'x^2+8x+16'}
    path.write_text(json.dumps([entry]))
    match = verified_text_type(current, {}, bank)
    assert match['selected_type']['source_topic_code'] == BINOMIAL_SQUARE
    assert match['scope'] == scope and match['is_provisional']
    assert BINOMIAL_SQUARE not in bank.scopes and BINOMIAL_SQUARE not in bank.catalog
    assert entry['expected_answer'] not in str(match)
    assert verified_text_type(dict(current, input_kind='photo'), {}, bank) is None
    other = SimpleNamespace(catalog=bank.catalog, scopes={'9102028': dict(scope, unit_code='03')})
    assert verified_text_type(current, {}, other) is None
    path.write_text(json.dumps([dict(entry, expected_answer='0')]))
    assert verified_text_type(current, {}, bank) is None


def test_representative_value_explains_the_choice_and_reaches_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, '자료에서 특이한 값의 영향을 덜 받는 대푯값의 종류와 값을 구하여라.\n'
                               '자료: 1, 3, 3, 5, 18\n제외할 값: 18')

    def work_for(problem):
        if problem.excluded:
            mean, median = problem.changes
            evidence = (f'평균의 변화={mean}', f'중앙값의 변화={median}')
        else:
            counts = ','.join(f'{value}:{count}' for value, count in Counter(problem.data).items())
            evidence = (f'도수={counts}',)
        answer = ','.join(map(str, problem.answer)) if isinstance(problem.answer, tuple) else str(problem.answer)
        return (*evidence, f'대푯값={problem.choice},{answer}')

    _check_cycle(client, clock, source, REPRESENTATIVE_VALUE, '대푯값=평균,6',
                 ('평균의 변화=3', '중앙값의 변화=0', '대푯값=중앙값,3'), work_for)
    assert 'm1.s2.u08.c001' in {card['concept_id'] for card in concept_cards(REPRESENTATIVE_VALUE)}


@pytest.mark.parametrize(('code', 'filename', 'body', 'notes', 'wrong', 'correct'), VISUAL_CASES)
def test_statistics_photo_checks_original_conditions_then_reaches_review(learner, code, filename, body, notes, wrong, correct):
    _, app, client, _, clock = learner
    content = None
    if body is None:
        items, error = load_catalog()
        assert error is None
        original = next(item for item in items if item['source_question_id'] == filename)
        body, _, notes = original['target_text'].partition(VISUAL_CONDITIONS_HEADING)
        body, notes = body.strip(), notes.strip()
        asset_dir = Path(__file__).resolve().parents[2] / 'data/problem_bank/geometry_assets'
        content = (asset_dir / filename).read_bytes()
    endpoint, version = _upload_with_transcription(app, client, filename, body, content=content, legacy_thumbnail=True)
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    pending, _ = turn(client, incomplete['id'], lines=correct)
    assert pending['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not pending['state']['independent_verified']

    checked = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    unconfirmed = prepare_session_target(dict(incomplete, target_text=checked))
    assert unconfirmed.problem is None and unconfirmed.clarification
    source, _ = _confirm_and_start(client, endpoint, checked, version)
    assert source['type_match']['selected_type']['source_topic_code'] == code
    _check_cycle(client, clock, source, code, wrong, correct, _visual_work)


def test_eight_types_have_five_distinct_verified_questions_each():
    items, error = load_catalog()
    assert error is None
    for code in {*POLYNOMIAL_EXPANSION_TYPES, *STATISTICS_VISUAL_TYPES, REPRESENTATIVE_VALUE}:
        questions = [item for item in items if item['type_code'] == code]
        assert len(questions) == len({item['source_id'] for item in questions}) == 5, code
        keys = {problem_key(item['target_text']) for item in questions}
        assert len(keys) == 5 and None not in keys, code
        assert bool(concept_cards(code)), code
        if code in STATISTICS_VISUAL_TYPES:
            assert all(item.get('geometry_image') for item in questions)
