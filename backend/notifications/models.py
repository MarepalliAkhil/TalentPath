import uuid

from django.conf import settings
from django.db import models


class Notification(models.Model):
    """In-app notification shown under the bell."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40)
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True, default="")
    link = models.CharField(max_length=200, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)
    # D-178: made during the person's quiet hours; shown in the bell from this time (or when they
    # press "Show now"). digest_at: when it was counted in a Morning summary.
    held_until = models.DateTimeField(null=True, blank=True, db_index=True)
    digest_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class EmailStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    SENT = "sent", "Sent"
    HELD = "held", "Held (not sent)"
    FAILED = "failed", "Failed"


class EmailOutbox(models.Model):
    """Every email the app writes (D-86). The outbox is also the send log: the delivery
    provider, attempts, the last (redacted) error and why a message was held."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="emails",
    )
    to_email = models.EmailField(max_length=254, db_index=True)
    kind = models.CharField(max_length=40)
    subject = models.CharField(max_length=200)
    body = models.TextField()
    # Optional single text attachment (for example an .ics calendar invite).
    attachment_name = models.CharField(max_length=120, blank=True, default="")
    attachment_type = models.CharField(max_length=60, blank=True, default="")
    attachment = models.TextField(blank=True, default="")
    html_body = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=10, choices=EmailStatus.choices, default=EmailStatus.QUEUED, db_index=True
    )
    provider = models.CharField(max_length=20, blank=True, default="")
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True, default="")
    hold_reason = models.CharField(max_length=160, blank=True, default="")
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # D-175: a per-email Reply-To (message threads use a signed reply address) and what the
    # provider reported after sending (delivered, opened, bounced), when it reports anything.
    reply_to_address = models.CharField(max_length=254, blank=True, default="")
    provider_message_id = models.CharField(max_length=200, blank=True, default="", db_index=True)
    provider_event = models.CharField(max_length=20, blank=True, default="")
    provider_event_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class EmailEventKind(models.TextChoices):
    SENT = "sent", "Sent"
    DELIVERED = "delivered", "Delivered"
    OPENED = "opened", "Opened (approximate)"
    CLICKED = "clicked", "Clicked"
    SOFT_BOUNCE = "soft_bounce", "Soft bounce"
    HARD_BOUNCE = "hard_bounce", "Hard bounce"
    BLOCKED = "blocked", "Blocked"
    SPAM = "spam", "Marked as spam"
    UNSUBSCRIBED = "unsubscribed", "Unsubscribed"
    FAILED = "failed", "Failed"


class EmailEvent(models.Model):
    """D-178: what the email provider reported about one sent email (transactional events webhook).
    Stored once per provider event (event_key is unique), so a repeated webhook changes nothing."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.ForeignKey(EmailOutbox, on_delete=models.CASCADE, related_name="events")
    event_key = models.CharField(max_length=64, unique=True)
    event = models.CharField(max_length=20, choices=EmailEventKind.choices)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["occurred_at"]


class SuppressionReason(models.TextChoices):
    HARD_BOUNCE = "hard_bounce", "Address bounced (undeliverable)"
    SPAM = "spam", "Marked an email as spam"
    UNSUBSCRIBED = "unsubscribed", "Unsubscribed"


class EmailSuppression(models.Model):
    """D-178: an address the provider told us about. A hard bounce stops every email to it (it cannot
    be delivered); a spam complaint or an unsubscribe stops non-essential emails only."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    address = models.EmailField(max_length=254, unique=True)
    reason = models.CharField(max_length=20, choices=SuppressionReason.choices)
    created_at = models.DateTimeField(auto_now_add=True)
