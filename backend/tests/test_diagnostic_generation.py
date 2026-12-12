"""Real reviewed templates plus persisted answer-only remediation, no model calls."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.db import diagnostics, level_tests
from app.tutor import diagnostic, diagnostic_generation as generation, level_test_supply
from app.tutor.unit_type_matcher import DEFAULT_BANK


@pytest.fixture(scope='module')
def bank():
    return level_test_supply.bank_candidates(DEFAULT_BANK)


def source(bank, code='7102020'):
    return deepcopy(next(item for item in bank if item['type_code'] == code))


def test_manifest_pins_every_current_reviewed_question_or_explicit_bank_only(bank):
    document = generation.manifest()
    assert {item['id'] for item in bank} == document['questions'].keys() | document['bank_only'].keys()
    assert len(document['questions']) == 71
    assert len(document['recipes']) == 22
    for item in bank:
        binding = generation.binding_for(item)
        if item['id'] in document['questions']:
            assert binding and binding['starting_level'] == 1
            recipe = document['recipes'][binding['recipe_id']]
            assert recipe['type_code'] == item['type_code']
            generation._baseline(json.dumps(recipe, ensure_ascii=False, sort_keys=True))
        else:
            assert binding is None


def test_unreadable_original_uses_pinned_template_and_rising_rungs(bank, monkeypatch):
    origin = source(bank)
    assert '절댓값' in origin['target_text']
    module = diagnostic.module_for(origin['type_code'])
    original_profile = module.profile
    seed = generation.manifest()['recipes']['diagnostic:7102020']['seed_text']
    def checked_profile(text, code):
        assert text == seed  # never feed the source prose to the profile reader
        return original_profile(text, code)
    monkeypatch.setattr(module, 'profile', checked_profile)
    monkeypatch.setattr(diagnostic, 'supply', lambda *_args, **_kwargs: pytest.fail('shared tutor supplier called'))
    used, levels = [origin], []
    for level in (1, 2, 3):
        item = generation.supply(origin, level, used, f'new-addition:{level}', DEFAULT_BANK)
        assert item and item['level_test_generated']
        assert level_test_supply.judge(item, item['expected_answer']) == 'correct'
        assert level_test_supply.judge(item, '999999') == 'incorrect'
        assert item['type_code'] == origin['type_code']
        assert item['adaptive']['template_id'] == 'M1-7102020-01'
        assert diagnostic.fingerprint(item) not in {diagnostic.fingerprint(i) for i in used}
        levels.append(item['diagnostic_difficulty']['effective_level'])
        used.append(item)
    assert levels == [1, 2, 3]


@pytest.mark.parametrize('change', ['revision', 'recipe_hash', 'type', 'unit', 'unknown_id'])
def test_binding_is_not_guessed_for_changed_or_unreviewed_items(bank, change):
    origin = source(bank)
    if change == 'revision':
        origin.pop('generation_binding'); origin['version'] = 'new-unreviewed-version'
    elif change == 'recipe_hash':
        origin['generation_binding']['recipe_sha256'] = 'tampered'
    elif change == 'type':
        origin['type_code'] = '7102030'
    elif change == 'unit':
        origin['unit'] = [2, 1, '02']
    else:
        origin.pop('generation_binding'); origin['id'] = 'not-reviewed'
    assert generation.binding_for(origin) is None
    assert generation.supply(origin, 1, [], 'invalid-binding', DEFAULT_BANK) is None


@pytest.mark.parametrize('code', ['7102012', '7102026', '7104004'])
def test_exact_generated_answers_use_diagnostic_grader_even_without_tutor_step_support(bank, code):
    item = generation.supply(source(bank, code), 1, list(bank), f'answer-only:{code}', DEFAULT_BANK)
    assert item and item['level_test_generated']
    assert level_test_supply.judge(item, item['expected_answer']) == 'correct'


def test_saved_old_result_keeps_progress_and_three_correct_type_completion(bank, monkeypatch):
    origin = source(bank)
    origin.pop('generation_binding')  # already-submitted legacy result
    with closing(sqlite3.connect(':memory:')) as connection:
        diagnostics.migrate(connection); level_tests.migrate(connection)
        diagnostics.register_level_test(connection, owner_id='owner', round_state={
            'id': 'saved-round', 'items': [origin], 'judgements': {origin['id']: 'incorrect'},
            'scope': {'current_units': [[1, 1, '02']]}, 'submitted_at': '2026-12-12',
            'policy_version': 'level-test-v1'})
        stored = diagnostics._read(connection, 'owner', 'saved-round')
        # Mimic a result written before template bindings existed.
        stored['types']['7102020']['origin'].pop('generation_binding')
        diagnostics._save(connection, 'owner', stored, stored['revision'])
        original_events = deepcopy(stored['events'])
        state = diagnostics.snapshot(connection, owner_id='owner', assessment_id='saved-round')
        monkeypatch.setattr(diagnostic, 'supply', lambda *_args, **_kwargs: pytest.fail('old supplier used'))
        observed = []
        for number, correct in enumerate((True, False, True, True, True)):
            state = diagnostics.next_item(connection, owner_id='owner', assessment_id='saved-round',
                expected_revision=state['revision'], bank_database=DEFAULT_BANK, type_code='7102020')
            private = diagnostics._read(connection, 'owner', 'saved-round')['current']
            assert private['level_test_generated']
            assert 'generation_binding' not in json.dumps(state, ensure_ascii=False)
            assert 'expected_answer' not in state['current']
            observed.append(private['diagnostic_difficulty']['effective_level'])
            state = diagnostics.answer(connection, owner_id='owner', assessment_id='saved-round',
                expected_revision=state['revision'], item_id=private['id'], request_id=f'answer-{number}',
                answer=private['expected_answer'] if correct else '999999')
            assert state['types'][0]['streak'] == (1, 0, 1, 2, 3)[number]
        assert observed == [1, 2, 1, 2, 3]
        assert state['phase'] == 'completed'
        assert diagnostics.next_item(connection, owner_id='owner', assessment_id='saved-round',
            expected_revision=state['revision'], bank_database=DEFAULT_BANK) == state
        final = diagnostics._read(connection, 'owner', 'saved-round')
        assert final['events'][:len(original_events)] == original_events
        assert final['types']['7102020']['answered'] == 5
        assert final['types']['7102020']['origin']['generation_binding']
        assert not any(event['evidence']['outcome']['independent_verified'] is True for event in final['events'])


def test_template_mapping_change_fails_closed(bank, monkeypatch):
    origin = source(bank)
    module = diagnostic.module_for(origin['type_code'])
    graph = deepcopy(module.load_graph())
    graph['templates']['M1-7102020-01']['source_text'] = 'unreviewed change'
    monkeypatch.setattr(module, 'load_graph', lambda: graph)
    assert generation.supply(origin, 1, [], 'changed-graph', DEFAULT_BANK) is None


def test_bank_only_type_and_unknown_question_never_profile_the_original(bank, monkeypatch):
    origin = source(bank, '7101031')
    monkeypatch.setattr(diagnostic, 'module_for', lambda *_: pytest.fail('should not infer a binding'))
    assert generation.supply(origin, 1, [], 'bank-only', DEFAULT_BANK) is None
