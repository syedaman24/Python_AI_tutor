"""Validated forms for student submissions and result interactions."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm


class StudentAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label="Student ID",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )


class StudentRegistrationForm(UserCreationForm):
    username = forms.CharField(
        label="Student ID",
        max_length=150,
        help_text="Choose a unique ID to use when you sign in.",
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username",)


class SubmissionForm(forms.Form):
    code = forms.CharField(
        label="Python code", max_length=5000,
        widget=forms.Textarea(attrs={"rows": 12, "spellcheck": "false", "maxlength": "5000"}),
    )
    note = forms.CharField(
        label="What did you expect to happen?", max_length=500,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": "500"}),
    )
    expected_output = forms.CharField(
        label="Expected output", required=False, max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Optional"}),
    )
    sample_input = forms.CharField(
        label="Sample input for input()",
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "One response per line"}),
    )
    level = forms.ChoiceField(
        choices=(("simple", "Simple"), ("normal", "Normal"), ("detailed", "Detailed")),
        initial="normal",
    )


class ClarifyForm(forms.Form):
    submission_id = forms.IntegerField(widget=forms.HiddenInput)
    answer = forms.ChoiceField(
        choices=(("yes", "Yes"), ("no", "No")),
        widget=forms.RadioSelect,
    )


class FollowUpForm(forms.Form):
    submission_id = forms.IntegerField()
    answer = forms.ChoiceField(choices=(("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")))


class PracticeAnswerForm(forms.Form):
    answer = forms.CharField(
        strip=False,
        max_length=5000,
        widget=forms.Textarea(attrs={
            "rows": 10,
            "spellcheck": "false",
            "maxlength": "5000",
            "placeholder": "Write your Python solution here…",
        }),
    )


class PracticeHintForm(forms.Form):
    level = forms.ChoiceField(choices=(("1", "1"), ("2", "2"), ("3", "3")))


class TraceFeedbackForm(forms.Form):
    rating = forms.IntegerField(min_value=1, max_value=5)
