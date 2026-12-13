"""Question-specific frozen starts and reviewed form progressions for diagnostics."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from . import diagnostic, diagnostic_shapes

MANIFEST = Path(__file__).with_name('diagnostic_generation_bindings.json')
VERSION = 'diagnostic-template-binding-v2'
FAILURES = (OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError)


def checksum(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=4)
def _read_manifest(path, stamp):
    document = json.loads(Path(path).read_text(encoding='utf-8'))
    if document['schema_version'] != VERSION:
        raise ValueError('Unknown diagnostic binding version')
    return document


def manifest():
    return _read_manifest(str(MANIFEST), MANIFEST.stat().st_mtime_ns)


def _path(binding):
    if 'generated_path' in binding:
        return binding['generated_path']
    return manifest()['paths'][binding['path_id']]


def _bundle(path):
    return {'path': path, 'recipes': {ident: manifest()['recipes'][ident]
            for ident in path['stages'] if ident in manifest()['recipes']}}


def _binding(path_id, path, *, generated=False):
    result = {'schema_version': VERSION, 'path_id': path_id,
              'path_sha256': checksum(_bundle(path)), 'starting_level': path['starting_level']}
    if generated:
        result['generated_path'] = deepcopy(path)
    return result


def binding_for(item):
    """V1 records upgrade by exact reviewed ID+revision, never by reparsing prose."""
    entry = manifest()['questions'].get(item['id'])
    saved = item.get('generation_binding')
    if saved and saved.get('schema_version') == VERSION:
        binding = deepcopy(saved)
    elif entry and entry['question_version'] == item.get('version'):
        path = manifest()['paths'][entry['path_id']]
        binding = _binding(entry['path_id'], path)
    else:
        return None
    try:
        path = _path(binding)
        if (binding['path_sha256'] != checksum(_bundle(path))
                or binding['starting_level'] != path['starting_level']
                or path['type_code'] != item['type_code']
                or list(path['unit']) != list(item.get('unit', ()))
                or not 1 <= path['starting_level'] <= len(path['stages'])):
            return None
        return binding
    except FAILURES:
        return None


def attach(item):
    result = deepcopy(item)
    if binding := binding_for(item):
        result['generation_binding'] = binding
    return result


def final_answer(item):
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
    raise ValueError('No exact final answer')


def _graph(code):
    from . import adaptive_m1_foundations
    module = diagnostic.module_for(code)
    return (module or adaptive_m1_foundations).load_graph()


def _validate(recipe):
    graph = _graph(recipe['type_code'])
    node = graph['types'][recipe['type_code']]
    if checksum(node) != recipe['type_graph_sha256']:
        raise ValueError('Review path after graph/type mapping changes')
    if set(recipe['concept_ids']) != set(node['concept_ids']):
        raise ValueError('Path differs from topic mapping')
    if checksum(graph) != recipe['graph_sha256']:
        raise ValueError('Reviewed generator graph changed')
    from . import adaptive_m1_foundations
    known={c['concept_id'] for c in graph.get('concepts',[])}
    known.update(c['concept_id'] for c in adaptive_m1_foundations.load_graph()['concepts'])
    if not set(recipe['required_concept_ids'])<=known:
        raise ValueError('Missing concept required by the reviewed form')
    if recipe['kind'] == 'adaptive':
        module = diagnostic.module_for(recipe['type_code'])
        if (module is None or module.VERSION != recipe['generator_version']
                or module.__name__.rsplit('.',1)[-1] != recipe['generator']):
            raise ValueError('Generator version changed')
        return module
    if recipe['generator_version'] != diagnostic_shapes.VERSION:
        raise ValueError('Shape verifier changed')
    return None


def _seen_texts(module, items):
    result = []
    for item in items:
        try:
            if module.signature(item['target_text']) is not None:
                result.append(item['target_text'])
        except FAILURES:
            continue
    return result


def bank_fallback(origin, level, used, seed, bank_database):
    from . import learning_catalog as catalog
    try:
        index, error = catalog.recommendation_index(bank_database)
        if error:
            return None
        seen = [origin, *used]
        selection = catalog.CatalogSelection(index, used_ids=[i['id'] for i in seen],
            seen_questions=[{'target_text':i['target_text'],
                             'source_text':i.get('source_question_text','')} for i in seen])
        item, fresh, _ = selection.choose(type_code=origin['type_code'],
            source_text=origin.get('source_question_text',''), source_target=origin['target_text'],mode='practice')
        if (not item or not fresh or not diagnostic.supported(item)
                or diagnostic.fingerprint(item) in {diagnostic.fingerprint(i) for i in seen}):
            return None
        item=deepcopy(item)
        item['diagnostic_difficulty']={'requested_level':level,'effective_level':None,'basis':'same_type_bank_unrated'}
        item['concept_ids']=[c['concept_id'] for c in catalog.concept_cards(origin['type_code'])]
        return item
    except FAILURES:
        return None


def _draw(recipe, seed, seen):
    module = _validate(recipe)
    if module:
        # This is a saved reviewed profile, NOT profile(origin['target_text']).
        baseline = deepcopy(recipe['profile'])
        item = module.generate(code=recipe['type_code'], origin=baseline, previous=baseline,
            result='unknown', mode='practice', review_round=0,
            seen=_seen_texts(module, seen), seed=seed)
        if item:
            item = deepcopy(item)
            item['expected_answer'] = final_answer(item)
            item['adaptive']['required_concept_ids'] = recipe['required_concept_ids']
        return item
    text, answer, steps = diagnostic_shapes.draw(recipe['spec'], seed)
    ident = 'generated-diagnostic-shape:' + checksum([recipe['type_code'], text])[:24]
    return {'id': ident, 'source_question_id':ident, 'type_code':recipe['type_code'],
        'type_name':_graph(recipe['type_code'])['types'][recipe['type_code']]['name'],
        'unit':recipe['unit'], 'question_text':text, 'target_text':text, 'expected_answer':answer,
        'adaptive':{'version':diagnostic_shapes.VERSION, 'template_id':recipe['template_id'],
            'expected_answer':answer, 'example_solution':steps,
            'concept_ids':recipe['concept_ids'], 'required_concept_ids':recipe['required_concept_ids'],
            'decision':'reviewed_form_progression'}}


def supply(origin, level, used, seed, bank_database):
    from .level_test_supply import judge
    try:
        binding = binding_for(origin)
        if binding is None or type(level) is not int or level < 1:
            return None
        path = _path(binding)
        effective = min(level, len(path['stages']))
        stage_id = path['stages'][effective-1]
        recipe = path.get('generated_recipes', {}).get(stage_id) or manifest()['recipes'][stage_id]
        seen = [origin, *used]
        excluded_ids = {item['id'] for item in seen}
        excluded_keys = {diagnostic.fingerprint(item) for item in seen}
        for attempt in range(4 if recipe['kind']=='adaptive' else 64):
            try:
                item = _draw(recipe, f'{seed}:form:{stage_id}:{attempt}', seen)
                if (not item or item['id'] in excluded_ids
                        or diagnostic.fingerprint(item) in excluded_keys
                        or item['type_code'] != path['type_code']
                        or list(item['unit']) != list(path['unit'])
                        or judge(item, item['expected_answer']) != 'correct'):
                    continue
                item['level_test_generated'] = True
                item['generation_binding'] = binding
                item['concept_ids'] = list(recipe['concept_ids'])
                item['diagnostic_difficulty'] = {'requested_level':level, 'effective_level':effective,
                    'max_level':len(path['stages']),
                    'basis':'validated_template_profile', 'template_id':recipe['template_id'],
                    'starting_level':binding['starting_level'], 'at_ceiling':effective < level,
                    'form_label':recipe['label'], 'progression_version':VERSION,
                    'match_basis':'reviewed_structure_and_conditions_not_empirical_difficulty'}
                return item
            except FAILURES:
                continue
    except FAILURES:
        pass
    return None


def inherit_generated(candidate, anchor):
    """A generated test question starts from its actual already-verified profile."""
    binding = binding_for(anchor)
    metadata = candidate.get('adaptive', {})
    if not binding or not metadata.get('profile'):
        return None
    module = diagnostic.module_for(candidate['type_code'])
    if module is None or metadata.get('version') != module.VERSION:
        return None
    old_path = _path(binding)
    path = deepcopy(old_path)
    ident = 'generated-start:'+checksum([candidate['id'], metadata['profile']])[:24]
    recipe = {'kind':'adaptive', 'generator':module.__name__.rsplit('.',1)[-1],
        'generator_version':module.VERSION, 'template_id':metadata['template_id'],
        'type_code':candidate['type_code'], 'unit':list(candidate['unit']),
        'concept_ids':_graph(candidate['type_code'])['types'][candidate['type_code']]['concept_ids'],
        'type_graph_sha256':checksum(_graph(candidate['type_code'])['types'][candidate['type_code']]),
        'graph_sha256':checksum(_graph(candidate['type_code'])),
        'required_concept_ids':metadata.get('required_concept_ids',_graph(candidate['type_code'])['types'][candidate['type_code']]['concept_ids']),
        'profile':deepcopy(metadata['profile']), 'label':'해당 생성 문항과 같은 조건',
        'seed_text':candidate['target_text']}
    position = path['starting_level']-1
    path['stages'][position] = ident
    path['generated_recipes'] = {ident: recipe}
    return _binding('generated:'+candidate['id'], path, generated=True)
