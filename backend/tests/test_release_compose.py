# 데몬·DB·모델 서버 접속 없이 배포 구성 검사
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from scripts.check_release import LOCK, ROOT, configure_runtime


def compose(tmp_path, *files, **settings):
    docker = shutil.which('docker')
    if not docker or not (ROOT / 'compose.yaml').is_file():
        pytest.skip('Run deployment checks from the source checkout with Docker Compose')
    environment = {key: os.environ[key] for key in ('HOME', 'PATH', 'SystemRoot', 'ProgramFiles')
                   if key in os.environ}
    if subprocess.run([docker, 'compose', 'version'], env=environment, capture_output=True, timeout=10).returncode:
        pytest.skip('Docker Compose is unavailable')
    empty = tmp_path / 'empty.env'
    empty.touch()
    # 실제 .env가 있어도 테스트용 값만 환경 변수로 치환
    environment.update(DIDGO_MODEL_SERVER_API_KEY='fixture', DIDGO_TUTOR_URL='http://localhost:11434',
                       DIDGO_OCR_PIPELINE='qwen-omniedu', DIDGO_TUTOR_PROVIDER='ollama',
                       DIDGO_QWEN_CHECKPOINT='legacy', DIDGO_QWEN_MODEL='legacy')
    environment.update(settings)
    command = [docker, 'compose', '--env-file', str(empty), '--project-name', 'unit-test']
    for filename in files:
        command.extend(['-f', filename])
    result = subprocess.run(command + ['config', '--format', 'json'], cwd=ROOT, capture_output=True,
                            env=environment, timeout=15, check=True)
    return json.loads(result.stdout)['services']


@pytest.mark.parametrize('profile', ['compose.release.yaml', 'compose.solution-flow.yaml'])
def test_optional_question_archives_are_mounted_read_only(tmp_path, profile):
    folder = tmp_path / '문제 데이터'
    service = compose(tmp_path, 'compose.yaml', profile, 'compose.bank-assets.yaml',
                      DIDGO_DATASET_ROOT=str(folder))['api']
    target = service['environment']['DIDGO_DATASET_ROOT']
    mount, = (volume for volume in service['volumes'] if volume['target'] == target)
    assert Path(mount['source']) == folder
    assert mount['read_only'] and not mount.get('bind', {}).get('create_host_path')


def test_model_image_requires_verified_weights_and_can_only_read_mounted_artifacts(tmp_path):
    service = compose(tmp_path, 'compose.models.release.yaml')['ocr-models']
    image = (ROOT / service['build']['dockerfile']).read_text()
    assert 'COPY backend/ocr_release.json' in image and 'COPY backend/scripts/check_release.py' in image
    assert '--release' in service['entrypoint']
    assert '--release' not in image.split('ENTRYPOINT')[-1]
    assert set(service['command']) == {'--host', '0.0.0.0', '--port', '8091'}
    assert 'DIDGO_QWEN_CHECKPOINT' not in service['environment']
    assert service['ports'][0]['host_ip'] == '127.0.0.1'
    assert {v['target'] for v in service['volumes']} == {
        service['environment']['DIDGO_QWEN_MODEL_DIR'], '/app/.venv/ocr-deploy'}
    assert all(v['read_only'] and not v.get('bind', {}).get('create_host_path') for v in service['volumes'])


@pytest.mark.parametrize('url', ['http://host.docker.internal:8091/v1', 'http://ocr-models:8091/v1'])
def test_release_student_api_uses_team_solver_and_qwen_ocr(tmp_path, url):
    settings = {'DIDGO_DOCKER_MODEL_URL': url, 'DIDGO_PERF_LOG': '1'} if 'ocr-models' in url else {}
    services = compose(tmp_path, 'compose.yaml', 'compose.release.yaml',
                       NEON_DATABASE_URL='postgresql://fixture', **settings)
    service = services['api']
    assert services['solution-flow-init']['command'][2] == 'scripts/setup_solution_flow.py'
    assert service['command'] == ['python', '-B', 'scripts/run_student_api.py', '--release',
                                  '--host', '0.0.0.0', '--port', '8000']
    assert service['build']['dockerfile'] == 'backend/Dockerfile'
    environment = service['environment']
    assert environment['NEON_DATABASE_URL'] == 'postgresql://fixture'
    assert environment['DIDGO_TYPE_BANK_DATABASE'] == ''
    assert environment['DIDGO_QWEN_URL'] == url
    assert environment['DIDGO_PERF_LOG'] == settings.get('DIDGO_PERF_LOG', '0')
    assert environment['DIDGO_MODEL_SERVER_API_KEY'] == 'fixture'
    assert not LOCK['runtime'].keys() & environment.keys()
    configure_runtime(environment)
    assert environment['DIDGO_TUTOR_PROVIDER'] == 'openai'
    assert environment['DIDGO_SOLVER_MODEL'] == 'gpt-6.2-sol'
    assert environment['DIDGO_TERRA_MODEL'] == 'gpt-6.1-terra'
    assert environment['DIDGO_VISION_PROVIDER'] == 'solver'
    assert environment['DIDGO_OCR_RELEASE'] == LOCK['release']
    for key in ('DIDGO_ORIENTATION_MODEL_DIR', 'DIDGO_LAYOUT_MODEL_DIR'):
        volume = next(v for v in service['volumes'] if v['target'] == environment[key])
        assert volume['read_only'] and not volume.get('bind', {}).get('create_host_path')
    assert Path(environment['DIDGO_TERRA_BUDGET_PATH']).parent == Path('/var/lib/didgo-solution')


@pytest.mark.parametrize(('overlay', 'pipeline'), [
    ('compose.local-mac.yaml', 'qwen-omniedu'), ('compose.ocr-terra.yaml', 'qwen-terra')])
def test_legacy_experiments_are_explicit_and_cannot_claim_release_identity(tmp_path, overlay, pipeline):
    services = compose(tmp_path, 'compose.yaml', 'compose.solution-flow.yaml', overlay,
                       DIDGO_LAYOUT_MODEL_DIR='./test-doclayout')
    api = services['api']
    assert '--release' not in api['command']
    assert api['environment']['DIDGO_OCR_PIPELINE'] == pipeline
    assert 'DIDGO_OCR_RELEASE' not in api['environment']
    if overlay == 'compose.local-mac.yaml':
        for name in ('api', 'solution-flow-init'):
            build = services[name]['build']
            assert Path(build['context']) == ROOT
            assert 'dockerfile_inline' in build and 'dockerfile' not in build
