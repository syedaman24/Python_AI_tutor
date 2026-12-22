from django.contrib import admin
from .models import (
    Student, MisconceptionClass, Misconception, ExampleNote, Explanation,
    Submission, FollowUpAttempt, TraceFeedback,
)


class ExampleNoteInline(admin.TabularInline):
    model = ExampleNote
    extra = 1


class ExplanationInline(admin.TabularInline):
    model = Explanation
    extra = 1


@admin.register(Misconception)
class MisconceptionAdmin(admin.ModelAdmin):
    list_display = ("name", "misconception_class", "code_signal")
    list_filter = ("misconception_class",)
    search_fields = ("name", "description", "code_signal")
    inlines = (ExampleNoteInline, ExplanationInline)


admin.site.register(Student)
admin.site.register(MisconceptionClass)
admin.site.register(Submission)
admin.site.register(FollowUpAttempt)
admin.site.register(TraceFeedback)

# Register your models here.
