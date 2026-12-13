"""새 그리기 및 중3 유형의 판정과 학습 이력을 확인한다."""

import json
from collections import Counter
from datetime import timedelta

import pytest
from app.db.student_store import bank_connection
from app.tutor import learning_catalog as catalog
from app.tutor.geometry_exact import expression, spelling
from app.tutor.geometry_trig import AxisTrig
from app.tutor.graph_drawing import PointDrawing, RayDrawing
from app.tutor.problem_target import prepare_target
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture

NEW_CODES = {
    '7102006', '7104003', '7104015', '8103013', '8105032',
    '7103022', '7103038', '8105018', '8104029', '9104001', '9205016',
}


def test_new_drawing_and_text_types_have_five_distinct_verified_questions():
    items, error = catalog.load_catalog()
    assert error is None
    selected = [item for item in items if item['type_code'] in NEW_CODES]
    original_authored_ids = {entry['id'] for entry in json.loads(catalog.AUTHORED_DATA.read_text(encoding='utf-8'))}
    originals = [item for item in selected
                 if item.get('source_kind') != 'authored' or item['source_id'] in original_authored_ids]
    assert Counter(item['type_code'] for item in originals) == dict.fromkeys(NEW_CODES, 5)
    assert len({item['source_id'] for item in selected}) == len(selected)
    assert len({catalog.problem_key(item['target_text']) for item in selected}) == len(selected)
    authored = [item for item in originals if item.get('source_kind') == 'authored']
    assert len(authored) == 15
    with bank_connection(catalog.DEFAULT_BANK) as bank:
        for item in selected:
            target, code = item['target_text'], item['type_code']
            prepared = prepare_target(target)
            assert prepared.learning_type_code == code
            is_authored = item.get('source_kind') == 'authored'
            # Additional variants can share a drawing type and accept typed answers.
            if not is_authored or item['source_id'] in original_authored_ids:
                assert ('drawing' in prepared.analysis) == (code in catalog.DRAWING_TYPES)
            assert 'answer' not in item and 'expected_answer' not in item
            if not is_authored:
                source = bank.execute(
                    'SELECT source_topic_code, source_id FROM questions q WHERE q.id=? AND NOT EXISTS ('
                    'SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)',
                    (item['source_question_id'],),
                ).fetchone()
                assert tuple(source) == (code, item['source_id'])


def _drawing(**payload):
    return '@drawing ' + json.dumps(payload)


def _proof_and_drawing(problem):
    if isinstance(problem, PointDrawing):
        points = {label: list(map(str, point)) if isinstance(point, tuple) else str(point)
                  for label, point in problem.points}
        return (_drawing(points=points),)
    if isinstance(problem, RayDrawing):
        value, relation = problem.inequality.original.solution
        return (f'{problem.inequality.variable}{relation}{value}',
                _drawing(endpoint=str(value), closed='=' in relation,
                         direction='right' if relation.startswith('>') else 'left'))
    y = problem.slope + problem.intercept
    parameters = (f'기울기={problem.slope}', f'y절편={problem.intercept}') if problem.identify_parameters else ()
    return (*parameters, f'x=1,y={y}', _drawing(points=[['0', str(problem.intercept)], ['1', str(y)]]))


def _quadratic_work(problem):
    reasons = []
    for label, choice in problem.choices:
        if not choice.defines_y:
            reason = 'y가 없다'
        elif choice.domain:
            reason = '분모에 x가 있다'
        else:
            reason = f'차수={choice.degree}'
        reasons.append(f'{label}: {reason}')
    return (*reasons, ','.join(sorted(problem.answer)) or '없음')


