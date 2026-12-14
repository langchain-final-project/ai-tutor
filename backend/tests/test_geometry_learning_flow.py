"""실제 원본과 검수 그림으로 도형 입력·숙련 확인·복습 연결을 검증한다."""

from collections import Counter
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.ocr.hybrid import HybridOCRPipeline
from app.tutor.geometry_angles import PARALLEL_TRIANGLE_ANGLE_TYPE, STRAIGHT_RIGHT_ANGLE_TYPE, _ANGLE_TOTALS, _RULE_NAMES
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_circle import CIRCLE_CYCLIC_EXTERIOR
from app.tutor.geometry_curriculum import BASIC_GEOMETRY_REASONING_TYPES
from app.tutor.geometry_diagonals import QUADRILATERAL_DIAGONALS
from app.tutor.geometry_problem import GEOMETRY_TYPES, read_geometry
from app.tutor.geometry_review_exercises import REVIEW_TYPES
from app.tutor.geometry_plane import PLANE_EXPANSION_TYPES, POLYGON_DIAGONALS
from app.tutor.geometry_triangle_sides import TRIANGLE_SIDES
from app.tutor.geometry_triangles import SIMILAR_LENGTH_TYPES
from app.tutor.geometry_trig import TRIG_AXIS_VALUES, TRIG_FROM_RATIO
from app.tutor.geometry_pythagorean import RECTANGLE_DISTANCE, RIGHT_TRIANGLE_CHOICES, _display_length
from app.tutor.geometry_spatial_relations import SPATIAL_RELATIONS
from app.tutor.geometry_triangle_reasons import RIGHT_TRIANGLE_CONGRUENCE
from app.tutor.learning_catalog import CatalogSelection, load_catalog, problem_key
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_hybrid_ocr import Backend, transcription
from test_learning_paths import learner, login, next_activity, read, start, turn


PHOTOS = Path(__file__).with_name('fixtures') / 'geometry_photos'
NEW_GEOMETRY_TYPES = {STRAIGHT_RIGHT_ANGLE_TYPE, PARALLEL_TRIANGLE_ANGLE_TYPE, TRIG_FROM_RATIO,
                      CIRCLE_CYCLIC_EXTERIOR, *SIMILAR_LENGTH_TYPES}
