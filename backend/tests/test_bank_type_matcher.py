"""전체 은행 연결, 2·3단원 확장, 범위별 저장과 유형 라벨 문제를 검사한다."""

from contextlib import closing
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.db.type_matches import load_type_match, save_type_match
from app.db.submissions import create_text_submission, submission_connection
from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.rational_type_focus import arithmetic_profile, rational_focus
from app.tutor.unit_type_matcher import classify_for_tutoring
from app.submission_api import create_submission_app


def rows():
    examples = [
        (1, 1, "02", "정수와 유리수", "7102006", "유리수와 수직선", "수직선에서 점 A, B에 대응하는 수를 구하시오."),
        (1, 1, "02", "정수와 유리수", "7102009", "절댓값 구하기", "-12의 절댓값을 구하시오."),
        (1, 1, "02", "정수와 유리수", "7102013", "두 유리수의 대소 관계", "두 수 -2와 -5의 대소 관계를 비교하시오."),
        (1, 1, "02", "정수와 유리수", "7102036", "곱셈의 계산 법칙", "다음 계산 과정에 이용된 곱셈의 계산 법칙을 구하시오."),
        (1, 1, "02", "정수와 유리수", "7102048", "거듭제곱꼴의 혼합 계산", "다음을 계산하여라. $2^3-(-3)^2+4$"),
        (1, 1, "02", "정수와 유리수", "7102029", "덧셈과 뺄셈의 혼합 계산 - 부호가 있는 경우", "다음 계산에 이용된 곱셈의 법칙을 고르시오. $3\\times 4$"),
        (1, 1, "03", "문자와 식", "7103047", "간단한 일차방정식의 풀이", "일차방정식 3x-2=7을 풀어라."),
        (1, 1, "03", "문자와 식", "7103049", "계수에 소수가 있는 일차방정식의 풀이", "일차방정식 0.2x-3=1을 풀어라."),
        (3, 1, "03", "이차방정식", "9103001", "이차방정식의 풀이", "이차방정식 x^2-5x+6=0을 풀어라."),
    ]
    return [dict(id=f"bank-{index}", grade=g, semester=s, unit_code=u, unit_name=unit,
                 source_topic_code=code, source_topic_name=name, question_text=text, figure_text=None)
            for index, (g, s, u, unit, code, name, text) in enumerate(examples)]


@pytest.fixture
def matcher():
    return BankTypeMatcher(rows())


@pytest.mark.parametrize("index", [1, 2, 6, 8])
def test_exact_questions_find_their_own_grade_unit_type(matcher, index):
    row = rows()[index]
    result = classify_for_tutoring(matcher, row["question_text"])
    assert result["method"] == "exact_match"
    assert result["matched_question_id"] == row["id"]
    assert result["selected_type"]["source_topic_code"] == row["source_topic_code"]
    assert result["scope"]["grade"] == row["grade"]
    assert result["scope"]["unit_code"] == row["unit_code"]


def test_goal_sensitive_matching_does_not_turn_multiplication_laws_into_addition(matcher):
    result = classify_for_tutoring(matcher, "다음 계산 과정 중 (가), (나)에 이용된 곱셈의 계산 방법을 고르시오.")
    assert result["candidates"][0]["source_topic_code"] == "7102036"
    assert result["scope"]["unit_code"] == "02"


def comparison_rows():
    examples = rows()
    additions = [
        (1, "02", "정수와 유리수", "7102015", "부등호를 사용한 대소 관계", "다음 두 수 사이에 부등호를 넣으시오. -3, -1"),
        (1, "02", "정수와 유리수", "7102014", "세 개 이상의 유리수의 대소 관계", "세 유리수의 대소 관계가 옳은 것은? -3, -1, 2"),
        (3, "01", "제곱근과 실수", "9101001", "제곱근의 대소 비교", r"다음 중 두 수의 대소 관계가 옳은 것은? ①\sqrt{3}>\sqrt{2} ②\sqrt{5}<\sqrt{3}"),
        (3, "01", "제곱근과 실수", "9101002", "두 실수의 대소 관계", "다음 중 두 실수의 대소 관계가 옳은 것은? ①0>0.1 ②-3<-2"),
    ]
    for index, (grade, unit, name, code, topic, text) in enumerate(additions):
        examples.append(dict(id=f"comparison-{index}", grade=grade, semester=1, unit_code=unit, unit_name=name,
                             source_topic_code=code, source_topic_name=topic, question_text=text, figure_text=None))
    return examples


