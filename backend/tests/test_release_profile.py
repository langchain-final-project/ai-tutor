"""No GPU, credentials or real model files are required for release integrity checks."""
from hashlib import sha256
import json
import os
import sys
from unittest.mock import patch

import pytest

from app.ocr_jobs import configured_pipeline_version, configured_ocr_models
from scripts import check_release as profile


def test_release_profile_separates_ocr_cache_and_preserves_private_settings(monkeypatch):
    monkeypatch.setenv('DIDGO_OCR_PIPELINE', 'qwen-visual')
    monkeypatch.delenv('DIDGO_OCR_RELEASE', raising=False)
    previous = configured_pipeline_version()
    settings = {'DIDGO_QWEN_URL': 'http://localhost:8888/v1', 'DIDGO_QWEN_MODEL': 'old'}
    profile.configure_runtime(settings)
    assert settings['DIDGO_QWEN_URL'] == 'http://localhost:8888/v1'
    assert settings['DIDGO_TUTOR_MODEL'] != settings['DIDGO_QWEN_MODEL']
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert configured_ocr_models() == profile.LOCK['model']
    assert configured_pipeline_version() == previous + ':qwen-20261213-review12-v1'
    with monkeypatch.context() as changed:
        changed.setenv('DIDGO_QWEN_MODEL', 'legacy')
        with pytest.raises(ValueError):
            configured_pipeline_version()
    monkeypatch.setenv('DIDGO_OCR_RELEASE', 'previous')
    with pytest.raises(ValueError):
        configured_pipeline_version()


@pytest.mark.parametrize('previous', ['openai-compatible', 'ollama', 'openai'])
def test_team_release_uses_sol_for_tutoring_and_separates_ocr_credentials(monkeypatch, previous):
    from app.tutor.session_model import create_tutor_client
    from app.tutor.solver_text import SolverTextTutorClient
    settings = dict(DIDGO_TUTOR_PROVIDER=previous, DIDGO_QWEN_URL='http://127.0.0.1:8091/v1',
                    DIDGO_MODEL_SERVER_API_KEY='ocr-only', DIDGO_SOLVER_API_KEY='team-solver',
                    DIDGO_TUTOR_URL='http://localhost:11434', DIDGO_SOLVER_MODEL='gpt-6.1-terra')
    profile.configure_runtime(settings)
    assert settings['DIDGO_TUTOR_PROVIDER'] == 'openai'
    assert 'DIDGO_TUTOR_API_KEY' not in settings
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    client = create_tutor_client()
    assert isinstance(client, SolverTextTutorClient)
    assert client.model == 'gpt-6.2-sol'
    assert client.transport.api_key == 'team-solver'


def test_relative_paddle_paths_use_release_root_even_when_started_from_backend(monkeypatch, tmp_path):
    monkeypatch.setattr(profile, 'ROOT', tmp_path)
    settings = {'DIDGO_LAYOUT_MODEL_DIR': 'local/layout', 'DIDGO_ORIENTATION_MODEL_DIR': ' '}
    profile.configure_runtime(settings)
    assert settings['DIDGO_LAYOUT_MODEL_DIR'] == str(tmp_path / 'local/layout')
    assert 'DIDGO_ORIENTATION_MODEL_DIR' not in settings


def test_release_preflight_rejects_legacy_and_broken_urls():
    from scripts.run_student_api import release_endpoint
    for url in ('http://127.0.0.1:11434', 'http://host.docker.internal:18092/v1', '', 'http://host:invalid'):
        assert not release_endpoint(url)
    for url in ('http://127.0.0.1:8091/v1', 'http://ocr-models:8091/v1', 'https://model.example/v1'):
        assert release_endpoint(url)


@pytest.mark.parametrize('orientation,solver_key', [(True, ''), (False, 'fake-key'), (True, 'fake-key')])
def test_release_preflight_and_start_use_same_checks(monkeypatch, capsys, orientation, solver_key):
    from scripts import check_ocr_setup, run_student_api
    monkeypatch.setattr(run_student_api, 'load_dotenv', lambda *_: None)
    monkeypatch.setattr(check_ocr_setup, 'report',
                        lambda: {'checks': {'orientation_model_files_present': orientation}})
    args = ['run_student_api.py', '--release']
    monkeypatch.setattr(sys, 'argv', args + ['--check-only'])
    with patch.dict(os.environ, {'DIDGO_TERRA_API_KEY': 'fake-key', 'DIDGO_SOLVER_API_KEY': solver_key,
                                 'OPENAI_API_KEY': ''}, clear=True):
        ok = orientation and bool(solver_key)
        assert run_student_api.main() == int(not ok)
        out = capsys.readouterr().out
        assert 'fake-key' not in out
        state = json.loads(out)
        assert state['status'] == ('configuration_ok' if ok else 'configuration_incomplete')
        assert not state['model_identity_verified'] and not state['external_requests']
        if not ok:
            monkeypatch.setattr(sys, 'argv', args)
            with pytest.raises(SystemExit) as error:
                run_student_api.main()
            assert error.value.code == 2


