from datetime import timedelta

import pytest

from app.tutor.geometry_triangles import SIMILAR_COMMON_ANGLE, SIMILAR_PARALLEL
from app.tutor.problem_target import prepare_session_target
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


STOCK_WORK = {
    SIMILAR_COMMON_ANGLE: (
        ('AB/AE=AC/AD', 'AE=4'), ('AB/AD=AC/AB', 'AD=81/14'), ('AB/BC=BC/BE', 'AE=5'),
        ('AC/AD=BC/DE', 'BC=8'), ('PR/PS=PQ/PT', 'PR=21'),
    ),
    SIMILAR_PARALLEL: (
        ('AD/AB=AE/AC', 'AE=8'), ('AD/DB=AE/EC', 'EC=10'), ('AB/DB=AC/EC', 'AC=15'),
        ('PS/PQ=ST/QR', 'QR=21'), ('QS/PQ=ST/PR', 'ST=10'),
    ),
}


@pytest.mark.parametrize(('code', 'text', 'wrong_line', 'work'), (
    (
        SIMILAR_COMMON_ANGLE,
        '△ABC와 △ADE에서 D는 변 AB 위에, E는 변 AC 위에 있다. '
        '∠ADE=∠ACB, AB=18cm, AC=20cm, AD=5cm일 때 AE의 길이를 구하여라.',
        '△ABC∼△ADE', ('AB/AE=AC/AD', 'AE=9/2'),
    ),
    (
        SIMILAR_PARALLEL,
        '△ABC에서 D는 변 AB 위에, E는 변 AC 위에 있다. '
        'DE∥BC, AD=6cm, AB=15cm, AC=25cm일 때 AE의 길이를 구하여라.',
        'AD/AC=AE/AB', ('AD/AB=AE/AC', 'AE=10'),
    ),
))
def test_similarity_first_error_and_fresh_practice_independent_review(learner, code, text, wrong_line, work):
    _, _, client, _, clock = learner
    source = new_tutor(client, text)
    problem = prepare_session_target(source).problem
    assert problem.type_code == code
    lines = (wrong_line, work[-1])
    wrong, _ = turn(client, source['id'], lines=lines)
    response = wrong['events'][-1]['response']
    assert response['action'] == 'retry'
    assert response['verification']['first_error_step_id'] == 'line-1'
    assert not wrong['state']['solved'] and not wrong['state']['assisted']
    hint, _ = turn(client, source['id'], intent='hint', lines=lines)
    assert hint['events'][-1]['response']['action'] == 'error_hint'
    assert hint['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    assert hint['state']['assisted'] and not hint['state']['solved']
    corrected, _ = turn(client, source['id'], lines=work)
    assert corrected['state']['solved'] and corrected['state']['assisted']

    used_sources = set()
    used_problems = {problem.key}
    path = start(client, source)
    assert path['type']['code'] == code
    for phase in ('practice', 'independent', 'review'):
        path = next_activity(client, path)
        assert path['phase'] == phase
        item = path['history'][-1]
        source_id = item['source_question_id']
        assert item['is_new_question'] and source_id not in used_sources
        used_sources.add(source_id)
        session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        candidate = prepare_session_target(session).problem
        assert candidate.type_code == code and candidate.key not in used_problems
        used_problems.add(candidate.key)
        number = int(source_id.rsplit('-', 1)[1])
        result, _ = turn(client, session['id'], lines=STOCK_WORK[code][number - 1])
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
        if phase == 'independent':
            assert path['status'] == 'review_scheduled' and not path['next_action']['available']
            clock['now'] += timedelta(days=1)
            path = read(client, path)
    assert path['review_count'] == 1
    assert [entry['outcome']['code'] for entry in path['history']] == [
        'practice_complete', 'independent_pass', 'review_pass',
    ]
