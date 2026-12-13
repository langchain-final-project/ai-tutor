"""The visual reviewer can select existing authored types absent from the seed bank."""

from types import SimpleNamespace

from app.tutor import learning_catalog
from app.tutor.visual_classification import (
    VisualClassification, classification_context, reconcile_classification,
)


SCOPE = {'grade': 3, 'semester': 2, 'unit_code': '07', 'unit_name': '통계'}
GENERAL = '9207091'
NO_ASSOCIATION = '9207093'


def bank():
    return SimpleNamespace(catalog={'9207001': '평균 구하기'}, scopes={'9207001': SCOPE}, data_version='seed')


def problem():
    return {'target_text': '다음 보기의 산점도를 보고 양의 상관관계가 있는 산점도를 모두 찾으시오.',
            'geometry_image': {'question_id': 'source'}}


def test_existing_validated_authored_scatterplot_types_are_offered_without_answers():
    matcher = bank()
    context = classification_context(problem(), matcher)
    options = {row['source_topic_code']: row for row in context['candidate_types']}
    assert set(options) == {GENERAL, NO_ASSOCIATION}
    for code in options:
        assert options[code] == {'source_topic_code': code, 'source_topic_name': learning_catalog.TYPES[code].name,
                                 'scope': SCOPE}
    assert matcher.catalog == {'9207001': '평균 구하기'}
    assert set(matcher.scopes) == {'9207001'}


def test_scatterplot_observation_can_connect_to_existing_authored_type():
    value = problem()
    for code, concept in ((GENERAL, '양의 상관관계'), (NO_ASSOCIATION, '상관관계가 없는 산점도')):
        result = VisualClassification(status='ready', representation='scatterplot', grade=3, semester=2,
            unit_code='07', concept_name=concept, task=value['target_text'], candidate_topic_code=code,
            evidence=['보기의 점들이 나타내는 상관관계를 분류한다.'], image_ids=['source'])
        reference = reconcile_classification(value, result, classification_context(value, bank()), image_ids={'source'})
        assert reference['crosscheck']['status'] == 'agreed'
        assert reference['selected_type']['source_topic_code'] == code
        assert reference['scope'] == SCOPE
        assert reference['is_provisional'] is True


def test_invalid_or_missing_authored_questions_do_not_create_type_options(monkeypatch):
    monkeypatch.setattr(learning_catalog, '_authored_items', lambda entries, registered: iter(()))
    learning_catalog._scatterplot_type_options.cache_clear()
    try:
        assert learning_catalog.scatterplot_type_options() == ()
    finally:
        learning_catalog._scatterplot_type_options.cache_clear()


def test_existing_bank_codes_are_not_relabelled_as_authored_types():
    matcher = bank()
    matcher.catalog[GENERAL] = '표준편차 구하기'
    matcher.scopes[GENERAL] = SCOPE
    context = classification_context(problem(), matcher)
    all_types = {row['source_topic_code']: row for row in context['_catalog_types']}
    assert all_types[GENERAL]['source_topic_name'] == '표준편차 구하기'
    assert all_types[NO_ASSOCIATION]['source_topic_name'] == learning_catalog.TYPES[NO_ASSOCIATION].name