REINFORCED_GEOMETRY_TYPES = ('7205016', '7205037', '7206010', '7206019', '9205012', '9206022')
HOLDOUTS = (
    (
        '7206009', 'triangle-angles.jpg', '다음 그림에서 ∠x의 크기를 구하여라.',
        '삼각형의 세 내각의 크기가 각각 45°, 95°, x°이다.',
        ('x+45+95=180', 'x=40'), '엇각이므로 x=40',
    ),
    (
        '7205074', 'M1_2_05_00041_39424.png',
        '다음 그림에서 AC=CD, BC=CE일 때 △ABC와 △DEC가 합동인 이유를 구하세요.',
        'A-C-D는 일직선, B-C-E는 일직선.',
        ('AC=CD', 'BC=CE', '∠ACB=∠DCE', 'SAS 합동'), 'SSS 합동',
    ),
    (
        '8207009', 'M2_2_07_00041_36217.png',
        '다음 그림에서 △ABC와 △BCD의 닮음 조건과 닮음비를 구하세요.',
        'AB=4, BC=6, AC=8, CD=9, BD=12.',
        ('AB/BC=BC/CD=AC/BD', 'SSS 닮음', '2:3'), 'AA 닮음',
    ),
    (
        '8208015', 'M2_2_08_00044_45944.png',
        '다음 그림의 △ABC에서 ∠C=90°가 되도록 하는 x의 값을 구하여라.',
        'AB=x+3, AC=x, BC=4.',
        ('(x+3)^2=x^2+4^2', '6x=7', 'x=7/6'), '(x+3)^2=x^2+3^2',
    ),
    (
        RECTANGLE_DISTANCE, 'M2_2_08_00044_46818.png',
        '다음 그림의 직사각형 ABCD에서 CP의 길이를 구하여라.',
        '직사각형 ABCD의 내부에 점 P가 있다. AP=4, BP=5, DP=6.',
        ('CP²=BP²+DP²-AP²', 'CP=3√5'), 'AP²+BP²=CP²+DP²',
    ),
    (
        '7206019', 'pentagon-interior.png', '다음 그림에서 ∠x의 크기를 구하여라.',
        '오각형의 다섯 내각의 크기는 각각 90°, 105°, 115°, 125°, x°이다.',
        ('90+105+115+125+x=(5-2)*180', 'x=105'), '외각의 합이므로 x=105',
    ),
    (
        '8206035', 'M2_2_06_00043_43790.png',
        '다음 그림의 평행사변형 ABCD의 둘레가 18cm일 때 AD의 길이를 구하여라.',
        'AD=2AB.',
        ('AB=CD', 'AD=BC', '2(AB+AD)=18', 'AD=6'), 'AB=AD',
    ),
    (
        '9205001', 'M3_2_05_00044_13949.png',
        '다음 그림의 직각삼각형 ABC에서 sin A × cos A의 값을 구하여라.',
        '∠B=90°, AB=15 cm, BC=8 cm.',
        ('AC²=15²+8²', 'AC=17', 'sin A=BC/AC=8/17', 'cos A=AB/AC=15/17', 'sin A×cos A=120/289'),
        'sin A=AB/AC=15/17',
    ),
    (
        '9206020', 'M3_2_06_00044_43357.png',
        '다음 그림의 원 O에서 ∠AOB=120°일 때, ∠APB의 크기를 구하여라.',
        'P는 작은 호 AB 위에 있다.',
        ('∠APB=(360°-120°)/2=120°',), '∠APB=120°/2=60°',
    ),
    (
        '7207038', 'solid-cylinder.png', '다음 그림과 같은 원기둥의 부피를 구하여라.',
        '밑면의 반지름은 7cm이고 높이는 13cm이다.',
        ('밑넓이=π*7^2', '부피=밑넓이*13=637π'), '부피=π*7*13',
    ),
)
CHECKED_WORK = {
    'M1_2_05_00041_44077.png': ('AB=CD', 'BC=AD', 'AC=CA', 'SSS 합동'),
    'M1_2_05_00042_04091.png': ('OA=OB', 'OC=OD', '∠AOC=∠BOD', 'SAS 합동'),
    'M1_2_05_00043_18992.png': ('AO=CO', 'OD=OB', '∠AOD=∠COB', 'SAS 합동'),
    'M2_2_07_00041_36213.png': ('AB/DE=BC/EF=AC/DF', 'SSS 닮음'),
    'M2_2_07_00041_36212.png': ('AB/DE=BC/EF=AC/DF', 'SSS 닮음', '2:1'),
    'M2_2_07_00041_36216.png': ('AB/CB=BC/BD=AC/CD', 'SSS 닮음'),
    'M1_2_06_00041_86667.png': ('90+90+70+x=(4-2)*180', 'x=110'),
    'M1_2_06_00041_89569.png': ('90+135+105+100+x=(5-2)*180', 'x=110'),
    'M1_2_06_00042_04296.png': ('90+90+90+x+x=(5-2)*180', 'x=135'),
    'M2_2_06_00041_44569.png': ('AD=BC', 'x=7'),
    'M2_2_06_00041_44570.png': ('AD=BC', '2x-4=x+2', 'x=6'),
    'M2_2_06_00043_43710.png': ('AB=CD', 'AD=BC', '2(6+AD)=28', 'AD=8'),
    'M3_2_05_00044_13357.png': ('sin A=BC/AC=3/5', 'sin A+cos A-sin C-cos C=3/5+4/5-4/5-3/5=0'),
    'M3_2_05_00044_41789.png': ('BC²=AB²-AC²', 'sin A*cos A=BC/AB*AC/AB=√2/3'),
    'M3_2_05_00044_41885.png': ('sin B=AC/AB', '(sin B+cos A)(tan B-tan A)=(√3/2+√3/2)*(√3-1/√3)=2'),
    'M3_2_06_00044_43275.png': ('∠AOB=2*∠APB=64°',),
    'M3_2_06_00044_43303.png': ('∠APB=∠AOB/2=65°',),
    'M3_2_06_00044_43220.png': ('∠BAC=∠BOC/2=100°',),
    'M1_2_07_00041_87342.png': ('밑넓이=π*3^2', '부피=밑넓이*10=90π'),
    'M1_2_07_00041_94770.png': ('밑넓이=π*4^2', '부피=밑넓이*10=160π'),
    'M1_2_07_00041_95040.png': ('밑넓이=π*5^2', '부피=밑넓이*10=250π'),
    'M1_2_07_00041_95504.png': ('부피=π*5^2*7=175π',),
    'M1_2_07_00043_12658.png': ('반지름=12π/(2π)=6', '부피=π*6^2*3=108π'),
}


