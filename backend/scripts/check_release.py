"""Verify explicitly pinned weights before starting a release server, without network calls."""
import argparse
from configparser import ConfigParser
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LOCK = json.loads((ROOT / 'backend/ocr_release.json').read_text(encoding='utf-8'))
RELEASE = LOCK['release']
ARTIFACTS = ROOT / '.venv/ocr-deploy' / RELEASE
CHECKPOINT = ARTIFACTS / 'qwen' / LOCK['checkpoint']


def verify(path, field, hashes=LOCK):
    with path.open('rb') as file:
        actual = hashlib.file_digest(file, 'sha256').hexdigest()
    if actual != hashes[field]:
        raise ValueError(f'{RELEASE} 파일 해시 불일치 ({field})')


def verify_base(directory):
    for filename in LOCK['base_sha256']:
        verify(directory / filename, filename, LOCK['base_sha256'])


def verify_checkpoint(path):
    verify(path / 'adapter_model.safetensors', 'adapter_sha256')
    verify(path / 'adapter_config.json', 'adapter_config_sha256')
    verify(path.parent / 'run_config.json', 'run_config_sha256')
    for filename in LOCK['checkpoint_files_sha256']:
        verify(path / filename, filename, LOCK['checkpoint_files_sha256'])


def verify_mac(preset):
    models = ConfigParser(interpolation=None)
    with preset.open(encoding='utf-8') as stream:
        models.read_string("[preset]\n" + stream.read())
    ocr = models[LOCK['model']]
    tutor = models[LOCK['runtime']['DIDGO_TUTOR_MODEL']]
    if any('lora' in key for cfg in models.values() for key in cfg):
        raise ValueError('병합된 GGUF에 추가 어댑터를 적용할 수 없습니다.')
    verify(ROOT / ocr['model'], 'mac_q8_sha256')
    verify(ROOT / ocr['mmproj'], 'mac_mmproj_sha256')
    verify(ROOT / tutor['model'], 'mac_tutor_sha256')


def configure_runtime(environ):
    # Explicit release mode uses a single non-secret profile. URLs/keys stay local.
    environ.update(LOCK['runtime'])
    environ['DIDGO_OCR_RELEASE'] = RELEASE


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--mac-preset', type=Path)
    group.add_argument('--checkpoint', type=Path, default=CHECKPOINT)
    parser.add_argument('--base', type=Path, help='Also hash the original HF base before conversion')
    args = parser.parse_args()
    if args.base:
        verify_base(args.base)
    if args.mac_preset:
        verify_mac(args.mac_preset)
    else:
        verify_checkpoint(args.checkpoint)
    print(json.dumps({'release': RELEASE, 'verified': 'mac_gguf' if args.mac_preset else 'adapter',
                      'adapter_sha256': LOCK['adapter_sha256'], 'base_revision': LOCK['base_revision']}))
