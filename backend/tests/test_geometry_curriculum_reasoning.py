"""Exercise the ordinary student flow for the four geometry reasoning additions."""

import json
from collections import Counter
from pathlib import Path

import pytest
from app.tutor.geometry_curriculum import CURRICULUM_GEOMETRY_TYPES
from app.tutor.geometry_problem import prepare_geometry, read_geometry
from app.tutor.learning_catalog import concept_cards, load_catalog, problem_key
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, turn
from test_tutor_238_learning_flow import _check_cycle

learner = _learner_fixture
_ROOT = Path(__file__).resolve().parents[2]
_TUTOR = _ROOT / 'backend/app/tutor'
_ASSETS = _ROOT / 'data/problem_bank/geometry_assets'
_MANIFESTS = ('geometry_curated_curriculum_reasoning.json', 'learning_curated_geometry_curriculum_reasoning.json')


def _entries():
    return [entry for filename in _MANIFESTS for entry in json.loads((_TUTOR / filename).read_text())]


def _sample(suffix):
    return next(entry for entry in _entries() if entry['question_id'].endswith(f'_{suffix}.png'))


def test_curriculum_geometry_selects_five_distinct_verifiable_sources_per_type():
    catalog, error = load_catalog()
    assert error is None
    entries = {entry['target_text']: entry for entry in _entries()}
    selected = [item for item in catalog if item['type_code'] in CURRICULUM_GEOMETRY_TYPES]
    assert Counter(item['type_code'] for item in selected) == dict.fromkeys(CURRICULUM_GEOMETRY_TYPES, 5)
    assert len({item['source_id'] for item in selected}) == len({problem_key(item['target_text']) for item in selected}) == 20
    assert sum(bool(item.get('geometry_image')) for item in selected) == 17
    for item in selected:
        assert concept_cards(item['type_code'])
        entry = entries[item['target_text']]
        problem = read_geometry(item['target_text'])
        resolved = set()
        for work in entry['verified_work']:
            verdict = problem.check_step(work, resolved, require_reasoning=True)
            assert verdict[0], (item['source_id'], work, verdict)
        assert verdict[1], (item['source_id'], verdict)


@pytest.mark.parametrize(('suffix', 'wrong'), (
    ('11777', '7개'), ('43120', '∠ADB=80°'), ('44406', 'RHA 합동'), ('45744', '가운데 삼각형의 넓이=ac/2'),
))
def test_each_geometry_type_reaches_fresh_independent_work_and_review(learner, approved_visual_type, suffix, wrong):
    _, app, client, _, clock = learner
    entries = {problem_key(entry['target_text']): entry['verified_work'] for entry in _entries()}
    entry = _sample(suffix)
    target = entry['target_text']
    body, _, notes = target.partition(VISUAL_CONDITIONS_HEADING)
    if suffix == '44406':
        source = new_tutor(client, body.strip())
    else:
        filename = entry['question_id']
        endpoint, version = _upload_with_transcription(
            app, client, filename, body.strip(), content=(_ASSETS / filename).read_bytes(), legacy_thumbnail=True)
        unconfirmed, version = _confirm_and_start(client, endpoint, body.strip(), version)
        pending, _ = turn(client, unconfirmed['id'], intent='hint')
        assert pending['events'][-1]['response']['action'] == 'ask_confirmation'
        approved_visual_type(entry['type_code'])
        source, _ = _confirm_and_start(client, endpoint, f'{body.strip()}\n{VISUAL_CONDITIONS_HEADING}\n{notes.strip()}', version)
    _check_cycle(client, clock, source, entry['type_code'], wrong, entry['verified_work'], lambda problem: entries[problem.key])


def test_invalid_conditions_and_bare_conclusions_do_not_count_as_proofs():
    isosceles = _sample('44254')['target_text']
    body, _, notes = isosceles.partition(VISUAL_CONDITIONS_HEADING)
    assert prepare_geometry(body.strip(), '점 D는 변 AB 위에 있다.')[0] is None
    assert prepare_geometry(body.strip(), f'{notes.strip()} AB=2cm, AC=3cm.')[0] is None
    assert prepare_geometry(body.strip(), f'{notes.strip()} AB=2cm, AB=3cm.')[0] is None
    assert not read_geometry(isosceles).check_step('AD는 BC를 수직이등분한다', set(), require_reasoning=True)[1]
    assert read_geometry(isosceles).check_step('AD⊥AB', set())[0] is False
    proof = read_geometry(_sample('45744')['target_text'])
    assert not proof.check_step('a²+b²=c²', set(), require_reasoning=True)[1]
    right_triangle = read_geometry(_sample('44404')['target_text'])
    assert right_triangle.check_step('∠B=∠E=40°', set())[0] is False
    assert not right_triangle.check_step('RHA합동', set(), require_reasoning=True)[1]
    prism = _sample('11777')['target_text'].partition(VISUAL_CONDITIONS_HEADING)[0]
    assert prepare_geometry(prism.strip())[0] is None
