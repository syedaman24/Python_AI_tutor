from unittest.mock import patch
from types import SimpleNamespace

from django.test import TestCase
from django.test import Client
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.urls import reverse
from explainer.features import extract_features
from explainer.models import (
    ExampleNote, Explanation, FollowUpAttempt, Misconception, MisconceptionClass,
    Student, Submission, TraceFeedback,
)
from explainer.tracer import run_trace


AI_COACH_RESPONSE = {
    "generated": True,
    "analogy": "A shared list has two labels.",
    "hint": "Trace the object each name refers to.",
    "check_question": "What changes if you append through alias?",
    "practice_focus": "Tracking a shared list reference",
    "practice_question": "Write a script to read space-separated integers and print the largest.",
    "practice_reference_code": (
        "raw = input()\n"
        "scores = list(map(int, raw.split()))\n"
        "best = scores[0]\n"
        "for score in scores[1:]:\n"
        "    if score > best:\n"
        "        best = score\n"
        "print(best)"
    ),
    "practice_test_cases": [
        {"inputs": ["10 5 18"], "expected_output": "18"},
        {"inputs": ["-4 -9 -1"], "expected_output": "-1"},
        {"inputs": ["7"], "expected_output": "7"},
        {"inputs": ["3 12 4 2"], "expected_output": "12"},
    ],
    "practice_sample_input": "10 5 18",
    "practice_sample_output": "18",
    "practice_hint_1": "Follow each score through the loop.",
    "practice_hint_2": "Keep track of the highest score so far.",
    "message": "Generated locally.",
}


class MisconceptionCatalogueTests(TestCase):
    def test_seed_creates_complete_catalogue(self):
        call_command("seed_misconceptions")

        self.assertEqual(MisconceptionClass.objects.count(), 5)
        self.assertEqual(Misconception.objects.count(), 20)
        for misconception in Misconception.objects.all():
            self.assertGreaterEqual(
                ExampleNote.objects.filter(misconception=misconception).count(), 6
            )
            self.assertEqual(
                Explanation.objects.filter(misconception=misconception).count(), 9
            )

    def test_seed_migrates_legacy_ids_without_detaching_submissions(self):
        MisconceptionClass.objects.create(pk=1, name="References and copying")
        legacy = Misconception.objects.create(
            pk=41,
            misconception_class_id=1,
            name="Assignment copies a list",
            description="Legacy seeded record",
            code_signal="assignment_alias_of_list",
            clarifying_question="Question?",
            followup_question="Question?",
            option_a="A", option_b="B", option_c="C", option_d="D",
            correct_option="A", followup_feedback="Feedback",
        )
        student = Student.objects.create(name="Legacy learner")
        submission = Submission.objects.create(
            student=student, code="items=[]", note="", expected_output="",
            detected_misconception=legacy,
        )

        call_command("seed_misconceptions")
        submission.refresh_from_db()
        self.assertEqual(submission.detected_misconception_id, 1)
        self.assertFalse(Misconception.objects.filter(pk=41).exists())
        self.assertEqual(Misconception.objects.count(), 20)
        call_command("seed_misconceptions")
        submission.refresh_from_db()
        self.assertEqual(submission.detected_misconception_id, 1)


class AnalysisFeatureTests(TestCase):
    def test_ast_detects_mutable_default_and_list_alias(self):
        features = extract_features(
            "items = []\nalias = items\nalias.append(1)\n"
            "def collect(value=[]):\n    value.append(1)\n"
        )
        self.assertTrue(features["assignment_alias_of_list"])
        self.assertTrue(features["mutable_default_arg"])

    def test_ast_does_not_report_unrelated_alias(self):
        features = extract_features("left = 1\nright = 2\nprint(left + right)")
        self.assertFalse(features["assignment_alias_of_list"])

    def test_tracer_returns_line_events_and_output(self):
        trace = run_trace("answer = 6 * 7\nprint(answer)")
        self.assertIsNone(trace["error"])
        self.assertEqual(trace["stdout"].strip(), "42")
        self.assertTrue(any(step["line_no"] == 2 for step in trace["steps"]))

    def test_tracer_blocks_imports_and_file_access(self):
        self.assertIn("Only math", run_trace("import os")["error"])
        self.assertIn("open()", run_trace("open('secret.txt')")["error"])

    def test_tracer_allows_safe_standard_library_imports(self):
        trace = run_trace("import math\nprint(math.sqrt(9))")
        self.assertIsNone(trace["error"])
        self.assertEqual(trace["stdout"].strip(), "3.0")

    def test_tracer_stops_infinite_loop(self):
        trace = run_trace("while True:\n    pass")
        self.assertTrue(trace["error"])
        self.assertLessEqual(len(trace["steps"]), 1000)


class StudentFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_misconceptions")

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="student-204",
            password="TraceLab-test-123!",
        )
        self.student = Student.objects.create(
            name=self.user.get_username(),
            user=self.user,
        )
        self.client.force_login(self.user)

    def test_home_and_dashboard_render(self):
        self.assertEqual(self.client.get(reverse("explainer:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("explainer:dashboard")).status_code, 200)

    @patch("explainer.views.generate_tutor", return_value=AI_COACH_RESPONSE)
    def test_analyze_persists_submission_trace_and_ai_coach(self, generate):
        response = self.client.post(reverse("explainer:analyze"), {
            "code": "items = []\nalias = items\nalias.append(1)\nprint(items)",
            "note": "I expected these lists to be separate.",
            "expected_output": "[]",
            "level": "normal",
        })
        self.assertEqual(response.status_code, 200)
        submission = Submission.objects.get()
        self.assertTrue(submission.trace)
        self.assertEqual(submission.ai_coach["analogy"], AI_COACH_RESPONSE["analogy"])
        self.assertEqual(
            submission.ai_coach["practice_reference_code"],
            AI_COACH_RESPONSE["practice_reference_code"],
        )
        self.assertEqual(
            submission.ai_coach["practice_sample_output"],
            "18",
        )
        generate.assert_called_once()
        self.assertContains(response, "VISUAL CODE TRACE")
        self.assertContains(response, "PERSONALIZED AI COACH")
        self.assertContains(response, "NEW PRACTICE")

    def test_submission_followup_feedback_and_detail(self):
        misconception = Misconception.objects.first()
        submission = Submission.objects.create(
            student=self.student, code="print(1)", note="", expected_output="1",
            detected_misconception=misconception,
        )
        response = self.client.post(reverse("explainer:followup"), {
            "submission_id": submission.pk, "answer": misconception.correct_option,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["correct"])
        self.assertEqual(FollowUpAttempt.objects.count(), 1)
        rating = self.client.post(reverse("explainer:trace-feedback", args=[submission.pk]), {"rating": "5"})
        self.assertEqual(rating.status_code, 200)
        self.assertEqual(TraceFeedback.objects.get().rating, 5)
        self.assertEqual(self.client.get(reverse("explainer:submission", args=[submission.pk])).status_code, 200)

    def test_submission_result_exposes_accessible_result_tabs(self):
        submission = Submission.objects.create(
            student=self.student, code="print(1)", note="I expected 2", expected_output="2",
        )
        response = self.client.get(reverse("explainer:submission", args=[submission.pk]))
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, 'role="tab"', count=4)
        self.assertContains(response, 'role="tabpanel"', count=4)
        self.assertContains(response, 'aria-controls="panel-explanation"')
        self.assertContains(response, 'aria-controls="panel-trace"')
        self.assertContains(response, 'aria-controls="panel-coach"')
        self.assertContains(response, 'aria-controls="panel-practice"')

    def test_older_unmatched_result_prompts_for_a_new_practice_exercise(self):
        submission = Submission.objects.create(
            student=self.student,
            code="print(85.0)",
            note="to give average",
            expected_output="85.0",
            confidence=0.11,
        )

        response = self.client.get(
            reverse("explainer:submission", args=[submission.pk])
        )

        self.assertContains(response, "PRACTICE EXERCISE UNAVAILABLE")
        self.assertContains(response, "Submit your code again to generate a new practice example")
        self.assertContains(response, 'id="clarify-title"')

    def test_practice_panel_shows_fresh_exercise_and_answer_input(self):
        submission = Submission.objects.create(
            student=self.student,
            code="print(86.0)",
            note="to give average",
            expected_output="85.0",
            confidence=0.11,
            ai_coach={
                "analogy": "Compare the values like two measurements.",
                "hint": "Inspect the value before it is printed.",
                "check_question": "What output did the code print?",
                "practice_focus": "Tracing scores in a loop",
                "practice_question": "Write a script to read space-separated integers and print the largest.",
                "practice_reference_code": (
                    "raw = input()\n"
                    "scores = list(map(int, raw.split()))\n"
                    "best = scores[0]\n"
                    "for score in scores[1:]:\n"
                    "    if score > best:\n"
                    "        best = score\n"
                    "print(best)"
                ),
                "practice_test_cases": [
                    {"inputs": ["10 5 18"], "expected_output": "18"},
                    {"inputs": ["-4 -9 -1"], "expected_output": "-1"},
                    {"inputs": ["7"], "expected_output": "7"},
                    {"inputs": ["3 12 4 2"], "expected_output": "12"},
                ],
                "practice_sample_input": "10 5 18",
                "practice_sample_output": "18",
                "practice_hint_1": "Follow each score.",
                "practice_hint_2": "Track the highest score so far.",
            },
            trace=[{
                "event": "line",
                "stdout": "86.0\n",
            }],
        )

        response = self.client.get(
            reverse("explainer:submission", args=[submission.pk])
        )

        self.assertContains(response, "NEW PRACTICE")
        self.assertContains(response, "Write a script to read space-separated integers and print the largest.")
        self.assertContains(response, "Sample input")
        self.assertContains(response, "10 5 18")
        self.assertContains(response, "Expected output")
        self.assertContains(response, "86.0")
        self.assertContains(response, 'class="ai-practice-form"')
        self.assertContains(response, 'name="answer"')
        self.assertContains(response, "Your Python solution")
        self.assertContains(response, "Run and check my solution")
        self.assertContains(response, "Reveal hint 1 of 3")
        self.assertContains(response, "data-hint-url=")
        self.assertNotContains(response, "print(best)")
        self.assertNotContains(response, "What output did the code print?")

    def test_unmatched_result_explanation_shows_its_own_expected_and_actual_output(self):
        submission = Submission.objects.create(
            student=self.student,
            code="print(86.0)",
            note="to give average",
            expected_output="85.0",
            confidence=0.11,
            trace=[{
                "step": 1,
                "line_no": 1,
                "event": "line",
                "function": "<module>",
                "locals": {},
                "globals": {},
                "stdout": "86.0\n",
                "aliases": [],
                "inputs": [],
            }],
        )

        response = self.client.get(
            reverse("explainer:submission", args=[submission.pk])
        )

        self.assertContains(response, "to give average")
        self.assertContains(response, "86.0")
        self.assertContains(response, "85.0")
        self.assertNotContains(response, "value = 1")

    def test_overwritten_swap_has_specific_explanation_without_false_clarification(self):
        submission = Submission.objects.create(
            student=self.student,
            code="left = 3\nright = 8\nleft = right\nright = left",
            note="I expected the numbers to swap.",
            expected_output="left=8, right=3",
        )

        response = self.client.get(
            reverse("explainer:submission", args=[submission.pk])
        )

        self.assertContains(response, "swap-order issue")
        self.assertContains(response, "left, right = right, left")
        self.assertContains(response, "Assignments run one at a time")
        self.assertNotContains(response, "ONE QUICK CHECK")
        self.assertNotContains(response, "value = 1")

    @patch("explainer.views.generate_tutor", return_value=AI_COACH_RESPONSE)
    def test_empty_catalogue_still_accepts_ai_coached_submission(self, generate):
        Misconception.objects.all().delete()
        response = self.client.post(reverse("explainer:analyze"), {
            "code": "x = 1", "note": "not sure",
            "expected_output": "", "level": "simple",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No catalogue match yet")
        self.assertTrue(Submission.objects.get().ai_coach)

    @patch("explainer.views.generate_tutor", side_effect=[AI_COACH_RESPONSE, AI_COACH_RESPONSE])
    def test_low_confidence_submission_can_be_clarified_with_ai(self, generate):
        response = self.client.post(reverse("explainer:analyze"), {
            "code": "answer = 7", "note": "unsure about this",
            "expected_output": "", "level": "normal",
        })
        submission = Submission.objects.latest("created_at")
        self.assertContains(response, "ONE QUICK CHECK")
        clarified = self.client.post(reverse("explainer:clarify"), {
            "submission_id": submission.pk, "answer": "yes",
        })
        self.assertEqual(clarified.status_code, 302)
        submission.refresh_from_db()
        self.assertIn("Clarification: yes, I expected", submission.note)
        self.assertEqual(self.client.get(clarified.url).status_code, 200)
        self.assertEqual(generate.call_count, 2)

    @patch("explainer.views.generate_tutor", return_value={
        "generated": False,
        "message": "Ollama is unavailable.",
    })
    def test_analysis_is_not_saved_when_required_ai_is_unavailable(self, generate):
        response = self.client.post(reverse("explainer:analyze"), {
            "code": "print(1)",
            "note": "I expected 2",
            "expected_output": "2",
            "level": "normal",
        })

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "AI analysis is required", status_code=503)
        self.assertFalse(Submission.objects.exists())

    def test_dashboard_aggregates_repeat_mistakes(self):
        misconception = Misconception.objects.first()
        for _ in range(2):
            Submission.objects.create(
                student=self.student, code="print(1)", note="", expected_output="1",
                detected_misconception=misconception,
            )
        response = self.client.get(reverse("explainer:dashboard"))
        self.assertContains(response, "appeared 2 times")
        self.assertContains(response, misconception.misconception_class.name)


class StudentAccountTests(TestCase):
    def test_registration_creates_student_profile_and_signs_in(self):
        response = self.client.post(reverse("explainer:register"), {
            "username": "CS-204",
            "password1": "A-strong-test-password-204!",
            "password2": "A-strong-test-password-204!",
        })

        user = get_user_model().objects.get(username="CS-204")
        self.assertRedirects(response, reverse("explainer:index"))
        self.assertTrue(user.student_profile)
        self.assertEqual(user.student_profile.name, "CS-204")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_login_authenticates_with_student_id_and_password(self):
        user = get_user_model().objects.create_user(
            username="CS-301",
            password="A-strong-test-password-301!",
        )

        response = self.client.post(reverse("explainer:login"), {
            "username": "CS-301",
            "password": "A-strong-test-password-301!",
        })

        self.assertRedirects(response, reverse("explainer:index"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_unauthenticated_student_pages_redirect_to_login(self):
        response = self.client.get(reverse("explainer:dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('explainer:login')}?next={reverse('explainer:dashboard')}",
        )

    def test_student_cannot_open_another_accounts_submission(self):
        owner = get_user_model().objects.create_user(
            username="CS-owner",
            password="A-strong-test-password-owner!",
        )
        owner_student = Student.objects.create(name="CS-owner", user=owner)
        submission = Submission.objects.create(
            student=owner_student,
            code="print(1)",
            note="",
            expected_output="1",
        )
        stranger = get_user_model().objects.create_user(
            username="CS-stranger",
            password="A-strong-test-password-stranger!",
        )
        self.client.force_login(stranger)

        dashboard = self.client.get(reverse("explainer:dashboard"))
        response = self.client.get(
            reverse("explainer:submission", args=[submission.pk])
        )

        self.assertNotContains(dashboard, "CS-owner")
        self.assertEqual(response.status_code, 404)

    @patch("explainer.views.generate_tutor", return_value=AI_COACH_RESPONSE)
    @patch("explainer.views.detect_misconception")
    def test_analysis_uses_only_the_signed_in_student_history(
        self, detect, generate
    ):
        detect.return_value = SimpleNamespace(
            misconception=None,
            confidence=0.1,
            alternatives=[],
        )
        current_user = get_user_model().objects.create_user(
            username="CS-current",
            password="A-strong-test-password-current!",
        )
        current_student = Student.objects.create(
            name="CS-current",
            user=current_user,
        )
        Submission.objects.create(
            student=current_student,
            code="print('past current')",
            note="I expected a current-account result",
            expected_output="",
        )
        other_user = get_user_model().objects.create_user(
            username="CS-other",
            password="A-strong-test-password-other!",
        )
        other_student = Student.objects.create(name="CS-other", user=other_user)
        Submission.objects.create(
            student=other_student,
            code="print('past other')",
            note="This should not be shared",
            expected_output="",
        )
        self.client.force_login(current_user)

        response = self.client.post(reverse("explainer:analyze"), {
            "code": "print('new')",
            "note": "I expected something else",
            "expected_output": "different",
            "level": "normal",
        })

        self.assertEqual(response.status_code, 200)
        submission = Submission.objects.exclude(
            note="I expected a current-account result"
        ).get(student=current_student)
        from explainer.ai_tutor import _learning_history

        history = _learning_history(submission)
        self.assertEqual(len(history), 1)
        self.assertEqual(
            history[0]["student_note"],
            "I expected a current-account result",
        )
        generate.assert_called_once()


class CsrfEnforcementTests(TestCase):
    def test_analyze_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("explainer:analyze"), {})
        self.assertEqual(response.status_code, 403)
