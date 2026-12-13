"""The Neon collector must count distinct reviewed problems, not saves or rephotos."""

import importlib.util
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend/scripts/neon_ocr_training_batch.py"
spec = importlib.util.spec_from_file_location("neon_ocr_training_batch", SCRIPT)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class Results:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


class Connection:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, _query):
        return Results(self.rows)


def sample(number, *, group=None, image=None, body=None):
    return {"id": number, "problem_group_key": group or f"group-{number}",
            "image_sha256": image or f"photo-{number}",
            "reviewed_sections": {"body": body or f"Find item {chr(65 + number)}",
                                  "table": "없음", "visual": "없음", "unreadable": "없음"}}


def test_distinct_count_excludes_repeated_group_photo_template_and_prior_attempt():
    rows = [sample(1), sample(2, group="group-1"), sample(3, image="photo-1"),
            sample(4, body="Find item B")]
    rows += [sample(number) for number in range(5, 30)]
    selected = module.eligible_rows(Connection(rows), excluded_ids={5})
    assert len(selected) == 20
    assert [row["id"] for row in selected[:3]] == [1, 6, 7]
    assert len({row["problem_group_key"] for row in selected}) == 20
