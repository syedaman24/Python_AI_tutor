"""Evaluate misconception ranking and tracing on the labelled CSV dataset."""

import csv
import math
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from explainer.dataset import load_dataset
from explainer.detector import detect_misconception
from explainer.models import (
    FollowUpAttempt, Misconception, MisconceptionClass, TraceFeedback,
)
from explainer.tracer import run_trace


class Command(BaseCommand):
    help = "Evaluate the detector and tracer against dataset/wrong_programs.csv"

    def add_arguments(self, parser):
        parser.add_argument("--dataset", type=Path, default=settings.BASE_DIR / "dataset" / "wrong_programs.csv")
        parser.add_argument("--output-dir", type=Path, default=settings.BASE_DIR / "evaluation")

    def handle(self, *args, **options):
        try:
            rows = load_dataset(options["dataset"])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        catalogue_ids = set(Misconception.objects.values_list("pk", flat=True))
        if catalogue_ids != set(range(1, 21)):
            raise CommandError(
                "The evaluation dataset expects misconception IDs 1–20. "
                "Run `python manage.py seed_misconceptions` first."
            )

        labels = []
        predictions = []
        second_labels = []
        confidences = []
        low_confidence = 0
        clarified = 0
        top1_correct = 0
        top3_correct = 0
        trace_success = 0
        class_totals = {}
        class_correct = {}

        for row in rows:
            truth = int(row["label_misconception_id"])
            second = int(row["second_reviewer_label"])
            detection = detect_misconception(row["code"], row["note"], row["expected_output"])
            prediction = detection.misconception.pk if detection.misconception else 0
            alternative_ids = {item["id"] for item in detection.alternatives}
            correct = prediction == truth
            top1_correct += int(correct)
            top3_correct += int(
                (truth == 0 and prediction == 0) or (truth != 0 and truth in alternative_ids)
            )
            labels.append(truth)
            predictions.append(prediction)
            second_labels.append(second)
            confidences.append(detection.confidence)
            is_low = detection.confidence < settings.DETECTOR_CONFIDENCE_THRESHOLD
            low_confidence += int(is_low)
            clarified += int(is_low and detection.needs_clarification)
            group = "Correct programs" if truth == 0 else str((truth - 1) // 4 + 1)
            class_totals[group] = class_totals.get(group, 0) + 1
            class_correct[group] = class_correct.get(group, 0) + int(correct)

            trace = run_trace(row["code"])
            trace_error = trace.get("error") or ""
            failed_to_run = any(
                marker in trace_error.lower()
                for marker in ("took too long", "could not be started", "stopped safely")
            )
            trace_success += int(not failed_to_run)

        count = len(rows)
        average_confidence = sum(confidences) / count
        class_names = {
            str(item.pk): item.name for item in MisconceptionClass.objects.order_by("pk")
        }
        per_class = {
            "Correct programs" if group == "Correct programs" else class_names.get(group, f"Class {group}"): (
                class_correct[group], class_totals[group]
            )
            for group in sorted(class_totals, key=lambda value: (value == "Correct programs", value))
        }
        try:
            from sklearn.metrics import cohen_kappa_score
            kappa = cohen_kappa_score(labels, second_labels)
            if not math.isfinite(float(kappa)):
                kappa = 0.0
        except ImportError as exc:
            raise CommandError("Evaluation requires scikit-learn, listed in requirements.txt.") from exc

        output_dir = options["output_dir"]
        output_dir.mkdir(parents=True, exist_ok=True)
        self._write_confusion(output_dir / "confusion_matrix.csv", labels, predictions)
        self._write_confusion_png(output_dir / "confusion_matrix.png", labels, predictions)
        report_path = output_dir / "report.md"
        report_path.write_text(
            self._report(
                count, top1_correct, top3_correct, per_class, average_confidence,
                low_confidence, clarified, kappa, trace_success,
                reviewer_labels_identical=(labels == second_labels),
            ),
            encoding="utf-8",
        )
        self.stdout.write(self.style.SUCCESS(
            f"Evaluated {count} programs; top-1 {top1_correct / count:.1%}, "
            f"top-3 {top3_correct / count:.1%}; report: {report_path}"
        ))

    @staticmethod
    def _write_confusion(path, truth, predicted):
        labels = list(range(21))
        matrix = [[0 for _ in labels] for _ in labels]
        for actual, guess in zip(truth, predicted):
            matrix[actual][guess] += 1
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["actual/predicted"] + labels)
            for label, row in zip(labels, matrix):
                writer.writerow([label] + row)

    @staticmethod
    def _write_confusion_png(path, truth, predicted):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from sklearn.metrics import ConfusionMatrixDisplay, confusion_matrix

        matrix = confusion_matrix(truth, predicted, labels=list(range(21)))
        figure, axis = plt.subplots(figsize=(12, 10))
        ConfusionMatrixDisplay(matrix, display_labels=list(range(21))).plot(
            ax=axis, colorbar=False, xticks_rotation=90, values_format="d",
        )
        axis.set_title("Misconception evaluation confusion matrix (0 = no match)")
        figure.tight_layout()
        figure.savefig(path, dpi=140)
        plt.close(figure)

    @staticmethod
    def _report(
        count, top1_correct, top3_correct, per_class, average_confidence,
        low_confidence, clarified, kappa, trace_success, reviewer_labels_identical,
    ):
        lines = [
            "# Evaluation report",
            "",
            "Generated from `dataset/wrong_programs.csv` by `python manage.py evaluate`.",
            "",
            "## Detector metrics",
            "",
            "| Metric | Result |",
            "|---|---:|",
            f"| Dataset programs | {count} |",
            f"| Top-1 accuracy | {top1_correct / count:.1%} ({top1_correct}/{count}) |",
            f"| Top-3 accuracy | {top3_correct / count:.1%} ({top3_correct}/{count}) |",
            f"| Average confidence | {average_confidence:.3f} |",
            f"| Low-confidence cases | {low_confidence}/{count} ({low_confidence / count:.1%}) |",
            f"| Low-confidence cases asking for clarification | {clarified}/{low_confidence} "
            f"({clarified / low_confidence:.1%} when applicable) |" if low_confidence else
            "| Low-confidence cases asking for clarification | 0/0 (not applicable) |",
            f"| Cohen's kappa (reviewer labels) | {kappa:.3f} |",
            "",
            "## Accuracy by class",
            "",
            "| Class | Correct | Programs | Accuracy |",
            "|---|---:|---:|---:|",
        ]
        for name, (correct, total) in per_class.items():
            lines.append(f"| {name} | {correct} | {total} | {correct / total:.1%} |")
        lines.extend([
            "",
            "## Trace and interaction metrics",
            "",
            "| Metric | Result |",
            "|---|---:|",
            f"| Trace success (no start failure or timeout) | {trace_success}/{count} "
            f"({trace_success / count:.1%}) |",
        ])
        followups = FollowUpAttempt.objects.count()
        correct_followups = FollowUpAttempt.objects.filter(is_correct=True).count()
        rating_count = TraceFeedback.objects.count()
        rating_average = (
            sum(TraceFeedback.objects.values_list("rating", flat=True)) / rating_count
            if rating_count else None
        )
        lines.extend([
            f"| Stored follow-up correctness | "
            f"{correct_followups}/{followups} ({correct_followups / followups:.1%}) |"
            if followups else "| Stored follow-up correctness | No stored attempts |",
            f"| Stored trace-helpfulness ratings | {rating_count}; average {rating_average:.2f}/5 |"
            if rating_average is not None else "| Stored trace-helpfulness ratings | No stored ratings |",
            "",
            "Confusion counts are in `confusion_matrix.csv`; the visualization is "
            "`confusion_matrix.png`. Synthetic labelled examples are not a substitute "
            "for evaluation on independently collected student submissions.",
            (
                "The primary and second-review labels in this synthetic CSV are identical; "
                "its kappa is a command/schema check, not independent annotator reliability."
                if reviewer_labels_identical else
                "The two label columns differ on some synthetic examples; validate agreement "
                "with independently reviewed real submissions before drawing research conclusions."
            ),
            "",
        ])
        return "\n".join(lines)
