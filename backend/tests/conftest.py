# 개발자 유료 API 호출 없이 분류 대역을 명시해 검증

import pytest


@pytest.fixture(autouse=True)
def isolated_type_reviewer(monkeypatch):
    from app.tutor.type_fallback import TerraTypeReviewer

    def unavailable():
        raise RuntimeError('Type reviewer not configured in this test')

    monkeypatch.setattr(TerraTypeReviewer, 'from_env', staticmethod(unavailable))


@pytest.fixture
def approved_visual_type(monkeypatch, isolated_type_reviewer):
    # 검수 유형만 지정하고 실제 매칭·검증·경로 선택 로직 사용
    from app.tutor.unit_type_matcher import get_unit_matcher
    from app.tutor.type_fallback import TerraTypeReviewer, TypeObservation
    from app.tutor.visual_classification import classification_context

    def approve(type_code):
        bank = get_unit_matcher()
        # 운영 목록에 검수를 마친 자체 제작 그래프 문항도 포함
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
