"""Pinned level-test templates; never infer generation parameters from an exam prompt.

This adapter belongs only to answer-only diagnostic learning. Tutor sessions and
scheduled reviews continue to use their existing providers and policies.
"""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from . import diagnostic

MANIFEST = Path(__file__).with_name('diagnostic_generation_bindings.json')
VERSION = 'diagnostic-template-binding-v1'
FAILURES = (OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError)


def checksum(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=4)
def _read_manifest(path, stamp):
    document = json.loads(Path(path).read_text(encoding='utf-8'))
    if document['schema_version'] != VERSION:
        raise ValueError('Unknown diagnostic template binding version')
    return document


def manifest():
    return _read_manifest(str(MANIFEST), MANIFEST.stat().st_mtime_ns)


def binding_for(item):
    """Resolve an exact reviewed question revision, or its server-saved binding.

    Old saved results resolve by ID+review hash, not by parsing their question.
    Unreviewed/new revisions remain bank-only until explicitly linked.
    """
    document = manifest()
    saved = item.get('generation_binding')
    if saved is not None:
        binding = deepcopy(saved)
    else:
        entry = document['questions'].get(item['id'])
        if not entry or entry['question_version'] != item.get('version'):
            return None
        recipe = document['recipes'][entry['recipe_id']]
        binding = {'schema_version': VERSION, 'recipe_id': entry['recipe_id'],
                   'recipe_sha256': checksum(recipe), 'starting_level': entry['starting_level']}
    recipe = document['recipes'].get(binding.get('recipe_id'))
    if (not recipe or binding.get('schema_version') != VERSION
            or binding.get('recipe_sha256') != checksum(recipe)
            or recipe['type_code'] != item['type_code']
            or list(recipe['unit']) != list(item.get('unit', ()))
            or type(binding.get('starting_level')) is not int
            or not 1 <= binding['starting_level'] <= 32):
        return None
    return binding


def attach(item):
    """Snapshot the reviewed binding inside the server's question record."""
    result = deepcopy(item)
    if binding := binding_for(item):
        result['generation_binding'] = binding
    return result


def final_answer(item):
    """Convert a verified numeric last step (e.g. 4+5=9) to answer-only 9."""
    from .level_test_supply import judge
    from .step_verifier import expression_value
    answer = item['adaptive']['expected_answer']
    if judge({**item, 'expected_answer': answer}, answer) == 'correct':
        return answer
    if answer.count('=') == 1:
        left, right = answer.split('=')
        if expression_value(left, '') == expression_value(right, ''):
            if judge({**item, 'expected_answer': right}, right) == 'correct':
                return right.strip()
    raise ValueError('Generator has no usable exact final answer')


def _baseline(recipe_json):
    recipe = json.loads(recipe_json)
    module = diagnostic.module_for(recipe['type_code'])
    if (module is None or module.__name__.rsplit('.', 1)[-1] != recipe['generator']
            or module.VERSION != recipe['generator_version']):
        raise ValueError('Generator does not match pinned recipe')
    graph = module.load_graph()
    node = graph['types'][recipe['type_code']]
    template = graph['templates'][recipe['template_id']]
    if (recipe['template_id'] not in node['template_ids']
            or checksum(template) != recipe['template_sha256']
            or set(node['concept_ids']) != set(recipe['concept_ids'])):
        raise ValueError('Template or concept mapping changed; review binding again')
    profile = module.profile(recipe['seed_text'], recipe['type_code'])
    if not profile:
        raise ValueError('Reviewed template seed has no validated profile')
    return profile


