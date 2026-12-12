"""A decimal restatement stays subject to the same checks as the fraction."""

import pytest

from app.tutor.session_service import _evidence, _guard_output


def guard(target, message, action="answer"):
    problem = {"target_text": target, "subject": "mathematics", "target_confirmed": True}
    request = {"intent": "answer" if action == "answer" else "hint"}
    observed = _evidence({"problem": problem, "request": request, "state": {}})["observation"]
    return _guard_output({"message": message, "action": action, "source": "model"}, observed,
                         target_text=target)


FRACTION = "(3w+2)/4-0.25=(w-1)/3"


@pytest.mark.parametrize(("target", "message"), [
    (FRACTION, r"정답은 $w = -\frac{7}{5}$ (또는 $-1.4$)입니다. $3(3w+1)=4(w-1)$에서 $5w=-7$입니다."),
    ("0.35(2z+1)-0.5=(z-3)/5", r"정답은 $z = -\frac{9}{10}$ (또는 $-0.9$)입니다. $50z=-45$입니다."),
])
def test_exact_decimal_and_supported_steps_preserve_generated_answer(target, message):
    result = guard(target, message)
    assert result["message"] == message
    assert result["output_verification"]["status"] == "checked"


@pytest.mark.parametrize("answer", [
    "w=-7/5 (또는 1.4)",
    "w=-7/5 (또는 -1.4001)",
    "w=-7/5 (또는 -1.4",
    "w=-7/5 (",
    "w=-7/(5 (또는 -1.4)",
    "w=-7/5 (또는 -1.4)+1",
    "w=-7/5 (또는 -1.4)이고 5w=7",
])
def test_invalid_alternate_or_bad_math_is_not_discarded(answer):
    result = guard(FRACTION, f"정답은 {answer}입니다. 5w=-7입니다.")
    assert result["output_guard"] == "generated_answer_replaced"


def test_restatement_does_not_count_as_work_or_allow_a_hint_to_give_the_answer():
    message = r"정답은 $w=-\frac{7}{5}$ (또는 $-1.4$)입니다."
    assert guard(FRACTION, message)["output_guard"] == "generated_answer_replaced"
    assert guard(FRACTION, message, "first_hint")["output_guard"] == "terminal_answer_removed"


@pytest.mark.parametrize('transition', [
    '양변을 -3/5로 나누면 -(3/5)v = -2/5입니다.',
    '양변을 -3/5로 나누어 항을 정리하면 -(3/5)v = -2/5입니다.',
    '-3/5*v=-2/5에서 양변에 3을 곱하면 v=2/3입니다.',
    '-3/5*v=-2/5에서 양변을 0으로 나누면 v=2/3입니다.',
])
def test_correct_final_value_does_not_validate_wrong_scaling(transition):
    target = '1.4-0.2(3v-(v-2))=(v+3)/5'
    result = guard(target, '정답은 v=2/3입니다. ' + transition)
    assert result.get('output_guard') == 'generated_answer_replaced'
    assert '-(3/5)*v=-2/5' in result['message']


def test_explicit_division_can_reverse_the_two_sides():
    message = '정답은 x=2입니다. 3x=6에서 양변을 3으로 나누면 2=x입니다.'
    assert guard('3x+4=10', message)['message'] == message


@pytest.mark.parametrize('target,explanation', [
    ('7-3(2x-1)=4x-20', '정답은 x=3입니다. 정답을 양변에 대입하면 -10x=-30이 됩니다.'),
    ('0.2(4u-3)+0.3=(u+2)/2', 'u=13/3입니다. 0.2(4u-3)+0.3을 계산하면 (3/10)u=13/10입니다.'),
    ('3x+2=11', '정답은 x=3입니다. 3x=9입니다. 대입하면 양변 모두 13이 됩니다.'),
])
def test_correct_solution_does_not_override_a_false_explanation(target, explanation):
    result = guard(target, explanation)
    assert result['output_guard'] == 'generated_answer_replaced'
    assert result['source'] == 'verified_answer'


def test_numeric_substitution_is_valid_after_collecting_terms():
    message = '정답은 x=3입니다. 3x=9입니다. 대입하면 양변 모두 11이 됩니다.'
    assert guard('3x+2=11', message)['message'] == message
