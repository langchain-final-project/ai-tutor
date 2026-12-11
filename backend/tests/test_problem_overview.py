"""Overview selection preserves relationships, native pixels and old OCR evidence."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

from PIL import Image, ImageDraw
import pytest

from app.ocr.problem_package import (
    bind_visual_conditions, build_problem_package, display_image_assets,
    package_archive, problem_input, solver_image_assets, solver_images,
)


def package_for(boxes, *, size=(1200, 1000)):
    output = BytesIO()
    with Image.new('RGB', size, 'white') as image:
        # Mark outside the individual diagram boxes, like a choice number or axis.
        ImageDraw.Draw(image).rectangle((5, 5, 15, 15), fill='red')
        image.save(output, 'PNG')
    content = output.getvalue()
    result = {'status': 'needs_review', 'text': '어느 평면도형을 회전시킨 것인가?',
              'layout_detection': {'status': 'detected', 'layout': {
                  'image_size': list(size), 'regions': [
                      {'id': f'r{i}', 'kind': 'figure', 'bbox': box, 'reading_order': i}
                      for i, box in enumerate(boxes)]}}}
    return content, build_problem_package(content, result, package_id='overview')


def test_even_an_enclosing_crop_cannot_replace_the_whole_question_and_choices():
    # The enclosing view is deliberately second, not last.
    content, package = package_for([
        [100, 100, 300, 400], [50, 50, 1000, 600], [600, 100, 900, 400],
    ])
    before = deepcopy(package)
    assert [a['id'] for a in display_image_assets(package)] == ['source']
    images = solver_images(content, package)
    assert [image['id'] for image in images] == ['source']
    assert images[0]['view_role'] == 'overview'
    assert images[0]['bbox_in_overview'] == [0, 0, 1, 1]
    assert sha256(images[0]['data']).hexdigest() == images[0]['sha256']
    with Image.open(BytesIO(images[0]['data'])) as image:
        assert image.size == (1200, 1000)
        assert image.getpixel((10, 10)) == (255, 0, 0)
    assert package == before
    # The old individual image URL must still resolve after the policy changes.
    assert solver_images(content, package, asset_id='visual-001')[0]['id'] == 'visual-001'


def test_rotation_choices_and_axis_margins_stay_in_one_original_image():
    content, package = package_for([
        [850, 150, 1150, 490],  # target solid
        [80, 360, 210, 610], [450, 360, 600, 610],
        [80, 740, 210, 950], [450, 740, 600, 950], [800, 740, 940, 950],
    ])
    assert [a['id'] for a in display_image_assets(package)] == ['source']
    assert len(solver_image_assets(package)) == 1
    with ZipFile(BytesIO(package_archive(content, package))) as archive:
        assert set(archive.namelist()) == {'problem.json', 'figure-1.png'}
        manifest = json.loads(archive.read('problem.json'))
        assert manifest['source_image']['image_ref'] == 'figure-1.png'
        assert manifest['visuals'][0]['view_role'] == 'overview'
        with Image.open(BytesIO(archive.read('figure-1.png'))) as image:
            assert image.size == (1200, 1000)
            assert image.getpixel((10, 10)) == (255, 0, 0)


@pytest.mark.parametrize('width, count', [(2048, 1), (2049, 3)])
def test_details_are_size_gated_and_never_displayed_as_extra_problem_images(width, count):
    content, package = package_for([
        [100, 100, 400, 800], [1000, 100, 1500, 800],
    ], size=(width, 1000))
    assert len(display_image_assets(package)) == 1
    images = solver_images(content, package)
    assert len(images) == count
    for image in images[1:]:
        assert image['view_role'] == 'detail'
        assert image['overview_image_id'] == 'source'
        assert all(0 <= value <= 1 for value in image['bbox_in_overview'])
    if count > 1:
        first_detail = next(image for image in images if image['id'] == 'visual-001')
        with Image.open(BytesIO(first_detail['data'])) as detail:
            assert detail.size == (300, 700)  # Native crop, never an invented upscale.


def test_large_overview_details_drop_nested_duplicates_and_obey_model_image_limit():
    boxes = [[100 + i*250, 100, 300 + i*250, 900] for i in range(10)]
    boxes.append([110, 110, 200, 300])  # Redundant child of the first detail.
    _, package = package_for(boxes, size=(3000, 1000))
    selected = solver_image_assets(package)
    assert len(selected) == 8
    assert selected[0]['id'] == 'source'
    assert 'visual-011' not in {a['id'] for a in selected}
    assert len(display_image_assets(package)) == 1


def test_old_condition_coordinates_rebind_to_whole_problem_without_losing_origin():
    _, package = package_for([
        [100, 100, 300, 300], [600, 100, 800, 300], [50, 10, 850, 400],
    ])
    condition = {'id': 'c1', 'image_id': 'visual-001', 'image_ref': 'figure-1.png',
                 'status': 'candidate', 'content_accuracy_verified': False,
                 'evidence_region': {'image_id': 'visual-001',
                     'coordinate_space': 'normalized_crop_0_1', 'bbox': [.25, .25, .75, .75],
                     'bbox_px': [50, 50, 150, 150], 'origin': 'top_left', 'bbox_format': 'xyxy'}}
    before = deepcopy(condition)
    rebound, = bind_visual_conditions(package, [condition])
    assert rebound['image_id'] == 'source' and rebound['image_ref'] == 'figure-1.png'
    assert rebound['source_visual_id'] == 'visual-001'
    assert rebound['content_accuracy_verified'] is False
    assert rebound['evidence_region']['bbox_px'] == pytest.approx([150, 150, 250, 250])
    assert rebound['evidence_region']['bbox'] == pytest.approx([150/1200, 150/1000, 250/1200, 250/1000])
    assert bind_visual_conditions(package, [rebound]) == [rebound]
    assert condition == before


def test_extracted_conditions_export_with_real_overview_refs_and_mapped_coordinates():
    content, package = package_for([[100, 100, 300, 300], [600, 100, 800, 300]])
    package['visual_readings'] = [{
        'asset_id': 'visual-001', 'status': 'completed', 'model': 'gpt-6.1-terra',
        'prepared_input': {'source_image_size': [200, 200], 'images': [
            {'image_id': 'figure-1', 'source_bbox': [0, 0, 200, 200]}]},
        'raw_response': {'text': json.dumps({'body_facts': [], 'question_target': None,
            'unreadable': [], 'visual_facts': [{
                'asset_id': 'figure-1', 'kind': 'segment_length', 'target': 'CD',
                'value': '6', 'unit': None, 'status': 'candidate', 'evidence': 'printed 6',
                'evidence_region': {'image_id': 'figure-1', 'bbox': [0, 0, 1000, 1000]}}]})},
    }]
    exported = problem_input(package)
    condition, = exported['visual_conditions']
    assert condition['image_id'] == 'source' and condition['source_visual_id'] == 'visual-001'
    assert condition['evidence_region']['bbox_px'] == pytest.approx([100, 100, 300, 300])
    with ZipFile(BytesIO(package_archive(content, package))) as archive:
        assert condition['image_ref'] in archive.namelist()
    # The second, unextracted image remains visibly present; do not claim full extraction.
    assert exported['visual_condition_extraction']['status'] == 'partial'


def test_failed_detection_keeps_full_source_and_verifies_source_digest():
    content, package = package_for([])
    assert display_image_assets(package)[0]['id'] == 'source'
    with pytest.raises(ValueError):
        solver_images(b'wrong pixels', package)