def _confirm_and_start(client, endpoint, text, version):
    confirmed = client.post(f'{endpoint}/confirm', json={
        'content_text': text, 'expected_version_number': version,
    })
    assert confirmed.status_code == 200, confirmed.text
    version = confirmed.json()['latest_input']['version_number']
    session = client.post(f'{endpoint}/tutor-sessions', json={
        'target_text': text, 'expected_input_version_number': version,
    })
    assert session.status_code == 201, session.text
    return session.json(), version


def _upload_with_transcription(app, client, file, body, *, pipeline_factory=None, content=None, legacy_thumbnail=False):
    if content is None:
        content = (PHOTOS / file).read_bytes()
    media_type = 'image/jpeg' if file.endswith('.jpg') else 'image/png'
    if legacy_thumbnail:
        # Source-only thumbnails without visual crops use the confirmed text verifier.
        with Image.open(BytesIO(content)) as image, BytesIO() as output:
            image.thumbnail((192, 192))
            image.save(output, format='JPEG' if media_type == 'image/jpeg' else 'PNG')
            content = output.getvalue()

    class Transcription:
        def stream(self, image):
            assert image == content
            yield {'type': 'result', 'result': {
                'status': 'needs_review', 'text': body, 'rotation_ccw': 0, 'issues': [], 'regions': [],
            }}

    app.state.ocr_jobs.pipeline_factory = pipeline_factory or Transcription
    uploaded = client.post('/submissions/photo', files={'files': (file, content, media_type)})
    assert uploaded.status_code == 201, uploaded.text
    endpoint = f"/submissions/{uploaded.json()['id']}"
    assert client.post(f'{endpoint}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=15)
    recognized = client.get(endpoint).json()['latest_input']
    assert recognized['content_text'] == body
    return endpoint, recognized['version_number']


def test_geometry_catalog_has_five_distinct_checked_figures_per_type():
    items, error = load_catalog()
    assert error is None
    figures = [item for item in items if item.get('geometry_image') and item['type_code'] in GEOMETRY_TYPES]
    mixed_sources = (NEW_GEOMETRY_TYPES | {SPATIAL_RELATIONS, RIGHT_TRIANGLE_CONGRUENCE}
                     | BASIC_GEOMETRY_REASONING_TYPES.keys() | REVIEW_TYPES.keys())
    image_types = GEOMETRY_TYPES.keys() - {POLYGON_DIAGONALS, TRIANGLE_SIDES, TRIG_AXIS_VALUES,
                                         RIGHT_TRIANGLE_CHOICES, QUADRILATERAL_DIAGONALS,
                                         *PLANE_EXPANSION_TYPES, *mixed_sources}
    counts = Counter(item['type_code'] for item in figures)
    assert counts.keys() - mixed_sources == image_types
    assert all(counts[code] >= 5 for code in image_types)
    assert len({item['source_id'] for item in figures}) == len(figures)
    assert {row[1] for row in HOLDOUTS}.isdisjoint(item['source_question_id'] for item in figures)
    assert all(read_geometry(item['target_text']).type_code == item['type_code'] for item in figures)
    for code in mixed_sources:
        targets = [item['target_text'] for item in items if item['type_code'] == code]
        assert len(targets) >= 5
        assert len({problem_key(target) for target in targets}) == len(targets)
        assert all(read_geometry(target).type_code == code for target in targets)


def test_reinforced_geometry_keeps_six_fresh_candidates_after_any_catalog_source():
    items, error = load_catalog()
    assert error is None
    for code in REINFORCED_GEOMETRY_TYPES:
        candidates = [item for item in items if item['type_code'] == code and item.get('geometry_image')]
        assert len(candidates) >= 7
        for source in candidates:
            used_ids = []
            for _ in range(6):
                item, fresh, _ = CatalogSelection(candidates, used_ids=used_ids).choose(
                    type_code=code, source_text=source['source_question_text'],
                    source_target=source['target_text'], mode='independent',
                )
                assert fresh and item['source_id'] != source['source_id'], source['source_question_id']
                used_ids.append(item['id'])


def test_shared_geometry_diagram_preserves_distinct_questions_without_picking_one_as_verified():
    prepared = prepare_target('다음 삼각형의 내각 문제를 풀어라. (1) x의 값을 구하여라. (2) y의 값을 구하여라.')
    assert prepared.problem is None and prepared.verification_target is None
    assert prepared.analysis['status'] == 'open_problem'
    assert prepared.analysis['choices'] == []
    assert prepared.analysis['question_items'] == [
        {'id': 'item-1', 'label': '(1)', 'question_text': 'x의 값을 구하여라.'},
        {'id': 'item-2', 'label': '(2)', 'question_text': 'y의 값을 구하여라.'},
    ]


def test_geometry_asks_for_clarification_on_ambiguous_mixed_fraction():
    prepared = prepare_target(r'밑면의 반지름이 $2\frac{1}{3}$cm인 원기둥의 부피를 구하여라.')
    assert prepared.problem is None
    assert prepared.clarification == '대분수인지 곱셈인지 확인해 주세요.'


@pytest.mark.parametrize('hybrid_candidate', [False, True], ids=['transcription', 'hybrid-candidate'])
def test_photo_with_two_lengths_asks_where_the_right_angle_is_marked(learner, hybrid_candidate):
    _, app, client, _, _ = learner
    body = '다음 그림의 삼각형 ABC에서 변 AB의 길이를 구하여라.'
    notes = 'AC=9 cm, BC=12 cm.'
    pipeline_factory = None
    if hybrid_candidate:
        qwen = Backend(transcription(body), 'qwen')
        omni = Backend(transcription(body, figure='각 C는 직각이다.'), 'omniedu')

        def pipeline_factory():
            return HybridOCRPipeline(qwen, omni, primary_engine='qwen')

    endpoint, version = _upload_with_transcription(
        app, client, 'M2_2_08_00044_45944.png', body, pipeline_factory=pipeline_factory,
    )
    if hybrid_candidate:
        recognized = client.get(endpoint).json()
        candidates = recognized['condition_extraction']['conditions']
        assert recognized['hybrid_transcription']['status'] == 'completed'
        assert any('OmniEdu' in item['label'] and '각 C는 직각이다.' in item['value'] for item in candidates)
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}', version)
    response, _ = turn(client, source['id'], lines=('AB=15',))
    feedback = response['events'][-1]['response']
    assert feedback['action'] == 'ask_confirmation' and '직각 표시' in feedback['message']
    assert not response['state']['solved'] and not response['state']['independent_verified']
    availability = client.get(f"/tutor-sessions/{source['id']}/learning-availability").json()
    assert not availability['available'] and '직각 표시' in availability['reason']


