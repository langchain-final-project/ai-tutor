"""Opt-in performance events shared by recognition and tutoring. No content or user IDs."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
import logging
import os
from time import monotonic

_LOG = logging.getLogger(__name__)


@dataclass
class GenerationDispatch:
    """Direct clients send one generation. Budgeted clients opt into preflight."""
    sent: bool = True
    token_count: bool = False


_dispatch = ContextVar('model_dispatch', default=None)


@contextmanager
def track_dispatch():
    dispatch = GenerationDispatch()
    token = _dispatch.set(dispatch)
    try:
        yield dispatch
    finally:
        _dispatch.reset(token)


def start_preflight():
    dispatch = _dispatch.get() or GenerationDispatch()
    dispatch.sent = False
    return dispatch


def emit(sample):
    if os.getenv('DIDGO_PERF_LOG') == '1':
        # The default ASGI log level must not hide explicitly enabled measurements.
        _LOG.warning('[didgo.timing] %s', json.dumps(sample, separators=(',', ':')))


class StageTimer:
    def __init__(self, flow):
        self.flow = flow
        self.start = self.last = monotonic()
        self.ms = {}

    def mark(self, stage):
        now = monotonic()
        self.ms[stage] = round((now - self.last) * 1000, 2)
        self.last = now

    def sample(self, status):
        return {'client': 'api', 'flow': self.flow, 'status': status,
                'ms': {**self.ms, 'total': round((monotonic() - self.start) * 1000, 2)}}


@contextmanager
def recognition_call(provider):
    """Count OCR generation attempts, including retries, without inspecting the image."""
    entry = {}
    if os.getenv('DIDGO_PERF_LOG') != '1':
        yield entry
        return
    started = monotonic()
    try:
        with track_dispatch() as dispatch:
            yield entry
    finally:
        usage = entry.get('usage')
        usage = usage if isinstance(usage, dict) else {}
        incoming = usage.get('input_tokens', usage.get('prompt_tokens'))
        outgoing = usage.get('output_tokens', usage.get('completion_tokens'))
        has_in = type(incoming) is int and incoming >= 0
        has_out = type(outgoing) is int and outgoing >= 0
        ok = entry.get('complete') is True
        cost = None
        if provider in {'terra', 'sol'}:
            from app.ocr.terra_budget import TerraBudget
            cost = TerraBudget.estimate_nanos(usage, model={'terra': 'gpt-6.1-terra', 'sol': 'gpt-6.2-sol'}[provider])
        sent = int(dispatch.sent)
        emit({'client': 'api', 'flow': 'ocr-model', 'status': 'ok' if ok else 'incomplete',
              'ms': {'total': round((monotonic() - started) * 1000, 2)},
              'counts': {'model_attempts': 1, 'input_token_calls': int(dispatch.token_count),
                         'preflight_rejections': 1 - sent, 'generation_calls': sent,
                         provider + '_calls': sent, 'failed_calls': int(sent and not ok),
                         'estimated_api_cost_nanos': cost or 0, 'unpriced_calls': int(sent and cost is None),
                         'reported_input_tokens': incoming if has_in else 0,
                         'reported_output_tokens': outgoing if has_out else 0,
                         'unreported_calls': int(sent and not (has_in and has_out))}})
