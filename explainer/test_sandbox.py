"""Regression tests for the subprocess sandbox's reflective escape boundary."""

from django.test import SimpleTestCase

from explainer.tracer import run_trace


class SandboxSecurityTests(SimpleTestCase):
    def test_generator_frame_escape_cannot_reach_tracer_or_host_environment(self):
        payload = (
            "g = (x for x in [1])\n"
            "frame = g.gi_frame\n"
            "trace = frame.f_back.f_globals['trace']\n"
            "print(trace.__globals__['os'].environ)"
        )
        result = run_trace(payload)
        self.assertTrue(result["error"])
        self.assertEqual(result["stdout"], "")
        self.assertEqual(result["steps"], [])
        self.assertNotIn("PATH", result["stdout"])
        self.assertNotIn("USERPROFILE", result["stdout"])

    def test_unsafe_import_and_file_access_are_rejected(self):
        for payload in (
            "import os\nos.system('echo host')",
            "import sys\nprint(sys.path)",
            "open('host-file.txt').read()",
        ):
            with self.subTest(payload=payload):
                result = run_trace(payload)
                self.assertTrue(result["error"])
                self.assertEqual(result["stdout"], "")

    def test_allowed_module_repr_does_not_disclose_host_installation_paths(self):
        result = run_trace("import copy\nprint([copy])")
        self.assertIsNone(result["error"])
        self.assertEqual(result["stdout"].strip(), "[<module 'copy' (sandboxed)>]")
        self.assertNotIn("site-packages", result["stdout"])
        self.assertNotIn("Python314", result["stdout"])

    def test_indirect_reflection_and_generator_access_are_rejected(self):
        for payload in (
            "value = []\nprint(value.__class__)",
            "value = []\nprint(getattr(value, '__class__'))",
            "items = (item for item in [1])\nprint(items)",
            "dynamic_class = type('Example', (), {})",
        ):
            with self.subTest(payload=payload):
                result = run_trace(payload)
                self.assertTrue(result["error"])
                self.assertEqual(result["stdout"], "")

    def test_class_and_exponentiation_are_rejected_explicitly(self):
        class_result = run_trace("class Example:\n    pass")
        power_result = run_trace("answer = 2 ** 4")
        self.assertIn("ClassDef", class_result["error"])
        self.assertIn("** exponentiation", power_result["error"])

    def test_timeout_remains_bounded(self):
        result = run_trace("while True:\n    pass", timeout=0.25)
        self.assertIn("too long", result["error"])
        self.assertLessEqual(len(result["steps"]), 1000)