def _axis_work(problem):
    if isinstance(problem, AxisTrig):
        coordinates = '(1,0)' if problem.angle == 0 else '(0,1)'
        answer = '정의되지 않는다' if problem.answer is None else spelling(problem.answer)
        return f'단위원의 점={coordinates}', answer
    target, = problem.targets
    answer, = problem.expected
    _, references = expression(target, problem.names)
    return (*(f'{name}={spelling(problem.names[name])}' for name in sorted(references)), spelling(answer))


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'reason', 'make_work'), [
    ('7102006', '수직선 위에 A(-1), B(3/2)를 표시하여라.',
     _drawing(points={'A': '1', 'B': '3/2'}), 'drawing_point_location', _proof_and_drawing),
    ('7104003', '좌표평면에 A(2, -3)를 표시하여라.',
     _drawing(points={'A': ['-3', '2']}), 'drawing_point_location', _proof_and_drawing),
    ('7104015', '정비례 관계 y=-5x/3의 그래프를 그려라.',
     _drawing(points=[['0', '0'], ['3', '5']]), 'drawing_line_point', _proof_and_drawing),
    ('8103013', '일차부등식 2x+3≥11의 해를 수직선에 나타내어라.',
     _drawing(endpoint='4', closed=False, direction='right'), 'drawing_ray_inclusion', _proof_and_drawing),
    ('8105032', '일차함수 y=-3x+1의 기울기와 y절편을 구하고 이를 이용하여 그래프를 그려라.',
     _drawing(points=[['0', '1'], ['1', '2']]), 'drawing_line_point', _proof_and_drawing),
    ('9104001', '다음 중 이차함수인 것을 모두 골라라. ㄱ. $y=(x+1)^2$; ㄴ. $y=(x+1)^2-x^2$',
     'ㄱ, ㄴ', 'quadratic_kind_answer_changed', _quadratic_work),
    ('9205016', 'tan90°의 값을 구하여라.', '0', 'trig_axis_answer_changed', _axis_work),
])
def test_api_records_first_error_independent_work_and_review(learner, code, prompt, wrong, reason, make_work):
    _, _, client, _, clock = learner
    drawing = code in catalog.DRAWING_TYPES
    source = new_tutor(client, prompt)
    assert bool(source['target_selection'].get('drawing')) is drawing
    failed, _ = turn(client, source['id'], lines=(wrong,))
    verification = failed['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == reason
    solve = make_work(prepare_target(prompt).problem)
    fixed, _ = turn(client, source['id'], lines=solve)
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
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        assert bool(attempt['target_selection'].get('drawing')) is drawing
        work = make_work(prepare_target(attempt['target_text']).problem)
        if phase == 'independent' and len(work) > 1:
            incomplete, _ = turn(client, attempt['id'], lines=work[:-1] if drawing else work[-1:])
            assert not incomplete['state']['independent_verified']
        solved, _ = turn(client, attempt['id'], lines=work)
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        reopened = client.get(f"/tutor-sessions/{attempt['id']}").json()
        assert reopened['events'][-1]['steps'][-1]['text'] == work[-1]
        path = read(client, path)
    assert len(originals) == 3
    assert path['history'][-1]['outcome']['code'] == 'review_pass'


def test_quadratic_classification_requires_degree_domain_and_function_evidence():
    prompt = ('다음 중 이차함수인 것을 모두 골라라. ㄱ. $y=(x+1)^2$; ㄴ. $y=(x+1)^2-x^2$; '
              'ㄷ. $y=x^3/x$; ㄹ. $x^2+x=0$')
    problem = prepare_target(prompt).problem
    assert problem.type_code == '9104001'
    assert problem.check_step('ㄱ, ㄷ', set())[2] == 'quadratic_kind_answer_changed'
    assert problem.check_step('ㄴ: 차수=2', set())[2] == 'quadratic_kind_reason'
    work = set()
    for line in ('ㄱ: y=x^2+2x+1', 'ㄴ: y=2x+1', 'ㄷ: x≠0', 'ㄹ: y가 없다'):
        assert problem.check_step(line, work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('ㄱ', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('답: ㄱ', work, require_reasoning=True)[:2] == (True, True)


def test_axis_trigonometry_checks_undefined_tangent_and_endpoint_values():
    tangent = prepare_target('tan90°의 값을 구하여라.').problem
    assert tangent.type_code == '9205016'
    assert tangent.check_step('0', set())[:2] == (False, False)
    reason = set()
    assert tangent.check_step('정의되지 않는다', reason, require_reasoning=True)[:2] == (True, False)
    assert tangent.check_step('cos90=0', reason, require_reasoning=True)[:2] == (True, False)
    assert tangent.check_step('정의되지 않는다', reason, require_reasoning=True)[:2] == (True, True)

    problem = prepare_target('다음을 계산하여라. sin0°+cos90°-tan45°').problem
    assert problem.type_code == '9205016'
    work = set()
    assert problem.check_step('tan45=1', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('-1', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('sin0=0', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('cos90=0', work, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('-1', work, require_reasoning=True)[:2] == (True, True)
