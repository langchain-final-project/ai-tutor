# 다항식·등식·평행이동·연립방정식의 텍스트 풀이 조건과 문제은행 원본 검증

from collections import Counter
from datetime import timedelta

import pytest
from app.tutor.core_207_text import CORE_207_TEXT_TYPES, read_core_207_text
from app.tutor.learning_catalog import load_catalog, problem_key
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture


@pytest.mark.parametrize(('text', 'code', 'wrong', 'steps', 'answer'), [
    ('다항식 $3x-2y-7$에서 항을 구하여라.', '7103022', '3x,2y,-7',
     ('상수항=-7',), '-7,3x,-2y'),
    ('다항식 $5y+2x-1$에서 x의 계수를 구하여라.', '7103022', '5',
     ('항=5y,2x,-1',), '2'),
    ('다음 등식 $5(x+2)=5x+10$은 방정식인지 항등식인지 구분하여라.', '7103038', '방정식',
     ('5x+10=5x+10',), '항등식'),
    ('다음 중 방정식을 모두 골라라. ㉠ $5x=10$ ㉡ $2x+1=2x+3$ ㉢ $2(x+1)=2x+2$',
     '7103038', '㉡', ('㉠: x=2',), '㉠'),
    ('일차함수 $y=4x-3$의 그래프를 y축의 방향으로 $2$만큼 평행이동한 그래프의 식을 구하여라.',
     '8105018', 'y=6x-3', ('이동후 y절편=-3+2',), 'y=4x-1'),
    (('일차함수 $y=2x-3$의 그래프를 y축의 방향으로 $p$만큼 평행이동하면 $y=2x+1$의 그래프가 된다. '
      '이때 $p$의 값을 구하여라.'), '8105018', 'p=-4', ('y=2x-3+p',), 'p=4'),
    ('연립방정식 $6x=3+10y$, $3x-5y=-2$의 해를 구하여라.', '8104029',
     '해가 무수히 많다', ('0=7',), '해가 없다'),
    ('연립방정식 $3x+6y=-12$, $x=-2y-4$의 해가 없는지 또는 무수히 많은지 판단하여라.', '8104029',
     '해가 없다', ('0=0',), '해가 무수히 많다'),
    ('연립방정식 $x-4y=2$, $2x+(1+k)y=4$의 해가 무수히 많을 때 $k$의 값을 구하여라.', '8104029',
     'k=9', ('1+k=-8',), 'k=-9'),
])
def test_text_types_require_evidence_and_reject_the_first_error(text, code, wrong, steps, answer):
    problem = read_core_207_text(text)
    assert problem and problem.type_code == code
    resolved = set()
    assert problem.check_step(wrong, resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, False)
    for step in steps:
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


