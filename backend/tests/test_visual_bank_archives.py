"""AI-only photo practice uses the configured question archive without awarding mastery."""

import sqlite3
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from app.tutor.session_service import run_turn
from app.tutor.unit_type_matcher import get_unit_matcher
from test_learning_paths import turn
from test_tutor_api import tutor
from test_visual_classification import ClassifyingSolver, observation
from test_visual_tutor import ocr_result, photo


TOPIC = '9205006'
NAME = '직각삼각형의 닮음을 이용한 삼각비의 값(2)-직각인 꼭짓점에서 수선을 내린 경우'
SOURCE = ('오른쪽 그림과 같이 ∠BAC=90°인 직각삼각형 ABC에서 AD⊥BC, '
          '∠BAD=x°, ∠CAD=y°일 때 sin x°-sin y°의 값은?')
SEEN, MISSING, FRESH = [f'M3_2_05_00006_0000{i}.png' for i in range(1, 4)]
OTHER_TOPIC = 'M3_2_05_00007_00004.png'


@pytest.fixture(autouse=True)
def trig_bank(tmp_path, monkeypatch):
    # Configure the local bank before the student API fixture constructs its routes.
    bank = tmp_path / 'bank.sqlite3'
    with sqlite3.connect(bank) as db:
        db.execute('CREATE TABLE topics(source_topic_code TEXT, source_topic_name TEXT)')
        other = ('9205007', '직선의 방정식과 삼각비')
        db.executemany('INSERT INTO topics VALUES (?,?)', [(TOPIC, NAME), other])
        db.execute('''CREATE TABLE questions(id TEXT, grade INTEGER, semester INTEGER, unit_code TEXT,
            source_topic_code TEXT, source_topic_name TEXT, question_text TEXT, question_filename TEXT,
            figure_text TEXT)''')
        for ident, text in [(SEEN, SOURCE), (MISSING, '그림에서 sin x의 값은?'),
                            (FRESH, '직각삼각형의 빗변에 내린 수선과 그림을 이용해 cos y를 구하시오.'),
                            (OTHER_TOPIC, '그림에서 직선의 기울기를 구하시오.')]:
            topic = other if ident == OTHER_TOPIC else (TOPIC, NAME)
            db.execute("INSERT INTO questions VALUES (?,3,2,'05',?,?,?,?,NULL)", (ident, *topic, text, ident))
    monkeypatch.setenv('DIDGO_TYPE_BANK_DATABASE', str(bank))
    monkeypatch.setenv('DIDGO_DATASET_ROOT', str(tmp_path))
    monkeypatch.setattr('app.student_photo_r2.R2PhotoStore.from_env', staticmethod(lambda: None))


class TrigSolver(ClassifyingSolver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        result = generated['result']
        solution = result['solution']
        solution.update(problem_summary=NAME, final_answer='-1/5',
                        solution_summary='sin x - sin y = 3/5 - 4/5 = -1/5')
        solution['conditions'][0].update(statement='AB = 6, AC = 8', evidence='두 변의 길이 표시')
        solution['conditions'][1].update(statement='AD⊥BC', evidence='문제에 주어진 수선')
        solution['derived_conditions'][0].update(statement='BC = 10')
        result['review']['completion'] = 'complete'
        result['review']['steps'][-1]['role'] = 'final_answer'
        return generated


def test_ai_review_offers_only_unseen_same_type_with_an_original_image(tutor, tmp_path, monkeypatch):
    _, app, client, runner, _ = tutor
    monkeypatch.setattr('app.submission_api.get_unit_matcher', get_unit_matcher)
    monkeypatch.setattr('app.ocr_jobs.read_problem_visuals', lambda _, result, **kwargs: result)
    solver = TrigSolver(observation(grade=3, semester=2, unit_code='05', concept_name=NAME,
                                   task='두 삼각비의 차 구하기', candidate_topic_code=TOPIC))
    monkeypatch.setattr(type(runner), '__call__', lambda self, *args: run_turn(*args, visual_client=solver))

    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': {**ocr_result(), 'text': SOURCE}}

    app.state.ocr_jobs.pipeline_factory = Pipeline
    upload = client.post('/submissions/photo', files={'files': ('triangle.png', photo(), 'image/png')})
    assert upload.status_code == 201, upload.text
    submission = f"/submissions/{upload.json()['id']}"
    assert client.post(submission + '/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(submission + '/confirm', json={'content_text': SOURCE, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(submission + '/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'], 'target_text': SOURCE})
    assert started.status_code == 201, started.text
    sid = started.json()['id']
    endpoint = f'/tutor-sessions/{sid}'
    checked, _ = turn(client, sid, lines=['BC = 10', 'sin x = 3/5', 'sin y = 4/5', 'sin x - sin y = -1/5'])
    assert checked['type_match']['crosscheck']['status'] == 'agreed'
    assert checked['events'][-1]['response']['action'] == 'tutor_complete'
    assert checked['alternative_practice']
    assert not checked['state']['solved'] and not checked['state']['independent_verified']

    def availability():
        response = client.get(endpoint + '/learning-availability')
        assert response.status_code == 200, response.text
        return response.json()

    assert 'bank_recommendations' not in availability()

    root = tmp_path / '3.개방데이터/1.데이터/Training/01.원천데이터'
    root.mkdir(parents=True)
    fresh_image = BytesIO()
    Image.new('RGB', (240, 200), 'green').save(fresh_image, 'PNG')
    with ZipFile(root / 'TS_1.문제_중학교_3학년.zip', 'w') as archive:
        archive.writestr('questions/' + SEEN, photo())
        archive.writestr('questions/' + FRESH, fresh_image.getvalue())
        archive.writestr('questions/' + OTHER_TOPIC, photo())
    result = availability()
    assert result['available'] is False
    offer = result['bank_recommendations']
    assert offer['type_code'] == TOPIC and not offer['mastery_claim']
    assert [item['question_id'] for item in offer['items']] == [FRESH]
    opened = client.post(endpoint + f'/bank-recommendations/{FRESH}/open', json={'start_tutor': True})
    assert opened.status_code == 200, opened.text
    next_id = opened.json()['session_id']
    assert client.get(f'/tutor-sessions/{next_id}/visuals/source').content == fresh_image.getvalue()
    assert 'bank_recommendations' not in availability()
    assert len(solver.contexts) == 1
