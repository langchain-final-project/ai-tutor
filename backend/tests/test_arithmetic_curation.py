import json

import pytest

from app.db.student_store import bank_connection
from app.tutor.learning_catalog import CURATED_DATA, _curated_target
from app.tutor.unit_type_matcher import DEFAULT_BANK


@pytest.mark.parametrize(
    ('question_id', 'rejected'),
    [
        ('M1_1_02_00041_41511.png', (
            {'source_normalization': 'changed'},
            {'target_text': '0.9+1.2-1.4-0.8+7.8'},
            {'expected_answer': '78/10'},
        )),
        ('M1_1_02_00043_04143.png', (
            {'source_choice': 3, 'target_text': '(-25)*(+1/5)', 'expected_answer': '-5'},
            {'expected_answer': '-23'},
        )),
    ],
)
def test_arithmetic_curation_matches_the_original_operation_and_answer(question_id, rejected):
    entries = json.loads(CURATED_DATA.read_text(encoding='utf-8'))
    entry, = [item for item in entries if item['question_id'] == question_id]
    with bank_connection(DEFAULT_BANK) as bank:
        original = bank.execute('SELECT * FROM questions WHERE id=?', (question_id,)).fetchone()
    assert _curated_target(original, entry) == entry['target_text']
    assert _curated_target(original, {**entry, 'source_answer_sha256': '0' * 64}) is None
    for change in rejected:
        assert _curated_target(original, {**entry, **change}) is None
