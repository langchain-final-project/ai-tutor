"""Text boxes, transition labels, construction blanks and inline figures coexist."""

from contextlib import contextmanager
from io import BytesIO
import json

from PIL import Image, ImageDraw
import pytest

from app.ocr.problem_package import build_problem_package, problem_input, solver_images
from app.ocr.retry import assess_result
from app.ocr.text_structure import read_text_structure
from app.ocr.trained import TextImageOCRPipeline
from app.ocr.visual_pipeline import read_problem_visuals
from app.ocr.terra import MODEL
from app.tutor.visual_input import attach_visual_package


class Backend:
    def __init__(self, text):
        self.text, self.images = text, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        self.images.append(image)
        yield {'type': 'complete', 'text': '[본문과 선택지]\n'+self.text, 'finish_reason': 'stop'}


class Layout:
    def detect(self, image):
        return {'status': 'detected', 'layout': {'image_size': list(image.size), 'regions': [
            # Deliberately wrong/overlapping detector boxes must not mask any text.
            {'id': 'outer', 'kind': 'figure', 'bbox': [0, 0, 580, 650], 'reading_order': 0},
            {'id': 'inner', 'kind': 'figure', 'bbox': [10, 100, 570, 640], 'reading_order': 1},
        ]}}


def photo():
    output = BytesIO()
    with Image.new('RGB', (600, 800), 'white') as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 10, 100, 50), fill='red')  # heading inside false figure
        draw.rectangle((10, 730, 550, 770), fill='blue')  # choices outside figure
        image.save(output, 'PNG')
    return output.getvalue()


CASES = [
    ('calculation_laws', '다음 계산 과정 중 (가), (나)에 이용된 계산 법칙을 고르시오.\n'
        r'\((-2.5)(1.7)(-4)=(-2.5)(-4)(1.7)=\{(-2.5)(-4)\}(1.7)\)' '\n'
        '(가): 1→2\n(나): 2→3\n① 교환, 분배 ② 교환, 결합', 'text_only'),
    ('expression_box', r'다음은 \(4(2x-5)=a\times2x+b\times(-5)=cx-20\)의 계산 과정이다. '
        r'정수 a,b,c에 대하여 \(a+b+c\)를 구하시오.', 'text_only'),
    ('segment_construction', r'선분 \(\overline{AB}\)와 길이가 같은 선분 PQ를 작도한다. [그림]' '\n'
        '㉠ 직선 위 점 P를 잡는다. ㉡ □로 AB의 길이를 잰다. ㉢ □의 길이를 반지름으로 원을 그린다.\n'
        '① 컴퍼스, AB ② 컴퍼스, PQ ③ 자, AB ④ 자, PQ ⑤ 각도기, AB', 'mixed'),
    ('angle_construction', r'다음 그림은 \(\angle XOY\)와 크기가 같은 각을 작도한 것이다. [그림]' '\n'
        r'옳지 않은 것은? ① \(OB=PC\) ② \(\angle AOB=\angle CPD\) ③ \(AB=CD\)', 'mixed'),
    ('polygon_text_box', '다음 조건을 모두 만족하는 다각형은?\n'
        '(가) 내각의 크기와 변의 길이가 모두 같다.\n(나) 한 꼭짓점에서 그을 수 있는 대각선은 7개이다.\n'
        '① 육각형 ② 칠각형 ③ 정팔각형 ④ 구각형 ⑤ 정십각형', 'text_only'),
    ('solids_choices', '다음 보기에서 다면체를 모두 고른 것은?\n<보기> [그림]\n'
        '① ㄱ,ㄷ ② ㄱ,ㄹ ③ ㄴ,ㄹ ④ ㄷ,ㅁ ⑤ ㄹ,ㅁ', 'mixed'),
    ('inline_cube_and_views', '오른쪽 그림과 같은 25개의 정육면체 모양 틀에 색깔 정육면체 [그림]가 끼워져 있다. '
        'A방향에서 본 모양은 [그림]이고 B방향에서 본 모양은 [그림]일 때 경우의 수를 구하여라.', 'mixed'),
]


