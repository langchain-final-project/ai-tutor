# 정답과 단위의 검증 기준은 유지하고 다음 단계를 점차 잘게 나누는 힌트 계획

from hashlib import sha256
import json
import re

from .learning_state import HINT_ACTIONS

_STRATEGIES = (
    '문제의 주어진 조건과 지금 시작할 한 가지 방향을 짧게 짚어 주세요.',
    '앞선 힌트보다 구체적으로, 쓸 관계나 공식을 제시하고 주어진 수가 어디에 들어가는지 연결하세요.',
    '현재 막힌 계산이나 판단을 더 작은 순서로 나누고, 첫 소단계 하나만 직접 보여 주세요.',
    '같은 설명을 되풀이하지 말고, 쉬운 비교 예시나 다른 표현으로 원리를 보여 준 뒤 현재 문제의 소단계로 연결하세요.',
    '학생이 바로 시도할 수 있는 빈칸 식이나 아주 작은 선택 하나로 안내하세요. 아직 하지 못한 첫 소단계만 다루세요.',
)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def plan_help(problem, state, request, events=()):
    key = _digest({name: problem.get(name) for name in (
        'id', 'target_text', 'target_input_text', 'input_version_number')})
    steps = request.get('steps') or state.get('last_steps', [])
    pages = request.get('notebook') or (state.get('last_notebook') or {}).get('pages', [])
    inline = request.get('student_text', '') if request.get('intent') == 'submit' else state.get('last_student_text', '')
    if steps or not re.search(r'[\d=]', inline) or re.search(r'[?？]|모르|왜|어떻게|설명', inline):
        inline = ''
    work = _digest({'steps': [{name: row.get(name) for name in ('id', 'text', 'state')}
                             for row in steps if row.get('state') != 'deleted'],
                    'pages': [{name: page.get(name) for name in ('id', 'sha256')} for page in pages],
                    'inline': inline})
    previous = state.get('_help_progress') or {}
    if previous.get('problem_key') == key and previous.get('work_key') == work:  # 문제와 풀이가 모두 같을 때만 이전 힌트 단계 이어가기
        count, history = previous.get('step', 0), list(previous.get('history', []))
    else:
        history = []
        # 힌트 제공 기록은 있으나 버전별 진도가 없는 구버전 세션 고려
        if not previous and steps == state.get('last_steps', []):
            history = [{'message': (event.get('response') or {}).get('message', '')[:1500]}
                       for event in events[-6:] if (event.get('response') or {}).get('action') in HINT_ACTIONS]
        count = max(len(history), state.get('hint_count', 0) if not previous and steps == state.get('last_steps', []) else 0)
    step = min(100, max(count + 1, 2 if request.get('intent') == 'more_help' else 1))  # 추가 도움 요청은 첫 힌트를 반복하지 않도록 최소 2단계부터 시작
    return {'problem_key': key, 'work_key': work, 'step': step,
            'strategy': _STRATEGIES[min(step - 1, len(_STRATEGIES) - 1)], 'history': history[-6:]}


def help_context(plan):
    return {'help_request_index': plan['step'], 'scaffold_strategy': plan['strategy'],
            'previous_help': plan['history'], 'must_add_support': plan['step'] > 1}


def repeated_hint(message, plan):
    if not isinstance(message, str):
        return False

    def normalize(text):
        # 문장 부호만 제거해 2.5와 25, 1,2와 12의 수학적 차이 보존
        return re.sub(r'[\s\\${}!?。？！]|(?<!\d)[.,]|[.,](?!\d)', '', text)

    value = normalize(message)
    if not value:
        return False
    for item in plan['history']:
        prior = normalize(item.get('message') or '')
        if prior == value:
            return True
        # 마지막 질문만 바뀐 긴 중복 설명 탐지
        # 같은 준비 과정 뒤에 새 계산이 이어진 경우 유지
        cutoff = max(32, int(max(len(value), len(prior)) * 0.75))
        if (min(len(value), len(prior)) >= cutoff and value[:cutoff] == prior[:cutoff]
                and not re.search(r'[\d=<>≤≥]', value[cutoff:] + prior[cutoff:])):
            return True
    return False


def save_help_progress(state, plan, response, *, can_request_more=True, question=''):
    if response.get('action') not in HINT_ACTIONS or not response.get('message'):
        return
    state['_help_progress'] = {name: plan[name] for name in ('problem_key', 'work_key', 'step')}
    item = {'step': plan['step'], 'action': response['action'], 'message': response['message'][:1500]}
    if question and len(question) <= 360:
        item['student_text'] = question
    state['_help_progress']['history'] = [*plan['history'], item][-6:]
    response['help_progress'] = {'step': plan['step'], 'strategy': plan['strategy'],
                                 'can_request_more': can_request_more}
