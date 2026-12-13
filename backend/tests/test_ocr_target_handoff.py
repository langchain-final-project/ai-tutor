"""OCR review chooses the question without dropping its shared material."""

from fastapi.testclient import TestClient
import pytest

from app.tutor.problem_target import analyze_target
from app.db.solution_records import solution_connection
from app.db.tutor_sessions import saved_problem
from test_tutor_api import login, tutor


SHARED = """[6~7] 다음은 어느 중학교 학생의 몸무게를 조사하여 나타낸 도수분포표이다. 물음에 답하시오.
<table><tr><th>몸무게(kg)</th><th>도수(명)</th></tr>
<tr><td>30 이상 40 미만</td><td>14</td></tr><tr><td>40~50</td><td>25</td></tr>
<tr><td>50~60</td><td>A</td></tr><tr><td>60~70</td><td>4</td></tr>
<tr><td>70~80</td><td>1</td></tr><tr><td>합계</td><td>50</td></tr></table>"""
QUESTION_6 = "몸무게가 50 kg 이상 70 kg 미만인 학생은 전체의 몇 %인가?\n① 10% ② 15% ③ 20% ④ 25% ⑤ 30%"
QUESTION_7 = "몸무게가 무거운 쪽에서 10번째인 학생이 속하는 계급의 계급값은?\n① 35 kg ② 45 kg ③ 55 kg ④ 65 kg ⑤ 75 kg"
SOURCE = f"{SHARED}\n6\n{QUESTION_6}\n7\n{QUESTION_7}"


@pytest.mark.parametrize('body', ['2x + 3 = 11', '\\[\n2x + 3 = 11\n\\]', '7y - 5 = 9'])
def test_ocr_solve_instruction_uses_the_same_equation_verifier(body):
    normal = analyze_target(f'다음 일차방정식을 푸시오.\n{body}')
    assert normal['status'] == 'single_equation'
    assert analyze_target(f'다음 일차방정식을 품시오.\n{body}') == normal


@pytest.mark.parametrize('body', [
    '2x+3=11, x=5', 'x>0일 때 2x+3=11', '2x+3=11 ① 4 ② 5', '2x+3', '2x+3=',
])
def test_ocr_solve_instruction_never_discards_conditions_or_choices(body):
    assert analyze_target(f'다음 일차방정식을 품시오.\n{body}')['status'] != 'single_equation'


def test_numbered_questions_keep_common_table_but_not_the_other_question():
    result = analyze_target(SOURCE)
    assert result['status'] == 'selection_required'
    assert [choice['id'] for choice in result['choices']] == ['subquestion-6', 'subquestion-7']
    first, second = result['choices']
    assert SHARED in first['target_text'] and SHARED in second['target_text']
    assert QUESTION_7 in second['target_text'] and QUESTION_6 not in second['target_text']
    assert QUESTION_6 in first['target_text'] and QUESTION_7 not in first['target_text']
    assert analyze_target(second['target_text'])['status'] != 'selection_required'


def test_one_question_with_multiple_answer_choices_does_not_need_target_selection():
    assert analyze_target(f'{SHARED}\n7\n{QUESTION_7}')['status'] != 'selection_required'
    assert analyze_target('다음 중 옳은 것은?\n① 교환법칙 ② 결합법칙 ③ 분배법칙')['choices'] == []
    assert analyze_target('다음 중 옳은 설명을 고르시오.\n1) 옳은 식은 이것이다.\n2) 옳은 식은 저것이다.')['choices'] == []
    grouped = analyze_target('다음 방정식을 풀어라. (1) 2x=4 (2) 3x=9')
    assert grouped['choices'] == [] and len(grouped['question_items']) == 2


@pytest.mark.parametrize('ending', ['찾으시오.', '찾아라.', '찾아보세요.'])
def test_scatterplot_find_questions_stay_in_one_exercise(ending):
    shared = '01 다음 보기의 산점도를 보고 물음에 답하시오.\n[그림]'
    questions = [f'{kind} 산점도를 모두 {ending}' for kind in (
        '양의 상관관계가 있는', '음의 상관관계가 있는', '상관관계가 없는')]
    source = shared + '\n\n' + '\n\n'.join(f'({i}) {body}' for i, body in enumerate(questions, 1))
    result = analyze_target(source)
    assert result['status'] == 'open_problem'
    assert result['choices'] == []
    assert [item['question_text'] for item in result['question_items']] == questions


