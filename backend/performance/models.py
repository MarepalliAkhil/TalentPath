"""Goals and quarterly reviews (Prompt 11, D-136).

The manager rates; HIRA may draft goal suggestions and the manager's comment, never a rating. HR
calibrates and approves; the employee sees the final review only after HR's approval. Review text is
encrypted at rest.
"""

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.fields import EncryptedTextField

User = settings.AUTH_USER_MODEL
RATING = [MinValueValidator(1), MaxValueValidator(5)]


class CycleStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class ReviewCycle(models.Model):
    """A review period (a quarter by default; HR sets the dates and deadlines)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60)
    starts_on = models.DateField()
    ends_on = models.DateField()
    self_review_due = models.DateField()
    manager_review_due = models.DateField()
    status = models.CharField(max_length=10, choices=CycleStatus.choices, default=CycleStatus.OPEN)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_on"]
        constraints = [models.UniqueConstraint(fields=["starts_on", "ends_on"], name="uniq_review_cycle")]

    def __str__(self):
        return self.name


class Goal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("hr.Employee", on_delete=models.CASCADE, related_name="goals")
    cycle = models.ForeignKey(ReviewCycle, on_delete=models.CASCADE, related_name="goals")
    title = models.CharField(max_length=160)
    measure = models.CharField(max_length=300)
    target = models.CharField(max_length=160)
    weight = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100)])
    due_on = models.DateField()
    progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    progress_note = models.CharField(max_length=300, blank=True, default="")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_on", "created_at"]


class ReviewStatus(models.TextChoices):
    NOT_STARTED = "not_started", "Not started"
    SELF_DONE = "self_done", "Self-review done"
    MANAGER_DONE = "manager_done", "Waiting for HR"
    RETURNED = "returned", "Returned to the manager"
    APPROVED = "approved", "Approved by HR"


class Review(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(ReviewCycle, on_delete=models.CASCADE, related_name="reviews")
    employee = models.ForeignKey("hr.Employee", on_delete=models.CASCADE, related_name="reviews")
    status = models.CharField(max_length=14, choices=ReviewStatus.choices, default=ReviewStatus.NOT_STARTED)
    self_review = EncryptedTextField(blank=True, default="")
    self_submitted_at = models.DateTimeField(null=True, blank=True)
    overall_rating = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    manager_comment = EncryptedTextField(blank=True, default="")
    comment_ai_drafted = models.BooleanField(default=False)
    manager_notes = EncryptedTextField(blank=True, default="")  # private to the manager and HR
    manager_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    manager_submitted_at = models.DateTimeField(null=True, blank=True)
    final_rating = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    hr_note = EncryptedTextField(blank=True, default="")
    returned_reason = EncryptedTextField(blank=True, default="")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cycle__starts_on", "employee__code"]
        constraints = [models.UniqueConstraint(fields=["cycle", "employee"], name="uniq_review")]

    @property
    def rating(self) -> int | None:
        """The rating that counts: HR's calibrated rating if set, else the manager's overall rating."""
        return self.final_rating or self.overall_rating


class GoalRating(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="ratings")
    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="ratings")
    rating = models.PositiveSmallIntegerField(validators=RATING)
    comment = EncryptedTextField(blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["review", "goal"], name="uniq_goal_rating")]
