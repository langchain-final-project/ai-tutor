"""확인 완료한 수정본의 자동 수집 현황. 학습·모델 교체는 실행하지 않는다."""

import os
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.db.submissions import submission_connection
from app.db import ocr_training_reviews as reviews


class ReviewVersion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version_number: int = Field(ge=1, strict=True)


def training_review_options():
    threshold = int(os.getenv('DIDGO_OCR_RETRAIN_MIN_SAMPLES', '10'))
    if not 1 <= threshold <= 100000:
        raise ValueError('DIDGO_OCR_RETRAIN_MIN_SAMPLES는 1~100000이어야 합니다.')
    return {'threshold': threshold, 'manifest': os.getenv('DIDGO_OCR_TRAINING_MANIFEST', str(reviews.DEFAULT_MANIFEST))}


def create_training_review_router(database, owner_dependency):
    router = APIRouter()
    options = training_review_options()
    threshold = options['threshold']

    @router.get('/submissions/{submission_id}/training-review')
    def read_review(submission_id: int, owner: Annotated[str, Depends(owner_dependency)]):
        with submission_connection(database) as connection:
            return reviews.review_state(connection, submission_id, owner, **options)

    @router.post('/submissions/{submission_id}/training-review/revoke')
    def revoke_review(submission_id: int, body: ReviewVersion, owner: Annotated[str, Depends(owner_dependency)]):
        with submission_connection(database, immediate=True) as connection:
            return reviews.revoke(connection, submission_id, owner, expected_version=body.expected_version_number, **options)

    @router.get('/ocr-training/progress')
    def read_progress(owner: Annotated[str, Depends(owner_dependency)]):
        with submission_connection(database) as connection:
            return reviews.progress(connection, threshold, manifest=options['manifest'])

    return router
