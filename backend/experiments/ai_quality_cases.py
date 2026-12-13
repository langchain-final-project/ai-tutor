"""Fixed, synthetic topic questions and visual tasks. Never pass the rubric to a tutor."""
from dataclasses import dataclass
from io import BytesIO

from .tutor_curriculum import examples


@dataclass(frozen=True)
class Topic:
    question: str
    anchors: tuple[str, ...]
    answer: str
    partial: str = ''


# Independent answer keys for examples(3). Use unambiguous intermediate work
# for the three examples whose reference solution occupies only a single line.
TOPICS = {
    'm1-s1-numbers': Topic('괄호와 곱셈이 함께 있을 때 계산 순서란 무엇인가요?', ('괄호', '곱셈', '순서'), '-1'),
    'm1-s1-expressions': Topic('분배법칙의 뜻을 쉽게 설명해 주세요.', ('분배', '각 항', '괄호'), 'x=5'),
    'm1-s1-coordinates': Topic('수직선에서 변화량의 뜻이 뭔가요?', ('이동', '변화', '거리', '간격'), '17'),
    'm1-s2-geometry': Topic('두 삼각형에서 대응하는 변이란 무엇인가요?', ('대응', '위치', '겹'), 'SAS'),
    'm1-s2-plane': Topic('다각형에서 대각선이란 무엇인가요?', ('꼭짓점', '잇', '연결'), '1080', '8-2=6'),
    'm1-s2-solid': Topic('원기둥의 밑넓이가 무슨 뜻인가요?', ('밑면', '원', '넓이'), '175π', '밑넓이=25π'),
    'm1-s2-statistics': Topic('도수분포표에서 도수란 무엇인가요?', ('계급', '개수', '학생 수', '빈도'), '25명'),
    'm2-s1-numbers': Topic('기약분수의 뜻을 알려줄 수 있나요?', ('약분', '공약수', '서로소'), '유한소수'),
    'm2-s1-equations': Topic('음수로 나누면 부등호의 방향이 왜 바뀌나요?', ('방향', '반대', '순서', '뒤집'), 'x≥-5'),
    'm2-s1-functions': Topic('일차함수의 기울기란 무엇인가요?', ('변화', '증가', '기울', '비율'), 'y=2x+5'),
    'm2-s2-shapes': Topic('삼각형의 외심이란 무엇인가요?', ('외접', '꼭짓점', '수직이등분'), '5cm'),
    'm2-s2-similarity': Topic('직각삼각형에서 빗변을 어떻게 찾나요?', ('직각', '마주', '가장 긴', '맞은편'), '20'),
    'm2-s2-probability': Topic('두 사건이 독립이라는 말의 뜻은 무엇인가요?', ('영향', '독립', '확률'), '1/3'),
    'm3-s1-real': Topic('제곱근이 무슨 뜻인가요?', ('제곱', '두 번', '곱'), '±5√2'),
    'm3-s1-equations': Topic('인수분해란 무엇인가요?', ('곱', '인수', '다항식'), 'x=1또는x=5'),
    'm3-s1-functions': Topic('함숫값의 증가량이 무슨 뜻인가요?', ('차이', '변화', '빼', '증가량'), '60'),
    'm3-s2-trigonometry': Topic('삼각비에서 대변은 어느 변인가요?', ('마주', '맞은편', '반대'), '5/13'),
    'm3-s2-circles': Topic('원의 접선이란 무엇인가요?', ('한 점', '접점', '수직'), '105°'),
    'm3-s2-statistics': Topic('산술평균의 뜻을 알려줄 수 있나요?', ('합', '나누', '더하', '더한'), '5', '변량의 합=15'),
}


@dataclass(frozen=True)
class Visual:
    kind: str
    question: str
    answer: str
    cells: tuple[tuple[str, str], ...] = ()


def table(question, answer, *rows):
    return Visual('표', '다음 표에서 ' + question, answer, rows)


