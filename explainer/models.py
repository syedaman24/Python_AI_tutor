"""Database models for the misconception explainer."""

from django.conf import settings
from django.db import models


class Student(models.Model):
    name = models.CharField(max_length=150)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name


class MisconceptionClass(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        verbose_name_plural = "misconception classes"

    def __str__(self) -> str:
        return self.name


class Misconception(models.Model):
    misconception_class = models.ForeignKey(
        MisconceptionClass, on_delete=models.CASCADE, related_name="misconceptions"
    )
    name = models.CharField(max_length=200)
    description = models.TextField()
    code_signal = models.CharField(max_length=100)
    clarifying_question = models.TextField()
    followup_question = models.TextField()
    option_a = models.CharField(max_length=300)
    option_b = models.CharField(max_length=300)
    option_c = models.CharField(max_length=300)
    option_d = models.CharField(max_length=300)
    correct_option = models.CharField(max_length=1, choices=[("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")])
    followup_feedback = models.TextField()

    def __str__(self) -> str:
        return self.name


class ExampleNote(models.Model):
    misconception = models.ForeignKey(
        Misconception, on_delete=models.CASCADE, related_name="example_notes"
    )
    text = models.TextField()
    language = models.CharField(max_length=20, default="english")


class Explanation(models.Model):
    LEVELS = (
        ("simple", "Simple"),
        ("normal", "Normal"),
        ("detailed", "Detailed"),
    )
    PARTS = (
        ("thought", "What you probably thought"),
        ("why", "Why that idea does not work"),
        ("correct", "The correct idea"),
    )

    misconception = models.ForeignKey(
        Misconception, on_delete=models.CASCADE, related_name="explanations"
    )
    level = models.CharField(max_length=10, choices=LEVELS)
    part = models.CharField(max_length=10, choices=PARTS)
    text = models.TextField()

    class Meta:
        unique_together = ("misconception", "level", "part")


class Submission(models.Model):
    LEVELS = (("simple", "Simple"), ("normal", "Normal"), ("detailed", "Detailed"))

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="submissions")
    code = models.TextField()
    note = models.TextField()
    expected_output = models.TextField()
    level = models.CharField(max_length=10, choices=LEVELS, default="normal")
    detected_misconception = models.ForeignKey(
        Misconception, null=True, blank=True, on_delete=models.SET_NULL
    )
    confidence = models.FloatField(default=0.0)
    alternatives = models.JSONField(default=list, blank=True)
    trace = models.JSONField(default=list, blank=True)
    ai_coach = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FollowUpAttempt(models.Model):
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name="followup_attempts"
    )
    chosen_option = models.CharField(max_length=1)
    is_correct = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)


class TraceFeedback(models.Model):
    submission = models.OneToOneField(
        Submission, on_delete=models.CASCADE, related_name="trace_feedback"
    )
    rating = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
