"""Opt-in performance events shared by recognition and tutoring. No content or user IDs."""

from contextlib import contextmanager
import json
import logging
import os
from time import monotonic

_LOG = logging.getLogger(__name__)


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
        emit({'client': 'api', 'flow': 'ocr-model', 'status': 'ok' if ok else 'incomplete',
              'ms': {'total': round((monotonic() - started) * 1000, 2)},
              'counts': {'generation_calls': 1, provider + '_calls': 1, 'failed_calls': int(not ok),
                         'estimated_api_cost_nanos': cost or 0, 'unpriced_calls': int(cost is None),
                         'reported_input_tokens': incoming if has_in else 0,
                         'reported_output_tokens': outgoing if has_out else 0,
                         'unreported_calls': int(not (has_in and has_out))}})