# The question requires data present only in the PNG. No real student inputs,
# API tokens, answer keys or private photos are embedded in a visual task.
VISUAL = {
    'm1-s1-numbers': table('a-b의 값을 구하여라.', '-12', ('a', '-5'), ('b', '7')),
    'm1-s1-expressions': table('a와 b의 값을 읽고 ax=b의 해를 구하여라.', '6', ('a', '4'), ('b', '24')),
    'm1-s1-coordinates': Visual('그래프', '다음 그래프에서 점 P의 x좌표를 구하여라.', '3'),
    'm1-s2-geometry': Visual('그림', '다음 그림에서 직각을 이루는 두 변의 길이의 합을 구하여라.', '7'),
    'm1-s2-plane': Visual('그림', '다음 그림의 삼각형의 넓이를 구하여라.', '6'),
    'm1-s2-solid': table('가로 a, 세로 b, 높이 c인 직육면체의 부피를 구하여라.', '60',
                         ('a', '3'), ('b', '4'), ('c', '5')),
    'm1-s2-statistics': table('각 계급의 도수를 읽고 전체 도수를 구하여라.', '19',
                              ('0 <= x < 5', '4'), ('5 <= x < 10', '8'), ('10 <= x < 15', '7')),
    'm2-s1-numbers': table('a/b의 값을 소수로 나타내어라.', '0.375', ('a', '3'), ('b', '8')),
    'm2-s1-equations': table('ax+b=0의 해를 구하여라.', '-4', ('a', '3'), ('b', '12')),
    'm2-s1-functions': Visual('그래프', '다음 그래프에서 원점과 점 P를 지나는 직선의 기울기를 구하여라.', '4/3'),
    'm2-s2-shapes': Visual('그림', '다음 그림에서 직각삼각형의 외접원의 지름을 구하여라.', '5'),
    'm2-s2-similarity': Visual('그림', '다음 그림에서 피타고라스 정리로 빗변의 길이를 구하여라.', '5'),
    'm2-s2-probability': table('빨간 공과 파란 공의 수를 읽고 임의로 한 개를 뽑을 때 빨간 공일 확률을 구하여라.',
                               '3/5', ('red', '6'), ('blue', '4')),
    'm3-s1-real': table('a+b의 양의 제곱근을 구하여라.', '7', ('a', '13'), ('b', '36')),
    'm3-s1-equations': table('두 근이 a와 b인 이차방정식의 두 근의 곱을 구하여라.', '-21',
                             ('a', '-3'), ('b', '7')),
    'm3-s1-functions': Visual('그래프', '다음 그래프의 점 P를 지나는 이차함수 y=ax²에서 a의 값을 구하여라.', '4/9'),
    'm3-s2-trigonometry': Visual('그림', '다음 그림에서 sin A의 값을 구하여라.', '3/5'),
    'm3-s2-circles': table('원주각이 보는 호의 중심각이 a도일 때 원주각의 크기를 구하여라.', '55', ('a', '110')),
    'm3-s2-statistics': table('주어진 세 자료의 중앙값을 구하여라.', '11', ('a', '18'), ('b', '5'), ('c', '11')),
}


def curriculum_examples():
    """Catch added or duplicate units before any provider is contacted."""
    from app.tutor.level_test import MAJOR_UNITS

    values = list(examples(3))
    if (len(values) != len(TOPICS) or
            not {ex.unit for ex in values} == TOPICS.keys() == VISUAL.keys() == {u.id for u in MAJOR_UNITS}):
        raise ValueError('평가 문항과 대단원 목록이 일치하지 않습니다.')
    return values


def _draw_task(task):
    from PIL import Image, ImageDraw

    # Integer scaling keeps the fixtures independent of installed native fonts.
    image = Image.new('RGB', (220, 180), 'white')
    pen = ImageDraw.Draw(image)
    if task.kind == '표':
        for i, (label, value) in enumerate(task.cells):
            y = 20 + i*44
            pen.rectangle((15, y, 205, y+44), outline='black')
            pen.line((140, y, 140, y+44), fill='black')
            pen.text((30, y+14), label, fill='black')
            pen.text((160, y+14), value, fill='black')
    elif task.kind == '그림':
        pen.line([(30, 150), (190, 150), (190, 30), (30, 150)], fill='black', width=2)
        pen.line([(176, 150), (176, 136), (190, 136)], fill='black')
        for position, label in [((15, 150), 'A'), ((195, 150), 'B'), ((191, 15), 'C'),
                                ((108, 155), '4'), ((195, 85), '3')]:
            pen.text(position, label, fill='black')
    else:
        for i in range(6):
            x, y = 30+28*i, 155-28*i
            pen.line([(x, 15), (x, 155)], fill='lightgray')
            pen.line([(30, y), (170, y)], fill='lightgray')
            pen.text((x-3, 158), str(i), fill='black')
            if i:
                pen.text((15, y-6), str(i), fill='black')
        pen.line([(30, 5), (30, 155), (186, 155)], fill='black', width=2)
        pen.ellipse((110, 39, 118, 47), fill='black')
        for position, label in [((120, 26), 'P'), ((190, 149), 'x'), ((15, 0), 'y')]:
            pen.text(position, label, fill='black')
    buf = BytesIO()
    image.resize((880, 720), Image.Resampling.NEAREST).save(buf, format='PNG')
    return buf.getvalue()


def visual_problem(task, *, with_image):
    """Use the tutor's normal validated image packaging without contacting OCR."""
    item = dict(target_text=task.question, source_text=task.question, input_kind='photo',
                target_confirmed=True, subject='mathematics', input_version_number=1,
                visual_context={'kind': task.kind, 'confirmed_conditions': ''})
    if with_image:
        from app.ocr.problem_package import build_problem_package, solver_images
        from app.tutor.visual_input import attach_visual_package

        image = _draw_task(task)
        region = {'표': 'table', '그림': 'figure', '그래프': 'graph'}[task.kind]
        ocr = {'status': 'needs_review', 'text': task.question, 'rotation_ccw': 0, 'issues': [],
               'layout_detection': {'status': 'detected', 'layout': {'image_size': [880, 720], 'regions': [
                   {'id': 'data', 'kind': region, 'bbox': [0, 0, 880, 720], 'reading_order': 0}]}}}
        package = build_problem_package(image, ocr, package_id='quality')
        package['input_version_number'] = 1
        attach_visual_package(item, {'input_kind': 'photo', 'problem_package': package})
        item['_visual_images'] = solver_images(image, package)
    return item
