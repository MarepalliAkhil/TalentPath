"""D-178: sourcing leads ("Save page to TalentPath", recruiters and HR).

Only the page URL, the page title and the note the person typed are stored (plus an optional job):
the extension never reads, scrapes or stores what is on the page, which keeps it within the terms
of sites such as LinkedIn and GitHub. The same URL can be saved once per job (the normalised URL,
url_key, is compared). Scope: a recruiter sees the leads they saved and leads linked to their own
jobs; HR sees every lead. "Invite to apply" sends a company-style invitation email with the job
link to an address the recruiter types in (it is not stored, only audited in masked form).
"""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Role
from core.audit import audit

from .models import LeadStatus, SourcingLead

LEAD_ROLES = (Role.RECRUITER, Role.HR)
TRACKING_PARAMS = ("utm_", "fbclid", "gclid", "trk", "ref", "mc_")


def url_key(url: str) -> str:
    """The URL without scheme differences, "www.", fragments, tracking parameters or a trailing
    slash, so the same profile saved twice is recognised."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return (url or "").strip().lower()[:500]
    host = (parts.hostname or "").lower().removeprefix("www.")
    query = "&".join(p for p in parts.query.split("&") if p and not p.lower().startswith(TRACKING_PARAMS))
    path = parts.path.rstrip("/") or ""
    return urlunsplit(("", host, path, query, "")).lstrip("/")[:500]


def visible_leads(user):
    qs = SourcingLead.objects.select_related("job", "created_by")
    if user.role == Role.HR:
        return qs
    if user.role == Role.RECRUITER:
        return qs.filter(Q(created_by=user) | Q(job__created_by=user))
    return qs.none()


def jobs_for(user):
    """Jobs a lead can be linked to: a recruiter's own open jobs; for HR every open job."""
    from jobs.models import Job, JobStatus

    qs = Job.objects.filter(status=JobStatus.OPEN).order_by("title")
    if user.role == Role.RECRUITER:
        qs = qs.filter(created_by=user)
    elif user.role != Role.HR:
        qs = qs.none()
    return qs


def save(user, *, url: str, title: str, note: str, job_id=None, request=None, via: str = "extension"):
    """Returns (lead, created). A URL already saved for the same job returns that lead."""
    if user.role not in LEAD_ROLES:
        raise PermissionDenied("Only recruiters and HR keep sourcing leads.")
    url = (url or "").strip()
    if not url.startswith(("https://", "http://")) or len(url) > 500 or " " in url:
        raise ValidationError({"url": "Only web pages (http or https) can be saved."})
    job = None
    if job_id:
        import uuid

        try:
            job = jobs_for(user).filter(pk=uuid.UUID(str(job_id))).first()
        except ValueError:
            job = None
        if job is None:
            raise ValidationError({"job": "Choose one of your open jobs, or no job."})
    key = url_key(url)
    existing = SourcingLead.objects.filter(url_key=key, job=job).first()
    if existing is not None:
        return existing, False
    lead = SourcingLead.objects.create(
        created_by=user,
        job=job,
        url=url,
        url_key=key,
        title=" ".join(str(title or "").split())[:200],
        note=str(note or "").strip()[:500],
    )
    audit(request, "leads.saved", actor=user, target=lead, via=via, job=str(job.pk) if job else "")
    return lead, True


def update(user, lead: SourcingLead, *, status: str | None = None, note: str | None = None, request=None):
    fields = []
    if status is not None:
        if status not in LeadStatus.values:
            raise ValidationError({"status": "Choose new, contacted, applied or not a fit."})
        lead.status = status
        fields.append("status")
    if note is not None:
        lead.note = str(note).strip()[:500]
        fields.append("note")
    if fields:
        lead.save(update_fields=[*fields, "updated_at"])
        audit(request, "leads.updated", actor=user, target=lead, status=lead.status)
    return lead


def invite(user, lead: SourcingLead, *, email: str, request=None):
    """Invite to apply: an official invitation with the job link, from the job's company."""
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.core.validators import validate_email

    from notifications.activity import suppressed
    from notifications.delivery import mask
    from notifications.services import queue_email

    if lead.job is None:
        raise ValidationError({"job": "Link the lead to a job first; the invitation needs the job link."})
    from jobs.models import JobStatus

    if lead.job.status != JobStatus.OPEN:
        raise ValidationError({"job": "That job is not open for applications."})
    address = (email or "").strip().lower()
    try:
        validate_email(address)
    except DjangoValidationError:
        raise ValidationError({"email": "Enter the person's email address."}) from None
    if suppressed(address) is not None:
        raise ValidationError({"email": "This address bounced or opted out of our emails before."})
    if lead.invited_at and timezone.now() - lead.invited_at < timedelta(days=7):
        raise ValidationError({"detail": "An invitation was sent in the last 7 days."})
    built = invitation_email(lead.job, user)
    queue_email(
        to_email=address,
        subject=built.subject,
        body=built.text,
        rendered=(built.text, built.html),
        kind="lead_invite",
        bell=False,
    )
    lead.invited_at = timezone.now()
    if lead.status == LeadStatus.NEW:
        lead.status = LeadStatus.CONTACTED
    lead.save(update_fields=["invited_at", "status", "updated_at"])
    audit(request, "leads.invited", actor=user, target=lead, to=mask(address))
    return lead


def invitation_email(job, sender):
    from notifications.candidate_emails import Content, company_for, render, site_link

    company = company_for(job)
    rows = [("Position", job.title)]
    location = getattr(getattr(job, "location", None), "name", "")
    if location:
        rows.append(("Location", location))
    return render(
        Content(
            template="lead_invite",
            subject=f"Invitation to apply: {job.title} at {company.name}",
            preheader=f"We think you would be a strong fit for the {job.title} role.",
            first_name="there",
            intro=[
                f"I came across your profile and think you could be a strong fit for the {job.title} "
                f"position at {company.name}. We would be glad to receive your application.",
            ],
            summary=rows,
            steps=[
                "Read the role and apply on our careers page with the button below; it takes a few minutes.",
                "Our recruitment team reviews every application and keeps you updated by email at each "
                "stage.",
            ],
            steps_title="How to apply",
            button="View the role and apply",
            link=site_link(f"/jobs/{job.slug}"),
            notes=[
                f"{sender.full_name}, Talent Acquisition Team, invited you. If you are not interested, you "
                "can ignore this email; we will not contact you about this role again.",
            ],
            closing="We look forward to hearing from you.",
            essential=False,
        ),
        company,
    )


def lead_dict(lead: SourcingLead) -> dict:
    return {
        "id": str(lead.id),
        "url": lead.url,
        "title": lead.title,
        "note": lead.note,
        "status": lead.status,
        "status_label": lead.get_status_display(),
        "job": {"id": str(lead.job_id), "title": lead.job.title} if lead.job_id else None,
        "saved_by": lead.created_by.full_name,
        "invited_at": lead.invited_at.isoformat() if lead.invited_at else None,
        "created_at": lead.created_at.isoformat(),
    }
