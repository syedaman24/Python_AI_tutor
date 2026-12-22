"""Backend selection, deterministic fallback, and detector score boundaries."""

from unittest.mock import patch

from django.test import TestCase, override_settings
import numpy as np

from explainer.detector import (
    _sentence_transformer_similarities,
    _similarities,
    detect_misconception,
)
from explainer.management.commands.seed_misconceptions import Command
from explainer.models import ExampleNote, Misconception


class MatchingBackendTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Command().handle()

    @override_settings(MATCHING_BACKEND="auto")
    @patch("explainer.detector._sentence_transformer_similarities")
    def test_available_sentence_transformer_path_is_used(self, sentence_scores):
        sentence_scores.return_value = [0.81, 0.12]
        self.assertEqual(_similarities("note", ["one", "two"]), [0.81, 0.12])
        sentence_scores.assert_called_once()

    @override_settings(MATCHING_BACKEND="auto")
    @patch("explainer.detector._sentence_model")
    def test_sentence_transformer_vectors_use_cosine_similarity(self, sentence_model):
        sentence_model.return_value.encode.return_value = np.array([
            [1.0, 0.0], [0.8, 0.6], [0.0, 1.0],
        ])
        scores = _sentence_transformer_similarities("query", ["close", "different"])
        self.assertAlmostEqual(scores[0], 0.8)
        self.assertAlmostEqual(scores[1], 0.0)

    @patch("explainer.detector._sentence_model", side_effect=FileNotFoundError)
    def test_missing_local_model_returns_to_fallback(self, missing_model):
        self.assertIsNone(_sentence_transformer_similarities("query", ["example"]))
        missing_model.assert_called_once()

    @override_settings(MATCHING_BACKEND="auto")
    @patch("explainer.detector._sentence_transformer_similarities", return_value=None)
    def test_missing_model_uses_deterministic_tfidf_without_download(self, unavailable):
        scores = _similarities("same phrase", ["same phrase", "unrelated words"])
        repeated = _similarities("same phrase", ["same phrase", "unrelated words"])
        self.assertEqual(unavailable.call_count, 2)
        self.assertEqual(len(scores), 2)
        self.assertAlmostEqual(scores[0], 1.0)
        self.assertGreater(scores[0], scores[1])
        self.assertEqual(scores, repeated)

    @override_settings(MATCHING_BACKEND="tfidf")
    def test_configured_tfidf_backend_skips_sentence_model(self):
        with patch("explainer.detector._sentence_transformer_similarities") as sentence_scores:
            scores = _similarities("same phrase", ["same phrase"])
        sentence_scores.assert_not_called()
        self.assertAlmostEqual(scores[0], 1.0)


class DetectorConfidenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Command().handle()

    @override_settings(MATCHING_BACKEND="tfidf")
    def test_exact_catalogue_note_matches_with_neutral_code(self):
        misconception = Misconception.objects.get(pk=1)
        note = ExampleNote.objects.filter(misconception=misconception).first().text
        result = detect_misconception("answer = 2", note)
        self.assertEqual(result.misconception, misconception)
        self.assertGreaterEqual(result.confidence, 0.45)

    @override_settings(MATCHING_BACKEND="tfidf")
    def test_code_signal_does_not_force_high_confidence(self):
        result = detect_misconception(
            "items = []\nalias = items\nalias.append(1)",
            "",
        )
        self.assertEqual(result.confidence, 0.4)
        self.assertIsNone(result.misconception)
        self.assertTrue(result.needs_clarification)

    @override_settings(MATCHING_BACKEND="tfidf", DETECTOR_CONFIDENCE_THRESHOLD=0.6)
    def test_confidence_equal_to_threshold_is_accepted(self):
        misconception = Misconception.objects.get(pk=1)
        note = ExampleNote.objects.filter(misconception=misconception).first().text
        result = detect_misconception("answer = 2", note)
        self.assertEqual(result.misconception, misconception)
        self.assertFalse(result.needs_clarification)

    @override_settings(MATCHING_BACKEND="tfidf", DETECTOR_CONFIDENCE_THRESHOLD=0.61)
    def test_confidence_below_threshold_requests_clarification(self):
        misconception = Misconception.objects.get(pk=1)
        note = ExampleNote.objects.filter(misconception=misconception).first().text
        result = detect_misconception("answer = 2", note)
        self.assertIsNone(result.misconception)
        self.assertTrue(result.needs_clarification)
        self.assertEqual(len(result.alternatives), 3)
