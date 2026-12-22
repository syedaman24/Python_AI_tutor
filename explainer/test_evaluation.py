"""Dataset schema and generated evaluation-report tests."""

import csv
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from explainer.dataset import load_dataset
from explainer.management.commands.seed_misconceptions import Command as SeedCommand


class DatasetTests(TestCase):
    def test_authored_dataset_has_all_labels_and_correct_programs(self):
        rows = load_dataset(Path(__file__).resolve().parents[1] / "dataset" / "wrong_programs.csv")
        self.assertGreaterEqual(len(rows), 60)
        labels = {int(row["label_misconception_id"]) for row in rows}
        self.assertEqual(labels, set(range(21)))

    def test_loader_rejects_missing_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("id,code\n1,print(1)\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_dataset(path)


class EvaluationCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SeedCommand().handle()

    @override_settings(MATCHING_BACKEND="tfidf")
    def test_evaluate_generates_metrics_and_confusion_outputs_from_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            dataset = folder / "tiny.csv"
            with dataset.open("w", encoding="utf-8", newline="") as output:
                writer = csv.writer(output)
                writer.writerow([
                    "id", "code", "note", "expected_output",
                    "label_misconception_id", "second_reviewer_label",
                ])
                writer.writerow([
                    1, "items=[]; alias=items; alias.append(1)",
                    "I expected b = a to make a separate list.", "[1]", 1, 1,
                ])
                writer.writerow([2, "print(2 + 2)", "", "4", 0, 0])
            call_command("evaluate", dataset=dataset, output_dir=folder)
            report = (folder / "report.md").read_text(encoding="utf-8")
            self.assertIn("Dataset programs | 2", report)
            self.assertIn("Top-1 accuracy | 100.0% (2/2)", report)
            self.assertTrue((folder / "confusion_matrix.csv").exists())
            self.assertTrue((folder / "confusion_matrix.png").exists())
