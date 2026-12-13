"""Relation-based classification, same-name types, and unrelated candidates."""
import pytest
import sqlite3

from fastapi.testclient import TestClient
from app.db.submissions import submission_connection
from app.db.type_matches import save_type_match
from test_unit_type_matcher import database, make_app, create_input, confirm, HEADERS

from app.tutor.bank_type_matcher import BankTypeMatcher, requested_scope
from app.tutor.proportion_type_focus import DIRECT_APPLICATION, INVERSE_APPLICATION, read_proportion_focus
from app.tutor.type_fallback import verified_text_type
from app.tutor.unit_type_matcher import classify_for_tutoring


PRICE_PROBLEM = ("다음은 300원짜리 초콜릿을 살 때 초콜릿의 개수와 지불한 금액의 관계를 나타낸 것이다. "
                 "초콜릿의 개수를 x, 지불한 금액을 y원이라 할 때 x와 y 사이의 관계식을 구하고 "
                 "초콜릿을 12개 샀을 때의 지불한 금액을 구하시오.")


def rows():
    examples = [
        (1, 1, '04', '좌표평면과 그래프', DIRECT_APPLICATION, '실생활에서의 활용',
         '한 개에 700원인 공책의 개수를 x, 지불한 금액을 y원이라 할 때 x와 y의 관계식을 구하여라.'),
        (1, 1, '04', '좌표평면과 그래프', INVERSE_APPLICATION, '실생활에서의 활용',
         '한 개에 x원인 볼펜 y개의 가격이 8000원일 때 x와 y 사이의 관계식을 구하여라.'),
        (1, 1, '03', '문자와 식', '7103066', '합이 일정한 문제',
         '초콜릿과 사탕의 개수의 합과 지불한 금액을 나타내는 식을 구하시오.'),
        (2, 2, '06', '삼각형과 사각형의 성질', '8206057', '여러 가지 사각형 사이의 관계',
         '다음 관계를 나타낸 그림에서 사각형의 개수와 관계를 구하시오.'),
        (2, 1, '05', '일차함수', '8105010', '일차함수의 식과 함숫값',
         '일차함수 y=300x+500이 나타내는 요금의 관계를 구하여라.'),
    ]
    return [dict(id=f'proportion-{i}', grade=g, semester=s, unit_code=u, unit_name=unit,
        source_topic_code=code, source_topic_name=name, question_text=text, figure_text=None)
        for i, (g, s, u, unit, code, name, text) in enumerate(examples)]


@pytest.mark.parametrize('item,price,count', [('초콜릿', 300, 12), ('공책', 850, 7), ('연필', 1200, 20)])
def test_constant_unit_price_does_not_depend_on_item_or_numeric_values(item, price, count):
    text = PRICE_PROBLEM.replace('초콜릿', item).replace('300', str(price)).replace('12', str(count))
    result = classify_for_tutoring(BankTypeMatcher(rows()), text, has_visuals=True)
    assert result['selected_type']['source_topic_code'] == DIRECT_APPLICATION
    assert result['scope']['unit_code'] == '04'
    assert [c['source_topic_code'] for c in result['candidates']] == [DIRECT_APPLICATION]


def test_variable_unit_price_and_fixed_total_select_inverse_not_same_named_direct():
    text = '한 개에 x원인 볼펜 y개의 가격이 6000원일 때 x와 y 사이의 관계식을 구하여라.'
    result = classify_for_tutoring(BankTypeMatcher(rows()), text)
    assert result['selected_type']['source_topic_code'] == INVERSE_APPLICATION
    assert [c['source_topic_code'] for c in result['candidates']] == [INVERSE_APPLICATION]


@pytest.mark.parametrize('table,expected', [
    ('| x(개) | 1 | 2 | 3 |\n| y(원) | 300 | 600 | 900 |', DIRECT_APPLICATION),
    ('| x | 1 | 2 | 4 |\n| y(원) | 12 | 6 | 3 |', INVERSE_APPLICATION),
    ('<table><tr><td>x</td><td>1</td><td>2</td><td>3</td></tr>'
     '<tr><td>y(원)</td><td>300</td><td>600</td><td>900</td></tr></table>', DIRECT_APPLICATION),
])
def test_visible_table_values_distinguish_ratio_from_product(table, expected):
    text = '다음 표는 두 수량 x와 y의 실생활 관계를 나타낸 것이다. 관계식을 구하여라.\n' + table
    assert read_proportion_focus(text).type_code == expected


@pytest.mark.parametrize('text', [
    '두 수량 x와 y 사이의 실생활 관계를 구하여라.',
    '기본요금 500원에 개당 300원이다. 개수를 x, 금액을 y라 할 때 관계식을 구하여라.',
    '일차함수 y=300x+500으로 요금의 관계를 나타낸다.',
    '두 수량 x와 y의 실생활 관계식 y=300x+200을 이용하여라.',
    '원점을 지나는 직선 위의 점 (x,y)에서 x와 y의 관계식을 구하여라.',
    '거리와 시간 x와 y의 관계식 y=300x에서 기울기를 구하여라.',
    '0원짜리 물건의 개수를 x, 금액을 y원이라 할 때 x와 y의 관계식을 구하여라.',
    '1개에 0원인 물건의 개수를 x, 금액을 y원이라 할 때 x와 y의 관계식을 구하여라.',
    '두 수량 x와 y의 실생활 관계식이 정비례가 아닌 것을 고르시오.',
    '두 수량 x와 y의 실생활 관계식을 구하여라.\n|x|1|2|3|\n|y|300|판독 불가|900|',
])
def test_incomplete_or_offset_relations_do_not_force_proportion_application(text):
    focus = read_proportion_focus(text)
    assert focus is None or focus.type_code is None


