# Qwen에 전달된 픽셀과 Terra·풀이 모델에 전달된 바이트를 대조해 분기 검증
# 모의 응답만 사용하며 실제 Terra 영역 탐지 정확도 평가·유료 요청·GPU 추론은 제외

from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

from PIL import Image, ImageChops, ImageDraw
import pytest

from app.ocr.problem_package import build_problem_package, package_archive, problem_input, solver_images
from app.ocr.terra import MODEL
from app.ocr.trained import TextImageOCRPipeline, TEXT_IMAGE_PROMPT, TEXT_IMAGE_DIAGRAM_RETRY_PROMPT
from app.ocr.visual_pipeline import read_problem_visuals
from app.ocr.visual_routing import VisualRegionRouter
from app.tutor.visual_input import attach_visual_package


def photo():
    with Image.new('RGB', (1000, 1000), 'white') as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 20, 450, 90), fill='red')       # 본문과 수식
        draw.rectangle((600, 120, 940, 450), fill='blue')   # 원기둥과 치수
        draw.rectangle((30, 510, 940, 900), outline='black', width=3)
        draw.rectangle((50, 530, 400, 600), fill='green')  # 예시 설명문
        draw.rectangle((70, 650, 900, 850), fill='orange') # 표기와 도형
        draw.rectangle((30, 920, 400, 970), fill='purple') # 표
        out = BytesIO()
        image.save(out, 'PNG')
    return out.getvalue()


class Layout:
    def __init__(self, kind='figure'):
        self.kind = kind

    def detect(self, image):
        # 도형의 외곽 상자가 본문과 수식까지 감싼 오탐 재현
        return {'status': 'detected', 'layout': {'image_size': list(image.size), 'regions': [
            {'id': 'outer', 'kind': self.kind, 'bbox': [0, 0, *image.size], 'reading_order': 0}]}}


class Client:
    def __init__(self, groups, *, status='ready'):
        self.groups, self.status, self.bundles = groups, status, []

    def analyze(self, bundle):
        self.bundles.append(bundle)
        return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
            'status': self.status, 'groups': self.groups, 'issues': []})}


class Backend:
    def __init__(self, body):
        self.body, self.images = body, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, content, prompt, max_tokens):
        self.images.append(content)
        yield {'type': 'complete', 'text': '[본문과 선택지]\n'+self.body, 'finish_reason': 'stop'}


def group(kind, bbox, *, mixed=False, masks=None, protected=None):
    return {'kind': kind, 'content': 'mixed' if mixed else 'visual', 'label': '보기·선택지·그림',
            'bbox': bbox, 'mask_boxes': masks if masks is not None else [bbox],
            'preserve_boxes': protected or []}


CASES = [
    ('formula_box', [], r'보기: \(x^2+2x+1\). 값을 구하시오. ① 1 ② 2'),
    ('visual_example', [group('example', [30, 510, 940, 900])], '보기에서 다면체를 고르시오. ① ㄱ, ㄴ ② ㄴ, ㄷ'),
    ('mixed_example', [group('example', [30, 510, 940, 900], mixed=True,
                             masks=[[60, 640, 910, 860]], protected=[[40, 520, 410, 610]])],
        r'보기: \(AB=3\). 해당 그림을 고르시오.'),
    ('formula_choices', [], r'값을 구하시오. ① \(\frac{1}{2}\) ② \(x^2\)'),
    ('visual_choices', [group('choices', [30, 510, 940, 900])], '다각형이 아닌 것을 모두 고르시오.'),
    ('mixed_choices', [group('choices', [30, 510, 940, 900], mixed=True,
                             masks=[[60, 640, 910, 860]], protected=[[40, 520, 410, 610]])],
        r'옳은 것을 고르시오. ① \(x=2\)'),
    ('table', [], '표에서 대응하는 값을 구하시오.\n\n[표]\nx | 1 | 2\ny | 300 | 600'),
    ('cylinder', [group('figure', [580, 100, 960, 480])],
        r'오른쪽 원기둥의 반지름은 \(3\mathrm{cm}\)이다. 부피를 구하시오.'),
    ('graph', [group('graph', [580, 100, 960, 480])],
        r'오른쪽 \(y=3x^2\)의 그래프를 보고 답하시오.'),
]


