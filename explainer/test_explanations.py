"""Tests for explanation content at each selected detail level."""

from django.test import SimpleTestCase

from explainer.explain import (
    corrected_example,
    explanation_for,
    level_explanations,
    unmatched_level_explanations,
)


class ExplanationLevelTests(SimpleTestCase):
    def test_unmatched_explanation_changes_with_selected_level(self):
        explanations = level_explanations(None)

        self.assertEqual(set(explanations), {"simple", "normal", "detailed"})
        for part_index in range(3):
            with self.subTest(part=part_index):
                texts = {
                    explanations[level][part_index][2]
                    for level in ("simple", "normal", "detailed")
                }
                self.assertEqual(len(texts), 3)

    def test_overwritten_swap_gets_relevant_explanation_and_example_at_each_level(self):
        code = "first = 3\nsecond = 8\nfirst = second\nsecond = first"
        explanations = level_explanations(None, code)

        for level in ("simple", "normal", "detailed"):
            why = dict(
                (key, text) for key, _, text in explanations[level]
            )["why"]
            self.assertIn("both", why)
        self.assertEqual(
            corrected_example(None, code),
            "first, second = second, first",
        )
        self.assertEqual(
            corrected_example(None, "print('not a swap')"),
            "",
        )

    def test_unmatched_feedback_uses_each_submission_note_and_output(self):
        average = unmatched_level_explanations(
            "to give average", "85.0", "86.0\n"
        )
        division = unmatched_level_explanations(
            "I expected 5", "5", "2\n"
        )

        average_thought = dict((key, text) for key, _, text in average["normal"])
        division_thought = dict((key, text) for key, _, text in division["normal"])
        self.assertIn("to give average", average_thought["thought"])
        self.assertIn("86.0", average_thought["why"])
        self.assertIn("85.0", average_thought["thought"])
        self.assertIn("I expected 5", division_thought["thought"])
        self.assertIn("2", division_thought["why"])
        self.assertNotEqual(average_thought["why"], division_thought["why"])
        self.assertEqual(corrected_example(None), "")
