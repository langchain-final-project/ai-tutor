"""A spoken question with an empty notebook must not become a graded submission."""

import json

from fastapi.testclient import TestClient

from app.ocr.terra import MODEL, TerraVisionClient
from app.tutor.geometry_triangles import TRIANGLE_MIDSEGMENT
from app.tutor.unit_type_matcher import UnitTypeMatcher
from test_speech_input import fake_transcriber
from test_visual_help_api import _confirm, database, disable_live_terra
from test_visual_tutor import result
from test_web_problem_package import Backend, HEADERS, app_for, upload_and_read


TARGET = ('오른쪽 그림과 같은 사각형 ABCD에서 AD=BC이고, ∠DAB+∠ABC=120°이다. '
          '대각선 AC, BD의 중점을 각각 P, Q라고 하고, CD의 중점을 R이라고 할 때, ∠PQR의 크기를 구하여라.')
HINTS = ('삼각형 ACD에서 P와 R이 각각 어느 변의 중점인지 찾아볼까요?',
         '두 중점을 잇는 선분은 나머지 변과 평행해요. PR과 QR에 각각 적용해 보세요.')


class LegacyTransport:
    """Return useful scaffolds alongside unsupported grading from an older provider."""

    def __init__(self):
        self.calls = []

    def generate_response(self, payload):
        parts = payload['input'][0]['content']
        assert any(item['type'] == 'input_image' for item in parts)
        context = json.loads(parts[0]['text'])
        value = result(context, message=HINTS[len(self.calls)])
        self.calls.append(context)
        value['diagnosis'].update(error_kind='insufficient_evidence', check_judgement='incorrect',
                                  reason='근거 없는 진단', concept_id='midpoint', concept_name='중점 연결 정리')
        if context['previous_solution'] is None:
            solution = value['solution']
            solution.update(problem_summary='사각형의 중점과 각도', final_answer='60°',
                            solution_summary='중점 연결 정리로 삼각형 PQR이 정삼각형임을 보인다.')
            solution['conditions'][0].update(statement='AD=BC', evidence='문제에 표시된 같은 길이 조건')
            solution['conditions'][1].update(statement='P, Q, R은 각각 AC, BD, CD의 중점')
            solution['derived_conditions'][0].update(statement='PR=QR')
            solution['goals'][0].update(goal='중점 확인', explanation='P와 R의 위치를 확인한다.')
            solution['goals'][1].update(explanation='중점 연결 정리를 적용한다.')
        else:
            del value['solution']
            value['solution_update'] = None
            value['review'].update(judgement='incorrect', completion='incomplete', first_error_step_id='invented',
                                   steps=[dict(step_id='invented', judgement='incorrect', role='work',
                                               reason='없는 풀이 줄', image_ids=[], condition_ids=[],
                                               superseded_by_step_id=None)])
        return {'status': 'completed', 'model': MODEL, 'text': json.dumps(value)}


def test_photo_voice_question_and_followup_save_hints_without_grading(database, monkeypatch):
    monkeypatch.setenv('DIDGO_SOLVER_MODEL', MODEL)
    matcher = UnitTypeMatcher([{'id': 'midpoints', 'question_text': TARGET, 'figure_text': None,
                               'source_topic_code': TRIANGLE_MIDSEGMENT, 'source_topic_name': '중점 연결 정리'}])
    monkeypatch.setattr('app.submission_api.get_unit_matcher', lambda _path: matcher)
    monkeypatch.setattr('app.tutor_api.get_unit_matcher', lambda _path: matcher)
    app = app_for(database, monkeypatch, Backend(TARGET))
    with TestClient(app, headers=HEADERS) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved, TARGET)
        start = client.post(f'/submissions/{sid}/tutor-sessions', json={
            'expected_input_version_number': version, 'target_text': TARGET,
        })
        assert start.status_code == 201, start.text
        session = start.json()
        endpoint = f"/tutor-sessions/{session['id']}"
        transport = LegacyTransport()
        monkeypatch.setattr(TerraVisionClient, 'generate_response', transport.generate_response)
        fake_transcriber(monkeypatch, '알려줘. 너무 모르겠어. 더 알려줘.')
        voice = client.post(endpoint + '/voice-question', files={'file': ('q.webm', b'audio', 'audio/webm')})
        assert voice.status_code == 200, voice.text
        for index, question in enumerate((voice.json()['text'], '중점을 찾은 다음은 어떻게 해요?')):
            body = {'request_id': f'no-work-{index}', 'expected_revision': session['revision'],
                    'intent': 'more_help', 'steps': [], 'work_input_mode': 'handwriting', 'student_text': question}
            posted = client.post(endpoint + '/turns', json=body)
            assert posted.status_code == 200, posted.text
            session = posted.json()
            assert session['pending_request'] is None
            assert session['state']['consecutive_errors'] == session['state']['attempts'] == 0
            response = session['events'][-1]['response']
            assert (response['action'], response['message']) == ('scaffold', HINTS[index])
            assert response['visual_review']['steps'] == []
            assert response['visual_diagnosis']['error_kind'] == 'none'
            assert response['visual_diagnosis']['concept_name'] is None
            assert '근거 없는 진단' not in posted.text and '60°' not in posted.text
            assert client.post(endpoint + '/turns', json=body).status_code == 200
            assert len(transport.calls) == index + 1
            assert transport.calls[-1]['has_work'] is False
            assert transport.calls[-1]['student_text'] == question
        assert transport.calls[-1]['previous_solution'] is not None
        events = client.get(endpoint + '/learning-evidence').json()['events']
        assert len(events) == 2
        for count, event in enumerate(events, 1):
            assert event['verification'] is None and event['attempt']['submit_count'] == 0
            assert event['help']['hints_delivered'] == count and not event['help']['answer_revealed']
            observation = event['visual_observation']
            assert (observation['judgement'], observation['completion']) == ('undetermined', 'no_work')
            assert observation['check_judgement'] is None
