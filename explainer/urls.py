"""URL routes for the student explainer."""

from django.urls import path

from explainer import views

app_name = "explainer"

urlpatterns = [
    path("register/", views.register, name="register"),
    path(
        "login/",
        views.StudentLoginView.as_view(),
        name="login",
    ),
    path("logout/", views.StudentLogoutView.as_view(), name="logout"),
    path("", views.index, name="index"),
    path("analyze/", views.analyze, name="analyze"),
    path("clarify/", views.clarify, name="clarify"),
    path("followup/", views.followup, name="followup"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("submission/<int:submission_id>/", views.submission_detail, name="submission"),
    path("submission/<int:submission_id>/ai-tutor/", views.ai_tutor, name="ai-tutor"),
    path(
        "submission/<int:submission_id>/check-answer/",
        views.check_practice_answer,
        name="check-practice-answer",
    ),
    path(
        "submission/<int:submission_id>/practice-hint/",
        views.practice_hint,
        name="practice-hint",
    ),
    path("trace-feedback/<int:submission_id>/", views.trace_feedback, name="trace-feedback"),
]