def test_release_check_and_start_both_reject_r2_on_sqlite(monkeypatch, capsys):
    from scripts import check_ocr_setup, run_student_api
    monkeypatch.setattr(run_student_api, 'load_dotenv', lambda *_: None)
    monkeypatch.setattr(check_ocr_setup, 'report', lambda: {'checks': {}})
    settings = {'DIDGO_DATABASE': 'test.sqlite3', 'OPENAI_API_KEY': 'test-only',
                'DIDGO_STUDENT_R2_ENDPOINT': 'https://' + 'a' * 32 + '.r2.cloudflarestorage.com',
                'DIDGO_STUDENT_R2_BUCKET': 'unit-test', 'DIDGO_STUDENT_R2_ACCESS_KEY_ID': 'test-only',
                'DIDGO_STUDENT_R2_SECRET_ACCESS_KEY': 'test-only'}
    with patch.dict(os.environ, settings, clear=True):
        args = ['run_student_api.py', '--release']
        monkeypatch.setattr(sys, 'argv', args + ['--check-only'])
        assert run_student_api.main() == 1
        report = json.loads(capsys.readouterr().out)
        assert report['configuration_errors'] == ['r2_requires_postgresql']
        assert 'test-only' not in str(report)
        monkeypatch.setattr(sys, 'argv', args)
        with pytest.raises(SystemExit):
            run_student_api.main()


def make_artifact(path, field, monkeypatch):
    path.write_bytes(field.encode())
    monkeypatch.setitem(profile.LOCK, field, sha256(path.read_bytes()).hexdigest())


def test_finetuned_checkpoint_requires_matching_weights_and_training_config(tmp_path, monkeypatch):
    path = tmp_path / profile.LOCK['checkpoint']
    path.mkdir()
    monkeypatch.setitem(profile.LOCK, 'checkpoint_files_sha256', {'tokenizer.json': sha256(b'ok').hexdigest()})
    (path / 'tokenizer.json').write_bytes(b'ok')
    make_artifact(path / 'adapter_model.safetensors', 'adapter_sha256', monkeypatch)
    make_artifact(path / 'adapter_config.json', 'adapter_config_sha256', monkeypatch)
    make_artifact(tmp_path / 'run_config.json', 'run_config_sha256', monkeypatch)
    profile.verify_checkpoint(path)
    (path / 'adapter_model.safetensors').write_bytes(b'earlier checkpoint')
    with pytest.raises(ValueError, match='adapter_sha256'):
        profile.verify_checkpoint(path)


def test_hf_base_hashes_must_match_even_when_revision_metadata_matches(tmp_path, monkeypatch):
    monkeypatch.setitem(profile.LOCK, 'base_sha256', {'config.json': sha256(b'expected').hexdigest()})
    (tmp_path / 'config.json').write_bytes(b'other')
    with pytest.raises(ValueError, match='config.json'):
        profile.verify_base(tmp_path)


def test_mac_preset_prevents_double_application_and_swapped_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, 'ROOT', tmp_path)
    make_artifact(tmp_path / 'ocr', 'mac_q8_sha256', monkeypatch)
    make_artifact(tmp_path / 'vision', 'mac_mmproj_sha256', monkeypatch)
    make_artifact(tmp_path / 'base', 'mac_tutor_sha256', monkeypatch)
    path = tmp_path / 'models.ini'
    valid = ('version = 1\n[*]\nparallel = 1\n[qwen3vl-4b-ocr-lora]\nmodel = ocr\n'
             'mmproj = vision\n[qwen3vl-4b-base-tutor]\nmodel = base\n')
    path.write_text(valid)
    profile.verify_mac(path)
    path.write_text(valid + 'lora = old\n')
    with pytest.raises(ValueError, match='GGUF'):
        profile.verify_mac(path)
    path.write_text(valid.replace('model = base', 'model = ocr'))
    with pytest.raises(ValueError, match='mac_tutor_sha256'):
        profile.verify_mac(path)
    for extra in ('hf-repo = legacy', 'mmproj = vision', '[old]\nmodel = ocr', 'alias = legacy'):
        path.write_text(valid + extra + '\n')
        with pytest.raises(ValueError, match='GGUF'):
            profile.verify_mac(path)