def test_missing_relationship_evidence_does_not_auto_select_a_same_named_type():
    text = '두 수량 x와 y 사이의 실생활 관계식을 구하여라.'
    result = classify_for_tutoring(BankTypeMatcher(rows()), text)
    assert result['selected_type'] is None and result['auto_select_allowed'] is False


def test_conflicting_text_and_table_do_not_approve_a_type():
    text = PRICE_PROBLEM + '\n|x|1|2|3|\n|y|300|600|1000|'
    result = classify_for_tutoring(BankTypeMatcher(rows()), text)
    assert result['selected_type'] is None
    assert result['auto_select_allowed'] is False
    assert all(c['source_topic_code'] in {DIRECT_APPLICATION, INVERSE_APPLICATION} for c in result['candidates'])


def test_explicit_later_unit_is_not_restricted_to_middle1_proportion():
    assert requested_scope('일차함수 y=300x+500이 나타내는 요금의 관계식을 구하여라.') == (2, 1, '05')


def test_visible_fixed_product_equation_uses_inverse_application():
    text = r'수량 x와 금액 y의 실생활 관계식은 $x\times y=600$이다. x와 y 사이의 관계를 구하여라.'
    assert read_proportion_focus(text).type_code == INVERSE_APPLICATION


def test_missing_bank_type_does_not_fill_three_unrelated_candidates():
    result = classify_for_tutoring(BankTypeMatcher(rows()[1:]), PRICE_PROBLEM)
    assert not result['candidates'] and result['selected_type'] is None


def test_exact_bank_label_disagreement_is_not_auto_confirmed():
    examples = rows()
    examples[1] = {**examples[1], 'question_text': PRICE_PROBLEM}
    result = classify_for_tutoring(BankTypeMatcher(examples), PRICE_PROBLEM)
    assert result['selected_type'] is None
    assert result['auto_select_allowed'] is False
    assert '유형' in result['reasons'][0]


@pytest.mark.parametrize('text, expected', [
    (PRICE_PROBLEM, DIRECT_APPLICATION),
    ('한 개에 x원인 볼펜 y개의 가격이 6000원일 때 x와 y 사이의 관계식을 구하여라.', INVERSE_APPLICATION),
])
def test_offline_proportion_reference_requires_matching_confirmed_text(text, expected):
    matcher = BankTypeMatcher(rows())
    current = {'input_kind': 'text', 'latest_input': {'confirmed_at': True, 'content_text': text}}
    reference = classify_for_tutoring(matcher, text)
    result = verified_text_type(current, reference, matcher)
    assert result['selected_type']['source_topic_code'] == expected
    assert result['is_provisional'] and result['method'] == 'confirmed_problem_rule'
    assert verified_text_type(dict(current, input_kind='photo'), reference, matcher) is None
    assert verified_text_type(current, dict(reference, auto_select_allowed=False), matcher) is None
    wrong = {'source_topic_code': INVERSE_APPLICATION if expected == DIRECT_APPLICATION else DIRECT_APPLICATION}
    assert verified_text_type(current, dict(reference, selected_type=wrong), matcher) is None


def test_existing_confirmed_problem_can_refresh_stale_classification_without_ocr(database, tmp_path, monkeypatch):
    matcher = BankTypeMatcher(rows())
    monkeypatch.setattr('app.submission_api.get_unit_matcher', lambda _path: matcher)
    sid = create_input(database, PRICE_PROBLEM)
    with TestClient(make_app(database, tmp_path / 'unused.sqlite3')) as client:
        initial = confirm(client, sid, PRICE_PROBLEM)['type_match']
        stale = {**initial, 'classifier_version': 'problem-bank-retrieval-v5',
                 'selected_type': {'source_topic_code': '8206057', 'source_topic_name': '여러 가지 사각형 사이의 관계'}}
        with submission_connection(database) as connection:
            connection.row_factory = sqlite3.Row
            latest = dict(connection.execute('SELECT * FROM problem_input_versions WHERE submission_id=?', (sid,)).fetchone())
            save_type_match(connection, latest, stale)
        path = f'/submissions/{sid}/type-match'
        fresh = client.post(path, headers=HEADERS, json={'expected_version_number': 1})
        assert fresh.status_code == 200, fresh.text
        result = fresh.json()
        assert result['selected_type']['source_topic_code'] == DIRECT_APPLICATION
        assert result['classifier_version'] != stale['classifier_version']
        assert client.get(f'/submissions/{sid}', headers=HEADERS).json()['type_match'] == result
        assert client.post(path, headers=HEADERS, json={'expected_version_number': 1}).json() == result
        assert client.post(path, headers=HEADERS, json={'expected_version_number': 2}).status_code == 409
    with submission_connection(database) as connection:
        assert connection.execute('SELECT count(*) FROM problem_input_versions').fetchone()[0] == 1
        assert connection.execute('SELECT count(*) FROM problem_ocr_jobs').fetchone()[0] == 0
        assert connection.execute('SELECT count(*) FROM problem_input_type_matches').fetchone()[0] == 3
