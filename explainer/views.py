"""Student submission, explanation, trace, feedback, and history views."""

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from explainer.ai_tutor import (
    assess_practice_answer,
    generate_tutor,
    practice_hint_for_submission,
)
from explainer.detector import detect_misconception
from explainer.explain import (
    corrected_example,
    explanation_for,
    level_explanations,
    unmatched_explanation_for,
    unmatched_level_explanations,
)
from explainer.features import find_overwritten_swap
from explainer.forms import (
    ClarifyForm,
    FollowUpForm,
    PracticeAnswerForm,
    PracticeHintForm,
    StudentAuthenticationForm,
    StudentRegistrationForm,
    SubmissionForm,
    TraceFeedbackForm,
)
from explainer.models import (
    FollowUpAttempt,
    MisconceptionClass,
    Misconception,
    Student,
    Submission,
    TraceFeedback,
)
from explainer.preprocess import clean_code, parse_code
from explainer.tracer import run_trace


def register(request):
    """Create a student account and its dedicated learning-history profile."""
    if request.user.is_authenticated:
        return redirect("explainer:index")
    form = StudentRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Student.objects.create(name=user.get_username(), user=user)
        login(request, user)
        return redirect("explainer:index")
    return render(request, "explainer/register.html", {"form": form})


class StudentLoginView(LoginView):
    template_name = "explainer/login.html"
    authentication_form = StudentAuthenticationForm
    redirect_authenticated_user = True


class StudentLogoutView(LogoutView):
    next_page = "explainer:login"


def _student_for_user(user):
    student, _ = Student.objects.get_or_create(
        user=user,
        defaults={"name": user.get_username()},
    )
    return student


def _owned_submission(request, submission_id, *related):
    return get_object_or_404(
        Submission.objects.select_related(*related),
        pk=submission_id,
        student__user=request.user,
    )


@login_required
def index(request):
    """Render the new-submission page with a safe empty catalogue state."""
    return render(request, "explainer/index.html", {
        "form": SubmissionForm(),
        "catalogue_count": Misconception.objects.count(),
    })


def _result_context(submission, syntax_error=None):
    misconception = submission.detected_misconception
    swap = find_overwritten_swap(submission.code) if not misconception else None
    trace = submission.trace or []
    trace_error = next(
        (step.get("message") for step in trace
         if step.get("event") == "error" and step.get("message")), "",
    )
    actual_output = next(
        (
            str(step.get("stdout", ""))
            for step in reversed(trace)
            if isinstance(step, dict) and step.get("stdout")
        ),
        "",
    )
    coach = submission.ai_coach or {}
    practice_fields = (
        "practice_focus", "practice_question", "practice_reference_code",
        "practice_hint_1", "practice_hint_2", "practice_test_cases",
        "practice_sample_input", "practice_sample_output",
    )
    practice_available = (
        all(
            isinstance(coach.get(field), str) and coach[field]
            for field in practice_fields
            if field != "practice_test_cases"
        )
        and isinstance(coach.get("practice_test_cases"), list)
        and bool(coach["practice_test_cases"])
    )
    if not misconception and not swap:
        explanations = unmatched_explanation_for(
            submission.level,
            submission.note,
            submission.expected_output,
            actual_output,
            trace_error,
        )
        all_explanations = unmatched_level_explanations(
            submission.note,
            submission.expected_output,
            actual_output,
            trace_error,
        )
    else:
        explanations = explanation_for(
            misconception, submission.level, submission.code
        )
        all_explanations = level_explanations(misconception, submission.code)
    try:
        question_options = [
            ("A", misconception.option_a),
            ("B", misconception.option_b),
            ("C", misconception.option_c),
            ("D", misconception.option_d),
        ] if misconception else []
    except AttributeError:
        question_options = []
    return {
        "submission": submission,
        "confidence_percent": round(submission.confidence * 100),
        "code_lines": submission.code.splitlines(),
        "misconception": misconception,
        "explanations": explanations,
        "all_explanations": all_explanations,
        "corrected_example": corrected_example(misconception, submission.code),
        "swap_detected": swap is not None,
        "alternatives": submission.alternatives or [],
        "needs_clarification": (
            not misconception and not swap and Misconception.objects.exists()
        ),
        "clarifying_question": (
            misconception.clarifying_question if misconception else
            "Did you expect a variable or value to change differently after this code ran?"
        ),
        "question_options": question_options,
        "trace": trace,
        "trace_error": trace_error,
        "practice_exercise": {
            "available": practice_available,
            "focus": coach.get("practice_focus", ""),
            "question": coach.get("practice_question", ""),
            "sample_input": coach.get("practice_sample_input", ""),
            "sample_output": coach.get("practice_sample_output", ""),
        },
        "feedback": getattr(submission, "trace_feedback", None),
        "syntax_error": syntax_error,
    }


