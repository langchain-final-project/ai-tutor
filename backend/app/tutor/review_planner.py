"""Plan review goals from delivered help; no extra model call or mastery claim."""
from datetime import datetime, timedelta
from functools import lru_cache
from typing import TypedDict

from langgraph.graph import START, END, StateGraph

POLICY = 'help-review-1-3-7-v1'
INTERVALS = (1, 3, 7)
CATEGORIES = ('formula_guidance', 'strategy_guidance', 'calculation_correction', 'answer_view')


def record_help(previous, state, request, response, type_code=None):
    summary = dict(previous.get('help_summary') or {})
    counts = dict(summary.get('counts') or {})
    action, intent = response.get('action'), request.get('intent')
    message = response.get('message', '')
    guidance = response.get('guidance') or {}
    delivered = bool(message and (guidance.get('kind') == 'hint' or
        intent in {'hint', 'more_help'} and action not in {'ask_confirmation', 'retry', 'undetermined', 'request_attempt'}))
    answer = action == 'answer' and bool(message)
    categories = []
    if answer:
        categories.append('answer_view')
    elif delivered:
        old_steps = {step['id']: step['text'] for step in previous.get('last_steps', [])}
        new_question = request.get('student_text', '')
        question = (new_question if new_question != previous.get('last_student_text', '') else '') + '\n' + '\n'.join(
            step['text'] for step in request.get('steps', []) if step.get('state') == 'active' and old_steps.get(step['id']) != step['text'])
        supports = response.get('visual_learning_support') or []
        known_support = set(summary.get('support_ids') or [])
        known_support.update(item.get('id') for item in (previous.get('visual_learning') or {}).get('support_needs', []))
        if '공식' in question or '공식' in message or any(item.get('kind') == 'formula_recall' and item.get('id') not in known_support for item in supports):
            categories.append('formula_guidance')
        summary['support_ids'] = sorted(item for item in known_support | {item.get('id') for item in supports} if item)[-100:]
        diagnosis = response.get('visual_diagnosis') or {}
        evidence = response.get('evidence') or {}
        if diagnosis.get('error_kind') == 'calculation' or response.get('reason') == 'numeric_calculation_error' or evidence.get('reason_code') in {'numeric_calculation_error', 'arithmetic_error', 'calculation_error'}:
            categories.append('calculation_correction')
        if not categories:
            categories.append('strategy_guidance')
    for category in categories:
        counts[category] = counts.get(category, 0) + 1
    history = list(summary.get('events') or [])
    if categories:
        history.append({'request_id': request['request_id'], 'categories': categories,
                        'source': 'delivered_response', 'verified_concept_deficit': False})
    solved = bool(state.get('solved') or (state.get('visual_tutoring') or {}).get('status') == 'completed')
    summary.update(type_code=type_code or summary.get('type_code'), counts=counts,
        hint_count=max(state.get('hint_count', 0), summary.get('hint_count', previous.get('hint_count', 0)) + int(delivered and not answer)),
        max_help_level=state.get('max_help_level', 0), answer_revealed=bool(state.get('answer_revealed') or counts.get('answer_view')),
        solved_after_help=solved and bool(counts or state.get('assisted')),
        outcome='completed_with_help' if solved and (counts or state.get('assisted')) else 'completed_without_recorded_help' if solved else 'not_completed',
        events=history[-100:], mastery_claim=False)
    state['help_summary'] = summary
    return summary


class Planning(TypedDict, total=False):
    summary: dict
    recent: dict
    round: int
    anchor: str
    focus: str
    goal: dict
    due_at: str


def _focus(turn):
    recent = turn.get('recent') or {}
    counts = recent.get('counts') or turn['summary'].get('counts') or {}
    focus = next((key for key in ('answer_view', 'formula_guidance', 'calculation_correction', 'strategy_guidance') if counts.get(key)), 'independent_attempt')
    return {'focus': focus}


def _goal(turn):
    focus, round_number = turn['focus'], turn['round']
    descriptions = {
        'formula_guidance': ('공식 떠올려 적용하기', '필요한 공식을 스스로 떠올려 새 문제에 적용해 보세요.'),
        'strategy_guidance': ('풀이 방법 스스로 선택하기', '어떤 방법으로 풀지 직접 정하고 풀이와 답을 적어 보세요.'),
        'calculation_correction': ('계산 정확하게 하기', '부호와 분수 계산을 확인하며 풀이와 답을 완성해 보세요.'),
        'answer_view': ('새 문제 스스로 해결하기', '이전 해설을 보지 않고 같은 유형의 새 문제를 처음부터 풀어보세요.'),
        'independent_attempt': ('풀이와 답 스스로 완성하기', '같은 유형의 새 문제를 풀어 풀이 과정과 답을 확인해 보세요.'),
    }
    title, description = descriptions[focus]
    if round_number == 2:
        description += ' 수치가 달라져도 같은 방법을 적용할 수 있는지 확인해요.'
    elif round_number == 3:
        description += ' 문제를 읽고 필요한 개념을 다시 떠올릴 수 있는지 확인해요.'
    return {'goal': {'focus': focus, 'title': title, 'description': description, 'round': round_number,
                     'basis': 'delivered_help_history', 'mastery_claim': False}}


def _schedule(turn):
    anchor = datetime.fromisoformat(turn['anchor'].replace('Z', '+00:00'))
    return {'due_at': (anchor + timedelta(days=INTERVALS[turn['round'] - 1])).isoformat(timespec='milliseconds').replace('+00:00', 'Z')}


@lru_cache(maxsize=1)
def _graph():
    graph = StateGraph(Planning)
    graph.add_node('help_evidence', _focus)
    graph.add_node('review_goal', _goal)
    graph.add_node('review_date', _schedule)
    graph.add_edge(START, 'help_evidence')
    graph.add_edge('help_evidence', 'review_goal')
    graph.add_edge('review_goal', 'review_date')
    graph.add_edge('review_date', END)
    return graph.compile()


def plan_review(summary, *, round_number, anchor, recent=None):
    if not 1 <= round_number <= len(INTERVALS):
        raise ValueError('복습 차수를 확인해 주세요.')
    result = _graph().invoke({'summary': summary, 'recent': recent or {}, 'round': round_number, 'anchor': anchor})
    return {'policy_version': POLICY, 'goal': result['goal'], 'due_at': result['due_at']}
