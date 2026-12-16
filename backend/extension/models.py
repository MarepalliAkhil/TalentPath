"""D-175: the TalentPath browser extension's pairing codes, device tokens and sourcing leads.

Neither a pairing code nor a device token is stored in the clear: only a keyed hash, so a database
copy cannot be used to sign in. A token is shown once, when the extension exchanges its code.
"""

import uuid

from django.conf import settings
from django.db import models


class Scope(models.TextChoices):
    NOTIFICATIONS = "notifications", "Read notifications"
    ACTIONS = "actions", "Your role's quick actions"
    MESSAGES = "messages", "Messages"
    LEADS = "leads", "Sourcing leads"


class PairingCode(models.Model):
    """A 6-digit code shown on the profile; valid for 5 minutes, single use."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pairing_codes")
    code_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class DeviceToken(models.Model):
    """A paired browser: a named, scoped, revocable token that expires after 90 days."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="device_tokens")
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    prefix = models.CharField(max_length=12)  # the first characters, so a person can tell tokens apart
    scopes = models.JSONField(default=list)
    browser = models.CharField(max_length=60, blank=True, default="")  # approximate, from the user agent
    created_at = models.DateTimeField(auto_now_add=True)
    renewed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_audit_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}…)"


class LeadStatus(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    APPLIED = "applied", "Applied"
    NOT_A_FIT = "not_a_fit", "Not a fit"


class SourcingLead(models.Model):
    """D-175, D-178: a page a recruiter or HR saved with "Save page to TalentPath": its URL, its title
    and a note typed in the extension, optionally linked to a job. Nothing from the page itself is
    read, scraped or stored. One lead per URL and job (url_key is the normalised URL)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sourcing_leads"
    )
    job = models.ForeignKey(
        "jobs.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="sourcing_leads"
    )
    url = models.URLField(max_length=500)
    url_key = models.CharField(max_length=500, db_index=True, default="")
    title = models.CharField(max_length=200, blank=True, default="")
    note = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=12, choices=LeadStatus.choices, default=LeadStatus.NEW)
    invited_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
