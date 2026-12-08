import json
from collections import Counter
from pathlib import Path

import pytest

from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_plane import prepare_plane


def test_polygon_calculation_must_write_a_value_to_finish():
    target = '오각형의 내각의 크기의 합을 구하여라.'
    problem, clarification = prepare_plane(target)
    assert clarification is None
    assert problem.check_step('i=i+0', set())[:2] == (True, False)
    assert problem.check_step('i=(5-2)*180=540', set(), require_reasoning=True)[:2] == (True, True)


_MANIFEST = Path(__file__).resolve().parents[1] / 'app' / 'tutor' / 'geometry_curated_plane.json'
_CURATED = json.loads(_MANIFEST.read_text(encoding='utf-8'))
_WORK = (
    ('(15-2)*180=2340',),
    ('n-3=5', '(8-2)*180=1080'),
    ('(6-2)*180=720',),
    ('(5-2)*180=540',),
    ('(9-2)*180=1260',),
    ('90+90+70+x=(4-2)*180', 'x=110'),
    ('90+135+105+100+x=(5-2)*180', 'x=110'),
    ('90+90+90+x+x=(5-2)*180', 'x=135'),
    ('(x+20)+(x+40)+(x+30)+x+(x+10)=540', '5x+100=540', 'x=88'),
    ('150+125+115+x+110=540', 'x=40'),
    ('x+(2x-50)+2x+95=360', 'x=63'),
    ('x+45+53+70+87+30=360', 'x=75'),
    ('360=70+85+x+100', 'x=105'),
    ('2x+120+50+65+3x=360', 'x=25'),
    ('115+137+x=360', 'x=108'),
    ('n(n-3)/2=20', 'n=8', '180-360/8=135'),
    ('n(n-3)/2=35', 'n=10', '180-360/10=144'),
    ('((5-2)*180)/5=108',),
    ('n=360/(180-156)', '(15-2)*180=2340'),
    ('n=360/(180-135)', '정팔각형'),
    ('l=2π*5*(72/360)=2πcm',),
    ('2π*4*(90/360)=2π',),
    ('πr^2*(240/360)=54π', 'r=9', 'l=2π*9*(240/360)=12πcm'),
    ('중심각=2*40', 'l=2*9*π*(80/360)=4πcm'),
    ('t=360/6*2', 'l=2*8*π*(120/360)=16π/3'),
    ('r=12π/(2π*240/360)', 's=9*12π/2=54πcm²'),
    ('s=π*12^2*(60/360)=24πcm²',),
    ('r=10π/(2π*120/360)', 's=15*10π/2=75πcm²'),
    ('t=360-90', 's=π*8^2*(270/360)=48πcm²'),
    ('r=10/2', 's=π*5^2*(120/360)=25π/3'),
)


@pytest.mark.parametrize(('entry', 'steps'), zip(_CURATED, _WORK, strict=True), ids=[e['question_id'] for e in _CURATED])
def test_original_plane_geometry_can_be_solved_with_verified_work(entry, steps):
    problem, question = prepare_plane(entry['target_text'])
    assert question is None and problem.type_code == entry['type_code']
    assert geometry_image(entry['question_id'], entry['image_sha256']).startswith(b'\x89PNG')
    resolved = set()
    for row in steps[:-1]:
        assert problem.check_step(row, resolved, require_reasoning=True)[:2] == (True, False), row
    assert problem.check_step(steps[-1], resolved, require_reasoning=True)[:2] == (True, True)


def test_manifest_has_five_distinct_originals_per_type():
    assert len(set(entry['question_id'] for entry in _CURATED)) == len(_CURATED) == 30
    assert len(set(entry['image_sha256'] for entry in _CURATED)) == len(_CURATED)
    assert set(Counter(entry['type_code'] for entry in _CURATED).values()) == {5}


def test_polygon_photo_requires_the_confirmed_angles_and_checks_the_first_error():
    body = '다음 그림에서 ∠y의 크기를 구하여라.'
    notes = '오각형의 다섯 내각의 크기는 각각 90°, 105°, 115°, 125°, y°이다.'
    problem, question = prepare_plane(body, '오각형이다.')
    assert problem is None and question
    problem, question = prepare_plane(body, notes)
    assert question is None and problem.type_code == '7206019'
    assert problem.check_step('외각의 합이므로 ∠y=105°', set())[:3] == (False, False, 'geometry_plane_rule_changed')
    assert problem.check_step('내각의 합=360°', set())[:3] == (False, False, 'geometry_plane_calculation_changed')
    assert problem.check_step('∠y=105°', set(), require_reasoning=True)[:3] == (
        True, False, 'geometry_plane_reasoning_required')
    resolved = set()
    assert problem.check_step('90+105+115+125+y=(5-2)×180', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('∠y=105°', resolved, require_reasoning=True)[:2] == (True, True)


def test_sector_requires_consistent_conditions_exact_pi_and_area_units():
    body = '다음 그림에서 색칠한 부채꼴의 넓이를 구하여라.'
    for notes in ('반지름이 6cm이다.', '반지름이 6cm이고 중심각이 150°인지 모르겠어요.',
                  '반지름이 6cm이고 지름이 10cm이고 중심각이 150°이다.',
                  '반지름이 6m이고 지름이 12cm이고 중심각이 150°이다.'):
        problem, question = prepare_plane(body, notes)
        assert problem is None and question, notes
    problem, question = prepare_plane(body, '반지름의 길이는 6cm이고 중심각의 크기는 150°이다.')
    assert problem is not None and question is None
    assert problem.check_step('S=47.1cm²', set())[:2] == (False, False)
    assert problem.check_step('S=15πcm', set())[:3] == (False, False, 'geometry_plane_unit_changed')
    assert problem.check_step('π*5^2*150/360=15π', set())[:2] == (False, False)
    assert problem.check_step('넓이=15πcm²', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(r'S=\pi\times6^2\times\frac{150}{360}=15\pi\mathrm{cm}^{2}',
                              set(), require_reasoning=True)[:2] == (True, True)
