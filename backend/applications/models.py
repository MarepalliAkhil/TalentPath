import re
import secrets
import uuid

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from core.fields import EncryptedTextField


class ApplicationStatus(models.TextChoices):
    """The hiring pipeline (Prompt 2, D-88). The order is enforced in applications/pipeline.py."""

    APPLIED = "applied", "Applied"
    SHORTLISTED = "shortlisted", "Shortlisted"
    ASSIGNMENT = "assignment", "Assignment"
    TECHNICAL = "technical", "Technical interview"
    SELECTED = "selected", "Selected (sent to HR)"
    HR_ROUND = "hr_round", "HR round"
    OFFER = "offer", "Offer"
    ONBOARDING = "onboarding", "Onboarding"
    HIRED = "hired", "Employee"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"


class HrOutcome(models.TextChoices):
    NONE = "", "Not recorded"
    PASSED = "passed", "Passed"
    NOT_PASSED = "not_passed", "Not passed"


class RejectionReason(models.TextChoices):
    SKILLS_GAP = "skills_gap", "Required skills not shown"
    EXPERIENCE_GAP = "experience_gap", "Experience below what the role needs"
    STRONGER_FIT = "stronger_fit", "Other candidates were a closer fit"
    ROLE_FILLED = "role_filled", "Role filled or closed"
    INTERVIEW_OUTCOME = "interview_outcome", "Interview outcome"
    NO_RESPONSE = "no_response", "Candidate did not respond"
    OTHER = "other", "Other"


class Source(models.TextChoices):
    """Where an application came from (week 4A analytics)."""

    CAREER_SITE = "career_site", "Career site"
    INTERNAL = "internal", "Internal"
    REFERRAL = "referral", "Referral"
    JOB_BOARD = "job_board", "Job board"
    HIRA_CHAT = "hira_chat", "Applied via HIRA chat"  # D-144: the conversational application


REFERENCE_RE = re.compile(r"^APP-\d{4}-\d{5}$")


def new_reference(year: int) -> str:
    """A readable application reference such as APP-2026-48213 (D-172).

    The five digits are random, not a counter, so a reference says nothing about how many people
    applied and cannot be walked through. It is a label for emails and phone calls only: every page
    and API still finds an application by its id and checks the signed-in person may see it.
    """
    return f"APP-{year:04d}-{secrets.randbelow(90000) + 10000:05d}"


class Application(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey("jobs.Job", on_delete=models.PROTECT, related_name="applications")
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="applications"
    )
    status = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.APPLIED,
        db_index=True,
    )
    cover_note = models.TextField(blank=True, default="")
    source = models.CharField(
        max_length=12, choices=Source.choices, default=Source.CAREER_SITE, db_index=True
    )
    resume_file = models.ForeignKey(
        "files.StoredFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resume_filename = models.CharField(max_length=120, blank=True, default="")
    resume_text = EncryptedTextField(blank=True, default="")
    # Blind screening: set when identity is revealed (automatically at the job's
    # reveal stage, or early by HR with a reason).
    identity_revealed_at = models.DateTimeField(null=True, blank=True)
    revealed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reveal_reason = models.CharField(max_length=300, blank=True, default="")
    # Internal only, never shown to the candidate.
    rejection_reason = models.CharField(
        max_length=20, choices=RejectionReason.choices, blank=True, default=""
    )
    rejection_note = EncryptedTextField(blank=True, default="")
    # HR round outcome, recorded by HR before the offer (Prompt 2).
    hr_outcome = models.CharField(max_length=12, choices=HrOutcome.choices, blank=True, default="")
    hr_outcome_note = EncryptedTextField(blank=True, default="")
    hr_outcome_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    hr_outcome_at = models.DateTimeField(null=True, blank=True)
    # D-172: shown to the candidate and staff and in every candidate email; never used for access.
    reference = models.CharField(max_length=16, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["job", "candidate"], name="uniq_application_job_candidate")
        ]

    def __str__(self) -> str:
        return f"{self.candidate_id} -> {self.job_id}"

    def save(self, *args, **kwargs):
        if self.reference:
            return super().save(*args, **kwargs)
        year = timezone.localtime(self.created_at or timezone.now()).year
        for _ in range(12):
            self.reference = new_reference(year)
            if Application.objects.filter(reference=self.reference).exists():
                continue
            try:
                # A savepoint, so losing a race for the same reference can be retried in place.
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not Application.objects.filter(reference=self.reference).exists():
                    raise  # another constraint (one application per job and candidate): not ours to retry
        self.reference = ""
        raise IntegrityError("Could not find a free application reference; try again.")

    @property
    def candidate_code(self) -> str:
        """Stable pseudonym shown while blind, e.g. "Candidate #7F3A"."""
        return f"Candidate #{self.id.hex[:4].upper()}"


class ApplicationEvent(models.Model):
    """Status history, shown to the candidate and to staff."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20, blank=True, default="")
    to_status = models.CharField(max_length=20)
    reason = models.CharField(max_length=20, blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class NoteKind(models.TextChoices):
    NOTE = "note", "Note"
    VOTE = "vote", "Vote"
    CANDIDATE_MESSAGE = "candidate_message", "Message from candidate"


class ApplicationNote(models.Model):
    """Staff notes, hiring-manager thumbs up/down, and messages candidates send via Ask HIRA.

    Never returned to candidates.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField(max_length=20, choices=NoteKind.choices, default=NoteKind.NOTE)
    vote = models.CharField(max_length=4, blank=True, default="")  # "up" | "down" | ""
    stage = models.CharField(max_length=20, blank=True, default="")
    body = EncryptedTextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ApplicationForm(models.Model):
    """The answers to the application form (D-83): personal, education, experience,
    compensation, links, screening answers and the declarations. Stored encrypted. The fit
    scorer never reads it; recruiters see compensation separately from the score."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.OneToOneField(Application, on_delete=models.CASCADE, related_name="form")
    data = EncryptedTextField(blank=True, default="")
    declared_at = models.DateTimeField()
    terms_version = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)


class ApplicationDraft(models.Model):
    """A half-finished application form, saved by the candidate (encrypted)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="application_drafts"
    )
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="drafts")
    data = EncryptedTextField(blank=True, default="")
    step = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="uniq_draft_per_job")]
        ordering = ["-updated_at"]


class ApplyChannel(models.TextChoices):
    FORM = "form", "Form"
    CHAT = "chat", "HIRA chat"


class ApplyStart(models.Model):
    """One candidate starting to apply for one job (D-149, recruiter analytics): where they started, the
    last question they reached and when they finished. Holds no answers."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="apply_starts")
    channel = models.CharField(max_length=10, choices=ApplyChannel.choices)
    last_field = models.CharField(max_length=60, blank=True, default="")
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    application = models.ForeignKey(Application, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="uniq_apply_start")]


class ApplyChat(models.Model):
    """HIRA's conversation for one application (D-145). The transcript is encrypted, shown only to the
    candidate, kept 90 days and deletable by them; recruiters see only the structured application.
    `state` holds what HIRA is asking and which values are still waiting for the candidate's confirmation;
    the answers themselves live in the same ApplicationDraft the form uses."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="+")
    transcript = EncryptedTextField(blank=True, default="")
    state = EncryptedTextField(blank=True, default="")
    language = models.CharField(max_length=5, default="en")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="uniq_apply_chat")]


class EmailCode(models.Model):
    """A one-time sign-up code sent by email (D-147): hashed, expires in 10 minutes, used once, at most
    five guesses. The email address is stored only as a keyed hash."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email_hash = models.CharField(max_length=64, db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    account_created_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
