from datetime import timedelta

from app.tutor.geometry_triangles import TRIANGLE_MIDSEGMENT, prepare_triangles
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_session_target, prepare_target
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


WORK = (
    'MN=BC/2=17/2', 'PR=ST*2=11', 'BC=2*DE=7', 'GI=DF*0.5=15/4', 'x=LM/2=21/10',
)


def test_midsegment_photo_needs_two_confirmed_midpoints():
    body = '다음 그림의 △ABC에서 x의 값을 구하여라.'
    conditions = 'M은 선분 AB의 중점, N은 선분 AC 위에 있다. BC=18cm, MN=x.'
    photo = {'target_text': body, 'source_text': body, 'input_kind': 'photo', 'target_confirmed': True,
             'visual_context': {'confirmed_conditions': conditions, 'candidate_text': 'N은 선분 AC의 중점이다.'}}
    missing = prepare_session_target(photo)
    assert missing.problem is None and '어느 변의 중점' in missing.clarification
    photo['visual_context']['confirmed_conditions'] += ' N은 선분 AC의 중점이다.'
    result = prepare_session_target(photo)
    assert result.learning_type_code == TRIANGLE_MIDSEGMENT
    resolved = set()
    assert result.problem.check_step('MN∥AB', resolved)[:3] == (False, False, 'geometry_triangle_evidence')
    assert result.problem.check_step('MN∥BC', resolved, require_reasoning=True)[:2] == (True, False)
    assert result.problem.check_step('x=9cm', resolved, require_reasoning=True)[2].endswith('_reasoning_required')
    assert result.problem.check_step('MN:BC=1:2', resolved, require_reasoning=True)[:2] == (True, True)


def test_midsegment_from_the_holdout_photo_equal_marks():
    body = '다음 그림에서 x의 값을 구하여라.'
    notes = '△ABC에서 A–M–B, A–N–C는 각각 순서대로 일직선이다. AM=MB, AN=NC, BC=10cm, MN=x.'
    result = prepare_session_target({'target_text': body, 'source_text': body, 'input_kind': 'photo',
                                     'visual_context': {'confirmed_conditions': notes}})
    assert result.learning_type_code == TRIANGLE_MIDSEGMENT
    assert result.problem.check_step('x=BC/2=5cm', set(), require_reasoning=True)[:2] == (True, True)


