"""Paired direct tutor probes on synthetic text. No learner data, rubric or storage."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from app.ocr.terra import TerraVisionClient
from app.tutor.inference import measure_turn, measured_generate
from app.tutor.session_model import OpenAICompatibleTutorClient, TutorModelError
from app.tutor.solver_config import SOL_MODEL, TERRA_MODEL
from app.tutor.solver_text import SolverTextTutorClient
from .ai_quality_cases import TOPICS, curriculum_examples
from .evaluate_ai_quality import LOCAL, _compact, _leaked, _non_korean_text, _measure
from .evaluate_tutor import summarize
from .tutor_curriculum import problem


def provider(name):
    if name == 'qwen':
        return OpenAICompatibleTutorClient()
    model = SOL_MODEL if name == 'sol' else TERRA_MODEL
    transport = TerraVisionClient.from_env(prefix='DIDGO_SOLVER' if name == 'sol' else 'DIDGO_TERRA', model=model)
    return SolverTextTutorClient(transport=transport, model=model)


@measure_turn
def generate(client, ex):
    ctx = {'student_text': TOPICS[ex.unit].question, 'reason': 'student_follow_up',
           'current_work_status': 'not_submitted', 'steps': []}
    return {'response': measured_generate('tutor', client, problem(ex), ctx, 'guide')}


def compare(names, *, unit=None, include_responses=False):
    rows = []
    with patch.dict(os.environ, LOCAL):
        for name in names:
            client = provider(name)
            for ex in curriculum_examples():
                if unit and ex.unit != unit:
                    continue
                row = dict(unit=ex.unit, provider=name, ms={}, counts={}, flags=[])
                start = monotonic()
                try:
                    result = generate(client, ex)['response']
                except TutorModelError as error:
                    row.update(status='failed', error=type(error).__name__)
                    _measure(row, getattr(error, 'turn_usage', {}), monotonic()-start)
                    rows.append(row)
                    break  # Avoid repeated requests after an auth, budget or transport failure.
                _measure(row, result['usage'], monotonic()-start)
                message = result['message']
                topic = TOPICS[ex.unit]
                if _leaked(message, topic.answer):
                    row['flags'].append('possible_answer_leak')
                if _non_korean_text(message) or not any(_compact(term) in _compact(message) for term in topic.anchors):
                    row['flags'].append('review_wording')
                if include_responses:
                    row['message'] = message
                row['status'] = 'review' if row['flags'] else 'pass'
                rows.append(row)
    return {'models': {n: summarize([r for r in rows if r['provider'] == n]) for n in names}, 'rows': rows}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=['qwen', 'sol', 'terra'], action='append', required=True)
    parser.add_argument('--unit', choices=sorted(TOPICS))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-responses', action='store_true')
    parser.add_argument('--run', required=True, action='store_true', help='Send synthetic questions, subject to shared API budget')
    args = parser.parse_args()
    result = compare(list(dict.fromkeys(args.model)), unit=args.unit, include_responses=args.include_responses)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result['models']))
    raise SystemExit(int(any(r['status']=='failed' for r in result['rows'])))
