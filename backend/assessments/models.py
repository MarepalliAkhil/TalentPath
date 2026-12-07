"""Assignment round (Prompt 2, D-89 to D-91): templates, the per-job choice and one attempt per
application.

An attempt keeps a snapshot of the questions it was sent with, so editing a template later never
changes a score already given.
"""

import uuid

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField


class TemplateKind(models.TextChoices):
    APTITUDE = "aptitude", "Aptitude"
    CODING = "coding", "Coding concepts"
    SQL = "sql", "SQL"
    DOMAIN = "domain", "Domain"


class QuestionKind(models.TextChoices):
    MCQ = "mcq", "Multiple choice"
    MSQ = "msq", "Multiple select"
    SHORT = "short", "Short answer"
    CODE = "code", "Code or SQL"


class AssignmentTemplate(models.Model):
    """5 to 10 questions. Each question is a dict: id, kind, section, prompt, marks, options and
    answer (choice questions), keywords (short and code questions) and language (code)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=TemplateKind.choices)
    description = models.CharField(max_length=400, blank=True, default="")
    instructions = models.TextField(blank=True, default="")
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    questions = models.JSONField(default=list)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class JobAssignment(models.Model):
    """The recruiter's choice for one job: which template, how long, and the pass mark."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.OneToOneField("jobs.Job", on_delete=models.CASCADE, related_name="assignment")
    template = models.ForeignKey(AssignmentTemplate, on_delete=models.PROTECT, related_name="jobs")
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    pass_percent = models.PositiveSmallIntegerField(default=60)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)


class AttemptStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Sent, not started"
    IN_PROGRESS = "in_progress", "In progress"
    SUBMITTED = "submitted", "Submitted"
    MISSED = "missed", "Not taken (window closed)"


FINISHED_ATTEMPT = (AttemptStatus.SUBMITTED, AttemptStatus.MISSED)


class AssignmentAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.OneToOneField(
        "applications.Application", on_delete=models.CASCADE, related_name="assignment_attempt"
    )
    template = models.ForeignKey(AssignmentTemplate, on_delete=models.PROTECT, related_name="attempts")
    template_name = models.CharField(max_length=120)
    questions = models.JSONField(default=list)  # snapshot at send time
    duration_minutes = models.PositiveSmallIntegerField()
    pass_percent = models.PositiveSmallIntegerField()
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    status = models.CharField(
        max_length=12, choices=AttemptStatus.choices, default=AttemptStatus.SCHEDULED, db_index=True
    )
    # Single use: the link starts exactly one attempt; the browser that started it gets a key.
    token_used_at = models.DateTimeField(null=True, blank=True)
    session_hash = models.CharField(max_length=64, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    auto_submitted = models.BooleanField(default=False)
    answers = EncryptedTextField(blank=True, default="")  # JSON {question id: answer}
    # Integrity signals, counted by the page: not proof of anything (D-91).
    time_spent = models.JSONField(default=dict, blank=True)  # {question id: seconds}
    tab_switches = models.PositiveIntegerField(default=0)
    paste_events = models.PositiveIntegerField(default=0)
    pastes_by_question = models.JSONField(default=dict, blank=True)
    # Scoring: automatic marks, then the recruiter's overrides for short and code answers.
    auto_marks = models.JSONField(default=dict, blank=True)
    review_marks = models.JSONField(default=dict, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    score = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    max_score = models.DecimalField(max_digits=6, decimal_places=1, default=0)
    percent = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, db_index=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
