# 합성 질문만 사용해 실제 학생 입력과 분리

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from time import monotonic
from unittest.mock import patch

from app.tutor.session_model import OpenAICompatibleTutorClient, TutorModelError
from app.tutor.session_service import POLICY_VERSION, run_turn
from app.tutor.telemetry import counters
from .evaluate_tutor import summarize

QUESTIONS = (
    '같은 항끼리 모으면 왜 계산이 쉬워져요?',
    '무조건 x항은 왼쪽으로 옮겨야 해요?',
    '이 방정식과 양팔저울은 무슨 관계예요?',
    '이항이 왜 가능한지 비유를 들어 설명해 줘',
)


def probe(n):
    start = monotonic()
    try:
        response = run_turn({'target_text': '4x+2=5x-1'}, {}, [],
                            {'intent': 'more_help', 'student_text': QUESTIONS[n], 'steps': []},
                            model_client=OpenAICompatibleTutorClient())['response']
        usage = response['usage']
        status = 'failed' if usage.get('failed_calls') or usage.get('queue_rejections') else response['source']
    except TutorModelError as error:
        usage = getattr(error, 'turn_usage', {})
        status = 'failed'
    return {'status': status, 'counts': counters(usage),
            'ms': {'total': round(1000*(monotonic()-start), 2),
                   **{key: round(1000*usage[key+'_seconds'], 2) for key in ('first_token', 'model_queue', 'model_request')
                      if usage.get(key+'_seconds') is not None}}}


def main():
    parser = ArgumentParser(description="로컬 Qwen의 동시 요청 처리와 토큰 사용량을 소규모로 점검")
    parser.add_argument('--workers', choices=(1, 2, 4), type=int, default=2)
    args = parser.parse_args()
    local = {'DIDGO_TUTOR_URL': 'http://127.0.0.1:8091/v1', 'DIDGO_TUTOR_MODEL': 'qwen3vl-4b-base-tutor',
             'DIDGO_TUTOR_PROFILE': 'standard', 'DIDGO_TUTOR_API_KEY': ''}
    start = monotonic()
    # 측정 중에만 로컬 모델 설정을 적용해 외부 모델 호출과 구분
    with patch.dict(os.environ, local), patch('app.tutor.text_fallback.configured_terra_timeout', return_value=None), \
            ThreadPoolExecutor(max_workers=args.workers) as pool:
        report = summarize(list(pool.map(probe, range(len(QUESTIONS)))))
    report.update(workers=args.workers, policy=POLICY_VERSION, wall_seconds=round(monotonic()-start, 3))
    print(json.dumps(report, indent=2))
    return int('failed' in report['statuses'] or report['counts']['generation_calls'] == 0)


if __name__ == '__main__':
    raise SystemExit(main())
