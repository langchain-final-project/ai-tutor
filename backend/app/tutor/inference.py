# 대화 차례별 사용량 집계와 제공자별 동시 요청 제한, 학생 입력은 저장 제외

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache, wraps
import os
from threading import BoundedSemaphore, Lock
from time import monotonic

from app.performance import track_dispatch


class TutorModelError(RuntimeError):
    # 모델 실패를 학생 오답이나 성공한 힌트로 기록하지 않기 위한 예외
    pass


class ModelBusy(TutorModelError):
    # 대기 제한 시간 안에 모델 동시 실행 한도에 여유가 생기지 않은 경우
    pass


@dataclass
class _Attempt:
    provider: str
    queue: float = 0
    elapsed: float = 0
    failed: bool = True
    rejected: bool = False
    sent: bool = False
    token_count: bool = False
    incoming: int | None = None
    outgoing: int | None = None
    cost: int | None = None


# LangGraph의 동기 노드까지 전달되는 요청별 문맥 활용
# 동시 접속 학생별 집계 분리와 통계 객체의 프롬프트 저장 방지
_attempts = ContextVar('tutor_attempts', default=None)
_current = ContextVar('current_generation', default=None)
_init_lock = Lock()


@lru_cache(maxsize=3)
def _slots(provider):
    # API 프로세스별 한도이므로 서버 시작 전 설정 필요
    key = {'tutor': 'DIDGO_TUTOR_MAX_INFLIGHT', 'sol': 'DIDGO_SOLVER_MAX_INFLIGHT', 'terra': 'DIDGO_TERRA_MAX_INFLIGHT'}[provider]
    try:
        limit = int(os.getenv(key, '2'))
        if 1 <= limit <= 32:
            return BoundedSemaphore(limit)
    except ValueError:
        pass
    raise TutorModelError(f'{key} 설정은 1~32 사이의 정수여야 합니다.')


@contextmanager
def model_slot(provider, *, timeout=10):
    # 원격 생성에만 동시 요청 제한 적용, 로컬 검사와 캐시 조회는 대기 생략
    # 동시 첫 요청에서 lru_cache 초기화가 두 번 실행될 가능성 고려
    with _init_lock:
        slots = _slots(provider)
    attempt = _current.get()
    started = monotonic()
    # 두 번째 힌트를 포함해도 예약 유예 시간보다 짧게 제한
    acquired = slots.acquire(timeout=min(10, timeout))
    if attempt is not None:
        attempt.queue = monotonic() - started
        attempt.rejected = not acquired
    if not acquired:
        raise ModelBusy('튜터 요청이 많아요. 잠시 뒤 같은 요청으로 다시 시도해 주세요.')
    try:
        yield
    finally:
        slots.release()


def _count(value):
    return value if type(value) is int and value >= 0 else None


def record_tokens(incoming, outgoing):
    # 잘리거나 잘못된 응답을 폐기해도 제공자 사용량 유지
    attempt = _current.get()
    if attempt is not None:
        if _count(incoming) is not None:
            attempt.incoming = incoming
        if _count(outgoing) is not None:
            attempt.outgoing = outgoing


def record_usage(usage):
    if not isinstance(usage, dict):
        return
    record_tokens(usage.get('input_tokens'), usage.get('output_tokens'))
    attempt = _current.get()
    if attempt is not None and attempt.provider in {'terra', 'sol'}:
        from app.ocr.terra_budget import TerraBudget
        from .solver_config import SOL_MODEL, TERRA_MODEL
        model = SOL_MODEL if attempt.provider == 'sol' else TERRA_MODEL
        attempt.cost = TerraBudget.estimate_nanos(usage, model=model)


@contextmanager
def _generation(provider, *, flow='type-review'):
    attempt = _Attempt(provider)
    calls = _attempts.get()
    if calls is not None:
        calls.append(attempt)
    token = _current.set(attempt)
    started = monotonic()
    try:
        with track_dispatch() as dispatch:
            yield
            attempt.failed = False
    finally:
        attempt.elapsed = monotonic() - started
        attempt.sent = dispatch.sent and not attempt.rejected
        attempt.token_count = dispatch.token_count
        _current.reset(token)
        if calls is None:
            from app.performance import emit
            counts = summarize_calls([attempt])
            emit({'client': 'api', 'flow': flow, 'status': 'failed' if attempt.failed else 'ok',
                  'ms': {'total': round(attempt.elapsed * 1000, 2)}, 'counts': counts})


@contextmanager
def measured_reference(provider):
    # 일반 튜터 대화와 별도로 실행하는 사진 참고 도움
    with _generation(provider, flow='visual-help'), model_slot(provider):
        yield


def measured_classification(client, problem, context, images):
    with _generation('terra'), model_slot('terra'):
        return client.classify(problem, context, images)


def measured_generate(provider, client, *args):
    # 폐기한 설명과 재시도를 포함해 생성 요청별 사용량 집계
    model = getattr(client, 'model', None)
    provider = {'gpt-6.2-sol': 'sol', 'gpt-6.1-terra': 'terra'}.get(model, provider)
    with _generation(provider):
        value = client.generate(*args)
        record_usage(value.get('usage'))
        return value


def summarize_calls(attempts):
    calls = [call for call in attempts if call.sent]
    incoming = sum(c.incoming or 0 for c in calls)
    outgoing = sum(c.outgoing or 0 for c in calls)
    missing_in = any(c.incoming is None for c in calls)
    missing_out = any(c.outgoing is None for c in calls)
    return {
        'model_attempts': len(attempts),
        'input_token_calls': sum(c.token_count for c in attempts),
        'preflight_rejections': sum(not c.sent and not c.rejected for c in attempts),
        'generation_calls': len(calls),
        'tutor_calls': sum(c.provider == 'tutor' for c in calls),
        'sol_calls': sum(c.provider == 'sol' for c in calls),
        'terra_calls': sum(c.provider == 'terra' for c in calls),
        'estimated_api_cost_nanos': sum(c.cost or 0 for c in calls),
        'unpriced_calls': sum(c.cost is None for c in calls),
        'failed_calls': sum(c.failed for c in calls),
        'queue_rejections': sum(c.rejected for c in attempts),
        'model_queue_seconds': round(sum(c.queue for c in attempts), 4),
        'model_request_seconds': round(sum(c.elapsed - c.queue for c in attempts if not c.rejected), 4),
        'unreported_calls': sum(c.incoming is None or c.outgoing is None for c in calls),
        'reported_input_tokens': incoming, 'reported_output_tokens': outgoing,
        'input_tokens': None if missing_in else incoming,
        'output_tokens': None if missing_out else outgoing,
        'total_tokens': None if missing_in or missing_out else incoming + outgoing,
    }


def measure_turn(run):
    @wraps(run)
    def measured(*args, **kwargs):
        attempts = []
        token = _attempts.set(attempts)
        try:
            result = run(*args, **kwargs)
            if attempts:
                response = result['response']
                response['usage'] = {**(response.get('usage') or {}), **summarize_calls(attempts)}
            return result
        except TutorModelError as error:
            error.turn_usage = summarize_calls(attempts)
            raise
        finally:
            _attempts.reset(token)
    return measured
