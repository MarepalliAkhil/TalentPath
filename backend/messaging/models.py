"""D-175: message threads between staff and a candidate (per job) or an employee.

- A candidate thread is one per candidate and job: the recruiters, HR and hiring managers who can
  see that application on the website see the same thread on the candidate card.
- An employee thread is one per pair of people (a manager and a report, or HR and an employee):
  only its participants see it.
- Internal notes (applications.ApplicationNote) are a different model and never appear here.
- Message text is stored encrypted. Each outgoing email is an EmailOutbox row; its status (and what
  the provider reports later) is the message's delivery status.
"""

import uuid

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField


class ThreadKind(models.TextChoices):
    CANDIDATE = "candidate", "Candidate and hiring team"
    EMPLOYEE = "employee", "Employee"
    DIRECT = "direct", "Direct message"  # D-178: admin and any user


class Thread(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=120, unique=True)  # job:<job>:<person> or pair:<a>:<b>
    kind = models.CharField(max_length=10, choices=ThreadKind.choices)
    subject = models.CharField(max_length=160)
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="threads_about"
    )
    application = models.ForeignKey(
        "applications.Application", null=True, blank=True, on_delete=models.CASCADE, related_name="threads"
    )
    job = models.ForeignKey(
        "jobs.Job", null=True, blank=True, on_delete=models.CASCADE, related_name="threads"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-last_message_at", "-created_at"]


class Participant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="thread_memberships"
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_at = models.DateTimeField(null=True, blank=True)
    # D-178: the random part of this member's reply address (reply+<key><signature>@INBOUND_DOMAIN);
    # it names nothing, and only the signature (THREAD_TOKEN_SECRET) makes it valid.
    reply_key = models.CharField(max_length=24, unique=True, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread", "user"], name="one_membership_per_thread")]


class Channel(models.TextChoices):
    WEB = "web", "Website"
    EXTENSION = "extension", "Browser extension"
    EMAIL = "email", "Email reply"


class Direction(models.TextChoices):
    OUTGOING = "outgoing", "Outgoing"
    INCOMING = "incoming", "Incoming"


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = EncryptedTextField()
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.WEB)
    # D-178: outgoing = from the hiring team or a colleague to the thread's person; incoming = from
    # the person (an answer in TalentPath or an email reply)
    direction = models.CharField(max_length=10, choices=Direction.choices, default=Direction.OUTGOING)
    raw_text = EncryptedTextField(blank=True, default="")  # an email reply as received, for reference
    email = models.ForeignKey(
        "notifications.EmailOutbox", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    attachments = models.JSONField(default=list, blank=True)  # [{name, type, size, accepted, reason, file}]
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]
