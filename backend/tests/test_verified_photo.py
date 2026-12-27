from pathlib import Path

from app.ocr.verified_photo import verified_photo_result
from app.tutor.geometry_tangent_lengths import prepare_tangent_lengths
from app.tutor.session_service import run_turn
from app.tutor.unit_type_matcher import DEFAULT_BANK
from app.tutor.visual_context import visual_context


PHOTO = (Path(__file__).resolve().parents[2] / "data/problem_bank/geometry_assets/M3_2_06_00044_42937.png")
CROP = {"coordinate_space": "exif_transposed", "image_size": [805, 160], "bbox": [0, 0, 412, 160]}


def test_reviewed_photo_keeps_verified_tangent_conditions_and_students_work():
    photo = PHOTO.read_bytes()
    result = verified_photo_result(photo, CROP, DEFAULT_BANK)
    assert result["verified_reference"]["question_id"] == PHOTO.name
    assert result["image_size"] == [412, 160]
    assert verified_photo_result(photo + b" ", CROP, DEFAULT_BANK) is None
    assert verified_photo_result(photo, {**CROP, "bbox": [0, 0, 125, 160]}, DEFAULT_BANK) is None

    body = result["text"].split("\n\n", 1)[0]
    problem = {
        "target_text": body,
        "target_confirmed": True,
        "input_kind": "photo",
        "visual_context": visual_context({"input_kind": "photo"}, result["text"]),
    }
    submitted = run_turn(problem, {}, [], {
        "intent": "submit", "steps": [{"id": "work", "state": "active", "text": "36=16+x^2"}], "student_text": "",
    })
    assert submitted["response"]["verification"]["judgement"] == "correct"
    answer = run_turn(problem, {}, [], {"intent": "answer", "steps": [], "student_text": ""})
    assert answer["response"]["source"] == "verified_answer"
    assert "2√5" in answer["response"]["message"]


def test_tangent_question_requests_only_the_missing_variable():
    target = "다음 그림에서 PA와 PB가 원 O의 접선일 때 x의 값을 구하여라."
    _, question = prepare_tangent_lengths(target)
    assert question == "그림에서 x가 표시된 선분의 이름을 확인해 주세요."
