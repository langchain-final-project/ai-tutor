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