def test_rational_comparison_candidates_remain_in_inferred_middle1_unit02():
    text = "다음 중 두 수의 대소 관계가 옳은 것은? ①0>+1/10 ②-3/2<-4/3 ③+1/8<-1"
    result = classify_for_tutoring(BankTypeMatcher(comparison_rows()), text)
    assert result["selected_type"]["source_topic_code"] == "7102013"
    assert 1 <= len(result["candidates"]) <= 3
    assert all((c["scope"]["grade"], c["scope"]["unit_code"]) == (1, "02") for c in result["candidates"])


def test_radical_choices_are_not_restricted_to_middle1_rational_comparison():
    text = r"다음 중 두 수의 대소 관계가 옳은 것은? ①\sqrt{7}>\sqrt{6} ②\sqrt{8}<\sqrt{5}"
    result = classify_for_tutoring(BankTypeMatcher(comparison_rows()), text)
    assert result["candidates"]
    assert all((c["scope"]["grade"], c["scope"]["unit_code"]) == (3, "01") for c in result["candidates"])


def test_radical_length_does_not_make_a_geometry_question_a_root_comparison():
    from app.tutor.bank_type_matcher import requested_scope
    assert requested_scope(r"다음 삼각형의 넓이는? ①\sqrt{3} ②\sqrt{5}") is None


def test_new_coordinate_prompt_uses_bank_type_in_its_own_unit():
    examples = rows() + [
        dict(id="coordinate", grade=1, semester=1, unit_code="04",
             unit_name="좌표평면과 그래프", source_topic_code="7104011",
             source_topic_name="원점에 대하여 대칭",
             question_text="두 점 A(3,4)와 B(-3,-4)는 원점에 대하여 대칭인 점이다.", figure_text=None),
    ]
    text = "좌표평면에서 점 P(-4,3)을 원점에 대하여 대칭이동한 점 Q의 좌표를 구하여라."
    result = classify_for_tutoring(BankTypeMatcher(examples), text)
    assert result["selected_type"]["source_topic_code"] == "7104011"
    assert result["scope"]["unit_code"] == "04"


def test_law_question_uses_working_when_operation_word_is_misread(matcher):
    text = ("다음 계산 과정 중 (가), (나)에 이용된 급설의 계산 법칙을 바르게 나열한 것은?\n"
            "(-2.5)×(+1.7)×(-4)\n=(-2.5)×(-4)×(+1.7)\n=[(-2.5)×(-4)]×(+1.7)\n=10×(+1.7)=17\n"
            "① (가) 교환법칙, (나) 분배법칙\n② (가) 교환법칙, (나) 결합법칙")
    result = classify_for_tutoring(matcher, text)
    assert result["selected_type"]["source_topic_code"] == "7102036"


def test_laws_in_answer_choices_do_not_change_a_product_value_question():
    text = "다음 계산의 값은? (-2.5)×(+1.7)×(-4)\n① 교환법칙 ② 결합법칙 ③ 분배법칙"
    assert rational_focus(text)[0] == "7102035"


def test_missing_operation_and_working_does_not_guess_multiplication_laws():
    text = "다음 과정에 이용된 계산 법칙은? ① 교환법칙 ② 결합법칙 ③ 분배법칙"
    assert rational_focus(text)[0] is None


def test_wrong_source_label_stays_visible_but_is_not_auto_confirmed(matcher):
    result = classify_for_tutoring(matcher, rows()[5]["question_text"])
    assert result["selected_type"] is None
    assert not result["auto_select_allowed"]
    assert result["matched_question_id"] is None
    assert result["candidates"][0]["source_topic_code"] == "7102029"


def test_unlabelled_reciprocal_type_is_not_invented(matcher):
    result = classify_for_tutoring(matcher, "다음 중 두 유리수가 서로 역수가 아닌 것은? ①3,1/3 ②2,1/2")
    assert result["selected_type"] is None


def test_unreadable_and_empty_queries_have_no_forced_type(matcher):
    for text in ("", "[판독 불가]", "다음 중 옳은 것은?", "다음을 계산하여라."):
        result = classify_for_tutoring(matcher, text)
        assert not result["candidates"]
        assert result["selected_type"] is None


def test_visual_body_match_does_not_claim_same_original_question(matcher):
    result = classify_for_tutoring(matcher, rows()[0]["question_text"], has_visuals=True)
    assert result["matched_question_id"] is None
    assert result["is_provisional"]


def test_scope_ambiguity_is_not_hidden():
    shared = "두 수의 관계를 비교하여라."
    examples = rows()
    examples[1] = {**examples[1], "question_text": shared}
    examples[6] = {**examples[6], "question_text": shared}
    result = classify_for_tutoring(BankTypeMatcher(examples), shared)
    assert result["selected_type"] is None
    assert result["matched_question_id"] is None