@pytest.mark.parametrize('name,groups,body', CASES, ids=[c[0] for c in CASES])
def test_pixels_containers_and_solver_handoff(name, groups, body):
    content = photo()
    original = Image.open(BytesIO(content))
    client, backend = Client(groups), Backend(body)
    router = VisualRegionRouter(lambda: client)
    result = TextImageOCRPipeline(backend, layout_detector=Layout(), visual_router=router).recognize(content)
    assert result['status'] == 'needs_review'
    assert result['text'] == body  # 처리 경로가 바뀌어도 기존 OCR 결과 보존
    assert len(client.bundles) == len(backend.images) == 1
    assert result['visual_routing']['raw_response']['model'] == MODEL
    # 마스크 개수와 함께 Qwen에 전달된 실제 바이트 확인
    with Image.open(BytesIO(backend.images[0])) as actual:
        expected = original.copy()
        for entry in groups:
            for box in entry['mask_boxes']:
                expected.paste('white', tuple(box))
        assert ImageChops.difference(expected, actual).getbbox() is None
        assert actual.getpixel((30, 30)) == original.getpixel((30, 30))
        assert actual.getpixel((50, 940)) == original.getpixel((50, 940))
        if name.startswith('mixed'):
            assert actual.getpixel((100, 560)) == original.getpixel((100, 560))
    package = build_problem_package(content, result, package_id=name)
    assert package['assets'][0]['bbox'] == [0, 0, 1000, 1000]
    exported = problem_input(package)
    assert len(exported['visuals']) == 1+len(groups)
    # 작은 사진도 원본의 전체 영역을 잘라 Terra로 전달하는지 확인
    class Observer:
        def __init__(self):
            self.bundles = []

        def analyze(self, bundle):
            self.bundles.append(bundle)
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'content_type': 'mixed', 'body_facts': [], 'visual_facts': [],
                'question_target': None, 'unreadable': []})}
    observer = Observer()
    read_problem_visuals(content, result, package_id=name, client_factory=lambda: observer)
    assert len(observer.bundles) == bool(groups)
    images = solver_images(content, package)
    assert images[0]['data'] == content
    for entry, image, metadata in zip(groups, images[1:], exported['visuals'][1:]):
        assert metadata['container_kind'] == entry['kind']
        assert metadata['bbox_px'] == entry['bbox']
        with Image.open(BytesIO(image['data'])) as crop:
            assert ImageChops.difference(crop, original.crop(tuple(entry['bbox']))).getbbox() is None
        assert image['bbox_in_overview'] == [v/1000 for v in entry['bbox']]
    if groups:
        assert len(observer.bundles[0].images) == 1+len(groups)
        assert observer.bundles[0].images[1] == images[1]['data']
    # 작은 묶음 그림의 누락을 막기 위해 확정 세션에도 분기 정보 보존
    problem = attach_visual_package({'source_text': body}, {'input_kind': 'photo', 'problem_package': package})
    if groups:
        assert len(solver_images(content, problem['visual_problem_package'])) == 1+len(groups)
    with ZipFile(BytesIO(package_archive(content, package))) as archive:
        doc = json.loads(archive.read('problem.json'))
        assert all(v['image_ref'] in archive.namelist() for v in doc['visuals'])
    original.close()


def test_formula_or_table_layout_has_no_new_provider_call_and_preserves_every_pixel():
    def forbidden():
        pytest.fail('No routing request is needed for text/formula/table-only detections')
    for kind in ('text', 'formula', 'table'):
        backend = Backend('식을 계산하시오. x+2=3')
        result = TextImageOCRPipeline(backend, layout_detector=Layout(kind),
                                     visual_router=VisualRegionRouter(forbidden)).recognize(photo())
        assert result['text'] == backend.body
        assert backend.images == [photo()]


@pytest.mark.parametrize('case', ['needs_review', 'overlap', 'outside', 'missing_protection', 'bad_model'])
def test_invalid_or_uncertain_routing_stops_before_hiding_text_or_calling_qwen(case):
    entry = group('example', [30, 510, 940, 900], mixed=True,
                  masks=[[60, 640, 910, 860]], protected=[[40, 520, 410, 610]])
    if case == 'overlap':
        entry['preserve_boxes'] = [[70, 650, 900, 850]]
    if case == 'outside':
        entry['mask_boxes'] = [[0, 0, 999, 999]]
    if case == 'missing_protection':
        entry['preserve_boxes'] = []
    client = Client([entry], status='needs_review' if case == 'needs_review' else 'ready')
    if case == 'bad_model':
        client.analyze = lambda _: {'model': 'other', 'status': 'completed', 'text': '{}'}
    backend = Backend('원본을 읽으시오.')
    with pytest.raises(ValueError):
        TextImageOCRPipeline(backend, layout_detector=Layout(), visual_router=VisualRegionRouter(lambda: client)).recognize(photo())
    assert backend.images == []


