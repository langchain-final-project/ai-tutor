"""승인/취소·중복 그룹·최신 버전·평가용 제외·권한·10개 집계를 확인한다."""

from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.db import ocr_training_reviews as reviews
from app.db.submissions import (create_photo_submission, save_ocr_result, create_initial_input_version,
    save_student_input_version, confirm_input_version, submission_connection)
from app.submission_api import create_submission_app


@pytest.fixture
def database(tmp_path):
    p = tmp_path/'reviews.sqlite3'
    with closing(sqlite3.connect(p)) as c:
        for name in ['001_problem_bank.sqlite.sql','002_problem_classification.sqlite.sql',
                     '004_problem_submissions.sqlite.sql','005_problem_ocr_jobs.sqlite.sql']:
            c.executescript((Path(__file__).resolve().parents[1]/'migrations'/name).read_text(encoding='utf-8'))
        reviews.ensure_training_review_schema(c)
    return p


@pytest.fixture
def manifest(tmp_path):
    p = tmp_path/'manifest.json'
    p.write_text(json.dumps({'samples': [dict(sample_id='held-out',group_id='exam-family',
        image_sha256='reserved-hash',label='05reserved_01.txt',split='test')]}), encoding='utf-8')
    return p


def sample(c, number=1, *, edited=True, confirmed=True, owner='A', filename='problem.png', crop=None, content_text=None):
    stream = BytesIO()
    with Image.new('RGB',(2,2),(number % 255, 0, 0)) as im:
        im.save(stream,format='PNG')
    ids = create_photo_submission(c, owner_id=owner, original_filename=filename,
                                 mime_type='image/png', image_content=stream.getvalue())
    sid = ids['submission_id']
    oid = save_ocr_result(c, uploaded_problem_id=ids['uploaded_problem_id'], model_name='qwen', pipeline_version='fixture',
                         result={'status':'needs_review','text':'wrong reading','selected_region':crop,'rotation_ccw':0})
    create_initial_input_version(c, submission_id=sid, owner_id=owner, ocr_result_id=oid)
    version = 1
    if edited:
        save_student_input_version(c,submission_id=sid,owner_id=owner,content_text=content_text or f'correct reading problem {chr(64+number)}',expected_version_number=1)
        version = 2
    if confirmed:
        confirm_input_version(c,submission_id=sid,owner_id=owner,expected_version_number=version)
    return sid, version


def approve(c, sid, version, manifest, group='book-u02-q10', owner='A'):
    return reviews.approve(c,sid,owner,expected_version=version,group_key=group,review_confirmed=True,manifest=manifest)


def test_explicit_approval_survives_reopen_and_can_be_revoked(database, manifest):
    with submission_connection(database) as c:
        sid,v = sample(c)
        assert reviews.review_state(c,sid,'A',manifest=manifest)['status']=='not_approved'
        state = approve(c,sid,v,manifest)
        assert state['status']=='approved'
        assert state['progress']['approved_problem_count']==1
        assert state['progress']['remaining']==9
        assert not state['progress']['automatic_training_enabled']
        assert approve(c,sid,v,manifest)['progress']['approved_problem_count']==1
    with submission_connection(database) as c:
        assert reviews.review_state(c,sid,'A',manifest=manifest)['status']=='approved'
        state = reviews.revoke(c,sid,'A',expected_version=v,manifest=manifest)
        assert state['progress']['approved_problem_count']==0


@pytest.mark.parametrize('edited,confirmed',[(False,True),(True,False)])
def test_unmodified_or_unconfirmed_data_is_ineligible(database,manifest,edited,confirmed):
    with submission_connection(database) as c:
        sid,v=sample(c,edited=edited,confirmed=confirmed)
        with pytest.raises(ValueError): approve(c,sid,v,manifest)
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==0


def test_rephotos_and_variants_share_one_manually_verified_group(database,manifest):
    with submission_connection(database) as c:
        for number in range(1,4):
            sid,v=sample(c,number)
            approve(c,sid,v,manifest,group='one-source-family')
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==1


def test_same_photo_cannot_be_counted_under_another_group(database,manifest):
    with submission_connection(database) as c:
        sid,v=sample(c)
        approve(c,sid,v,manifest,group='original-group')
        second,v2=sample(c)
        with pytest.raises(ValueError,match='original-group'): approve(c,second,v2,manifest,group='other-group')
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==1


