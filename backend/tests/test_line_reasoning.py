"""일차방정식과 두 직선의 교점에서 이어지는 풀이를 검증한다."""

import pytest

from app.tutor.line_reasoning import (
    CONCURRENT_LINES, LINE_FEATURES, LINE_FINAL_NEEDS_WORK, LINE_REWRITE, LINE_THROUGH_INTERSECTION,
    is_extended_line_bank_answer,
)
from app.tutor.linear_function import graph_help
from app.tutor.problem_target import prepare_target
from app.tutor.step_verifier import GRAPH_PROFILE, verify


REWRITE = '일차방정식 x-2y+4=0을 y=ax+b의 꼴로 고쳐라.'
FEATURES = '일차방정식 5x-2y-6=0의 그래프의 기울기와 y절편을 구하여라.'
THROUGH = ('두 일차방정식 2x-y+3=0, x+y+3=0의 그래프의 교점과 점 (1,2)를 지나는 '
           '직선의 방정식을 구하여라.')
CONCURRENT = (
    '두 직선 y=2x-1, y=-x+5의 교점이 직선 y=ax-3 위에 있을 때, 상수 a의 값을 구하여라.'
)


def check(source, *steps, require_reasoning=False):
    prepared = prepare_target(source)
    problem = {'schema_version': 'verification-problem-v1', 'id': 'problem', 'revision': 'v1',
               'equation': source, 'variable': 'x', 'domain': 'real', 'confirmed': True, 'profile': GRAPH_PROFILE}
    work = {'schema_version': 'verification-work-v1', 'problem_id': 'problem', 'problem_revision': 'v1',
            'steps': [{'id': f'line-{index}', 'text': text, 'state': 'active', 'confirmed': True}
                      for index, text in enumerate(steps, 1)]}
    return prepared.problem, verify(problem, work, prepared_problem=prepared.problem, require_reasoning=require_reasoning)


@pytest.mark.parametrize(('source', 'type_code', 'steps', 'answer'), (
    (REWRITE, LINE_REWRITE, ('-2y=-x-4', 'y=x/2+2'), r'$y=\frac{1}{2}x+2$'),
    (FEATURES, LINE_FEATURES, ('y=(5/2)x-3', '기울기=5/2, y절편=-3'), r'기울기: $\frac{5}{2}$, $y$절편: $-3$'),
    (THROUGH, LINE_THROUGH_INTERSECTION, ('3x=-6', 'x=-2', 'y=-1', 'x-y+1=0'), '$x-y+1=0$'),
    (CONCURRENT, CONCURRENT_LINES, ('교점: (2,3)', '3=2a-3', 'a=3'), '$3$'),
))
def test_prepared_graph_validates_work_and_keeps_final_only_incomplete(source, type_code, steps, answer):
    graph, result = check(source, *steps)
    assert graph.type_code == type_code
    assert (result['judgement'], result['completion']) == ('correct', 'complete')
    assert is_extended_line_bank_answer(graph, answer)
    _, no_work = check(source, steps[-1])
    assert (no_work['judgement'], no_work['completion']) == ('correct', 'incomplete')
    assert no_work['steps'][-1]['reason_code'] == LINE_FINAL_NEEDS_WORK
    _, assessment = check(source, steps[-1], require_reasoning=True)
    assert assessment['reason_code'] == 'assessment_reasoning_required'


@pytest.mark.parametrize(('source', 'partial'), (
    (REWRITE, 'x-2y+4=0'),
    (FEATURES, '기울기=5/2'),
    (THROUGH, '기울기=1'),
    (CONCURRENT, '3=2a-3'),
))
def test_verified_intermediate_work_is_distinct_from_a_verified_final_without_work(source, partial):
    _, result = check(source, partial, require_reasoning=True)
    assert (result['judgement'], result['completion']) == ('correct', 'incomplete')
    assert result['reason_code'] == 'verified_observed_steps'