def test_midsegment_rejects_the_wrong_base_even_when_its_length_matches():
    target = ('△ABC에서 M과 N은 각각 변 AB와 AC의 중점이다. '
              'AB=10cm, BC=10cm일 때, MN의 길이를 구하여라.')
    problem, clarification = prepare_triangles(target)
    assert clarification is None and problem.type_code == TRIANGLE_MIDSEGMENT
    resolved = set()
    for work in ('MN=AB/2=5cm', '중점연결정리이므로 MN=0.5*AB=5cm', 'MN=(1/2)*AB=5cm',
                 'MN=AB*0.5=BC/2=5cm'):
        assert problem.check_step(work, resolved)[:3] == (False, False, 'geometry_triangle_evidence')
        assert resolved == set()
    assert problem.check_step('MN=(1/2)*BC=5cm', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('MN=10/2=5cm', resolved, require_reasoning=True)[:2] == (True, True)
    unavailable, clarification = prepare_triangles(target, 'MN=6cm이다.')
    assert unavailable is None and '서로 맞는지' in clarification


def test_midsegment_does_not_use_negated_or_contradictory_topology():
    body = '다음 그림의 △ABC에서 MN의 길이를 구하여라.'
    notes = 'M은 변 AB의 중점이고 N은 변 AC의 중점이 아니다. BC=22cm.'
    missing, clarification = prepare_triangles(body, notes)
    assert missing is None and '어느 변의 중점' in clarification
    notes = 'M은 변 AB의 중점이고 N은 변 AC의 중점이다. A-B-M은 순서대로 일직선 위에 있다. BC=22cm.'
    missing, clarification = prepare_triangles(body, notes)
    assert missing is None and '서로 맞는지' in clarification


def test_midsegment_does_not_promote_unconfirmed_collinearity_or_negated_parallel_lines():
    body = '다음 그림의 △ABC에서 MN의 길이를 구하여라.'
    notes = 'A-M-B와 A-N-C가 한 직선인지 확인해야 한다. AM=MB, AN=NC, BC=18.'
    missing, _ = prepare_triangles(body, notes)
    assert missing is None

    given = '△ABC에서 M과 N은 각각 AB와 AC의 중점이다. BC=18cm. MN의 길이를 구하여라.'
    for notes in ('MN과 AB는 평행하지 않다.', 'MN과 AB는 평행인지 확인해야 한다.'):
        problem, clarification = prepare_triangles(given, notes)
        assert clarification is None and problem.type_code == TRIANGLE_MIDSEGMENT
        assert problem.check_step('MN∥AB', set())[:3] == (False, False, 'geometry_triangle_evidence')
        assert problem.check_step('MN∥BC', set())[:2] == (True, False)


def test_midsegment_verifies_symbolic_sas_without_known_leg_lengths():
    body = ('△ABC에서 M과 N은 각각 AB와 AC의 중점이다. '
            'BC=12cm일 때, MN의 길이를 구하여라.')
    problem, clarification = prepare_triangles(body)
    assert clarification is None and problem.type_code == TRIANGLE_MIDSEGMENT
    resolved = set()
    assert problem.check_step('AM:AB=AN:AC=2:1', resolved)[:3] == (False, False, 'geometry_triangle_evidence')
    assert problem.check_step('∠MAN=∠BAC, AM:AB=AN:AC=1:2이므로 SAS 닮음', resolved)[:2] == (True, False)
    assert problem.check_step('MN=BC/2=6cm', resolved, require_reasoning=True)[:2] == (True, True)


def test_each_authored_midsegment_has_a_distinct_verified_solution():
    items, error = load_catalog()
    candidates = [item for item in items if item['type_code'] == TRIANGLE_MIDSEGMENT]
    assert error is None and len(candidates) == len(WORK)
    assert len({problem_key(item['target_text']) for item in candidates}) == len(WORK)
    for item in candidates:
        assert item['source_kind'] == 'authored'
        number = int(item['source_id'].rsplit('-', 1)[1])
        problem = prepare_target(item['target_text']).problem
        assert problem.type_code == TRIANGLE_MIDSEGMENT
        assert problem.check_step(WORK[number - 1], set(), require_reasoning=True)[:2] == (True, True)


def test_midsegment_connects_first_error_to_fresh_practice_and_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, '△ABC에서 M, N은 각각 AB, AC의 중점이다. BC=23cm일 때, MN의 길이를 구하여라.')
    wrong, _ = turn(client, source['id'], lines=('MN=2*BC', 'MN=23/2'))
    retry = wrong['events'][-1]['response']
    assert retry['action'] == 'retry' and retry['verification']['first_error_step_id'] == 'line-1'
    assert not wrong['state']['assisted'] and wrong['state']['hint_count'] == 0
    hinted, _ = turn(client, source['id'], intent='hint')
    feedback = hinted['events'][-1]['response']
    assert feedback['action'] == 'error_hint'
    assert feedback['verification']['first_error_step_id'] == 'line-1'
    assert hinted['state']['hint_count'] == 1 and not hinted['state']['answer_revealed']
    corrected, _ = turn(client, source['id'], lines=('MN=BC/2=23/2',))
    assert corrected['state']['solved'] and corrected['state']['assisted']

    path = start(client, source)
    assert path['type']['code'] == TRIANGLE_MIDSEGMENT
    used_sources = set()
    for phase in ('practice', 'independent', 'review'):
        path = next_activity(client, path)
        assert path['phase'] == phase
        item = path['history'][-1]
        source_id = item['source_question_id']
        assert item['is_new_question'] and source_id not in used_sources
        used_sources.add(source_id)
        number = int(source_id.rsplit('-', 1)[1])
        result, _ = turn(client, path['active_session_id'], lines=(WORK[number - 1],))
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
