"""New classification tests use explicit fakes, never the developer's paid API."""

import pytest


@pytest.fixture(autouse=True)
def isolated_type_reviewer(monkeypatch):
    from app.tutor.type_fallback import TerraTypeReviewer

    def unavailable():
        raise RuntimeError('Type reviewer not configured in this test')

    monkeypatch.setattr(TerraTypeReviewer, 'from_env', staticmethod(unavailable))


@pytest.fixture
def approved_visual_type(monkeypatch, isolated_type_reviewer):
    """Opt in to a reviewed type, leaving matching, verification and routing real."""
    from app.tutor.unit_type_matcher import get_unit_matcher
    from app.tutor.type_fallback import TerraTypeReviewer, TypeObservation
    from app.tutor.visual_classification import classification_context

    def approve(type_code):
        bank = get_unit_matcher()
        # The production catalog also includes reviewed, authored graph items.
        catalog = classification_context({}, bank, force=True)['_catalog_types']
        item = next(option for option in catalog if option['source_topic_code'] == type_code)
        scope = item['scope']
        monkeypatch.setattr('app.submission_api.get_unit_matcher', lambda _: bank)

        class Reviewer:
            def classify(self, problem, context, images):
                return TypeObservation(status='ready', representation='mixed', grade=scope['grade'],
                    semester=scope['semester'], unit_code=scope['unit_code'], concept_name=item['source_topic_name'],
                    task='확인한 조건으로 문제 해결', candidate_topic_code=type_code,
                    evidence=['학생이 원본에서 확인한 조건'], image_ids=[image['id'] for image in images])

        monkeypatch.setattr(TerraTypeReviewer, 'from_env', staticmethod(Reviewer))
    return approve