@pytest.mark.parametrize(('source', 'steps', 'reason', 'hint'), (
    (REWRITE, ('-2y=-x+4', 'y=x/2+2'), 'line_rearrangement_changed', '항을 옮길 때'),
    (FEATURES, ('y=(5/2)x-3', '기울기=5/2, y절편=3'), 'line_feature_y', '상수항'),
    (THROUGH, ('교점: (-2,1)', 'x-y+1=0'), 'line_intersection_changed', '처음 두 직선'),
    (THROUGH, ('교점: (-2,-1)', 'x-2y=0'), 'line_target_slope', '점이나 기울기'),
    (CONCURRENT, ('교점: (2,3)', '3=2a+3'), 'line_parameter_changed', '세 번째 직선'),
))
def test_first_error_has_stage_specific_hint(source, steps, reason, hint):
    graph, result = check(source, *steps)
    first = result['first_error_step_id']
    assert first
    assert next(step for step in result['steps'] if step['step_id'] == first)['reason_code'] == reason
    assert hint in graph_help(graph, result, 'error_hint')


def test_equivalent_forms_and_explicit_intercept_calculation():
    _, rewrite = check(REWRITE, r'y=(x+4)/2 \Rightarrow y=x/2+2')
    assert rewrite['completion'] == 'complete'
    _, copied = check(REWRITE, '0=x-2y+4', 'y=x/2+2')
    assert copied['completion'] == 'incomplete'
    _, repeated_answer = check(REWRITE, 'y=x/2+2 ⇒ y=x/2+2', require_reasoning=True)
    assert repeated_answer['reason_code'] == 'assessment_reasoning_required'
    fraction = '일차방정식 x+3y-6=0을 y=ax+b의 꼴로 고쳐라.'
    _, signed_fraction = check(fraction, '3y=-x+6', 'y=(-1/3)x+2')
    assert (signed_fraction['judgement'], signed_fraction['completion']) == ('correct', 'complete')
    features = '일차방정식 x-2y-2=0의 그래프의 기울기, x절편, y절편을 차례로 구하여라.'
    _, result = check(features, 'x-2=0', '1/2, 2,-1')
    assert (result['judgement'], result['completion']) == ('correct', 'complete')
    _, through = check(THROUGH, 'P=(-2,-1)', '기울기=(2-(-1))/(1-(-2))=1',
                       'y=x+b', '-1=-2+b', 'y=x+1')
    assert (through['judgement'], through['completion']) == ('correct', 'complete')


def test_vertical_line_and_unsupported_geometry():
    problem = '두 직선 y=x, y=-x+2의 교점과 점 (1,4)를 지나는 직선의 방정식을 구하여라.'
    _, result = check(problem, 'x=1, y=1', 'x=1')
    assert (result['judgement'], result['completion']) == ('correct', 'complete')
    _, vertical_final = check(problem, 'x=1', require_reasoning=True)
    assert vertical_final['reason_code'] == 'assessment_reasoning_required'
    unsupported = '세 직선 y=x, y=x+1, y=ax-3이 한 점에서 만날 때, 상수 a의 값을 구하여라.'
    assert prepare_target(unsupported).problem is None


def test_multi_item_feature_prompt_preserves_the_shared_question():
    text = ('다음 일차방정식의 그래프의 기울기, x절편, y절편을 차례로 구하여라. '
            '(1) $x-2y-2=0$ (2) $2x+3y=15$')
    prepared = prepare_target(text)
    assert prepared.analysis['status'] == 'open_problem'
    items = prepared.analysis['question_items']
    assert [item['question_text'] for item in items] == ['$x-2y-2=0$', '$2x+3y=15$']
    for item in items:
        equation = item['question_text'].strip('$')
        task = f'일차방정식 {equation}의 그래프의 기울기, x절편, y절편을 차례로 구하여라.'
        assert prepare_target(task).learning_type_code == LINE_FEATURES