def test_photo_accepts_confirmed_angle_observations_in_korean():
    body = r'다음 그림의 삼각형 ABC에서 \(\angle B\)의 크기를 구하여라.'
    notes = '점 A. 점 B. 점 C. 각 A는 53도. 각 C는 79도. 각 B는 x.'
    target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    prepared = prepare_session_target({
        'input_kind': 'photo', 'target_confirmed': True, 'target_text': target, 'source_text': target,
        'visual_context': {'kind': '그림', 'confirmed_conditions': notes},
    })
    assert prepared.learning_type_code == '7206009'
    assert prepared.problem.answer == 48


def test_photo_solver_uses_only_conditions_from_confirmed_original():
    _, _, body, notes, _, _ = HOLDOUTS[0]
    unchecked_target = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    photo = {
        'input_kind': 'photo', 'target_confirmed': True, 'source_text': body, 'target_text': unchecked_target,
        'condition_extraction': {'conditions': [{'kind': 'note', 'value': notes}]},
    }
    unchecked = prepare_session_target(photo)
    assert unchecked.problem is None and unchecked.clarification

    checked = prepare_session_target({
        **photo, 'source_text': unchecked_target, 'visual_context': {'confirmed_conditions': notes},
    })
    assert checked.learning_type_code == '7206009'
    assert checked.problem.answer == 40