@pytest.mark.parametrize('name,text,content_type', CASES, ids=[c[0] for c in CASES])
def test_seven_problem_shapes_preserve_all_pixels_and_use_one_overview_review(name, text, content_type):
    content = photo()
    backend = Backend(text)
    result = TextImageOCRPipeline(backend, layout_detector=Layout()).recognize(content)
    assert result['status'] == 'needs_review'
    assert result['text'] == text
    with Image.open(BytesIO(backend.images[0])) as image:
        assert image.getpixel((20, 20)) == (255, 0, 0)
        assert image.getpixel((20, 750)) == (0, 0, 255)
    bundles = []

    class Observer:
        def analyze(self, bundle):
            bundles.append(bundle)
            facts = [] if content_type == 'text_only' else [{
                'asset_id': 'figure-1', 'kind': 'inline_figure', 'target': '인쇄된 그림',
                'value': None, 'unit': None, 'status': 'candidate', 'evidence': '원본의 도형과 표식'}]
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'content_type': content_type, 'body_facts': [], 'question_target': None,
                'visual_facts': facts, 'unreadable': []})}

    result = read_problem_visuals(content, result, package_id=name, client_factory=Observer)
    assert len(bundles) == 1 and len(bundles[0].images) == 1
    assert bundles[0].manifest['source_image_size'] == [600, 800]
    with Image.open(BytesIO(bundles[0].images[0])) as image:
        assert image.getpixel((20, 750)) == (0, 0, 255)
    package = build_problem_package(content, result, package_id=name)
    problem = {'target_text': text, 'source_text': text, 'input_kind': 'photo'}
    attach_visual_package(problem, {'input_kind': 'photo', 'problem_package': package})
    assert ('visual_problem_package' in problem) == (content_type != 'text_only')
    assert package['visual_content_assessment']['content_accuracy_verified'] is False
    if name == 'segment_construction':
        assert len(package['text_structure']['intentional_blanks']) == 2
        assert not assess_result(result)['unreadable_count']
    if name == 'calculation_laws':
        assert [(r['label'], r['from_step'], r['to_step']) for r in package['text_structure']['step_references']] == [
            ('가', 1, 2), ('나', 2, 3)]
    assert problem_input(package)['visuals'][0]['id'] == 'source'


def test_unresolved_transition_labels_are_flagged_not_guessed():
    structure = read_text_structure('다음 계산 과정 중 (가), (나)의 법칙은? a×b×c=b×a×c')
    assert structure['step_references'] == []
    assert structure['warnings'][0]['code'] == 'step_reference_unresolved'
    assert read_text_structure('(가): 2→1')['step_references'] == []


def test_a_quadrilateral_symbol_is_not_an_answer_blank():
    assert read_text_structure(r'□ABCD가 정사각형이다. \square ABCD의 넓이')['intentional_blanks'] == []
    assert len(read_text_structure('□ 안에 들어갈 도구와 선분 AB를 고르시오.')['intentional_blanks']) == 1


@pytest.mark.parametrize('text', ['문제: ① ② ③ ④ ⑤', '본문: ① 1 ② 2', '10\n① 1 ② 2', '문제: 10\n① 1 ② 2'])
def test_generic_heading_and_choices_do_not_pass_as_a_complete_stem(text):
    assert TextImageOCRPipeline(Backend(text)).recognize(photo())['status'] == 'failed'


def test_inline_visual_hint_survives_an_empty_detector_and_plain_text_needs_no_provider():
    def forbidden():
        pytest.fail('A text-only problem without diagram hints must not invoke Terra')
    content = photo()
    plain = TextImageOCRPipeline(Backend('다음 식의 값을 구하시오. x+2=3')).recognize(content)
    assert read_problem_visuals(content, plain, package_id='plain', client_factory=forbidden)['visual_readings'] == []
    inline = TextImageOCRPipeline(Backend('본문 안의 정육면체 [그림]를 보고 구하시오.')).recognize(content)
    bundles = []
    class Observer:
        def analyze(self, bundle):
            bundles.append(bundle)
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'content_type': 'mixed', 'body_facts': [], 'question_target': None,
                'visual_facts': [], 'unreadable': []})}
    enriched = read_problem_visuals(content, inline, package_id='inline', client_factory=Observer)
    assert len(bundles) == 1
    package = build_problem_package(content, enriched, package_id='inline')
    assert package['vision_input_required']
    assert solver_images(content, package)[0]['id'] == 'source'
    problem = {'target_text': inline['text'], 'source_text': inline['text'], 'input_kind': 'photo'}
    attach_visual_package(problem, {'input_kind': 'photo', 'problem_package': package})
    assert 'visual_problem_package' in problem


@pytest.mark.parametrize('damage', ['unknown', 'contradictory_facts', 'unreadable', 'qwen_uncertain'])
def test_incomplete_or_conflicting_classification_never_disables_visual_input(damage):
    result = TextImageOCRPipeline(Backend('식을 계산하여라. 2+3'), layout_detector=Layout()).recognize(photo())
    reading = {'content_type': 'text_only', 'body_facts': [], 'question_target': None,
               'visual_facts': [], 'unreadable': []}
    if damage == 'unknown':
        del reading['content_type']
    elif damage == 'contradictory_facts':
        reading['visual_facts'] = [{'asset_id': 'figure-1', 'kind': 'segment_length', 'target': 'AB',
                                  'value': '6', 'unit': None, 'status': 'candidate', 'evidence': 'printed 6'}]
    elif damage == 'unreadable':
        reading['unreadable'] = ['small symbol']
    else:
        result['transcription_review_warnings'].append({'code': 'trained_unreadable', 'message': 'uncertain text'})
    class Observer:
        def analyze(self, bundle):
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps(reading)}
    enriched = read_problem_visuals(photo(), result, package_id='uncertain', client_factory=Observer)
    package = build_problem_package(photo(), enriched, package_id='uncertain')
    assert package['vision_input_required'] is True
