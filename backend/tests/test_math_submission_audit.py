"""Regression samples through the public session service and scope checks."""
import pytest

from app.tutor.frequency_problem import read_frequency_total
from app.tutor.m1_coordinates import read_coordinate_extension
from experiments.audit_math_submissions import audit


def test_each_unit_awards_only_the_complete_independent_solution():
    report = audit()
    assert not report['missing_units']
    assert report['submissions'] == 38
    assert report['false_accepts'] == 0
    assert report['held_valid'] == 0
    assert not report['failures'], report['failures']


def test_independent_sample_never_credits_a_wrong_solution():
    report = audit(independent=True)
    assert not report['missing_units'] and report['valid'] == 19
    assert report['submissions'] == 38 and report['false_accepts'] == 0
    assert report['by_expected']['correct'].get('incorrect', 0) == 0
    assert not report['failures'], report['failures']


@pytest.mark.parametrize('step, valid', [
    ('3-8=-5', True), ('3+(-8)=-5', True), ('-8+3=-5', True),
    ('-2-3=-5', False), ('3+8=-5', False), ('3-8=5', False),
])
def test_displacement_must_preserve_origin_and_signed_distance(step, valid):
    problem = read_coordinate_extension(
        '수직선에서 기준점의 좌표는 3이고 한 칸의 간격은 2이다. 기준점에서 왼쪽으로 4칸 이동한 점의 좌표를 구하여라.')
    assert problem.check_step(step, set())[0] is valid


@pytest.mark.parametrize('facts', [
    '10초 이상 8초 미만인 계급의 도수가 전체의 20%이고 그 계급의 도수는 6명',
    '7초 이상 9초 미만인 계급의 도수가 전체의 0%이고 그 계급의 도수는 6명',
    '7초 이상 9초 미만인 계급의 도수가 전체의 20%이고 다른 계급의 도수는 6명',
    '7초 이상 9초 미만인 계급의 도수가 전체의 20%이고 그 계급의 도수는 1 6명',
])
def test_inconsistent_or_unrelated_frequency_cannot_establish_a_total(facts):
    assert read_frequency_total(f'{facts}일 때, 전체 학생 수를 구하여라.') is None
