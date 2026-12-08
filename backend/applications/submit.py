"""Submitting an application (D-144): ONE path for the multi-step form and for HIRA's chat.

    the form's data (same shape from both) -> validate_form (the form's serializer, declarations included)
      -> the resume (uploaded now, or the one on the profile) -> apply_to_job (checks, encryption, parsing,
         matching, emails, pipeline) -> the draft is removed -> the analytics start is marked finished

Nothing here knows which screen called it apart from the `source` recorded on the application.
"""

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.audit import audit
from core.demo import check_demo_upload
from files.storage import read_file

from .form import TERMS_VERSION, validate_form
from .models import ApplicationDraft, ApplyStart
from .services import apply_to_job

SOURCES = ("career_site", "referral", "job_board", "hira_chat")


def submit_application(request, *, job, raw_form, upload=None, source: str = "career_site"):
    """`raw_form`: the form's JSON (or dict). `upload`: (bytes, filename) or None for the profile resume."""
    user = request.user
    if source not in SOURCES:
        raise ValidationError({"source": ["Choose career site, referral or job board."]})
    form = validate_form(raw_form, user=user, job=job)
    if upload is not None:
        data, filename = upload
        if len(data) > settings.RESUME_MAX_BYTES:
            raise ValidationError({"resume": ["Resumes must be 5 MB or smaller."]})
        check_demo_upload(user, len(data))
    elif form["use_profile_resume"]:
        from growth.models import CareerProfile

        career = CareerProfile.objects.filter(user=user).select_related("resume_file").first()
        if career is None or career.resume_file is None:
            raise ValidationError({"resume": ["Upload a resume: your profile has none."]})
        data, filename = read_file(career.resume_file), career.resume_filename or "resume.pdf"
    else:
        raise ValidationError(
            {"resume": ["Attach your resume (PDF or DOCX) or use the one on your profile."]}
        )
    with transaction.atomic():
        application = apply_to_job(
            candidate=user,
            job=job,
            filename=filename,
            data=data,
            cover_note=form["cover_letter"],
            source=source,
            form=form,
        )
        ApplicationDraft.objects.filter(candidate=user, job=job).delete()
        ApplyStart.objects.filter(candidate=user, job=job).update(
            finished_at=timezone.now(), application=application
        )
    audit(
        request,
        "applications.create",
        target=application,
        job=str(job.id),
        terms=TERMS_VERSION,
        source=source,
    )
    return application


def note_start(user, job, channel: str, last_field: str = "") -> None:
    """Analytics (D-149): the first start fixes the channel; later visits only move the last question."""
    if getattr(user, "role", "") != "candidate":
        return
    start, created = ApplyStart.objects.get_or_create(
        candidate=user,
        job=job,
        defaults={"channel": channel, "started_at": timezone.now(), "last_field": last_field[:60]},
    )
    if not created and last_field and start.finished_at is None and start.last_field != last_field:
        start.last_field = last_field[:60]
        start.save(update_fields=["last_field"])