def _work_for(problem, source_question_id):
    if problem.type_code == '7206009':
        return f"{'+'.join(problem.forms)}=180", f'{problem.variable}={problem.answer}'
    if problem.type_code == '8208015':
        hypotenuse, = problem.hypotenuses
        longest = problem.sides[hypotenuse].text
        legs = [side.text for index, side in enumerate(problem.sides) if index != hypotenuse]
        answer, = problem.answers
        return f'({longest})^2=({legs[0]})^2+({legs[1]})^2', f'{problem.variable}={_display_length(answer)}'
    if problem.type_code == RECTANGLE_DISTANCE:
        a, b, c, d = problem.side_labels
        return f'{a}²+{c}²={b}²+{d}²', f'{problem.variable}={_display_length(problem.answers[0])}'
    return CHECKED_WORK[source_question_id]


def _expanded_angle_work(problem):
    steps = []
    if transfer := problem.transfer:
        steps.append(f'{_RULE_NAMES[transfer.rule]}이므로 ∠{transfer.interior}={transfer.form}')
    sum_of_angles = '+'.join(f'({form})' for form in problem.forms)
    return (*steps, f'{sum_of_angles}={_ANGLE_TOTALS[problem.rule]}', f'{problem.target}={problem.answer}')


@pytest.mark.parametrize('code', (STRAIGHT_RIGHT_ANGLE_TYPE, PARALLEL_TRIANGLE_ANGLE_TYPE))
def test_new_angle_photo_uses_verified_conditions_and_fresh_review(learner, approved_visual_type, code):
    _, app, client, _, clock = learner
    source_item = next(item for item in load_catalog()[0] if item['type_code'] == code)
    image = source_item['geometry_image']
    problem = read_geometry(source_item['target_text'])
    quantity = '크기를' if problem.target.startswith('∠') else '값을'
    body = f'다음 그림에서 {problem.target}의 {quantity} 구하여라.'
    endpoint, version = _upload_with_transcription(
        app, client, image['question_id'], body, content=geometry_image(image['question_id'], image['sha256']),
    )
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    response, _ = turn(client, incomplete['id'], lines=(f'{problem.target}={problem.answer}',))
    assert response['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not response['state']['independent_verified']

    confirmed = f"{body}\n\n{VISUAL_CONDITIONS_HEADING}\n{source_item['target_text']}"
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, confirmed, version)
    result, _ = turn(client, source['id'], lines=(f'{problem.target}=0',))
    assert result['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    result, _ = turn(client, source['id'], lines=_expanded_angle_work(problem))
    assert result['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code

    used = {source_item['source_question_id']}
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        item = path['history'][-1]
        assert item['mode'] == phase and item['is_new_question']
        assert item['source_question_id'] not in used
        used.add(item['source_question_id'])
        active = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        checked = prepare_session_target(active)
        assert checked.learning_type_code == code
        result, _ = turn(client, active['id'], lines=_expanded_angle_work(checked.problem))
        assert result['state']['solved'], result['events'][-1]['response']
        if phase != 'practice':
            assert result['state']['independent_verified'] and not result['state']['assisted']
    assert [item['outcome']['code'] for item in read(client, path)['history']] == [
        'practice_complete', 'independent_pass', 'review_pass',
    ]


@pytest.mark.parametrize(('code', 'file', 'body', 'notes', 'valid_work', 'wrong_line'), HOLDOUTS)
def test_photo_error_then_new_figure_independent_and_review(
        learner, approved_visual_type, code, file, body, notes, valid_work, wrong_line):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, file, body, legacy_thumbnail=True)
    unconfirmed, version = _confirm_and_start(client, endpoint, body, version)
    needs_details, _ = turn(client, unconfirmed['id'], intent='hint')
    assert needs_details['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not needs_details['state']['independent_verified']
    assert not client.get(f"/tutor-sessions/{unconfirmed['id']}/learning-availability").json()['available']

    checked_photo = f'{body}\n\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, checked_photo, version)
    assert source['id'] != unconfirmed['id'] and source['input_kind'] == 'photo'
    assert source['target_selection']['status'] == 'structured_reasoning'
    assert client.get(f'{endpoint}/tutor-targets').json()['status'] == 'structured_reasoning'
    assert not client.get(f"/tutor-sessions/{unconfirmed['id']}").json()['is_current']

    wrong, _ = turn(client, source['id'], lines=(wrong_line, *valid_work[-1:]))
    feedback = wrong['events'][-1]['response']['verification']
    assert feedback['first_error_step_id'] == 'line-1', feedback
    assert not wrong['state']['solved']
    solved, _ = turn(client, source['id'], lines=valid_work)
    assert solved['state']['solved'] and not solved['state']['assisted']

    original_source_ids = set()
    signatures = {problem_key(checked_photo)}
    catalog_images = {item['source_question_id']: item['geometry_image'] for item in load_catalog()[0]
                      if item.get('geometry_image')}
    path = start(client, source)
    assert path['type']['code'] == code
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            assert client.post('/auth/logout').status_code == 204
            assert client.get(f'{session_url}/geometry-image').status_code == 401
            login(client, register=False)
            assert read(client, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        item = path['history'][-1]
        assert item['source_question_id'] not in original_source_ids
        original_source_ids.add(item['source_question_id'])
        session_url = f"/tutor-sessions/{path['active_session_id']}"
        session = client.get(session_url).json()
        assert session['geometry_image'] is not None
        diagram = client.get(f'{session_url}/geometry-image')
        assert diagram.status_code == 200 and diagram.headers['content-type'] == 'image/png'
        expected_image = catalog_images[item['source_question_id']]
        assert diagram.content == geometry_image(expected_image['question_id'], expected_image['sha256'])
        assert session['target_selection']['status'] == 'structured_reasoning'
        problem = prepare_session_target(session).problem
        assert problem.key not in signatures
        signatures.add(problem.key)
        result, _ = turn(client, session['id'], lines=_work_for(problem, item['source_question_id']))
        assert result['state']['solved'], result['events'][-1]['response']
        if phase != 'practice':
            assert result['state']['independent_verified'] and not result['state']['assisted']
        path = read(client, path)
    assert path['review_count'] == 1
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']
