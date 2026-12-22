"""Trace state progression, nested aliases, input, and unsupported syntax."""

from django.test import SimpleTestCase

from explainer.tracer import run_trace


class TraceProgressionTests(SimpleTestCase):
    def test_semicolon_statements_capture_alias_and_nested_mutation(self):
        trace = run_trace("a=[1,[2]]; b=a; b[1].append(3); print(a)")
        self.assertIsNone(trace["error"])
        self.assertEqual(trace["stdout"].strip(), "[1, [2, 3]]")
        self.assertGreaterEqual(len(trace["steps"]), 4)
        first = trace["steps"][0]
        self.assertIn("a", first["locals"])
        second = trace["steps"][1]
        self.assertIn("b", second["locals"])
        self.assertIn(["local.a", "local.b"], second["aliases"])
        third = trace["steps"][2]
        self.assertEqual(third["locals"]["a"]["value"], "[1, [2, 3]]")
        self.assertEqual(third["locals"]["b"]["value"], "[1, [2, 3]]")
        self.assertIn(["local.a", "local.b"], third["aliases"])
        self.assertEqual(trace["steps"][-1]["stdout"].strip(), "[1, [2, 3]]")

    def test_input_can_be_replayed_and_is_recorded_as_a_string(self):
        trace = run_trace(
            'response = input("age? ")\nprint(response)',
            input_values=["14"],
        )
        self.assertIsNone(trace["error"])
        self.assertEqual(trace["inputs"], ["14"])
        self.assertEqual(trace["stdout"], "age? 14\n")
        self.assertEqual(trace["steps"][0]["locals"]["response"]["type"], "str")

    def test_input_can_be_split_directly_for_code_practice_solutions(self):
        trace = run_trace(
            "numbers = list(map(int, input().split()))\nprint(max(numbers))",
            input_values=["3 8 2"],
        )

        self.assertIsNone(trace["error"])
        self.assertEqual(trace["stdout"], "8\n")
        self.assertEqual(trace["inputs"], ["3 8 2"])

    def test_supported_safe_imports_still_trace(self):
        trace = run_trace("import math\nanswer = math.sqrt(9)\nprint(answer)")
        self.assertIsNone(trace["error"])
        self.assertEqual(trace["stdout"].strip(), "3.0")

    def test_classes_and_power_operator_are_explicitly_rejected(self):
        self.assertIn("ClassDef", run_trace("class Item:\n    pass")["error"])
        self.assertIn("** exponentiation", run_trace("answer = 2 ** 3")["error"])
