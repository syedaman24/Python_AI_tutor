"""Seed or refresh the 20-misconception catalogue."""

from django.core.management.base import BaseCommand
from django.db import transaction

from explainer.catalogue import CLASSES, HINGLISH_MARKERS, MISCONCEPTIONS
from explainer.models import (
    ExampleNote,
    Explanation,
    Misconception,
    MisconceptionClass,
    Submission,
)


def _idea_from_note(note):
    idea = note.lower().rstrip(".")
    for prefix in (
        "i expected ", "i thought ", "i used ", "i changed ", "i modified ",
        "i assigned ", "i printed ", "i put ", "i compared ", "i tried ",
    ):
        if idea.startswith(prefix):
            return idea[len(prefix):]
    return idea


class Command(BaseCommand):
    help = "Seed or refresh the 20 misconception catalogue records"

    def handle(self, *args, **options):
        with transaction.atomic():
            prior_ids_by_name = {}
            for existing in Misconception.objects.order_by("pk"):
                prior_ids_by_name.setdefault(existing.name, existing.pk)

            for index, class_name in enumerate(CLASSES, start=1):
                MisconceptionClass.objects.update_or_create(
                    pk=index, defaults={"name": class_name}
                )

            seeded_ids = []
            for offset, (name, signal, plain_note) in enumerate(MISCONCEPTIONS):
                misconception_class = MisconceptionClass.objects.get(pk=(offset // 4) + 1)
                idea = _idea_from_note(plain_note)
                misconception, _ = Misconception.objects.update_or_create(
                    pk=offset + 1,
                    defaults={
                        "misconception_class": misconception_class,
                        "name": name,
                        "description": f"{name}. This is a common reason for a wrong Python result.",
                        "code_signal": signal,
                        "clarifying_question": f"Did you expect {idea}?",
                        "followup_question": f"Which idea is correct for: {name}?",
                        "option_a": "Understand Python's actual rule",
                        "option_b": "The language guessed the intended result",
                        "option_c": "A variable always copies automatically",
                        "option_d": "The code executes only at the end",
                        "correct_option": "A",
                        "followup_feedback": (
                            f"Yes. {name} means Python follows a specific rule rather than guessing intent."
                        ),
                    },
                )
                prior_id = prior_ids_by_name.get(name)
                if prior_id and prior_id != misconception.pk:
                    Submission.objects.filter(
                        detected_misconception_id=prior_id
                    ).update(detected_misconception_id=misconception.pk)
                seeded_ids.append(misconception.pk)

                ExampleNote.objects.filter(misconception=misconception).delete()
                Explanation.objects.filter(misconception=misconception).delete()
                note_texts = [
                    plain_note,
                    f"I thought {name.lower()}",
                    f"My Python result was wrong because of {name.lower()}",
                    f"Bhai {HINGLISH_MARKERS[offset]}",
                    f"Mujhe laga {name.lower()}",
                    f"Code ka result alag hai, maybe {name.lower()}",
                ]
                if offset == 5:
                    note_texts.append("Bhai function me value badli toh caller ko milni chahiye")
                if offset == 17:
                    note_texts.append("I thought print gives a value back to the caller.")
                for text in note_texts:
                    ExampleNote.objects.create(
                        misconception=misconception,
                        text=text,
                        language=(
                            "hinglish"
                            if text.lower().startswith(("bhai ", "mujhe ", "code ka "))
                            else "english"
                        ),
                    )

                explanations = {
                    "thought": (
                        f"You may have expected {idea}.",
                        f"You probably expected {idea}. The code, however, follows Python's normal rule.",
                        f"Your mental model appears to treat {name.lower()} as a language guess about intent. Python instead applies a precise rule.",
                    ),
                    "why": (
                        f"This idea does not work because Python handles {name.lower()} differently.",
                        f"Python follows the rule for {name.lower()}, so the result may differ from the intention in the note.",
                        f"The relevant Python rule is not based on intent. Names, objects, scope, iteration, or types determine the actual behaviour.",
                    ),
                    "correct": (
                        f"Correct idea: Python applies the rule for {name.lower()}.",
                        f"Apply the Python rule for {name.lower()}, test it with a tiny example, and trace the exact variables.",
                        f"Correct idea with Python rule: {plain_note} Compare the relevant object, scope, type, or control-flow behaviour before changing code.",
                    ),
                }
                for level_index, level in enumerate(("simple", "normal", "detailed")):
                    for part, texts in explanations.items():
                        Explanation.objects.create(
                            misconception=misconception,
                            level=level,
                            part=part,
                            text=texts[level_index],
                        )

            Misconception.objects.exclude(pk__in=seeded_ids).delete()

        self.stdout.write(self.style.SUCCESS("Seeded 5 classes and 20 misconceptions."))