def test_arithmetic_profile_keeps_fraction_and_unary_sign_distinct():
    assert arithmetic_profile("(-3)+(-2)")["ops"] == {"+"}
    assert arithmetic_profile(r"\\frac{1}{2}+\\frac{3}{4}")["fraction"]
    assert rational_focus("다음 계산 과정에서 사용한 곱셈의 계산 법칙을 고르시오.")[0] == "7102036"
    assert rational_focus("다음을 계산하여라. 2^3+4")[0] == "7102048"
    assert arithmetic_profile("8÷2")["ops"] == {"/"}
    assert arithmetic_profile(r"8\div 2")["ops"] == {"/"}
    assert arithmetic_profile("문제 7\n-3의 절댓값")["ops"] == set()


def test_multiplication_cannot_be_auto_selected_as_integer_subtraction(matcher):
    result = classify_for_tutoring(matcher, "절댓값이 8인 양수 a와 절댓값이 2인 음수 b의 a×b의 값은?")
    assert result["selected_type"] is None
    assert result["scope"]["unit_code"] == "02"


def test_polynomial_calculation_does_not_use_first_degree_focus():
    from app.tutor.bank_type_matcher import question_focus
    assert question_focus(r"다음 다항식을 계산하여라. $3x^2\times 2x$")[0] == "8102001"
    assert question_focus(r"다음을 계산하여라. $3ab\times 2a$") == (None, None)


@pytest.mark.parametrize("text", [
    "정수 a, b, c에 대하여 a+b+c의 값을 구하시오. 다음은 4(2x-5)를 계산하는 과정이다.",
    "다음 수량 사이의 관계를 등식으로 나타내시오. a를 3배 한 수는 a에 6을 더한 수와 같다.",
    "다음 방정식 중에서 x=-1을 해로 갖는 것은? ①2x+2=-3 ②x+4=-1",
    "a=5, b=-2일 때, 4a-5b의 값을 구하시오.",
])
def test_linear_algebra_context_does_not_become_integer_arithmetic(text):
    from app.tutor.bank_type_matcher import requested_scope
    assert requested_scope(text) == (1, 1, "03")


def test_api_saves_unit02_scope_and_reloads_it_without_bank_answers(tmp_path):
    database = tmp_path / "student.sqlite3"
    bank = tmp_path / "bank.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(database)) as connection:
        for name in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql", "004_problem_submissions.sqlite.sql", "005_problem_ocr_jobs.sqlite.sql"):
            connection.executescript((migrations / name).read_text(encoding="utf-8"))
    with closing(sqlite3.connect(bank)) as connection:
        connection.executescript("""CREATE TABLE units(grade INTEGER,semester INTEGER,unit_code TEXT,unit_name TEXT);
        CREATE TABLE topics(source_topic_code TEXT PRIMARY KEY,source_topic_name TEXT);
        CREATE TABLE questions(id TEXT PRIMARY KEY,grade INTEGER,semester INTEGER,unit_code TEXT,question_text TEXT,figure_text TEXT,source_topic_code TEXT,answer TEXT);""")
        seen = set()
        for row in rows():
            unit = (row["grade"], row["semester"], row["unit_code"], row["unit_name"])
            if unit not in seen:
                connection.execute("INSERT INTO units VALUES(?,?,?,?)", unit)
                seen.add(unit)
            connection.execute("INSERT OR IGNORE INTO topics VALUES(?,?)", (row["source_topic_code"], row["source_topic_name"]))
            connection.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?)", (row["id"], row["grade"], row["semester"], row["unit_code"], row["question_text"], None, row["source_topic_code"], "SECRET_ANSWER"))
        connection.commit()
    before = bank.read_bytes()
    app = create_submission_app(database, dev_token="bank-types", owner_id="student", type_bank_database=bank)
    headers = {"Authorization": "Bearer bank-types"}
    text = rows()[1]["question_text"]
    with submission_connection(database) as connection:
        sid = create_text_submission(connection, owner_id="student", content_text=text)["submission_id"]
    with TestClient(app) as client:
        confirmed = client.post(f"/submissions/{sid}/confirm", headers=headers, json={"expected_version_number": 1, "content_text": text})
        assert confirmed.status_code == 200
        result = confirmed.json()["type_match"]
        assert result["scope"]["unit_code"] == "02"
        assert result["selected_type"]["source_topic_code"] == "7102009"
        assert "SECRET_ANSWER" not in str(result)
        assert client.get(f"/submissions/{sid}", headers=headers).json()["type_match"] == result
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT scope_key FROM problem_input_type_matches").fetchone()[0] == "middle1-semester1-unit02"
    assert bank.read_bytes() == before
