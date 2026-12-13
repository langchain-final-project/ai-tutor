"""Per-turn accounting and bounded provider concurrency. No student content is retained."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache, wraps
import os
from threading import BoundedSemaphore, Lock
from time import monotonic


class TutorModelError(RuntimeError):
    """모델 실패를 학생의 오답이나 성공한 힌트로 저장하지 않기 위한 오류."""


class ModelBusy(TutorModelError):
    """No provider slot was available within the queue budget."""


@dataclass
class _Attempt:
    provider: str
    queue: float = 0
    elapsed: float = 0
    failed: bool = True
    rejected: bool = False
    incoming: int | None = None
    outgoing: int | None = None


# LangGraph propagates the request context to synchronous nodes. Never share a
# counter between concurrent students or save prompts in an analytics object.
_attempts = ContextVar('tutor_attempts', default=None)
_current = ContextVar('current_generation', default=None)
_init_lock = Lock()


@lru_cache(maxsize=3)
def _slots(provider):
    # Limits are per API process. Configure before starting the server.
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
    """Bound only remote generation. Local checks and cache hits never wait here."""
    # lru_cache can initialize twice on the first concurrent cache miss.
    with _init_lock:
        slots = _slots(provider)
    attempt = _current.get()
    started = monotonic()
    # Shorter than the reservation grace period, including a possible second hint.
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
    """Keep provider usage even when a truncated or invalid response is rejected."""
    attempt = _current.get()
    if attempt is not None:
        if _count(incoming) is not None:
            attempt.incoming = incoming
        if _count(outgoing) is not None:
            attempt.outgoing = outgoing


def measured_generate(provider, client, *args):
    """Count each generation, including a rejected explanation or a retry."""
    if getattr(client, 'model', None) == 'gpt-6.2-sol':
        provider = 'sol'
    attempt = _Attempt(provider)
    calls = _attempts.get()
    if calls is not None:
        calls.append(attempt)
    token = _current.set(attempt)
    started = monotonic()
    try:
        result = client.generate(*args)
        usage = result.get('usage') or {}
        record_tokens(usage.get('input_tokens'), usage.get('output_tokens'))
        attempt.failed = False
        return result
    finally:
        attempt.elapsed = monotonic() - started
        _current.reset(token)


def summarize_calls(attempts):
    calls = [call for call in attempts if not call.rejected]
    incoming = sum(c.incoming or 0 for c in calls)
    outgoing = sum(c.outgoing or 0 for c in calls)
    missing_in = any(c.incoming is None for c in calls)
    missing_out = any(c.outgoing is None for c in calls)
    return {
        'generation_calls': len(calls),
        'tutor_calls': sum(c.provider == 'tutor' for c in calls),
        'sol_calls': sum(c.provider == 'sol' for c in calls),
        'terra_calls': sum(c.provider == 'terra' for c in calls),
        'failed_calls': sum(c.failed for c in calls),
        'queue_rejections': len(attempts) - len(calls),
        'model_queue_seconds': round(sum(c.queue for c in attempts), 4),
        'model_request_seconds': round(sum(c.elapsed - c.queue for c in calls), 4),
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