@login_required
def analyze(request):
    """Validate, analyze, persist, and render one student submission."""
    if request.method != "POST":
        return redirect("explainer:index")
    form = SubmissionForm(request.POST)
    if not form.is_valid():
        return render(request, "explainer/index.html", {
            "form": form,
            "catalogue_count": Misconception.objects.count(),
        }, status=400)
    values = form.cleaned_data
    student = _student_for_user(request.user)
    code = clean_code(values["code"])
    _, syntax_error = parse_code(code)
    detection = detect_misconception(code, values["note"], values["expected_output"])
    sample_inputs = values["sample_input"].splitlines()[:10]
    trace_result = run_trace(code, input_values=sample_inputs)
    steps = trace_result.get("steps", [])
    if trace_result.get("error"):
        steps.append({"event": "error", "message": trace_result["error"], "line_no": None})
    submission = Submission(
        student=student,
        code=code,
        note=values["note"],
        expected_output=values["expected_output"],
        level=values["level"],
        detected_misconception=detection.misconception,
        confidence=detection.confidence,
        alternatives=detection.alternatives,
        trace=steps,
    )
    coach = generate_tutor(submission)
    if not coach["generated"]:
        return render(request, "explainer/index.html", {
            "form": form,
            "catalogue_count": Misconception.objects.count(),
            "ai_error": coach["message"],
        }, status=503)
    if student.pk is None:
        student.save()
    submission.ai_coach = {
        key: coach[key]
        for key in (
            "analogy", "hint", "check_question", "message",
            "practice_focus", "practice_question", "practice_reference_code",
            "practice_hint_1", "practice_hint_2", "practice_test_cases",
            "practice_sample_input", "practice_sample_output",
        )
    }
    submission.save()
    return render(request, "explainer/result.html", _result_context(submission, syntax_error))


@require_POST
@login_required
def clarify(request):
    """Append a Yes/No clarification and rerun detection on the saved submission."""
    form = ClarifyForm(request.POST)
    if not form.is_valid():
        return redirect("explainer:index")
    submission = _owned_submission(request, form.cleaned_data["submission_id"])
    answer_text = "yes, I expected the original variable or value to change" if form.cleaned_data["answer"] == "yes" else (
        "no, I did not expect the original variable or value to change"
    )
    clarification = f" Clarification: {answer_text}"
    submission.note = f"{submission.note[:500 - len(clarification)]}{clarification}".strip()
    detection = detect_misconception(submission.code, submission.note, submission.expected_output)
    submission.detected_misconception = detection.misconception
    submission.confidence = detection.confidence
    submission.alternatives = detection.alternatives
    coach = generate_tutor(submission)
    if not coach["generated"]:
        submission.refresh_from_db()
        context = _result_context(submission)
        context["ai_error"] = coach["message"]
        return render(request, "explainer/result.html", context, status=503)
    submission.ai_coach = {
        key: coach[key]
        for key in (
            "analogy", "hint", "check_question", "message",
            "practice_focus", "practice_question", "practice_reference_code",
            "practice_hint_1", "practice_hint_2", "practice_test_cases",
            "practice_sample_input", "practice_sample_output",
        )
    }
    submission.save(update_fields=(
        "note", "detected_misconception", "confidence", "alternatives", "ai_coach"
    ))
    return redirect(reverse("explainer:submission", args=(submission.pk,)))


@require_POST
@login_required
def followup(request):
    """Record a multiple-choice response and return the correctness feedback."""
    form = FollowUpForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Choose one of the answer options."}, status=400)
    submission = _owned_submission(request, form.cleaned_data["submission_id"])
    misconception = submission.detected_misconception
    if not misconception:
        return JsonResponse({"error": "There is no follow-up question for this result yet."}, status=400)
    chosen = form.cleaned_data["answer"]
    correct = chosen == misconception.correct_option
    FollowUpAttempt.objects.create(submission=submission, chosen_option=chosen, is_correct=correct)
    return JsonResponse({
        "correct": correct,
        "feedback": misconception.followup_feedback if correct else "Not quite. Review the explanation above, then try another small example.",
    })