def test_routing_is_reused_for_ocr_retry_but_not_for_different_pixels():
    client = Client([group('figure', [580, 100, 960, 480])])
    router = VisualRegionRouter(lambda: client)
    for _ in range(2):
        TextImageOCRPipeline(Backend('부피를 구하시오.'), layout_detector=Layout(), visual_router=router).recognize(photo())
    assert len(client.bundles) == 1
    with Image.open(BytesIO(photo())) as image:
        image.putpixel((0, 0), (1, 2, 3))
        router.plan(image, Layout().detect(image))
    assert len(client.bundles) == 2


def test_rounding_never_erases_adjacent_protected_text_in_small_photos():
    entry = group('example', [0, 0, 1000, 1000], mixed=True,
                  masks=[[500, 0, 1000, 1000]], protected=[[0, 0, 500, 1000]])
    with Image.new('RGB', (119, 81), 'red') as source:
        router = VisualRegionRouter(lambda: Client([entry]))
        plan = router.plan(source, {'status': 'detected', 'layout': {'regions': [
            {'kind': 'figure', 'bbox': [0, 0, 119, 81]}]}})
        from app.ocr.visual_routing import mask_qwen_image
        with mask_qwen_image(source, plan) as masked:
            assert masked.getpixel((59, 20)) == (255, 0, 0)
            assert masked.getpixel((60, 20)) == (255, 255, 255)


def test_crop_plan_is_bound_to_selected_upright_image_and_rejects_stale_metadata():
    client = Client([group('figure', [580, 100, 960, 480])])
    result = TextImageOCRPipeline(Backend('부피를 구하시오.'), layout_detector=Layout(),
                                 visual_router=VisualRegionRouter(lambda: client)).recognize(photo())
    changed = deepcopy(result)
    changed['visual_routing']['source_sha256'] = '0'*64
    with pytest.raises(ValueError, match='일치'):
        build_problem_package(photo(), changed, package_id='wrong')
    for prompt in (TEXT_IMAGE_PROMPT, TEXT_IMAGE_DIAGRAM_RETRY_PROMPT):
        assert '[그림]을 남기' not in prompt and '① [그림]' not in prompt


def test_selected_and_rotated_problem_uses_the_same_coordinates_for_mask_and_original_crop():
    from app.ocr.selection import crop_photo_region
    content = photo()
    selection = {'coordinate_space': 'exif_transposed', 'image_size': [1000, 1000],
                 'bbox': [100, 50, 900, 950]}
    client = Client([group('figure', [500, 100, 900, 700])])
    backend = Backend('원기둥의 부피를 구하시오.')
    result = TextImageOCRPipeline(backend, layout_detector=Layout(), rotation=90,
                                 visual_router=VisualRegionRouter(lambda: client)).recognize(crop_photo_region(content, selection))
    result['selected_region'] = selection
    package = build_problem_package(content, result, package_id='selected-rotated')
    images = solver_images(content, package)
    assert package['coordinate_space']['image_size'] == [900, 800]
    assert package['visual_routing']['groups'][0]['bbox'] == [450, 80, 810, 560]
    with Image.open(BytesIO(crop_photo_region(content, selection))) as selected:
        with selected.rotate(90, expand=True) as upright:
            with Image.open(BytesIO(images[1]['data'])) as actual:
                assert ImageChops.difference(actual, upright.crop((450, 80, 810, 560))).getbbox() is None


def test_legacy_visual_hints_are_not_suppressed_when_the_detector_misses_a_diagram():
    from app.ocr.text_structure import needs_visual_reading
    backend = Backend('오른쪽 그림을 보고 각의 크기를 구하시오.')
    def forbidden():
        pytest.fail('There were no layout candidates for a preflight request')
    result = TextImageOCRPipeline(backend, layout_detector=Layout('text'),
                                 visual_router=VisualRegionRouter(forbidden)).recognize(photo())
    package = build_problem_package(photo(), result, package_id='missed')
    assert needs_visual_reading(result, package)


def test_empty_observation_cannot_remove_routed_figures_from_the_tutor():
    result = TextImageOCRPipeline(Backend('부피를 구하시오.'), layout_detector=Layout(),
        visual_router=VisualRegionRouter(lambda: Client([group('figure', [580, 100, 960, 480])]))).recognize(photo())
    class EmptyObserver:
        def analyze(self, bundle):
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'content_type': 'text_only', 'body_facts': [], 'visual_facts': [],
                'question_target': None, 'unreadable': []})}
    enriched = read_problem_visuals(photo(), result, package_id='conflict', client_factory=EmptyObserver)
    package = build_problem_package(photo(), enriched, package_id='conflict')
    assert package['vision_input_required'] is True
    assert any(i['code'] == 'routing_observation_conflict' for i in package['validation']['issues'])
    problem = attach_visual_package({'source_text': result['text']}, {'input_kind': 'photo', 'problem_package': package})
    assert len(solver_images(photo(), problem['visual_problem_package'])) == 2