def test_find_word_in_multiple_choice_options_is_not_a_subquestion():
    result = analyze_target('다음 중 옳은 설명을 고르시오.\n'
                            '1) 두 변량에서 상관관계를 찾을 수 있다.\n'
                            '2) 산점도에서 규칙을 찾아볼 수 없다.')
    assert result['status'] != 'selection_required'


def test_numeric_answer_options_are_retained_inside_the_selected_question():
    text = f'{SHARED}\n6\n몇 %인가?\n1) 십 퍼센트\n2) 이십 퍼센트\n7\n계급값은?\n1) 삼십오\n2) 오십오'
    selected = analyze_target(text)['choices'][1]
    assert selected['id'] == 'subquestion-7'
    assert '1) 삼십오\n2) 오십오' in selected['target_text']
    assert '십 퍼센트' not in selected['target_text']


def test_draft_preview_is_read_only_and_start_binds_to_latest_confirmed_question(tutor):
    database, app, client, _, owner = tutor
    submission = client.post('/submissions/text', json={'content_text': SOURCE}).json()
    sid = submission['id']
    preview_url = f'/submissions/{sid}/tutor-targets'
    body = {'content_text': SOURCE, 'expected_input_version_number': 1}
    preview = client.post(preview_url, json=body)
    assert preview.status_code == 200, preview.text
    choice = preview.json()['choices'][1]
    current = client.get(f'/submissions/{sid}').json()
    assert current['latest_input']['version_number'] == 1
    assert current['latest_input']['confirmed_at'] is None
    assert client.post(f'/submissions/{sid}/tutor-sessions', json={
        'expected_input_version_number': 1, 'target_text': choice['target_text'],
        'target_choice_id': choice['id'],
    }).status_code == 409
    assert client.post(preview_url, json={**body, 'expected_input_version_number': 2}).status_code == 409
    with TestClient(app) as other:
        assert other.post(preview_url, json=body).status_code == 401
        login(other, 'target-preview-other@example.com')
        assert other.post(preview_url, json=body).status_code == 404
    confirmed = client.post(f'/submissions/{sid}/confirm', json={
        'content_text': SOURCE, 'expected_version_number': 1,
    })
    assert confirmed.status_code == 200, confirmed.text
    request = {'expected_input_version_number': 1, 'target_text': choice['target_text'], 'target_choice_id': choice['id']}
    started = client.post(f'/submissions/{sid}/tutor-sessions', json=request)
    assert started.status_code == 201, started.text
    session = started.json()
    with solution_connection(database) as connection:
        assert saved_problem(connection, owner_id=owner, session_id=session['id'])['target_choice_id'] == 'subquestion-7'
    assert session['source_text'] == SOURCE
    assert SHARED in session['target_text'] and QUESTION_6 not in session['target_text']
    assert client.post(f'/submissions/{sid}/tutor-sessions', json=request).json()['id'] == session['id']
    assert client.post(f'/submissions/{sid}/tutor-sessions', json={**request, 'target_text': QUESTION_6}).status_code == 422


def test_photo_question_selection_preserves_table_image_package(tutor, monkeypatch):
    from test_visual_tutor import photo, ocr_result

    database, app, client, _, owner = tutor
    result = {**ocr_result(), 'text': SOURCE}
    result['layout_detection']['layout']['regions'] = [
        {'id': 'shared-table', 'kind': 'table', 'bbox': [0, 0, 200, 160], 'reading_order': 0},
    ]
    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': result}

    monkeypatch.setattr('app.ocr_jobs.read_problem_visuals', lambda image, value, **kwargs: value)
    uploaded = client.post('/submissions/photo', files={'files': ('shared-table.png', photo(), 'image/png')})
    assert uploaded.status_code == 201, uploaded.text
    sid = uploaded.json()['id']
    app.state.ocr_jobs.pipeline_factory = Pipeline
    assert client.post(f'/submissions/{sid}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f'/submissions/{sid}/confirm', json={'content_text': SOURCE, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    choice = client.get(f'/submissions/{sid}/tutor-targets').json()['choices'][1]
    started = client.post(f'/submissions/{sid}/tutor-sessions', json={
        'expected_input_version_number': 1, 'target_text': choice['target_text'], 'target_choice_id': choice['id'],
    })
    assert started.status_code == 201, started.text
    assert len(started.json()['problem_visuals']) == 1
    assert started.json()['problem_visuals'][0]['kind'] == 'source'
    with solution_connection(database) as connection:
        bound = saved_problem(connection, owner_id=owner, session_id=started.json()['id'])
        assert bound['target_choice_id'] == 'subquestion-7'
        assert bound['source_text'] == SOURCE
        assert bound['visual_problem_package']['visuals'][0]['kind'] == 'table'
