"""Validate and summarize the labelled CSV evaluation corpus."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from explainer.dataset import load_dataset


class Command(BaseCommand):
    help = "Validate dataset/wrong_programs.csv before detector evaluation"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            default=settings.BASE_DIR / "dataset" / "wrong_programs.csv",
        )

    def handle(self, *args, **options):
        try:
            rows = load_dataset(options["dataset"])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        labels = sorted({int(row["label_misconception_id"]) for row in rows})
        self.stdout.write(self.style.SUCCESS(
            f"Loaded and validated {len(rows)} labelled programs across {len(labels)} labels."
        ))