def test_distinct_crops_of_one_page_can_be_distinct_problems(database,manifest):
    with submission_connection(database) as c:
        first,v=sample(c,crop={'image_size':[2,2],'bbox':[0,0,1,2]})
        second,v2=sample(c,crop={'image_size':[2,2],'bbox':[1,0,2,2]},content_text='a different second problem')
        approve(c,first,v,manifest,group='page-q1')
        approve(c,second,v2,manifest,group='page-q2')
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==2


def test_full_image_selection_and_original_image_are_same_photo_context(database,manifest):
    with submission_connection(database) as c:
        first,v=sample(c)
        second,v2=sample(c,crop={'image_size':[2,2],'bbox':[0,0,2,2]})
        approve(c,first,v,manifest,group='page-q1')
        with pytest.raises(ValueError): approve(c,second,v2,manifest,group='different-name')


def test_known_source_group_cannot_be_reassigned_and_reserved_hash_is_blocked(database,tmp_path):
    with submission_connection(database) as c:
        first,v=sample(c,filename='known.jpg')
        second,v2=sample(c,number=2,filename='renamed.jpg')
        sha=c.execute('SELECT image_sha256 FROM uploaded_problems p JOIN problem_submissions s ON s.uploaded_problem_id=p.id WHERE s.id=?',(second,)).fetchone()[0]
        m=tmp_path/'known.json'
        m.write_text(json.dumps({'samples':[
            dict(sample_id='known',group_id='known-family',image_sha256='train-hash',label='known.txt',split='train'),
            dict(sample_id='reserved',group_id='exam-family',image_sha256=sha,label='reserved.txt',split='validation')]}),encoding='utf-8')
        with pytest.raises(ValueError,match='known-family'): approve(c,first,v,m,group='different-key')
        assert approve(c,first,v,m,group='known-family')['progress']['approved_problem_count']==1
        with pytest.raises(ValueError,match='검증'): approve(c,second,v2,m,group='renamed-group')


def test_new_input_version_invalidates_old_approval(database,manifest):
    with submission_connection(database) as c:
        sid,v=sample(c)
        approve(c,sid,v,manifest)
        save_student_input_version(c,submission_id=sid,owner_id='A',content_text='new correction',expected_version_number=v)
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==0
        with pytest.raises(ValueError): approve(c,sid,v,manifest)
        confirm_input_version(c,submission_id=sid,owner_id='A',expected_version_number=3)
        assert reviews.review_state(c,sid,'A',manifest=manifest)['status']=='not_approved'
        assert approve(c,sid,3,manifest)['progress']['approved_problem_count']==1


@pytest.mark.parametrize('filename',['reserved_01.jpg','reserved_1.jpg'])
def test_held_out_filename_and_family_are_excluded(database,manifest,filename):
    with submission_connection(database) as c:
        sid,v=sample(c,filename=filename)
        with pytest.raises(ValueError,match='시험'): approve(c,sid,v,manifest)
        other,v2=sample(c,number=2)
        with pytest.raises(ValueError,match='시험'): approve(c,other,v2,manifest,group='exam-family')


def test_ten_distinct_approved_groups_reach_threshold_without_starting_training(database,manifest):
    with submission_connection(database) as c:
        for number in range(1,11):
            sid,v=sample(c,number)
            state=approve(c,sid,v,manifest,group=f'book-q{number}')
            assert state['progress']['ready_for_training_review']==(number==10)
        assert state['progress']['approved_problem_count']==10
        assert not state['progress']['automatic_training_enabled']
        assert not reviews.progress(c,threshold=50,manifest=manifest)['ready_for_training_review']


def test_changed_photo_context_is_not_counted_until_reviewed_again(database,manifest):
    with submission_connection(database) as c:
        sid,v=sample(c)
        approve(c,sid,v,manifest)
        c.execute("UPDATE problem_ocr_results SET raw_response_json=?",(json.dumps({'rotation_ccw':90}),))
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==0
        assert not reviews.review_state(c,sid,'A',manifest=manifest)['eligible']
        assert approve(c,sid,v,manifest)['progress']['approved_problem_count']==1


def test_already_used_reviews_are_not_counted_as_new_data(database,manifest):
    with submission_connection(database) as c:
        sid,v=sample(c)
        approve(c,sid,v,manifest)
        c.execute("UPDATE ocr_training_reviews SET used_in_training_at='2026-11-29T00:00:00Z'")
        assert reviews.progress(c,manifest=manifest)['approved_problem_count']==0


