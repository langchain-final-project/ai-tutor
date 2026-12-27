# 시각 자료를 확정된 제출 버전에 연결하고 원본 바이트는 서버에서 조회

from copy import deepcopy
import re

from app.ocr.problem_package import SCHEMA, bind_visual_conditions, solver_images, visual_conditions
from app.ocr.text_structure import needs_visual_reading


def attach_visual_package(problem, submission):
    package = submission.get("problem_package")
    if submission.get("input_kind") != "photo" or not isinstance(package, dict) or package.get("schema_version") != SCHEMA:
        return problem
    bank_source = package.get("origin") == "problem_bank"
    assessment = package.get('visual_content_assessment') or {}
    if (not bank_source and assessment.get('content_type') == 'text_only'
            and assessment.get('vision_input_required') is False
            and package.get('vision_input_required') is False):
        return problem  # 텍스트·수식 영역만으로 도형 문제 단정 금지
    needs_images = (bank_source or package.get("visuals")
                    or needs_visual_reading({'text': problem.get('source_text', '')}, package)
                    or re.search(r"그림|도형|그래프|수직선|작도|아래\s*표|다음\s*표", problem.get("source_text", "")))
    if not needs_images:
        return problem
    if not bank_source and not package.get("visuals") and min(package.get("coordinate_space", {}).get("image_size", [0, 0])) < 200:
        # 작은 대체 썸네일은 누락된 시각 조건의 근거에서 제외
        # 해당 기록은 기존 확인·도구 검증 경로 유지
        return problem
    # OCR 관찰은 미검증 후보로 구분해 원본 이미지와 함께 전달
    keys = ("schema_version", "id", "status", "uploaded_image_sha256", "selected_region", "rotation_ccw",
            "coordinate_space", "assets", "visuals", "input_version_number", 'text_structure',
            'visual_content_assessment', 'vision_input_required', 'visual_routing')
    problem["visual_problem_package"] = {key: deepcopy(package[key]) for key in keys if key in package}
    conditions, extraction = visual_conditions(package)
    problem["visual_problem_package"].update(visual_conditions=conditions, visual_condition_extraction=extraction)
    return problem


def load_visual_images(database, *, owner_id, problem, asset_id=None):
    from app.db.solution_records import solution_connection
    from app.db.submissions import get_uploaded_photo
    from app.student_photo_r2 import read_photo_bytes

    # 소유권 확인 후 해당 트랜잭션 밖에서 원격 저장소 조회
    with solution_connection(database) as connection:
        photo = get_uploaded_photo(connection, submission_id=problem["submission_id"], owner_id=owner_id)
    package = problem["visual_problem_package"]
    # 전체 그림 선택 기능 도입 이전에 고정된 세션의 원본 자료 보존
    # 실행용 사본의 OCR 후보 근거만 다시 연결
    problem['visual_problem_package'] = {**package, 'visual_conditions': bind_visual_conditions(
        package, package.get('visual_conditions', []))}
    return solver_images(read_photo_bytes(photo), package, asset_id=asset_id)