def bank_fallback(origin, level, used, seed, bank_database):
    """Keep the existing same-type catalog safety net without profiling the source."""
    from . import learning_catalog as catalog
    try:
        index, error = catalog.recommendation_index(bank_database)
        if error:
            return None
        seen = [origin, *used]
        selection = catalog.CatalogSelection(index, used_ids=[i['id'] for i in seen],
            seen_questions=[{'target_text': i['target_text'],
                             'source_text': i.get('source_question_text', '')} for i in seen])
        item, fresh, _ = selection.choose(type_code=origin['type_code'],
            source_text=origin.get('source_question_text', ''),
            source_target=origin['target_text'], mode='practice')
        if (not item or not fresh or not diagnostic.supported(item)
                or diagnostic.fingerprint(item) in {diagnostic.fingerprint(i) for i in seen}):
            return None
        item = deepcopy(item)
        item['diagnostic_difficulty'] = {'requested_level': level, 'effective_level': None,
                                        'basis': 'same_type_bank_unrated'}
        item['concept_ids'] = [c['concept_id'] for c in catalog.concept_cards(origin['type_code'])]
        return item
    except FAILURES:
        return None


def _seen_texts(module, items):
    """Some exam prose has no generator signature. Still deduplicate it below.

    No source profile/parameter inference occurs here: signatures only exclude
    already exposed mathematical content, across all types and assessments.
    """
    result = []
    for item in items:
        try:
            if module.signature(item['target_text']) is not None:
                result.append(item['target_text'])
        except FAILURES:
            continue
    return result


def supply(origin, level, used, seed, bank_database):
    """Generate a fresh exact-checked item from the pinned baseline and rung.

    No binding/invalid recipe => None, allowing the existing approved bank
    fallback. A bank question never receives an invented calibrated level.
    """
    from .level_test_supply import judge
    try:
        binding = binding_for(origin)
        if binding is None or type(level) is not int or level < 1:
            return None
        recipe = manifest()['recipes'][binding['recipe_id']]
        module = diagnostic.module_for(recipe['type_code'])
        # load_graph also checks today's concept inventory even with a cached seed.
        module.load_graph()
        baseline = deepcopy(_baseline(json.dumps(recipe, ensure_ascii=False, sort_keys=True)))
        chosen, effective = deepcopy(baseline), 1
        for rung in range(min(level, 32) - 1):
            raised, _ = module.policy(baseline, chosen, 'independent', 'practice', 0)
            if raised == chosen:
                break
            preview = module.generate(code=recipe['type_code'], origin=baseline, previous=chosen,
                result='independent', mode='practice', review_round=0, seen=[],
                seed=f"{binding['recipe_sha256']}:{rung}")
            if preview is None:
                break  # validated ceiling; do not label an unverified rung as harder
            chosen = deepcopy(preview['adaptive']['profile'])
            effective += 1
        seen = [origin, *used]
        excluded_ids = {item['id'] for item in seen}
        excluded_keys = {diagnostic.fingerprint(item) for item in seen}
        texts = _seen_texts(module, seen)
        for attempt in range(4):
            item = module.generate(code=recipe['type_code'], origin=baseline, previous=chosen,
                result='unknown', mode='practice', review_round=0, seen=texts,
                seed=f'{seed}:bound:{attempt}')
            if item is None:
                continue
            if (item['id'] in excluded_ids or diagnostic.fingerprint(item) in excluded_keys
                    or item['type_code'] != recipe['type_code']
                    or list(item['unit']) != recipe['unit']
                    or item['adaptive']['template_id'] != recipe['template_id']):
                continue
            item = deepcopy(item)
            # Generators already verify these answers/proof steps using exact math.
            try:
                item['expected_answer'] = final_answer(item)
            except (ValueError, ArithmeticError):
                continue
            if judge(item, item['expected_answer']) != 'correct':
                continue
            item['level_test_generated'] = True
            item['concept_ids'] = list(recipe['concept_ids'])
            item['generation_binding'] = binding
            item['diagnostic_difficulty'] = {'requested_level': level, 'effective_level': effective,
                'basis': 'validated_template_profile', 'template_id': recipe['template_id'],
                'starting_level': binding['starting_level'], 'at_ceiling': effective < level}
            return item
    except FAILURES:
        return None
    return None