def test_student_confirmation_does_not_enqueue_legacy_sqlite_training(database,manifest,monkeypatch):
    monkeypatch.setenv('DIDGO_OCR_TRAINING_MANIFEST',str(manifest))
    with submission_connection(database) as c:
        sid,v=sample(c,confirmed=False)
    app=create_submission_app(database,dev_token='review-token',owner_id='A')
    headers={'Authorization':'Bearer review-token'}
    body={'expected_version_number':v,'content_text':'correct reading problem A'}
    endpoint=f'/submissions/{sid}/training-review'
    with TestClient(app) as client:
        assert client.get(endpoint,headers=headers).status_code==404
        assert client.post(endpoint+'/approve',headers=headers,json={}).status_code==404
        confirmed = client.post(f'/submissions/{sid}/confirm', headers=headers, json=body)
        assert confirmed.status_code == 200
        assert confirmed.json()['training_collection_available'] is False
        assert confirmed.json()['review_status'] == 'confirmed'
        assert client.get('/ocr-training/progress',headers=headers).status_code==404
    with submission_connection(database) as connection:
        assert connection.execute("SELECT count(*) FROM ocr_training_reviews").fetchone()[0] == 0


def test_startup_does_not_collect_legacy_sqlite_training_data(database,manifest,monkeypatch):
    monkeypatch.setenv('DIDGO_OCR_TRAINING_MANIFEST',str(manifest))
    with submission_connection(database) as c:
        sample(c)
        sample(c,2,edited=False)
        sample(c,3,confirmed=False)
    for _ in range(2):
        app=create_submission_app(database,dev_token='review-token',owner_id='A')
        with TestClient(app) as client:
            assert client.get('/ocr-training/progress',headers={'Authorization':'Bearer review-token'}).status_code==404
    with submission_connection(database) as connection:
        assert connection.execute("SELECT count(*) FROM ocr_training_reviews").fetchone()[0] == 0


def test_student_api_preserves_existing_legacy_approvals_without_exposing_them(database, manifest):
    with submission_connection(database) as db:
        sid, version = sample(db)
        approve(db, sid, version, manifest)
        approved = db.execute('SELECT * FROM ocr_training_reviews').fetchall()
        assert len(approved) == 1
    app = create_submission_app(database, dev_token='review-token', owner_id='A')
    headers = {'Authorization': 'Bearer review-token'}
    with TestClient(app) as client:
        endpoint = f'/submissions/{sid}'
        assert client.get(endpoint, headers=headers).json()['training_collection_available'] is False
        assert client.get(endpoint + '/training-review', headers=headers).status_code == 404
        revoked = client.post(endpoint + '/training-review/revoke', headers=headers,
                              json={'expected_version_number': version})
        assert revoked.status_code == 404
    with submission_connection(database) as db:
        assert db.execute('SELECT * FROM ocr_training_reviews').fetchall() == approved


def test_auto_collection_groups_renamed_rephotos_and_numeric_variants(database,manifest):
    with submission_connection(database) as c:
        for number in range(1,4):
            sid,v=sample(c,number,filename=f'photo_{number}.png',content_text=f'compute {number}+{number+1}')
            reviews.collect_confirmed(c,sid,'A',expected_version=v,manifest=manifest)
        assert reviews.progress(c,manifest=manifest)['collected_problem_count']==1


def test_reserved_body_shape_blocks_renamed_input(database,manifest):
    label=manifest.parent/'05reserved_01.txt'
    label.write_text('[본문과 선택지]\ncompute 2+3\n[표]\n없음',encoding='utf-8')
    with submission_connection(database) as c:
        sid,v=sample(c,filename='renamed.jpg',content_text='compute 8+9')
        reviews.collect_confirmed(c,sid,'A',expected_version=v,manifest=manifest)
        assert reviews.progress(c,manifest=manifest)['collected_problem_count']==0


def test_collection_failure_does_not_undo_student_confirmation(database,manifest,monkeypatch):
    monkeypatch.setenv('DIDGO_OCR_TRAINING_MANIFEST',str(manifest.parent/'missing.json'))
    with submission_connection(database) as c:
        sid,v=sample(c,confirmed=False)
    app=create_submission_app(database,dev_token='review-token',owner_id='A')
    with TestClient(app) as client:
        response=client.post(f'/submissions/{sid}/confirm',headers={'Authorization':'Bearer review-token'},
                             json={'expected_version_number':v,'content_text':'correct reading problem A'})
        assert response.status_code==200
        assert response.json()['review_status']=='confirmed'