def test_identical_zero_sides_can_be_an_identity_in_x():
    problem = read_core_207_text('다음 등식 $x-x=0$은 방정식인지 항등식인지 구분하여라.')
    work = set()
    assert problem.check_step('0=0', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('항등식', work, require_reasoning=True)[:2] == (True, True)


def test_system_parameter_answers_can_be_given_on_separate_lines():
    problem = read_core_207_text(
        '연립방정식 $ax+y=x+b$, $2x+y=3$의 해가 무수히 많기 위한 상수 $a,b$의 값을 각각 구하여라.'
    )
    work = set()
    assert problem.check_step('a=3', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('a-1=2', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('b=3', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('상수항 비교: b=3', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('a=3,b=3', work, require_reasoning=True)[:2] == (True, True)


def test_text_types_have_five_distinct_verified_originals_each():
    items, error = load_catalog()
    assert not error
    new_items = [item for item in items
                 if item['type_code'] in CORE_207_TEXT_TYPES and item.get('source_kind') != 'authored']
    assert Counter(item['type_code'] for item in new_items) == dict.fromkeys(CORE_207_TEXT_TYPES, 5)
    assert len({item['source_id'] for item in new_items}) == len(new_items)
    assert len({problem_key(item['target_text']) for item in new_items}) == len(new_items)


_BANK_WORK = {
    'M1_1_03_00043_03112.png': ('항=6', '6'),
    'M1_1_03_00041_61414.png': ('상수항=-7', '3x,-2y,-7'),
    'M1_1_03_00042_97001.png': ('항=-4a^2,3a,-5', '3개'),
    'M1_1_03_00042_97002.png': ('항=-4x,0.7y,3.2', '3.2'),
    'M1_1_03_00041_61415.png': ('항=x/2,y/3', '1/2'),
    'M1_1_03_00041_61954.png': ('㉠:x=1', '㉥:x=3', '㉠,㉥'),
    'M1_1_03_00042_97096.png': ('㉠:x=4', '㉡:x=3', '㉣:x=2', '㉠,㉡,㉣'),
    'M1_1_03_00042_97020.png': ('㉣:3y=3y', '㉩:2x+4=2x+4', '㉣,㉩'),
    'M1_1_03_00042_97094.png': ('2x=2x', '항등식'),
    'M1_1_03_00041_61062.png': ('3x-6=3x-6', '항등식'),
    'M2_1_05_00043_30930.png': ('이동후 y절편=-3+p', 'p=4'),
    'M2_1_05_00041_37975.png': ('이동후 y절편=b+2', 'b=-1'),
    'M2_1_05_00042_33694.png': ('이동후 y절편=4+b', 'a=-3,b=-2'),
    'M2_1_05_00043_30987.png': ('이동후 y절편=1+a', 'a=-2'),
    'M2_1_05_00042_29652.png': ('이동후 y절편=-6+5', 'y=-2x-1'),
    'M2_1_04_00042_29635.png': ('0=7', '해가 없다'),
    'M2_1_04_00043_29818.png': ('0=0', '해가 무수히 많다'),
    'M2_1_04_00042_23292.png': ('1+k=-8', 'k=-9'),
    'M2_1_04_00043_29794.png': ('3-k=-10', 'k=13'),
    'M2_1_04_00043_29831.png': ('a-1=2', '상수항 비교: b=3', 'a=3,b=3'),
}


@pytest.mark.parametrize(('code', 'target', 'wrong', 'corrected'), [
    ('7103022', '다항식 $4a-7b+2$에서 $b$의 계수를 구하여라.', '4', ('항=4a,-7b,2', '-7')),
    ('7103038', '다음 등식 $5(x+2)=5x+10$은 방정식인지 항등식인지 구분하여라.',
     '방정식', ('5x+10=5x+10', '항등식')),
    ('8105018', '일차함수 $y=4x-3$의 그래프를 y축의 방향으로 $2$만큼 평행이동한 그래프의 식을 구하여라.',
     'y=6x-3', ('이동후 y절편=-3+2', 'y=4x-1')),
    ('8104029', '연립방정식 $x+y=3$, $2x+2y=7$의 해를 구하여라.',
     '해가 무수히 많다', ('0=1', '해가 없다')),
])
def test_text_student_recovers_from_first_error_and_reaches_next_day_review(learner, code, target, wrong, corrected):
    _, _, client, _, clock = learner
    source = new_tutor(client, target)
    failed, _ = turn(client, source['id'], lines=(wrong,))
    assert failed['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    fixed, _ = turn(client, source['id'], lines=corrected)
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    originals = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        original = path['history'][-1]['source_question_id']
        originals.add(original)
        steps = _BANK_WORK[original]
        if phase == 'independent':
            bare, _ = turn(client, path['active_session_id'], lines=(steps[-1],))
            assert not bare['state']['independent_verified']
        solved, _ = turn(client, path['active_session_id'], lines=steps)
        assert solved['state']['solved'] and solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == 3
    assert path['history'][-1]['outcome']['code'] == 'review_pass'
