"""Cross-check bank retrieval against the same image review used for tutoring."""

from copy import deepcopy
from hashlib import sha256
import json
import re
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field


METHOD = 'terra_visual_crosscheck'
POLICY = 'visual-type-crosscheck-v3'
REASONS = {
    'pending': '본문과 원본 그림을 함께 보고 학습 유형을 확인할 예정이에요.',
    'agreed': '본문·그림의 AI 유형 판단과 문제은행 유형 후보가 일치했어요.',
    'corrected': '본문과 자료를 다시 검토해 기존 후보 대신 맞는 문제은행 유형을 연결했어요.',
    'conflict': '그림을 보고 판단한 유형과 기존 분류 결과가 달라 유형 연결을 보류했어요.',
    'unmapped': '그림에서 판단한 개념에 맞는 문제은행 유형을 연결하지 못했어요.',
    'uncertain': '문제의 유형을 판단할 그림·본문 근거가 부족해 연결을 보류했어요.',
    'catalog_unavailable': '문제은행 유형 목록을 확인하지 못해 유형 연결을 보류했어요.',
}


class VisualClassification(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    status: Literal['ready', 'uncertain']
    representation: Literal['geometry', 'function_graph', 'scatterplot', 'statistics_chart',
                            'number_line', 'construction', 'table', 'mixed', 'other', 'text']
    grade: int | None = Field(ge=1, le=3)
    semester: int | None = Field(ge=1, le=2)
    unit_code: str | None = Field(pattern=r'^\d{2}$')
    concept_name: str = Field(min_length=1, max_length=120)
    task: str = Field(min_length=1, max_length=300)
    candidate_topic_code: str | None = Field(pattern=r'^\d{7}$')
    evidence: list[str] = Field(min_length=1, max_length=4)
    image_ids: list[str] = Field(min_length=1, max_length=8)


def has_curated_reference(problem):
    context = problem.get('learning_context') or {}
    bank = problem.get('bank_reference') or {}
    return bool(context.get('type_code') or
                (problem.get('input_confirmation_source') == 'problem_bank' and bank.get('type_code')))


def needs_visual_classification(problem):
    if problem.get('subject', 'mathematics') != 'mathematics' or has_curated_reference(problem):
        return False
    if problem.get('geometry_image'):
        return True
    package = problem.get('visual_problem_package') or {}
    if not package:
        return False  # Student handwriting alone does not change a text problem's type.
    assessment = package.get('visual_content_assessment') or {}
    if (assessment.get('content_type') == 'text_only'
            and assessment.get('vision_input_required') is False
            and not package.get('vision_input_required') and not package.get('visuals')):
        return False
    # A confirmed two-column table or plotted dataset supplies its own type.
    # Never discard a pending or conflicting cross-check from an existing session.
    if (problem.get('input_kind') == 'photo' and problem.get('target_text')
            and (problem.get('visual_context') or {}).get('confirmed_conditions')
            and (problem.get('type_match') or {}).get('method') != METHOD):
        from .problem_target import prepare_session_target
        from .text_fallback import confirmed_photo_data
        prepared = prepare_session_target(problem)
        if not prepared.clarification and confirmed_photo_data(problem, prepared.problem):
            return False
    return True


def original_reference(problem):
    reference = problem.get('type_match') or {}
    if reference.get('method') == METHOD:
        reference = reference.get('classifier_reference') or {}
    return deepcopy(reference)


def whole_input(problem):
    """Only a full question may share the submission's classification."""
    from .visual_context import VISUAL_CONDITIONS_HEADING
    if problem.get('target_choice_id') or problem.get('learning_context') or problem.get('bank_reference'):
        return False
    source = problem.get('source_text') or ''
    target = problem.get('target_input_text', problem.get('target_text', '')).strip()
    if not target:
        return False
    return target == source.strip() or (
        problem.get('input_kind') == 'photo' and target == source.partition(VISUAL_CONDITIONS_HEADING)[0].strip())


def classification_key(problem):
    """Keep student-confirmed conditions in the identity even when separated for solving."""
    from .visual_solver import input_key
    canonical = {**problem, 'target_input_text': problem['source_text']} if whole_input(problem) else problem
    key = input_key(canonical)
    selection = problem.get('visual_selection') or {}
    choice = problem.get('target_choice_id')
    if not choice and not selection.get('choices'):
        return key
    # A selected table or figure can supply conditions outside content_text.
    bound = [key, choice, selection.get('choices'), (problem.get('visual_context') or {}).get('confirmed_conditions')]
    return sha256(json.dumps(bound, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def matches_review(problem, reference):
    check = (reference or {}).get('crosscheck') or {}
    return ((reference or {}).get('method') == METHOD and check.get('policy_version') == POLICY
            and check.get('input_key') == classification_key(problem))


def _reference(problem, status, *, selected=None, scope=None):
    original = original_reference(problem)
    return {
        'method': METHOD, 'status': 'classified' if selected else 'needs_review',
        'is_provisional': True, 'selected_type': selected, 'scope': scope,
        'candidates': ([{**selected, 'scope':scope}] if selected else []),
        'classifier_reference': original,
        'crosscheck': {'policy_version': POLICY, 'status': status, 'verified': False,
                      'input_key': classification_key(problem)},
        'reasons': [REASONS[status]],
    }


def reference_for_problem(problem):
    if not needs_visual_classification(problem):
        reference = problem.get('type_match')
        if has_curated_reference(problem) and (reference or {}).get('method') == METHOD:
            return original_reference(problem) or None
        return reference
    reference = problem.get('type_match') or {}
    if matches_review(problem, reference):
        return reference
    return _reference(problem, 'pending')


def classification_blocked(problem, reference=None):
    if has_curated_reference(problem):
        return False
    reference = reference if reference is not None else reference_for_problem(problem)
    needs_image = needs_visual_classification(problem)
    if not needs_image and (reference or {}).get('method') != METHOD:
        return False
    check = (reference or {}).get('crosscheck') or {}
    if (needs_image or problem.get('target_text')) and not matches_review(problem, reference):
        return True
    return check.get('policy_version') != POLICY or check.get('status') not in {'agreed', 'corrected'}


def with_saved_classification(problem, state):
    """Keep frozen problem JSON immutable; the version-bound review lives in state."""
    if not needs_visual_classification(problem):
        reference = reference_for_problem(problem)
        return {**problem, 'type_match': reference} if reference != problem.get('type_match') else problem
    from .visual_solver import input_key
    updated = deepcopy(problem)
    review = state.get('_visual_type_review') or {}
    reference = review.get('type_match') or {}
    if review.get('input_key') == input_key(problem) and matches_review(problem, reference):
        updated['type_match'] = deepcopy(reference)
    else:
        updated['type_match'] = reference_for_problem(problem)
    return updated


def classification_context(problem, matcher=None, *, force=False):
    """Only server-owned catalog entries may be chosen; no answers or reference text."""
    if not force and not needs_visual_classification(problem):
        return None
    reference = original_reference(problem)
    choices = [reference.get('selected_type'), *reference.get('candidates', [])]
    catalog, scopes = dict(getattr(matcher, 'catalog', {})), dict(getattr(matcher, 'scopes', {}))
    if catalog and scopes and not any('산점도' in name or '상관관계' in name for name in catalog.values()):
        from .learning_catalog import scatterplot_type_options
        for code, name, unit in scatterplot_type_options():
            # Preserve imported metadata on collisions; never rename a bank type.
            if code in catalog:
                continue
            scope = next((value for value in scopes.values()
                          if tuple(value.get(key) for key in ('grade', 'semester', 'unit_code')) == unit), None)
            if scope is not None:
                catalog[code], scopes[code] = name, dict(scope)
    catalog_types = [{'source_topic_code': code, 'source_topic_name': name, 'scope': dict(scopes[code])}
                     for code, name in catalog.items() if code in scopes]
    options = {}
    for choice in choices:
        code = (choice or {}).get('source_topic_code')
        if code in catalog and code in scopes:
            options[code] = {'source_topic_code': code, 'source_topic_name': catalog[code],
                             'scope': dict(scopes[code])}
    # Expand relevant catalog metadata before the model call; a wrong top three
    # must not be the only choices offered to the reviewer.
    related = catalog_candidates(problem.get('target_text', ''), catalog_types)
    for item in related:
        options[item['source_topic_code']] = item
    units = {tuple(scope.get(key) for key in ('grade', 'semester', 'unit_code')): dict(scope)
             for scope in scopes.values()}
    return {'policy_version': POLICY, 'catalog_available': bool(catalog and scopes),
            'candidate_types': list(options.values())[:16], 'unit_options': list(units.values()),
            '_catalog_types': catalog_types,
            'catalog_version': getattr(matcher, 'data_version', None),
            'instruction': '먼저 본문과 문제 이미지로 개념·물음을 판단하고, 맞는 후보가 없으면 유형 코드는 null로 두세요.'}


def _solids(text):
    """Keep a sphere distinct from 구하다, 반구 and generic 입체도형."""
    shapes = set(re.findall(r'원기둥|원뿔|각기둥|각뿔|육면체|반구', text))
    if re.search(r'쇠공|고무공|(?<![가-힣])(?:공|구)(?=$|[^가-힣]|와|의|는|가|를|에|로|인|을|이)', text):
        shapes.add('구')
    return shapes


class _SolidFit(NamedTuple):
    outer: str | None
    shapes: set[str]

    def matches(self, name):
        if not self.outer or len(self.shapes) != 2:
            return False
        topic = _solid_fit(name)
        return self.outer == topic.outer and self.shapes <= topic.shapes


def _solid_fit(text):
    """Return the enclosing body and the solids. Reversing the fit changes the task."""
    if not re.search(r'꼭\s*맞(?:게|는|아|도록|는다)', text) or re.search(r'맞게\s*들어가지\s*않', text):
        return _SolidFit(None, set())
    outer = re.search(r'(원기둥|원뿔|각기둥|각뿔|육면체|반구|(?<![가-힣])구)'
                      r'\s*(?:모양\s*(?:의\s*)?)?(?:그릇|용기|통)?\s*(?:안\s*)?에\s*꼭\s*맞', text)
    return _SolidFit(outer[1] if outer else None, _solids(text))


def catalog_candidates(description, entries, *, representation=None, scope=None):
    """Search server-owned names, using concept evidence rather than student answers."""
    compact = re.sub(r'\s+', '', description)
    terms = set(re.findall(r'[가-힣A-Za-z]{2,}', description))
    scatter = representation == 'scatterplot' or '산점도' in compact or '상관관계' in compact
    fitted = _solid_fit(description)
    ranked = []
    for item in entries:
        if scope and tuple(item['scope'].get(k) for k in ('grade', 'semester', 'unit_code')) != scope:
            continue
        name = re.sub(r'\s+', '', item['source_topic_name'])
        if scatter and not any(word in name for word in ('산점도', '상관관계')):
            continue
        words = set(re.findall(r'[가-힣A-Za-z]{2,}', item['source_topic_name']))
        score = (10 if name and name in compact else 0) + sum(2 for word in words & terms if word not in {'구하기', '문제'})
        if fitted.matches(item['source_topic_name']):
            score += 20
        if scatter: score += 5
        if score:
            ranked.append((score, item))
    return [item for _, item in sorted(ranked, key=lambda pair: (-pair[0], pair[1]['source_topic_code']))[:12]]


def reconcile_classification(problem, observation, context, *, image_ids, allow_text=False):
    """Agreement is an AI-supported reference, never proof of student mastery."""
    if observation is None:
        return _reference(problem, 'pending')
    if (observation.status != 'ready' or not observation.evidence
            or any(not value.strip() or len(value) > 500 for value in observation.evidence)
            or not set(observation.image_ids).issubset(image_ids)
            or not allow_text and not observation.image_ids):
        return _reference(problem, 'uncertain')
    scope_key = (observation.grade, observation.semester, observation.unit_code)
    if None in scope_key:
        return _reference(problem, 'uncertain')
    if not context or not context.get('catalog_available'):
        return _reference(problem, 'catalog_unavailable')
    entries = context.get('_catalog_types') or context.get('candidate_types', [])
    options = {item['source_topic_code']: item for item in entries}
    code = observation.candidate_topic_code
    original = (original_reference(problem).get('selected_type') or {}).get('source_topic_code')
    description = observation.concept_name + ' ' + observation.task
    fit = _solid_fit(problem.get('target_text', ''))
    if len(fit.shapes) >= 2 and (fit.outer or code is None):
        # A missing shortlist entry can be recovered from two agreeing sources.
        # Never silently replace an explicit conflicting choice from the reviewer.
        if observation.representation != 'geometry' or _solids(description) != fit.shapes:
            return _reference(problem, 'unmapped')
        retrieved = [item for item in entries
                     if tuple(item['scope'].get(k) for k in ('grade', 'semester', 'unit_code')) == scope_key
                     and fit.matches(item['source_topic_name'])]
        if code is not None and code not in {item['source_topic_code'] for item in retrieved}:
            return _reference(problem, 'conflict' if code in options else 'unmapped')
        if code is None:
            if len(retrieved) != 1:
                return _reference(problem, 'unmapped')
            code = retrieved[0]['source_topic_code']
    elif code is None:
        retrieved = catalog_candidates(description, entries, representation=observation.representation,
                                       scope=scope_key)
        if len(retrieved) != 1:
            return _reference(problem, 'unmapped')
        code = retrieved[0]['source_topic_code']
    candidate = options.get(code)
    if not candidate:
        return _reference(problem, 'unmapped')  # No invented IDs or names enter persistence.
    scope = candidate['scope']
    if scope_key != tuple(scope.get(key) for key in ('grade', 'semester', 'unit_code')):
        return _reference(problem, 'uncertain')
    if observation.representation == 'scatterplot' and not any(
            word in candidate['source_topic_name'] for word in ('산점도', '상관관계')):
        return _reference(problem, 'unmapped')
    return _reference(problem, 'corrected' if original and code != original else 'agreed', scope=deepcopy(scope), selected={
        'source_topic_code': code, 'source_topic_name': candidate['source_topic_name']})


def recover_unmapped_type(problem, state, get_catalog):
    """Reuse a bound Terra observation without retrying inference or changing the stored record."""
    from app.ocr.problem_package import solver_image_assets
    from .solver_config import TERRA_MODEL
    from .visual_solver import input_key

    review = state.get('_visual_type_review') or {}
    reference = problem.get('type_match') or {}
    check = reference.get('crosscheck') or {}
    if (check.get('status') != 'unmapped' or reference.get('selected_type')
            or review.get('type_match') != reference or review.get('model') != TERRA_MODEL
            or not review.get('attempted') or not problem.get('visual_problem_package')
            or problem.get('input_kind') != 'photo' or not problem.get('target_confirmed')
            or problem.get('attempt_mode', 'practice') != 'practice' or not whole_input(problem)
            or not matches_review(problem, reference) or review.get('input_key') != input_key(problem)):
        return None
    fit = _solid_fit(problem.get('target_text', ''))
    if not fit.outer or len(fit.shapes) != 2:
        return None
    try:
        observation = VisualClassification.model_validate(review.get('observation'))
    except ValueError:
        return None
    scope = (observation.grade, observation.semester, observation.unit_code)
    summary = observation.model_dump(include={'concept_name', 'task', 'representation'})
    if (observation.status != 'ready' or observation.candidate_topic_code is not None
            or None in scope or check.get('observation') != summary):
        return None
    images = solver_image_assets(problem['visual_problem_package'])
    result = reconcile_classification(problem, observation, get_catalog(*scope),
                                      image_ids={image['id'] for image in images})
    if result.get('selected_type'):
        result['crosscheck']['observation'] = summary
        return result
    return None
