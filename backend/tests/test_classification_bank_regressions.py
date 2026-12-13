"""Known task families exercised against the actual read-only bank.

These are explicit regression assertions, not adjudicated gold for all photos.
The classifier receives text only, never filenames or a folder grade.
"""

import re
from pathlib import Path

import pytest

from experiments.replay_hybrid_classification import read_bank
from app.tutor.unit_type_matcher import classify_for_tutoring


@pytest.fixture(scope="module")
def bank():
    path = Path(__file__).resolve().parents[2] / "data/problem_bank/problem_bank.seed.sqlite3"
    if not path.is_file():
        pytest.skip("The full problem bank is not installed")
    return read_bank(path)


@pytest.mark.parametrize("text,expected", [
    ("두 자연수의 최대공약수가 12일 때 이 두 자연수의 공약수는 모두 몇 개인가?", "공약수"),
    ("두 자연수 a,b의 최소공배수가 18일 때 두 자리 공배수는 몇 개인지 구하시오.", "공배수"),
    ("ab<0이고 a>b일 때 제1사분면에 있는 점은? ① (-a,-b) ② (a,b)", "사분면"),
    ("점 (a,b)가 제2사분면에 있다. 점 (b-a,ab)는 제몇 사분면에 속하는가?", "사분면"),
    ("3x+2=-3+ax가 x에 대한 일차방정식이 되기 위한 상수 a의 조건을 구하시오.", "일차방정식.*조건"),
    ("a=5,b=-2일 때 4a-5b의 값을 구하시오.", "문자가2개이상"),
    ("오른쪽 그림은 반비례 y=a/x의 그래프이다. 이때 a-b의 값은?", "y=a/x"),
    ("사과를 3명에게 a개씩 주고 8개 남았다. 처음 사과의 개수를 a를 사용한 식으로 나타내시오.", "수량을식으로"),
    ("다음 수량 사이의 관계를 등식으로 나타내시오. a를 3배 한 수는 a에 6을 더한 수와 같다.", "등식"),
    ("오른쪽 그림의 사각뿔에서 교점의 개수를 a, 교선의 개수를 b라 할 때 a+b의 값은?", "교점|교선"),
    ("√7의 소수 부분을 a라 할 때 7-2√7의 소수 부분은 m+na이다. m²+n²의 값을 구하여라.", "부분"),
    ("n≤2000인 자연수 n에 대하여 √3(√n+1)이 자연수가 되도록 하는 n의 개수를 구하여라.", "제곱근.*자연수"),
    ("부등식 (2x-1)/4-(x-2)/3<a/2를 만족하는 자연수가 3개일 때 a의 범위를 구하시오.", "해의개수.*주어진"),
])
def test_reviewed_question_goal_is_present_in_the_top_candidate(bank, text, expected):
    result = classify_for_tutoring(bank, text)
    assert result["candidates"], result.get("reasons")
    assert re.search(expected, result["candidates"][0]["source_topic_name"].replace(" ", "")), result["candidates"]


@pytest.mark.parametrize("text,forbidden", [
    ("직육면체의 모든 면을 지나 다시 점 P로 돌아오는 최단 거리를 구하여라.", "회전체|원기둥"),
    ("sinθ+cosθ=1일 때 sin²θ+cos²θ의 값을 구하여라.", "각의크기구하기"),
    ("삼각형 ABC에서 BC=8, PQ∥BA, PR∥CA이다. □PQAR의 넓이는 △ABC 넓이의 3/8일 때 BP의 길이를 구하여라.", "원과접선|원의반지름"),
    ("△ABC에서 AB를 10% 늘이고 AC를 20% 줄였다. 새 삼각형의 넓이는 처음의 몇 배인가?", "높이가같은|사각형내|무게중심"),
])
def test_known_wrong_subtypes_are_never_automatically_selected(bank, text, forbidden):
    result = classify_for_tutoring(bank, text)
    assert not re.search(forbidden, (result.get("selected_type") or {}).get("source_topic_name", "").replace(" ", ""))
