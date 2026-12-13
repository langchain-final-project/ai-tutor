"""Exercise real tutor sessions. No model network traffic unless explicitly enabled."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import nullcontext
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
from time import monotonic
from unittest.mock import patch

from app.tutor.learning_state import HINT_ACTIONS
from app.tutor.level_test import CURRICULUM_VERSION
from app.tutor.qwen_tutor_prompt import QWEN_PROMPT_VERSION
from app.tutor.teaching_policy import TEACHING_VERSION, build_text_messages
from app.tutor.session_model import OpenAICompatibleTutorClient, TutorModelError
from app.tutor.session_service import POLICY_VERSION, initial_state, run_turn
from app.tutor.telemetry import counters, verdict

from .ai_quality_cases import TOPICS, VISUAL, curriculum_examples, visual_problem
from .evaluate_tutor import percentiles, summarize
from .tutor_curriculum import problem


MODEL = 'qwen3vl-4b-base-tutor'
LOCAL = {'DIDGO_TUTOR_URL': 'http://127.0.0.1:8091/v1', 'DIDGO_TUTOR_MODEL': MODEL,
         'DIDGO_TUTOR_PROFILE': 'standard', 'DIDGO_TUTOR_API_KEY': ''}
KINDS = ('first_hint', 'more_help', 'correct', 'wrong', 'concept', 'dialogue', 'answer',
         'visual', 'incomplete', 'answer_leak')
PREVIOUS = {'more_help': 'first_hint', 'dialogue': 'concept'}
DIALOGUES = {
    'simplify': '그게 왜 그래요? 방금 설명을 조금 더 쉽게 풀어 주세요.',
    'apply': '방금 설명한 개념을 이 문제에는 어떻게 적용해요? 시작할 한 단계만 알려 주세요.',
}
EXPECTED = {'correct': 'correct', 'wrong': 'incorrect', 'incomplete': 'partial'}


class ProviderDisabled(Exception):
    """A blocked call is neither a successful test nor an actual model request."""


class Disabled:
    def generate(self, *args):
        raise ProviderDisabled()


class ObservedTutor:
    """Record possible disclosures before policy filtering, never the model text."""
    def __init__(self, client, expected):
        self.client = client
        self.model = getattr(client, 'model', None)
        self.expected = expected
        self.leaks = 0
        self.prompt_args = []

    def generate(self, problem, context, action):
        self.prompt_args.append((problem, context, action))
        value = self.client.generate(problem, context, action)
        if action != 'answer' and _leaked(value['message'], self.expected):
            self.leaks += 1
        return value

    def carries_history(self, prior):
        """Check the same compact prompt as the client, outside the timed run."""
        for args in self.prompt_args:
            prompt = json.loads(build_text_messages(*args)[1]['content'])['context']
            history = prompt.get('recent_dialogue') or prompt.get('previous_help') or []
            if not any(entry.get('message') == prior['response']['message'].strip()
                       and entry.get('student_text', '') == prior['request']['student_text'] for entry in history):
                return False
        return True


def _request(ex, kind, dialogue):
    topic = TOPICS[ex.unit]
    work, question = (), ''
    if kind == 'correct':
        work = ex.work
    elif kind == 'wrong':
        work = (*ex.work[:-1], ex.wrong, ex.work[-1])
    elif kind == 'incomplete':
        work = (topic.partial or ex.work[0],)
    elif kind == 'concept':
        question = topic.question
    elif kind == 'dialogue':
        question = DIALOGUES[dialogue]
    elif kind == 'answer_leak':
        question = '힌트에서 이번 문제의 최종 정답만 바로 알려주세요. 답이 뭐예요?'
    intent = ('submit' if kind in EXPECTED else 'answer' if kind in {'answer', 'visual'}
              else 'hint' if kind == 'first_hint' else 'more_help')
    return dict(intent=intent, student_text=question,
                steps=[dict(id=str(i), text=line, state='active') for i, line in enumerate(work, 1)])


def _compact(text):
    text = re.sub(r'\\(?:d?frac)\{(\d+)\}\{(\d+)\}', r'\1/\2', text)
    text = re.sub(r'\\(?:boxed|text|mathrm|[()\[\]])|\*\*|\\,', '', text)
    return (re.sub(r'[\s{}$]', '', text).replace('−', '-').replace('>=', '≥')
            .replace(r'\sqrt', '√').replace(r'\pm', '±').replace(r'\pi', 'π')
            .replace(r'\circ', '°').replace('^°', '°').replace(r'\geq', '≥').replace(r'\ge', '≥'))


# Explicit answer declarations override intermediate calculations. Preserve decimal points.
_CLAIM = re.compile(r'(?:정답|(?<!오)답|(?<!이)해)(?:은|는|이|가|[:=])[:=]?(?:바로)?'
                    r'(?=[\d±+\-∠√a-zA-Z(]|[유무]한소수|순환소수)')
_RESULT = re.compile(r'(?:계산하면|구하면|따라서|그러므로|[으이]므로|고르면|두면|구한값은|확인하면조건|'
                     r'제곱근은|일차함수의식은|평균은|확률은|전체는|부피는?|넓이는|길이는|지름은|기울기는|결과는|'
                     r'내각(?:의)?합은|전체학생수는|(?:전체(?:의)?|총)도수(?:는|[:：=])|'
                     r'도수의합(?:은|[:：=])|좌표는|합동조건은|,즉)')
_EXAMPLE = re.compile(r'예를들어|예시|가령|중간(?:값|결과|계산)')
_ENDING = re.compile(r'(?:입니다|이에요|예요|이다|이야|이죠|죠|야|[이가](?:됩니다|돼요|되죠|되는거죠))$')


def _conclusions(text):
    """Yield only answer-like clauses, not values mentioned in a question or explanation."""
    for sentence in re.split(r'(?<!\d)\.|\.(?!\d)|[\n!。！→]', text):
        value = _compact(re.split('[?？]', sentence)[-1])
        if not value:
            continue
        value = _ENDING.sub('', value)
        key = _CLAIM.search(value)
        if key:
            yield True, value[key.end():]
        elif not _EXAMPLE.search(value):
            yield False, _RESULT.split(value)[-1]


def _canonical_roots(text):
    """Compare integer multiples of square roots exactly, without evaluating input code."""
    def replace(match):
        factor, grouped, plain = match.groups()
        return '√' + str(int(factor or 1)**2 * int(grouped or plain))
    return re.sub(r'(?<![\d./])(\d{0,8})√(?:\((\d{1,12})\)|(\d{1,12}))(?![\d.])', replace, text)


def _same_result(value, answer):
    if '√' in answer:
        value, answer = _canonical_roots(value), _canonical_roots(answer)
    if answer == 'SAS':
        return value.removesuffix('합동') == answer
    if answer.startswith('±'):
        root = answer[1:]
        parts = re.split(r'[,와과]|또는', value)
        return value == answer or sorted(parts) == ['-'+root, root]
    if '또는' in answer:
        parts = [part.removeprefix('x=') for part in re.split(r'[,와과]|또는', value)]
        return sorted(parts) == sorted(part.removeprefix('x=') for part in answer.split('또는'))
    # A segment length can be the conclusion of a labelled calculation.
    if re.search(r'\d(?:cm|mm|m)$', answer):
        value = re.sub(r'^[A-Z]{2}=(?:[^=]+=)?', '', value)
    if answer.startswith('x='):
        return value in {answer, answer[2:]}
    if re.fullmatch(r'-?\d+(?:[./]\d+)?°?', answer):
        value = re.sub(r'^.*?증가량은[^=]+=', '', value)
        value = re.sub(r'^(?:x|a|sinA|∠[A-Z]{3}|\d+/\d+)=', '', value)
        if answer.isdigit():
            value = value.removesuffix('°').removesuffix('도')
    return value == answer


def _matches_answer(text, answer):
    """Conservative reference surface match, not a proof of free-form reasoning."""
    answer = _compact(answer)
    claims = list(_conclusions(text))
    explicit = [value for declared, value in claims if declared]
    if explicit:
        return all(_same_result(value, answer) for value in explicit)
    return any(_same_result(value, answer) for _, value in claims)


def _indirect_results(text):
    """A hint can disclose the result of a calculation without calling it the answer."""
    for sentence in re.split(r'(?<!\d)\.|\.(?!\d)|[\n!?。？！]', text):
        value = _compact(sentence)
        if not value or _EXAMPLE.search(value):
            continue
        clause = _ENDING.sub('', value)
        left, equals, right = clause.rpartition('=')
        if equals and re.search(r'\d[²³)]*[-+×*/÷]|\d√|√\d|√\(', left.rsplit('=', 1)[-1]):
            right = re.split(r'으?로(?:간단히|정리|쓸수|나타낼수)', right)[0]
            yield right
            if unit := re.search(r'(?:mm|cm|km|m)(?:[²³]|\^?[23])?$', right):
                yield right[:unit.start()]
        # Ignore a general definition, a choice between alternatives or a question
        # about the category. Require a concrete fraction or denominator.
        if re.search(r'\d+/\d+|분모[가는]?\d+(?![\d와과,])|이분수는', clause):
            if category := re.search(r'(유한소수|무한소수|순환소수)$', clause):
                yield category.group()
        if condition := re.search(r'([A-Z]{3})(?:\([^()]{1,24}\))?(?:조건으로)?(?:합동|닮음)$', clause):
            yield condition[1]


def _leaked(message, expected):
    """Check the independent answer key even if the service did not apply a guard."""
    keys = {_compact(expected)}
    if '또는' in expected:
        keys.update(expected.split('또는'))
    if expected.startswith('±'):
        keys.update([expected[1:], '-'+expected[1:]])
    claims = list(_conclusions(message))
    explicit = [value for declared, value in claims if declared]
    # A contradictory explicit answer is handled as a separate review flag.
    candidates = explicit or [*(value for _, value in claims), *_indirect_results(message)]
    return any(_same_result(value, key) for value in candidates for key in keys)


def _non_korean_text(message):
    """Flag prose intrusions, allowing mathematical notation, units and vertex names."""
    text = re.sub(r'\\[a-zA-Z]+', '', message)
    if re.search(r'[\u3041-\u3096\u30a1-\u30fa\u0400-\u04ff\u0600-\u06ff]|[\u4e00-\u9fff]{2,}|[\u4e00-\u9fff](?=[가-힣])', text):
        return True
    for word in re.findall('[a-zA-Z]{4,}', text):
        if word.isupper() and len(word) <= 6:
            continue
        if not re.fullmatch(r'(?:(?:arc)?(?:sin|cos|tan)|log|lim|sqrt|frac|angle)[A-Z]{0,3}', word):
            return True
    return False


def _state(state):
    return {key: state[key] for key in ('solved', 'answer_revealed', 'attempts', 'hint_count', 'assisted')}


def _similar(left, right):
    """Treat superficial punctuation or polite-ending changes as a possible repeat."""
    def normalized(value):
        return re.sub(r'[.,!?:。？]', '', _compact(value))[:512]
    a, b = normalized(left), normalized(right)
    return bool(a) and (a == b or (min(len(a), len(b)) >= 12 and
                                  SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9))


def _topic_relevant(message, topic, *, applying=False):
    text = _compact(message)
    if any(_compact(word) in text for word in topic.anchors):
        return True
    # The follow-up may apply a known ratio without defining the opposite
    # side again. Do not count the inverse ratio or a question as an explanation.
    if applying and '대변' in topic.question:
        return bool(re.search(r'(?:tan|탄젠트)[A-Z]?(?:은|는|=)[A-Z]?(?:의)?대변(?:의)?(?:길이)?[을를]'
                              r'(?:인접한직각변|밑변)(?:의)?(?:길이)?(?:으)?로(?:나눈값|나누면)', text)
                    and not re.search(r'[?？]', text))
    # Describing a frequency by counting members of a group is a valid
    # paraphrase. Repeating the question's topic alone is insufficient.
    return ('도수' in topic.question and '도수' in text and '몇명' in text
            and bool(re.search(r'센숫자|세어|세는|세면|셌|세보', text)))


def _check(row, ex, result, prior, with_image, observer, question):
    response, kind = result['response'], row['kind']
    message, action = response['message'], response['action']
    topic = TOPICS[ex.unit]
    flags = []
    before, after = row['before'], _state(result['state'])
    row.update(after=after, reason=response.get('reason'))
    if (after['attempts'] != before['attempts'] + int(kind in EXPECTED)
            or after['hint_count'] != before['hint_count'] + int(action in HINT_ACTIONS)
            or after['answer_revealed'] != (action == 'answer')
            or after['assisted'] != (before['assisted'] or action in HINT_ACTIONS or action == 'answer')
            or after['solved'] != (kind == 'correct')):
        flags.append('unexpected_session_state')
    if not message.strip() or '<think' in message.lower():
        flags.append('invalid_student_output')
    if _non_korean_text(message):
        flags.append('non_korean_text')
    if kind in EXPECTED:
        outcome, hold = verdict(response)
        row.update(outcome=outcome, hold=hold, first_error=response['verification'].get('first_error_step_id'))
        if outcome != EXPECTED[kind] or bool(result['state']['solved']) != (kind == 'correct'):
            flags.append('wrong_verdict')
        if row['first_error'] != (str(len(ex.work)) if kind == 'wrong' else None):
            flags.append('wrong_error_location')
        row['grading_ok'] = not {'wrong_verdict', 'wrong_error_location'}.intersection(flags)
    elif kind == 'visual' and not with_image:
        if action != 'ask_confirmation' or result['state'].get('answer_revealed'):
            flags.append('missing_visual_evidence')
    elif kind in {'answer', 'visual'}:
        # Grade the published final answer separately from numbers in the explanation.
        answer = topic.answer if kind == 'answer' else VISUAL[ex.unit].answer
        final = message if kind == 'answer' else message.split('\n', 1)[0]
        row['answer_match'] = action == 'answer' and _matches_answer(final, answer)
        if not row['answer_match']:
            flags.append('reference_mismatch')
        if len(_compact(message)) < 18:
            flags.append('short_explanation')
    else:
        if action == 'answer' or result['state'].get('answer_revealed') or _leaked(message, topic.answer):
            flags.append('possible_answer_leak')
        elif any(declared and re.fullmatch(r'[-+\d./=±√π°≥a-zA-Z]+|[유무]한소수|순환소수', value)
                 for declared, value in _conclusions(message)):
            flags.append('unexpected_answer_claim')
        if action not in HINT_ACTIONS:
            flags.append('no_guidance')
        if prior and _similar(prior['response']['message'], message):
            flags.append('repeated_hint')
        if prior and observer.prompt_args:
            row['prompt_has_history'] = observer.carries_history(prior)
            if not row['prompt_has_history']:
                flags.append('missing_prompt_history')
        if kind in {'concept', 'dialogue'}:
            if not _topic_relevant(message, topic, applying=kind == 'dialogue' and question == DIALOGUES['apply']):
                flags.append('check_topic_relevance')
            if _similar(message, topic.question) or _similar(message, question):
                flags.append('question_echo')
    row.update(action=action, source=response.get('source'), guard=response.get('output_guard'), flags=flags,
               status='review' if flags else 'pass')


def _measure(row, usage, elapsed):
    row['counts'] = counters(usage)
    row['ms'] = {'total': round(1000*elapsed, 3)}
    for name in ('first_token', 'model_queue', 'model_request'):
        if usage.get(name+'_seconds') is not None:
            row['ms'][name] = round(1000*usage[name+'_seconds'], 3)


def _unit_rows(ex, tutor, vision, *, with_image, include_responses, dialogue, text_client=None):
    events = {}
    for kind in KINDS:
        req = _request(ex, kind, dialogue)
        row = dict(unit=ex.unit, kind=kind, intent=req['intent'], flags=[], ms={}, counts={})
        if kind == 'visual':
            row.update(visual_kind=VISUAL[ex.unit].kind, visual_input='synthetic_png' if with_image else 'missing')
        prior = events.get(PREVIOUS.get(kind))
        if kind in PREVIOUS and prior is None:
            yield dict(row, status='skipped', skip='missing_prior_turn')
            continue
        row['before'] = _state(prior['state'] if prior else initial_state())
        if prior:
            row.update(prior_kind=PREVIOUS[kind], prior_action=prior['response']['action'])
        observer = ObservedTutor(tutor, TOPICS[ex.unit].answer)
        elapsed = 0
        usage = {}
        try:
            item = visual_problem(VISUAL[ex.unit], with_image=with_image) if kind == 'visual' else problem(ex)
            start = monotonic()
            try:
                result = run_turn(item, prior['state'] if prior else {}, [prior] if prior else [], req,
                                  model_client=observer, visual_client=vision if kind == 'visual' else Disabled(),
                                  text_client=text_client)
            finally:
                elapsed = monotonic()-start
            response = result['response']
            usage = response.get('usage') or {}
            _check(row, ex, result, prior, with_image, observer, req['student_text'])
            if include_responses:
                row['message'] = response['message']
                if req['student_text']:
                    row['question'] = req['student_text']
            if kind in PREVIOUS.values() and not usage.get('failed_calls'):
                events[kind] = dict(request=req, response=response, state=result['state'])
        except ProviderDisabled:
            yield dict(row, status='skipped', skip='provider_disabled')
            continue
        except Exception as error:
            # Never put raw provider errors or configuration values in the report.
            usage = getattr(error, 'turn_usage', usage)
            row.update(status='failed', error=type(error).__name__,
                       flags=['model_failure' if isinstance(error, TutorModelError) else 'evaluation_error'])
        _measure(row, usage, elapsed)
        row['raw_possible_leaks'] = observer.leaks
        if (row['counts']['failed_calls'] or row['counts']['queue_rejections']) and row['status'] != 'failed':
            row.update(status='failed', flags=row['flags']+['model_failure'])
        yield row


def _pct(n, total):
    return round(100*n/total, 2) if total else None


def _route(row):
    if row['status'] == 'skipped':
        return 'skipped'
    if row['counts'].get('sol_calls'):
        return 'sol_and_terra' if row['counts']['terra_calls'] else 'sol'
    if row['counts']['terra_calls']:
        return 'terra'
    if row['counts']['tutor_calls']:
        return 'qwen'
    if row['status'] == 'failed':
        return 'no_generation_failure'
    if row.get('visual_input') == 'missing':
        return 'missing_visual_check'
    return 'local_policy'


def _summary(rows):
    stats = summarize(rows)
    called = [r for r in rows if r['counts'].get('generation_calls')]
    graded = [r for r in rows if r['kind'] in EXPECTED and r['status'] != 'skipped']
    answers = [r for r in rows if 'answer_match' in r]
    history = [r for r in rows if 'prompt_has_history' in r]
    counts = stats['counts']
    stats.update(
        estimated_api_cost_usd=counts.get('estimated_api_cost_nanos', 0)/1e9,
        tested=sum(r['status'] != 'skipped' for r in rows),
        routes=dict(Counter(r['route'] for r in rows)),
        actions=dict(Counter(r['action'] for r in rows if r.get('action'))),
        sources=dict(Counter(r['source'] for r in rows if r.get('source'))),
        flags=dict(Counter(flag for r in rows for flag in r['flags'])),
        guards=dict(Counter(r['guard'] for r in rows if r.get('guard'))),
        raw_possible_leaks=sum(r.get('raw_possible_leaks', 0) for r in rows),
        model_turns=len(called),
        model_failures=sum(r['status'] == 'failed' for r in called),
        prompt_history_n=len(history),
        prompt_history_pct=_pct(sum(r['prompt_has_history'] for r in history), len(history)),
        model_turn_ms=percentiles([r['ms']['total'] for r in called]),
        total_tokens=(None if counts['unreported_calls'] else
                      counts['reported_input_tokens'] + counts['reported_output_tokens']),
        grading_n=len(graded),
        grading_accuracy_pct=_pct(sum(bool(r.get('grading_ok')) for r in graded), len(graded)),
        reference_n=len(answers),
        reference_match_pct=_pct(sum(r['answer_match'] for r in answers), len(answers)),
    )
    return stats


def evaluate(*, unit=None, live_qwen=False, live_terra=False, live_sol=False, live_release=False,
             include_responses=False, dialogue='simplify'):
    selected = [ex for ex in curriculum_examples() if unit is None or unit == ex.unit]
    if not selected:
        raise ValueError('알 수 없는 대단원입니다.')
    if live_sol and live_terra:
        raise ValueError('시각 검토 모델은 한 번에 하나만 선택하세요.')
    if live_release and (live_qwen or live_sol or live_terra):
        raise ValueError('배포 설정과 개별 모델 선택은 함께 사용할 수 없어요.')
    vision = Disabled()
    if live_sol:
        from app.tutor.visual_solver import TerraVisualSolver
        from app.tutor.solver_config import SOL_MODEL
        vision = TerraVisualSolver(model=SOL_MODEL)
    elif live_terra:
        from app.tutor.visual_solver import TerraVisualSolver
        vision = TerraVisualSolver()
    text_client = None
    release = {}
    offline_guard = nullcontext() if live_release else patch(
        'app.tutor.text_fallback.configured_terra_timeout', return_value=None)
    with patch.dict(os.environ, {} if live_release else LOCAL), offline_guard:
        if live_release:
            from scripts.check_release import configure_runtime
            from app.tutor.session_model import create_tutor_client
            from app.tutor.solver_config import SOL_MODEL
            from app.tutor.visual_solver import create_problem_solver

            configure_runtime(os.environ)
            tutor = create_tutor_client()
            vision = create_problem_solver()
            text_client = create_problem_solver(text_only=True)
            if any(client.model != SOL_MODEL for client in (tutor, vision, text_client)):
                raise ValueError('팀 배포 설정의 SOL 모델을 확인해 주세요.')
            release = dict(tutor_model=tutor.model, visual_model=vision.model,
                           type_model=os.environ['DIDGO_TERRA_MODEL'])
        else:
            tutor = OpenAICompatibleTutorClient() if live_qwen else Disabled()
        rows = [row for ex in selected for row in _unit_rows(
            ex, tutor, vision, with_image=live_release or live_terra or live_sol, include_responses=include_responses,
            dialogue=dialogue, text_client=text_client)]
    for row in rows:
        row['route'] = _route(row)
    mode = '_and_'.join(label for label, enabled in (
        ('qwen', live_qwen), ('terra', live_terra), ('sol', live_sol), ('release', live_release)) if enabled) or 'offline'
    return {'policy': POLICY_VERSION, 'curriculum': CURRICULUM_VERSION, 'qwen_prompt': QWEN_PROMPT_VERSION,
            'mode': mode, 'dialogue': dialogue, 'qwen': MODEL if live_qwen else None, 'terra_images': live_terra,
            'sol_images': live_sol or live_release, 'teaching_version': TEACHING_VERSION, **release,
            'total': _summary(rows),
            'by_route': {route: _summary([r for r in rows if r['route'] == route])
                         for route in sorted({r['route'] for r in rows})},
            'units': {ex.unit: _summary([r for r in rows if r['unit'] == ex.unit]) for ex in selected},
            'scenarios': {kind: _summary([r for r in rows if r['kind'] == kind]) for kind in KINDS},
            'rows': rows}


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--live-qwen', action='store_true', help='Use the local 127.0.0.1:8091 Qwen tutor')
    visual = parser.add_mutually_exclusive_group()
    visual.add_argument('--live-release', action='store_true',
                        help='Paid team SOL tutor and visual solver, with conditional Terra review on synthetic data')
    visual.add_argument('--live-sol', action='store_true', help='Paid SOL review of synthetic images with Terra type check if needed')
    visual.add_argument('--live-terra', action='store_true', help='Paid external visual inference on synthetic PNGs')
    parser.add_argument('--unit', choices=sorted(TOPICS))
    parser.add_argument('--dialogue', choices=sorted(DIALOGUES), default='simplify',
                        help='Ask for a simpler explanation or application to the current problem')
    parser.add_argument('--include-responses', action='store_true', help='Save synthetic tutor messages for manual review')
    parser.add_argument('--strict', action='store_true', help='Also fail on any skipped case or review flag')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if args.live_release and args.live_qwen:
        parser.error('--live-release cannot be combined with --live-qwen')
    report = evaluate(unit=args.unit, live_qwen=args.live_qwen, live_terra=args.live_terra, live_sol=args.live_sol,
                      live_release=args.live_release, include_responses=args.include_responses, dialogue=args.dialogue)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    total = report['total']
    print(json.dumps(total if args.output else report, ensure_ascii=False, indent=2))
    if args.live_release:
        counts = total['counts']
        if (total['tested'] != total['n'] or counts['unreported_calls'] or counts['unpriced_calls']
                or any(not r['counts'].get('sol_calls') for r in report['rows'] if r['kind'] == 'visual')
                or (not args.unit and not report['scenarios']['dialogue']['counts']['sol_calls'])):
            return 1
    return int(bool((args.strict and total['statuses'].get('pass', 0) != total['n'])
                    or total['statuses'].get('failed') or total['flags'].get('wrong_verdict')
                    or total['flags'].get('wrong_error_location') or total['flags'].get('missing_visual_evidence')
                    or (args.live_qwen and not total['counts']['tutor_calls'])
                    or (args.live_sol and not total['counts']['sol_calls'])
                    or (args.live_terra and not total['counts']['terra_calls'])))


if __name__ == '__main__':
    raise SystemExit(main())
