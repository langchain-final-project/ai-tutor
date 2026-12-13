"""Bind visual inputs to the confirmed submission version, resolving bytes server-side."""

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
        return problem  # A text/formula box is not inherently a geometry problem.
    needs_images = (bank_source or package.get("visuals")
                    or needs_visual_reading({'text': problem.get('source_text', '')}, package)
                    or re.search(r"그림|도형|그래프|수직선|작도|아래\s*표|다음\s*표", problem.get("source_text", "")))
    if not needs_images:
        return problem
    if not bank_source and not package.get("visuals") and min(package.get("coordinate_space", {}).get("image_size", [0, 0])) < 200:
        # A tiny fallback thumbnail cannot establish missing visual conditions.
        # Keep the existing confirmation/tool-verification path for these records.
        return problem
    # Carry OCR observations as unverified candidates alongside the original images.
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

    # Remote storage is read after the owner check and outside its transaction.
    with solution_connection(database) as connection:
        photo = get_uploaded_photo(connection, submission_id=problem["submission_id"], owner_id=owner_id)
    package = problem["visual_problem_package"]
    # Frozen sessions can predate overview selection. Preserve their source data,
    # and rebind only the runtime copy of OCR candidate evidence.
    problem['visual_problem_package'] = {**package, 'visual_conditions': bind_visual_conditions(
        package, package.get('visual_conditions', []))}
    return solver_images(read_photo_bytes(photo), package, asset_id=asset_id)
