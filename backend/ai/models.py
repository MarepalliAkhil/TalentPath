"""AI foundation models (Prompt 8, docs/AI_ARCHITECTURE.md).

Nothing here stores a raw prompt. Conversation memory and proposal arguments are encrypted; the call log
keeps a hash of the input, counts and outcomes only.
"""

import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField

from .fields import VectorField

AGENTS = ("hiring", "onboarding", "employee", "performance", "payroll", "admin", "hr")


class AISettings(models.Model):
    """One row (pk=1). Everything is OFF until an admin turns it on; every change is audited."""

    enabled = models.BooleanField(default=False)
    agents = models.JSONField(default=dict, blank=True)  # agent -> bool; missing means off
    embeddings_enabled = models.BooleanField(default=False)
    per_user_daily_requests = models.PositiveIntegerField(default=30)
    global_daily_requests = models.PositiveIntegerField(default=500)
    monthly_budget_inr = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("500"))
    timeout_seconds = models.PositiveSmallIntegerField(default=20)
    retries = models.PositiveSmallIntegerField(default=1)
    breaker_failures = models.PositiveSmallIntegerField(default=3)
    breaker_cooldown_seconds = models.PositiveIntegerField(default=300)
    max_tool_calls = models.PositiveSmallIntegerField(default=4)
    max_output_tokens = models.PositiveIntegerField(default=700)
    memory_turns = models.PositiveSmallIntegerField(default=6)
    budget_shutoff_month = models.CharField(
        max_length=7, blank=True, default=""
    )  # "2026-12" when the cap hit
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        verbose_name_plural = "AI settings"


class Outcome(models.TextChoices):
    OK = "ok", "Answered by the model"
    TEMPLATE = "template", "Model answer replaced by a template (number check)"
    REFUSED = "refused", "Refused (safety)"
    OFF = "off", "AI switched off: basic mode"
    AGENT_OFF = "agent_off", "Agent switched off: basic mode"
    CONSENT = "consent", "No consent yet"
    USER_CAP = "user_cap", "Daily limit for the person reached: basic mode"
    GLOBAL_CAP = "global_cap", "Daily limit reached: basic mode"
    BUDGET = "budget", "Monthly budget reached: basic mode"
    BREAKER = "breaker", "Provider paused after failures: basic mode"
    ERROR = "error", "Provider error: basic mode"
    NO_AGENT = "no_agent", "No assistant for this person: basic mode"


class AICall(models.Model):
    """One assistant turn. Hash of the input only: never the prompt or personal data."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=20)
    lifecycle_status = models.CharField(max_length=12, blank=True, default="")
    agent = models.CharField(max_length=20, blank=True, default="")
    provider = models.CharField(max_length=30, blank=True, default="")
    model = models.CharField(max_length=80, blank=True, default="")
    tools = models.JSONField(default=list, blank=True)  # names of tools the model asked for
    outcome = models.CharField(max_length=12)  # an Outcome value
    latency_ms = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_inr = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))
    input_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class ToolOutcome(models.TextChoices):
    OK = "ok", "Ran"
    PROPOSAL = "proposal", "Proposal created (needs the person's Confirm)"
    NOT_OFFERED = "not_offered", "Not one of this role's tools"
    DENIED = "denied", "Refused: permission or ownership"
    INVALID = "invalid", "Refused: arguments failed validation"
    ERROR = "error", "Failed"


class AIToolCall(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    call = models.ForeignKey(AICall, on_delete=models.CASCADE, related_name="tool_calls")
    tool = models.CharField(max_length=60)
    outcome = models.CharField(max_length=12)  # a ToolOutcome value
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class AIConsent(models.Model):
    """The first-use notice, accepted per person and version; withdrawing keeps the row with a time."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_consents")
    version = models.CharField(max_length=20)
    accepted_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-accepted_at"]


class AIMemory(models.Model):
    """Recent turns for one person, encrypted; the person can clear it at any time."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_memory")
    messages = EncryptedTextField(blank=True, default="[]")
    updated_at = models.DateTimeField(auto_now=True)


class ProposalStatus(models.TextChoices):
    PENDING = "pending", "Waiting for your Confirm"
    DONE = "done", "Confirmed and done"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"
    FAILED = "failed", "Could not be done"


class AIProposal(models.Model):
    """A change the model suggested. It never runs until the person presses Confirm, and then it runs
    through the normal service with the same permission checks (hiring and pay changes then follow
    their usual approvals)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_proposals")
    tool = models.CharField(max_length=60)
    args = EncryptedTextField(default="{}")
    summary = models.TextField()  # the whole card text the person confirms (an email body can be long)
    status = models.CharField(max_length=10, default=ProposalStatus.PENDING)
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AccessLabel(models.TextChoices):
    PUBLIC = "public", "Public"
    CANDIDATE = "candidate", "Candidates"
    EMPLOYEE = "employee", "Employees"
    STAFF = "staff", "Staff"
    HR = "hr", "HR only"


class SourceType(models.TextChoices):
    JOB = "job", "Job"
    HANDBOOK = "handbook", "Handbook section"
    POLICY = "policy", "Policy"
    LEARNING = "learning", "Learning resource"
    FAQ = "faq", "FAQ"
    COMPANY = "company", "Company profile"


class KnowledgeChunk(models.Model):
    """A searchable passage. Retrieval filters by the caller's access labels before any ranking."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_type = models.CharField(max_length=12, db_index=True)  # a SourceType value
    source_id = models.CharField(max_length=64)
    chunk_index = models.PositiveSmallIntegerField(default=0)
    title = models.CharField(max_length=200)
    text = models.TextField()
    link = models.CharField(max_length=200, blank=True, default="")
    access_label = models.CharField(max_length=10, db_index=True)  # an AccessLabel value
    version = models.PositiveIntegerField(default=1)
    checksum = models.CharField(max_length=64)
    embedding = VectorField(null=True, blank=True)
    embedding_model = models.CharField(max_length=80, blank=True, default="", db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "source_id", "chunk_index"], name="uniq_knowledge_chunk"
            )
        ]


class MockInterview(models.Model):
    """A candidate's practice interview (Prompt 9). Private to the candidate: not linked to any
    application, never shown to staff, never part of a score. Answers and feedback are encrypted."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mock_interviews"
    )
    job = models.ForeignKey("jobs.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    job_title = models.CharField(max_length=120)
    round_type = models.CharField(max_length=12)  # technical | hr | behavioural
    questions = models.JSONField(default=list)  # [{text, skill, look_for}] from the question bank
    answers = EncryptedTextField(blank=True, default="[]")  # JSON: [{answer, feedback}]
    summary = EncryptedTextField(blank=True, default="")  # JSON once finished
    status = models.CharField(max_length=10, default="active")  # active | done | abandoned
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class InterviewKit(models.Model):
    """Questions and a scoring rubric for one interview round (Prompt 9): drafted by HIRA, saved only
    after the recruiter confirms, then edited by people like any other plan setting."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    round = models.OneToOneField("interviews.InterviewRound", on_delete=models.CASCADE, related_name="kit")
    questions = models.JSONField(default=list)  # [{text, skill, look_for}]
    rubric = models.JSONField(default=list)  # [{criterion, look_for, levels}]
    status = models.CharField(max_length=10, default="draft")  # draft (edited by people from here on)
    source = models.CharField(max_length=10, default="hira")  # hira | edited
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)
