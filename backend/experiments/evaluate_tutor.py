"""Evaluate the common tutor without network access or aggregate opt-in performance logs."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from math import ceil, isfinite
from pathlib import Path
import re
from time import monotonic
from unittest.mock import patch

from app.tutor.level_test import CURRICULUM_VERSION, MAJOR_UNITS
from app.tutor.qwen_tutor_prompt import QWEN_PROMPT_VERSION
from app.tutor.step_verifier import VERIFIER_VERSION
from app.tutor.session_service import POLICY_VERSION, run_turn
from app.tutor.telemetry import counters, verdict
from .tutor_curriculum import examples, problem, reference_work


_STAGES = {'total', 'prepare', 'upload', 'ocr', 'fetch', 'render', 'turn', 'handwriting', 'queue',
           'load', 'recognition', 'verify', 'visual', 'save', 'reserve', 'finish', 'snapshot',
           'model_request', 'model_queue', 'first_token'}


class NoProvider:
    def generate(self, *args):
        raise RuntimeError('Unexpected provider request in offline evaluation')


def cases(variants=6, authored=True):
    for n in range(1, variants + 1):
        for ex in examples(n):
            # A correct final answer must not mask an active incorrect step.
            key = f'{ex.unit}-{n}'
            wrong = (*ex.work[:-1], ex.wrong, ex.work[-1])
            yield key, ex, 'correct', ex.work
            yield key, ex, 'wrong', wrong
            yield key, ex, 'deleted', wrong
            yield key, ex, 'uncertain', wrong
    if authored:
        for key, ex in reference_work():
            yield key, ex, 'authored', ex.work


def evaluate(case):
    key, ex, kind, work = case
    suspect = len(ex.work)
    steps = [dict(id=str(i), text=line, state=kind if i == suspect and kind in {'uncertain', 'deleted'} else 'active')
             for i, line in enumerate(work, 1)]
    request = dict(intent='submit', student_text='', steps=steps)
    start = monotonic()
    row = dict(key=key, unit=ex.unit, kind=kind, ok=False)
    try:
        result = run_turn(problem(ex), {}, [], request, model_client=NoProvider(), visual_client=NoProvider())
        response = result['response']
        outcome, hold = verdict(response)
        checked = response['verification']
        expected = {'wrong': 'incorrect', 'uncertain': 'held'}.get(kind, 'correct')
        first = checked.get('first_error_step_id')
        ok = outcome == expected and result['state']['solved'] == (expected == 'correct')
        if kind == 'wrong':
            ok = ok and first == str(suspect)
        elif kind == 'uncertain':
            ok = ok and first is None and response['action'] == 'ask_confirmation'
        elif kind == 'deleted':
            ok = ok and checked['steps'][suspect-1].get('skipped') is True
        row.update(outcome=outcome, hold=hold, first=first, ok=ok, action=response['action'],
                   counts=counters(response.get('usage') or {}))
    except Exception as error:
        # Keep coverage and failures in the denominator even on a broken parser.
        row.update(outcome='error', error=type(error).__name__)
    row['ms'] = {'total': round((monotonic() - start)*1000, 3)}
    return row


def percentiles(values):
    ordered = sorted(values)
    if not ordered:
        return {'n': 0}
    return {'n': len(ordered), **{f'p{q}': ordered[ceil(len(ordered)*q/100)-1] for q in (50, 95)}}


def summarize(rows):
    times, by_status = defaultdict(list), defaultdict(list)
    counts, holds, outcomes, statuses = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        for key, duration in row['ms'].items():
            if key in _STAGES and type(duration) in (int, float) and 0 <= duration < 86400000 and isfinite(duration):
                times[key].append(duration)
                if key == 'total' and row.get('status'):
                    by_status[row['status']].append(duration)
        counts.update(counters(row.get('counts') or {}))
        if row.get('outcome'):
            outcomes[row['outcome']] += 1
        if row.get('hold'):
            holds[row['hold']] += 1
        if row.get('status'):
            statuses[row['status']] += 1
    return {'n': len(rows), 'outcomes': dict(outcomes), 'holds': dict(holds), 'statuses': dict(statuses),
            'held_pct': round(100 * outcomes['held'] / outcomes.total(), 2) if outcomes else None,
            'total_ms_by_status': {status: percentiles(values) for status, values in by_status.items()},
            'counts': dict(counts), 'ms': {key: percentiles(values) for key, values in times.items()}}


def quality(rows):
    return {**summarize(rows), 'passed': sum(r['ok'] for r in rows),
            'unexpected_holds': sum(r['outcome']=='held' and r['kind']!='uncertain' for r in rows),
            'false_accepts': sum(r['outcome']=='correct' and r['kind'] in {'uncertain', 'wrong'} for r in rows)}


def curriculum(variants, authored, workers):
    with patch('app.tutor.text_fallback.configured_terra_timeout', return_value=None), \
            ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(evaluate, cases(variants, authored)))
    units = {unit.id: quality([r for r in rows if r['unit']==unit.id]) for unit in MAJOR_UNITS}
    failures = [{k: v for k, v in r.items() if k not in ('counts', 'ms')} for r in rows if not r['ok']]
    missing = [key for key, values in units.items() if not values['n']]
    return {'policy': POLICY_VERSION, 'curriculum': CURRICULUM_VERSION, 'verifier': VERIFIER_VERSION,
            'qwen_prompt': QWEN_PROMPT_VERSION, 'workers': workers, 'missing_units': missing, 'total': quality(rows),
            'by_kind': {kind: quality([r for r in rows if r['kind']==kind]) for kind in sorted({r['kind'] for r in rows})},
            'units': units, 'failures': failures}


def timings(paths):
    """Only aggregate known metrics. Never copy raw log lines into the report."""
    groups = defaultdict(list)
    for path in paths:
        with path.open(encoding='utf-8') as stream:
            for line in stream:
                _, marker, value = line.partition('[didgo.timing]')
                if not marker:
                    continue
                try:
                    event = json.loads(value)
                except ValueError:
                    continue
                if (not isinstance(event, dict) or event.get('client') not in ('web', 'mobile', 'api')
                        or event.get('flow') not in ('ocr', 'ocr-model', 'type-review', 'visual-help', 'work-photo',
                                                    'submit', 'hint', 'more_help', 'answer')
                        or not isinstance(event.get('ms'), dict)
                        or not isinstance(event.get('counts', {}), dict)
                        or any(not isinstance(event[field], str) or not re.fullmatch('[a-z][a-z0-9_]{0,79}', event[field])
                               for field in ('status', 'outcome', 'hold') if event.get(field) is not None)):
                    continue
                groups[event['client'] + '/' + event['flow']].append(event)
    return {group: summarize(rows) for group, rows in groups.items()}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--variants', type=int, choices=range(1, 7), default=6)
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=1)
    parser.add_argument('--quick', action='store_true', help='Skip the authored line-by-line corpus')
    parser.add_argument('--timings', type=Path, nargs='+', help='Aggregate client/API timing logs only')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = timings(args.timings) if args.timings else curriculum(args.variants, not args.quick, args.workers)
    if args.output:
        if args.timings and args.output.resolve() in {p.resolve() for p in args.timings}:
            parser.error('Choose a separate output file to preserve input logs.')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report.get('total', report) if args.output else report, ensure_ascii=False, indent=2))
    return int(not report or bool(report.get('missing_units') or report.get('failures')))


if __name__ == '__main__':
    raise SystemExit(main())
