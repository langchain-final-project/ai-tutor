"""Verify a student's local variable in the perimeter of a triangle with two radii."""

import pytest

from app.tutor.geometry_problem import prepare_geometry
from app.tutor.session_service import _evidence
from app.tutor.step_verifier import _ExpressionIssue


TARGET = '점 O는 삼각형 ABC의 외심이다. AC=14cm이고 삼각형 AOC의 둘레는 30cm일 때 OB의 길이를 구하여라.'
WORK = ('AO = BO = CO', 'AO + CO + AC = 30', 'x + x + 14 = 30', 'x = 8', 'OB = 8 cm')


def verify(steps):
    problem = {'target_text': TARGET, 'subject': 'mathematics', 'target_confirmed': True}
    request = {'intent': 'submit', 'steps': [
        {'id': str(i), 'text': line, 'state': 'active'} for i, line in enumerate(steps, 1)
    ]}
    return _evidence({'problem': problem, 'state': {}, 'request': request})['observation']['verification']


def test_circumcenter_radius_substitution_is_scored_line_by_line():
    result = verify(WORK)
    assert (result['judgement'], result['completion']) == ('correct', 'complete')
    assert [s['judgement'] for s in result['steps']] == ['correct'] * 5
    assert result['first_error_step_id'] is None
    # Once both the equal radii and the perimeter establish what x means,
    # repeating the same answer under the original name is optional.
    assert verify(WORK[:-2])['completion'] == 'incomplete'
    assert verify(WORK[:-1])['completion'] == 'complete'


@pytest.mark.parametrize('equation', ['x+x+15=31', '16=2x', '2x=30-14'])
def test_perimeter_allows_equivalent_sides_after_identifying_the_radius(equation):
    checked = verify([*WORK[:2], equation, *WORK[3:]])
    assert (checked['judgement'], checked['completion']) == ('correct', 'complete')


@pytest.mark.parametrize(('line', 'mistake'), [
    (1, 'AO = AC = CO'),
    (2, 'AO + CO + AC = 31'),
    (3, 'x + x + 14 = 31'),
    (3, 'x + x + 15 = 30'),
    (3, 'x + 14 = 30'),
    (4, 'x = 7'),
    (4, 'x = 8 mm'),
    (5, 'OB = 16 cm'),
])
def test_correct_end_value_cannot_hide_a_wrong_substitution(line, mistake):
    work = list(WORK)
    work[line - 1] = mistake
    result = verify(work)
    assert result['judgement'] == 'incorrect'
    assert result['first_error_step_id'] == str(line)


def test_confirmed_prior_work_binds_a_variable_only_in_that_submission():
    target = ('점 P는 △DEF의 외심이다. DF=12mm이고 △DPF의 둘레가 26mm일 때 '
              'PE의 길이를 구하여라.')
    problem, _ = prepare_geometry(target)
    resolved = set()
    for step in ('DP=PF=PE', '26=FD+PD+PF', '26=12+2y'):
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('y=7', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('PE=7mm', resolved, require_reasoning=True)[:2] == (True, True)
    for equation, evidence in [('y=7', set()), ('x=7', resolved)]:
        with pytest.raises(_ExpressionIssue) as error:
            problem.check_step(equation, evidence)
        assert error.value.code == 'geometry_alias_unresolved'
    assert 'PE=(26−12)÷2=7mm' in problem.help({}, 'answer')


@pytest.mark.parametrize('prior', [(), WORK[:1], WORK[1:2]])
def test_radius_is_not_assumed_from_the_answer(prior):
    result = verify([*prior, *WORK[2:]])
    assert result['judgement'] != 'correct'


@pytest.mark.parametrize('target', [
    TARGET.replace('30cm', '30m'),
    TARGET.replace('30cm', '30°'),
    TARGET.replace('30cm', '30cm²'),
    TARGET.replace('30cm', '27cm'),
    TARGET.replace('AC=14cm이고', ''),
    TARGET.replace('외심', '내심'),
])
def test_do_not_infer_a_radius_from_conflicting_or_missing_facts(target):
    assert prepare_geometry(target)[0] is None
