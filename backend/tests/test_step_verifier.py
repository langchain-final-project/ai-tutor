# 일차방정식 검증기의 합성 회귀 사례
# 실행: python3 -B -m unittest discover -s backend/tests -p 'test_step_verifier.py' -v
# 정상·오류·미확인·삭제·지원 범위와 완료 상태를 검사함


from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.tutor.step_verifier import (
    ASSESSMENT_REASONING_REQUIRED, EXPRESSION_PROFILE, INEQUALITY_PROFILE, INTEGER_PROFILE, RATIONAL_PROFILE, verify,
)


def problem(equation="2(x+3)=10", **changes):
    return {"schema_version": "verification-problem-v1", "id": "p1", "revision": "v1",
            "equation": equation, "variable": "x", "domain": "real", "confirmed": True,
            "profile": "linear-equation-v1", **changes}


def work(*texts):
    return {"schema_version": "verification-work-v1", "problem_id": "p1", "problem_revision": "v1",
            "steps": [{"id": f"s{i}", "text": text, "state": "active", "confirmed": True}
                      for i, text in enumerate(texts, 1)]}


class StepVerifierTests(unittest.TestCase):
    def test_standard_path(self):
        result = verify(problem(), work("2(x+3)=10", "2x+6=10", "2x=4", "x=2"))
        self.assertEqual((result["judgement"], result["completion"], result["valid_prefix_until_step_id"]),
                         ("correct", "complete", "s4"))
        self.assertIsNone(result["first_error_step_id"])

    def test_alternative_path_and_skipped_operations(self):
        for path in [("x+3=5", "x=2"), ("x=2",), ("2=x",), ("(x)=4/2",)]:
            with self.subTest(path=path):
                result = verify(problem(), work(*path))
                self.assertEqual(result["judgement"], "correct")
                self.assertEqual(result["completion"], "complete")

    def test_independent_linear_equation_requires_grounded_work(self):
        original = problem("2x+3=9")
        for lines in (("x=3",), ("9=2x+3", "x=3"), ("x=3+0",)):
            with self.subTest(lines=lines):
                result = verify(original, work(*lines), require_reasoning=True)
                self.assertEqual(result["judgement"], "correct")
                self.assertEqual(result["reason_code"], ASSESSMENT_REASONING_REQUIRED)
                self.assertEqual(result["completion"], "incomplete")
        for lines in (("2x=6", "x=3"), ("2x+3=9 → 2x=6 → x=3",), ("x=(9-3)/2=3",),
                      ("3=6/2=x",)):
            with self.subTest(lines=lines):
                result = verify(original, work(*lines), require_reasoning=True)
                self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))
        wrong = verify(original, work("2x=7 → x=3"), require_reasoning=True)
        self.assertEqual(wrong["first_error_step_id"], "s1")
        wrong_value = verify(original, work("x=(9-3)/2=4"), require_reasoning=True)
        self.assertEqual(wrong_value["first_error_step_id"], "s1")
        simple = verify(problem("x=3"), work("3=x"), require_reasoning=True)
        self.assertEqual(simple["completion"], "complete")

    def test_answer_padding_and_backward_equations_are_not_independent_reasoning(self):
        original = problem('2x+3=9')
        for lines in (
            ('x+0=3', 'x=3'), ('3=1(x)', 'x=3'), ('x=3/1',),
            ('x=3 → 2x=6 → x=3',), ('x=3', '2x=6', 'x=3'),
        ):
            with self.subTest(lines=lines):
                checked = verify(original, work(*lines), require_reasoning=True)
                self.assertEqual((checked['judgement'], checked['completion'], checked['reason_code']),
                                 ('correct', 'incomplete', ASSESSMENT_REASONING_REQUIRED))
                self.assertEqual(verify(original, work(*lines))['completion'], 'complete')
        for lines in (('2x=6', 'x+0=3', 'x=3'), ('x=3', 'x=(9-3)/2=3')):
            with self.subTest(lines=lines):
                self.assertEqual(verify(original, work(*lines), require_reasoning=True)['completion'], 'complete')

    def test_real_source_calculation_survives_neutral_padding(self):
        unit_difference = problem('2x+11=3x+4')
        for lines in (('x=(11−4)/(3−2)=7',), ('x=(11-4)/(3+(-2))=7',)):
            with self.subTest(lines=lines):
                self.assertEqual(verify(unit_difference, work(*lines), require_reasoning=True)['completion'], 'complete')
        padded_left = verify(problem('2x+3=9'), work('x+0=(9−3)/2=3', 'x=3'), require_reasoning=True)
        self.assertEqual((padded_left['judgement'], padded_left['completion']), ('correct', 'complete'))

        for original, lines in (
            (unit_difference, ('x=7/1=7',)),
            (unit_difference, ('x=7/(1+0)=7',)),
            (unit_difference, ('x=7/(2-1)=7',)),
            (problem('2x+3=9'), ('x+0=3*1=3', 'x=3')),
            (problem('x-7=0'), ('x=7+0',)),
        ):
            with self.subTest(lines=lines):
                checked = verify(original, work(*lines), require_reasoning=True)
                self.assertEqual((checked['judgement'], checked['reason_code']),
                                 ('correct', ASSESSMENT_REASONING_REQUIRED))

    def test_answer_padding_preserves_inequality_direction_without_certifying_work(self):
        original = problem('-2x>6', profile=INEQUALITY_PROFILE)
        for lines in (('x+0<-3', 'x<-3'), ('-3>1x', 'x<-3'), ('x<-3 → 2x<-6 → x<-3',)):
            with self.subTest(lines=lines):
                checked = verify(original, work(*lines), require_reasoning=True)
                self.assertEqual((checked['judgement'], checked['reason_code']),
                                 ('correct', ASSESSMENT_REASONING_REQUIRED))
        for lines in (('x<6/-2',), ('2x<-6', 'x<-3')):
            with self.subTest(lines=lines):
                self.assertEqual(verify(original, work(*lines), require_reasoning=True)['completion'], 'complete')
        wrong_direction = verify(original, work('x+0>-3', 'x<-3'), require_reasoning=True)
        self.assertEqual(wrong_direction['first_error_step_id'], 's1')

    def test_neutral_operations_do_not_turn_a_calculation_answer_into_work(self):
        cases = (
            ('(-7)+(+3)', INTEGER_PROFILE, ('-4+0=-4', '1*(-4)=-4', '(-4)+(2-2)=-4', '-4=-1-3=-4'), '-7+3=-4'),
            ('1/4+1/4', RATIONAL_PROFILE, ('(1+0)/2=1/2', '1/2*1=1/2'), '(1+1)/4=1/2'),
            ('4x-2x+6-3', EXPRESSION_PROFILE, ('2x+3+0=2x+3', '2x+0+3=2x+3', '2(x+0)+3=2x+3'), '2x+6-3=2x+3'),
        )
        for source, profile, answers, genuine in cases:
            original = problem(source, profile=profile)
            for answer in answers:
                with self.subTest(answer=answer):
                    checked = verify(original, work(answer), require_reasoning=True)
                    self.assertEqual((checked['judgement'], checked['completion'], checked['reason_code']),
                                     ('correct', 'incomplete', ASSESSMENT_REASONING_REQUIRED))
            self.assertEqual(verify(original, work(genuine), require_reasoning=True)['completion'], 'complete')

    def test_correct_prefix_incomplete(self):
        result = verify(problem(), work("x+3=5"))
        self.assertEqual((result["judgement"], result["completion"]), ("correct", "incomplete"))

    def test_right_answer_does_not_erase_wrong_work(self):
        result = verify(problem(), work("2(x+3)=10", "2x+3=10", "x=2"))
        self.assertEqual(result["judgement"], "incorrect")
        self.assertEqual(result["first_error_step_id"], "s2")
        self.assertEqual(result["first_observed_error_step_id"], "s2")
        self.assertEqual(result["completion"], "complete")
        self.assertEqual(result["valid_prefix_until_step_id"], "s1")

    def test_wrong_answer_is_incomplete(self):
        result = verify(problem(), work("x=3"))
        self.assertEqual((result["judgement"], result["completion"]), ("incorrect", "incomplete"))

    def test_unknown_before_error_cannot_establish_earliest_error(self):
        value = work("2x+6=10", "x+3=5", "x=3")
        value["steps"][1]["confirmed"] = False
        result = verify(problem(), value)
        self.assertEqual(result["judgement"], "incorrect")
        self.assertEqual(result["action"], "ask_confirmation")
        self.assertIsNone(result["first_error_step_id"])
        self.assertEqual(result["first_observed_error_step_id"], "s3")
        self.assertEqual(result["earliest_unresolved_step_id"], "s2")
        self.assertEqual(result["valid_prefix_until_step_id"], "s1")

    def test_unknown_after_error_preserves_confirmed_error(self):
        value = work("x=3", "x=2")
        value["steps"][1]["state"] = "uncertain"
        result = verify(problem(), value)
        self.assertEqual(result["first_error_step_id"], "s1")
        self.assertEqual(result["earliest_unresolved_step_id"], "s2")
        self.assertEqual(result["action"], "continue")
        self.assertEqual(result["completion"], "unknown")

    def test_unknown_input_is_not_student_error(self):
        for text in ("x?2", "답은 x=2 또는 x=3", "x==2", "x=", "2 3x=6", "$2$3x=46",
                     r"1\frac{1}{2}x=3", "x²=4"):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual(result["judgement"], "undetermined")
                self.assertEqual(result["action"], "ask_confirmation")
                self.assertIsNone(result["first_error_step_id"])

    def test_linear_step_uses_the_same_math_for_equivalent_student_notation(self):
        for text, plain in (("ｘ＝２", "x=2"), (r"x=\frac{4}{2}", "x=4/2"),
                            (r"답은 \(x=\frac{4}{2}\)입니다.", "x=4/2"), ("따라서 x=2", "x=2"),
                            ("x=4⁄2예요.", "x=4/2")):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))
                self.assertEqual(result["steps"][0]["text"], text)
                independent = verify(problem(), work(text), require_reasoning=True)
                self.assertEqual(independent["judgement"], "correct")
                expected = verify(problem(), work(plain), require_reasoning=True)
                self.assertEqual(independent["completion"], expected["completion"])
        self.assertEqual(verify(problem(), work("2·x=4"))["judgement"], "correct")
        wrong = verify(problem(), work(r"답은 \(x=\frac{6}{2}\)입니다."))
        self.assertEqual(wrong["first_error_step_id"], "s1")

    def test_stated_operations_check_both_sides_against_previous_line(self):
        source = problem("2x+6=12")
        lines = ("양변에서 6을 빼면 2x=6", "양변을 2로 나누면 3=x")
        result = verify(source, work(*lines), require_reasoning=True)
        self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))
        self.assertEqual([row["text"] for row in result["steps"]], list(lines))

        for line in ("양변을 2로 나누면 x+6=6", "양변을 2로 나누면 x=3", "양변에 0을 곱하면 x=3"):
            with self.subTest(line=line):
                result = verify(source, work(line))
                self.assertEqual(result["judgement"], "incorrect")
                self.assertEqual(result["first_error_step_id"], "s1")

        unknown = work("2x=6", "양변을 2로 나누면 x=3")
        unknown["steps"][0]["state"] = "uncertain"
        result = verify(source, unknown, require_reasoning=True)
        self.assertEqual(result["judgement"], "undetermined")
        self.assertIsNone(result["first_error_step_id"])
        self.assertEqual(result["steps"][1]["reason_code"], "previous_equation_unconfirmed")

    def test_supported_korean_variants_preserve_the_stated_math(self):
        source = problem("2x+6=12")
        valid = [
            ("2x=6 (양변에서 6을 뺌)", "양쪽을 2로 나누니까 x=3"),
            ("양변에서 6을 빼고 2로 나누면 x=3",),
        ]
        for lines in valid:
            with self.subTest(lines=lines):
                checked = verify(source, work(*lines))
                self.assertEqual((checked["judgement"], checked["completion"]), ("correct", "complete"))
                self.assertEqual([step["text"] for step in checked["steps"]], list(lines))
        wrong = verify(source, work("양변에서 6을 빼고 2로 곱하면 x=3"))
        self.assertEqual(wrong["judgement"], "incorrect")
        self.assertEqual(wrong["steps"][0]["reason_code"], "stated_operation_mismatch")

    def test_empty_unreadable_regions_keep_their_location(self):
        for text, state, confirmed in [("", "uncertain", False), (" ", "active", False),
                                       ("", "active", True)]:
            with self.subTest(text=text, state=state, confirmed=confirmed):
                value = work(text, "x=3")
                value["steps"][0].update(state=state, confirmed=confirmed)
                result = verify(problem(), value)
                self.assertEqual(result["action"], "ask_confirmation")
                self.assertEqual(result["earliest_unresolved_step_id"], "s1")
                self.assertIsNone(result["first_error_step_id"])
                self.assertEqual(result["first_observed_error_step_id"], "s2")

    def test_confirmed_deletion_excludes_wrong_line(self):
        value = work("x=3", "x=2")
        value["steps"][0]["state"] = "deleted"
        result = verify(problem(), value)
        self.assertEqual(result["judgement"], "correct")
        self.assertTrue(result["steps"][0]["skipped"])
        self.assertEqual(result["steps"][1]["previous_step_id"], None)

    def test_unconfirmed_deletion_is_not_silently_discarded(self):
        value = work("x=3", "x=2")
        value["steps"][0].update(state="deleted", confirmed=False)
        result = verify(problem(), value)
        self.assertEqual(result["judgement"], "undetermined")
        self.assertEqual(result["earliest_unresolved_step_id"], "s1")
        self.assertFalse(result["steps"][0]["skipped"])

    def test_no_active_work_routes_to_first_hint(self):
        for value in (work(), work("x=3")):
            if value["steps"]:
                value["steps"][0]["state"] = "deleted"
            result = verify(problem(), value)
            self.assertEqual((result["judgement"], result["action"], result["completion"]),
                             ("undetermined", "first_hint", "no_work"))

    def test_exact_fraction_decimal_and_minus(self):
        for equation, steps in [("x/2+1=2", ["x/2=1", "x=2"]),
                                ("0.1x=0.3", ["x=3"]),
                                ("−x=−2", ["x=2"]),
                                ("(1/2)x=1", ["x=2"]),
                                ("2（x+3）＝10", ["2×x=4", "x=2"]),
                                ("x+2(3)=8", ["x=2"])]:
            with self.subTest(equation=equation):
                result = verify(problem(equation), work(*steps))
                self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))

    def test_ambiguous_division_and_identifier_are_held(self):
        for text in ("1/2x=1", "2/3(x+1)=2", "1/-2x=-1", "x1=2"):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual(result["judgement"], "undetermined")
                self.assertEqual(result["action"], "ask_confirmation")

    def test_supported_explicit_fraction_product(self):
        result = verify(problem(), work("(1/2)*x=1", "x=2"))
        self.assertEqual(result["judgement"], "correct")

    def test_student_nonlinear_or_variable_denominator_is_held(self):
        for text in ("x*x=4", "x**2=4", "x^2=4", "1/x=1/2", "x/(x-x+1)=2"):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual(result["judgement"], "undetermined")
                self.assertIsNone(result["first_error_step_id"])

    def test_identity_contradiction_and_zero_division_are_not_equivalent(self):
        for text in ("0=0", "0=1", "x/0=2"):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual(result["judgement"], "incorrect")
                self.assertEqual(result["first_error_step_id"], "s1")

    def test_auxiliary_arithmetic_checks_values_without_replacing_the_equation(self):
        source = problem("2x+6=12")
        result = verify(source, work("12-6=6", "2x=6", "6÷2=3", "양변을 2로 나누면 ∴ x=3", "6÷2=3"),
                        require_reasoning=True)
        self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))
        self.assertEqual([row["reason_code"] for row in result["steps"]], [
            "verified_auxiliary_calculation", "equivalent_solution_set",
            "verified_auxiliary_calculation", "verified_stated_operation", "verified_auxiliary_calculation",
        ])
        wrong = verify(source, work("2x=6", "6÷2=4", "양변을 2로 나누면 x=3"))
        self.assertEqual(wrong["judgement"], "incorrect")
        self.assertEqual(wrong["first_error_step_id"], "s2")
        self.assertEqual(wrong["steps"][1]["reason_code"], "auxiliary_calculation_mismatch")
        self.assertEqual(wrong["steps"][2]["judgement"], "correct")

        auxiliary_only = verify(source, work("6÷2=3"))
        self.assertEqual((auxiliary_only["judgement"], auxiliary_only["completion"]), ("correct", "incomplete"))
        ungrounded_answer = verify(source, work("1+2=3", "x=3"), require_reasoning=True)
        self.assertEqual(ungrounded_answer["reason_code"], ASSESSMENT_REASONING_REQUIRED)

    def test_korean_denominator_explanation_preserves_declared_operation(self):
        source = problem("x+(x+x/2)/2=6x-4")
        for multiplier, judgement, code in (
            (4, "correct", "verified_stated_operation"),
            (3, "incorrect", "stated_operation_mismatch"),
        ):
            line = f"양변에 {multiplier}를 곱해서 분모를 없애면 4x+2(x+x/2)=24x-16이에요."
            result = verify(source, work(line, "7x=24x-16", "17x=16", "∴ x=16/17"))
            self.assertEqual(result["judgement"], judgement)
            self.assertEqual(result["steps"][0]["text"], line)
            self.assertEqual(result["steps"][0]["reason_code"], code)
            self.assertEqual(result["first_error_step_id"], None if multiplier == 4 else "s1")

    def test_unsupported_problem_never_judges_student(self):
        for original in [problem("x*x=4"), problem("1/x=1"), problem("0x=1"), problem("x=x"),
                         problem(domain="complex"), problem(profile="geometry-v1")]:
            with self.subTest(original=original):
                result = verify(original, work("x=3"))
                self.assertEqual((result["judgement"], result["action"]), ("undetermined", "unsupported"))
                self.assertIsNone(result["first_error_step_id"])

    def test_unconfirmed_problem_and_stale_revision(self):
        p, w = problem(), work("x=3")
        for change, expected_code in [("revision", "problem_revision_mismatch"),
                                      ("problem_id", "problem_revision_mismatch"),
                                      ("confirmed", "problem_unconfirmed")]:
            with self.subTest(change=change):
                a, b = deepcopy(p), deepcopy(w)
                if change == "confirmed":
                    a[change] = False
                else:
                    b["problem_revision" if change == "revision" else change] = "other"
                result = verify(a, b)
                self.assertEqual((result["judgement"], result["action"]), ("undetermined", "ask_confirmation"))
                self.assertEqual(result["reason_code"], expected_code)

    def test_contract_errors_are_explicit(self):
        values = []
        a, b = problem(), work("x=2"); a["extra"] = True; values.append((a, b))
        a, b = problem(), work("x=2"); del a["domain"]; values.append((a, b))
        a, b = problem(), work("x=2"); a["confirmed"] = 1; values.append((a, b))
        a, b = problem(), work("x=2"); b["steps"][0]["confirmed"] = 1; values.append((a, b))
        a, b = problem(), work("x=2", "x=2"); b["steps"][1]["id"] = "s1"; values.append((a, b))
        a, b = problem(), work("x=2"); b["steps"][0]["state"] = "approved"; values.append((a, b))
        a, b = problem(), work("x=2"); b["steps"][0]["text"] = 2; values.append((a, b))
        a, b = problem(), work("x=2"); a["variable"] = "xy"; values.append((a, b))
        a, b = problem(), work("x=2"); b["steps"] *= 101; values.append((a, b))
        for a, b in values:
            with self.subTest(problem=a, work=b):
                with self.assertRaises(ValueError): verify(a, b)

    def test_input_limits_and_code_are_not_executed(self):
        for text in ("(" * 40 + "x" + ")" * 40 + "=2", "-" * 40 + "x=2",
                     "9" * 40 + "x=2", "x+" * 200 + "x=2", "x=" + "1" * 600,
                     "__import__('os').system('echo unsafe')=2"):
            with self.subTest(text=text):
                result = verify(problem(), work(text))
                self.assertEqual(result["judgement"], "undetermined")

    def test_confirmed_raw_input_is_preserved_and_not_mutated(self):
        p, w = problem(), work(" 2（x+3）＝10 ", "x=2")
        snapshot = deepcopy((p, w))
        result = verify(p, w)
        self.assertEqual((p, w), snapshot)
        self.assertEqual(result["steps"][0]["text"], " 2（x+3）＝10 ")

    def test_supported_variable_is_not_hardcoded(self):
        result = verify(problem("3y=6", variable="y"), work("y=2"))
        self.assertEqual((result["judgement"], result["completion"]), ("correct", "complete"))


if __name__ == "__main__":
    unittest.main()