@login_required
def dashboard(request):
    """Summarise the signed-in student's own attempts and practice accuracy."""
    student = _student_for_user(request.user)
    submissions = Submission.objects.select_related(
        "student", "detected_misconception__misconception_class"
    ).filter(student=student).order_by("-created_at")
    class_counts = {
        row["detected_misconception__misconception_class_id"]: row["total"]
        for row in submissions.filter(detected_misconception__isnull=False).order_by().values(
            "detected_misconception__misconception_class_id"
        ).annotate(total=Count("id"))
    }
    classes = list(MisconceptionClass.objects.all())
    submission_total = submissions.count()
    class_rows = [{
        "name": item.name,
        "count": class_counts.get(item.pk, 0),
        "percent": min(100, round(class_counts.get(item.pk, 0) * 100 / max(1, submission_total))),
    } for item in classes]

    topic_rows = list(
        submissions.filter(detected_misconception__isnull=False).order_by()
        .values("detected_misconception_id", "detected_misconception__name")
        .annotate(total=Count("id"))
        .order_by("-total", "detected_misconception__name")[:5]
    )
    repeats = next((row for row in topic_rows if row["total"] >= 2), None)
    attempts = FollowUpAttempt.objects.filter(submission__student=student)
    answer_total = attempts.count()
    correct_total = attempts.filter(is_correct=True).count()
    student_rows = []
    student_submissions = student.submissions.order_by("-created_at")
    student_rows.append({
        "student": student,
        "count": student_submissions.count(),
        "latest": student_submissions.first(),
        "accuracy": _student_accuracy(student.pk),
    })
    recent_submissions = [
        {"submission": item, "confidence_percent": round(item.confidence * 100)}
        for item in submissions[:30]
    ]
    return render(request, "explainer/dashboard.html", {
        "submission_rows": recent_submissions,
        "class_rows": class_rows,
        "topic_rows": topic_rows,
        "repeat": repeats,
        "student_rows": student_rows,
        "submission_count": submission_total,
        "student_id": request.user.get_username(),
        "accuracy": round(correct_total * 100 / answer_total) if answer_total else None,
        "answer_total": answer_total,
    })


def _student_accuracy(student_id):
    attempts = FollowUpAttempt.objects.filter(submission__student_id=student_id)
    count = attempts.count()
    return round(attempts.filter(is_correct=True).count() * 100 / count) if count else None


@login_required
def submission_detail(request, submission_id):
    submission = _owned_submission(
        request, submission_id, "detected_misconception", "student"
    )
    return render(request, "explainer/result.html", _result_context(submission))


@require_POST
@login_required
def ai_tutor(request, submission_id):
    """Return a local tutor hint without guessing when no diagnosis is confirmed."""
    submission = _owned_submission(
        request, submission_id, "detected_misconception"
    )
    result = generate_tutor(submission)
    if not result["generated"]:
        return JsonResponse(result, status=503)
    return JsonResponse({
        key: result[key]
        for key in ("generated", "analogy", "hint", "check_question", "message")
    })


@require_POST
@login_required
def check_practice_answer(request, submission_id):
    """Assess a practice answer against the sandboxed exercise output."""
    submission = _owned_submission(
        request, submission_id, "detected_misconception"
    )
    form = PracticeAnswerForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Write a Python solution before asking the system to check it."},
            status=400,
        )
    answer = form.cleaned_data["answer"]
    if not answer.strip():
        return JsonResponse(
            {"error": "Write a Python solution before asking the system to check it."},
            status=400,
        )
    result = assess_practice_answer(
        submission, answer
    )
    return JsonResponse(result, status=200 if result["checked"] else 503)


@require_POST
@login_required
def practice_hint(request, submission_id):
    """Reveal one of three progressively stronger hints."""
    submission = _owned_submission(request, submission_id)
    form = PracticeHintForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Choose a hint level from 1 to 3."}, status=400)
    result = practice_hint_for_submission(
        submission, int(form.cleaned_data["level"])
    )
    if result is None:
        return JsonResponse(
            {"error": "No concept-practice exercise is available. Submit the code again to generate one."},
            status=503,
        )
    return JsonResponse({"hint": result})


@require_POST
@login_required
def trace_feedback(request, submission_id):
    """Upsert a trace usefulness rating for this submission."""
    submission = _owned_submission(request, submission_id)
    form = TraceFeedbackForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Choose a rating from 1 to 5."}, status=400)
    feedback, _ = TraceFeedback.objects.update_or_create(
        submission=submission, defaults={"rating": form.cleaned_data["rating"]}
    )
    return JsonResponse({"saved": True, "rating": feedback.rating})
