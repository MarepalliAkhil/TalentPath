from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException, ValidationError

from accounts.models import Role, User
from core.audit import audit
from files.storage import save_file
from jobs.models import Job, JobStatus
from notifications.services import notify, push_realtime

from .blind import is_blind, maybe_auto_reveal
from .models import Application, ApplicationEvent, ApplicationNote, NoteKind, RejectionReason
from .models import ApplicationStatus as S
from .pipeline import BULK_TARGETS, NOTE_STAGES, TRANSITIONS, WITHDRAWABLE, check_order, check_preconditions
from .resume import CONTENT_TYPES, ResumeError, inspect_resume, safe_filename

STAFF_TRANSITIONS = TRANSITIONS  # older imports
HM_NOTE_STAGES = NOTE_STAGES

# Customer-safe stage words for candidates (D-27): no scores, no internal wording.
CANDIDATE_STATUS_WORDS = {
    S.APPLIED: "Received",
    S.SHORTLISTED: "Under review",
    S.ASSIGNMENT: "Assignment",
    S.TECHNICAL: "Interview stage",
    S.SELECTED: "Moving to the HR round",
    S.HR_ROUND: "HR round",
    S.OFFER: "Offer stage",
    S.ONBOARDING: "Onboarding",
    S.HIRED: "Joined",
    S.REJECTED: "Not progressing",
    S.WITHDRAWN: "Withdrawn",
}


class DuplicateApplication(APIException):
    status_code = 409
    default_detail = "You have already applied to this job."
    default_code = "duplicate_application"


def apply_to_job(
    *,
    candidate,
    job,
    filename: str,
    data: bytes,
    cover_note: str = "",
    silent=False,
    source: str = "career_site",
    form: dict | None = None,
):
    if job.status != JobStatus.OPEN:
        raise ValidationError({"job": "This job is not accepting applications."})
    if Application.objects.filter(job=job, candidate=candidate).exists():
        raise DuplicateApplication()
    try:
        kind, text = inspect_resume(data)
    except ResumeError as exc:
        raise ValidationError({"resume": str(exc)}) from exc
    name = safe_filename(filename, kind)
    with transaction.atomic():
        stored = save_file(owner=candidate, original_name=name, content_type=CONTENT_TYPES[kind], raw=data)
        try:
            with transaction.atomic():
                application = Application.objects.create(
                    job=job,
                    candidate=candidate,
                    cover_note=cover_note.strip()[:2000],
                    source=source,
                    resume_file=stored,
                    resume_filename=name,
                    resume_text=text,
                )
        except IntegrityError as exc:
            raise DuplicateApplication() from exc
        if form is not None:
            save_form(application, candidate, form)
        ApplicationEvent.objects.create(
            application=application, from_status="", to_status=S.APPLIED, actor=candidate
        )
    from matching.services import process_application

    process_application(application)
    broadcast_board(application, event="new")
    if not silent:
        from notifications import candidate_emails

        notify(
            candidate,
            kind="application_received",
            title=f"Application received: {job.title}",
            body=f"Thanks for applying to {job.title}. We will update you here as it moves forward.",
            link="/candidate",
            email_content=candidate_emails.application_received(application),
        )
        notify(
            job.created_by,
            kind="new_application",
            title=f"New application for {job.title}",
            body=(
                f"{application.candidate_code} applied to {job.title}."
                if is_blind(application)
                else f"{candidate.full_name} applied to {job.title}."
            ),
            link=f"/recruiter/jobs/{job.id}/applications",
        )
    return application


def save_form(application, candidate, form: dict) -> None:
    """Keep the application form (encrypted) and, the first time, the date of birth on the
    profile, where it then becomes a locked field (D-81, D-83)."""
    import json

    from django.utils import timezone

    from accounts.models import Profile

    from .form import TERMS_VERSION
    from .models import ApplicationForm

    ApplicationForm.objects.create(
        application=application,
        data=json.dumps(form, default=str),
        declared_at=timezone.now(),
        terms_version=TERMS_VERSION,
    )
    profile, _ = Profile.objects.get_or_create(user=candidate)
    dob = form.get("personal", {}).get("date_of_birth", "")
    if dob and not profile.date_of_birth:
        profile.date_of_birth = dob
        profile.save(update_fields=["date_of_birth", "updated_at"])


def _record(application, old, new, actor, reason=""):
    application.status = new
    application.save(update_fields=["status", "updated_at"])
    ApplicationEvent.objects.create(
        application=application, from_status=old, to_status=new, actor=actor, reason=reason
    )


def _coordinate(application, old, new, actor, silent) -> None:
    """Hand stage changes to HIRA (interview scheduling, cancelling interviews)."""
    from interviews.coordinator import on_stage_changed

    on_stage_changed(application, old, new, actor=actor, silent=silent)


def board_viewers(job) -> set:
    """Everyone who can see this job's board and should get live updates."""
    ids = {job.created_by_id}
    if job.hiring_manager_id:
        ids.add(job.hiring_manager_id)
    ids.update(User.objects.filter(role=Role.HR, is_active=True).values_list("id", flat=True))
    return ids


def broadcast_board(application, event: str = "moved") -> None:
    payload = {
        "type": "board",
        "event": event,
        "job": str(application.job_id),
        "application": str(application.id),
        "status": application.status,
    }
    for user_id in board_viewers(application.job):
        push_realtime(user_id, payload)


def suggested_jobs(application, limit: int = 3) -> list:
    """Open jobs that match skills on the candidate's resume (for kind rejection messages)."""
    from matching.services import profile_skill_slugs

    skills = profile_skill_slugs(application.candidate)
    if not skills:
        return []
    applied = Application.objects.filter(candidate=application.candidate).values("job_id")
    scored = []
    for job in Job.objects.public().exclude(pk__in=applied).prefetch_related("required_skills"):
        overlap = len(skills & {s.slug for s in job.required_skills.all()})
        if overlap:
            scored.append((overlap, job.title, job))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [job for _, _, job in scored[:limit]]


def rejection_message(application) -> str:
    """Kind and short. Never mentions the score, the reason or anything personal."""
    title = application.job.title
    lines = [
        f"Thank you for applying to {title} and for the time you put into it.",
        "We have decided not to move forward with your application for this role.",
    ]
    jobs = suggested_jobs(application)
    if jobs:
        lines.append(
            "These open roles match skills on your resume: " + "; ".join(j.title for j in jobs) + "."
        )
    lines.append("We would be glad to see you apply again.")
    return " ".join(lines)


def move_application(
    application,
    new_status: str,
    actor,
    *,
    silent=False,
    reason: str = "",
    note: str = "",
    request=None,
    checks: bool = True,
):
    """Move one application one step (D-88). The order is always enforced; `checks=False` skips the
    "is the assignment finished / feedback complete" preconditions and is used only by the seed,
    which then writes those records itself. Who may move is checked by the views (pipeline.authorize).
    """
    old = application.status
    check_order(application, new_status)
    if checks:
        check_preconditions(application, new_status)
    if new_status == S.REJECTED:
        if reason not in RejectionReason.values:
            raise ValidationError({"reason": "Choose a reason for rejecting."})
        application.rejection_reason = reason
        application.rejection_note = (note or "").strip()[:2000]
        application.save(update_fields=["rejection_reason", "rejection_note", "updated_at"])
    _record(application, old, new_status, actor, reason=reason if new_status == S.REJECTED else "")
    maybe_auto_reveal(application, actor=actor, request=request)
    audit(request, "applications.status", actor=actor, target=application, old=old, new=new_status)
    broadcast_board(application)
    _coordinate(application, old, new_status, actor, silent)
    from growth.services import internal_stage_notice

    internal_stage_notice(application, new_status)
    if new_status == S.SELECTED:
        _tell_hr(application, silent)
    if not silent:
        from notifications import candidate_emails

        label = CANDIDATE_STATUS_WORDS.get(new_status, S(new_status).label)
        rejected = new_status == S.REJECTED
        body = (
            rejection_message(application)
            if rejected
            else f"Your application for {application.job.title} has moved to: {label}."
        )
        # D-172: the official layout. A rejection never carries the reason or the recruiter's note.
        email = (
            candidate_emails.rejection(application, suggested_jobs(application))
            if rejected
            else candidate_emails.status_update(application, label)
        )
        notify(
            application.candidate,
            kind="application_status",
            title=email.subject if rejected else f"Update on {application.job.title}: {label}",
            body=body,
            email_content=email,
            link="/internal-jobs"
            if application.source == "internal"
            else "/jobs"
            if new_status == S.REJECTED
            else "/candidate",
        )
    return application


def _tell_hr(application, silent: bool) -> None:
    """A candidate was selected: every HR person sees them in the Sent to HR queue."""
    if silent:
        return
    for person in User.objects.filter(role=Role.HR, is_active=True):
        notify(
            person,
            kind="sent_to_hr",
            title=f"Sent to HR: {application.candidate.full_name} for {application.job.title}",
            body="The recruiter selected this candidate after the technical interview. "
            "Schedule the HR round.",
            link=f"/hr/pipeline/{application.id}",
        )


@transaction.atomic
def bulk_move(applications, new_status: str, actor, *, reason: str = "", note: str = "", request=None):
    """All or nothing: every application must allow the move."""
    from .pipeline import authorize

    if new_status not in BULK_TARGETS:
        raise ValidationError({"status": "Bulk moves can go to Shortlisted or Rejected only."})
    problems = [
        app.candidate_code for app in applications if new_status not in TRANSITIONS.get(app.status, ())
    ]
    if problems:
        raise ValidationError({"status": f"Cannot move {', '.join(problems)} to {new_status}."})
    for app in applications:
        authorize(actor, app, new_status)
        move_application(app, new_status, actor, reason=reason, note=note, request=request)
    return applications


def add_note(application, author, *, body: str = "", vote: str = "", request=None) -> ApplicationNote:
    body = (body or "").strip()
    vote = (vote or "").strip()
    if vote not in ("", "up", "down"):
        raise ValidationError({"vote": "Use up or down."})
    if not body and not vote:
        raise ValidationError({"body": "Write a note or choose thumbs up or down."})
    if len(body) > 2000:
        raise ValidationError({"body": "Keep notes under 2000 characters."})
    if author.role == Role.MANAGER and application.status not in HM_NOTE_STAGES:
        raise ValidationError(
            {"status": "Managers add notes at the Shortlisted, Assignment and Technical interview stages."}
        )
    if vote and author.role != Role.MANAGER:
        raise ValidationError({"vote": "Thumbs up or down is for the manager."})
    note = ApplicationNote.objects.create(
        application=application,
        author=author,
        kind=NoteKind.VOTE if vote else NoteKind.NOTE,
        vote=vote,
        stage=application.status,
        body=body,
    )
    audit(request, "applications.note", actor=author, target=application, vote=vote or None)
    broadcast_board(application, event="note")
    return note


def add_candidate_message(application, candidate, body: str, request=None) -> ApplicationNote:
    body = (body or "").strip()
    if not body:
        raise ValidationError({"message": "Write a message for the recruiter."})
    if len(body) > 1000:
        raise ValidationError({"message": "Keep the message under 1000 characters."})
    note = ApplicationNote.objects.create(
        application=application,
        author=candidate,
        kind=NoteKind.CANDIDATE_MESSAGE,
        stage=application.status,
        body=body,
    )
    who = application.candidate_code if is_blind(application) else candidate.full_name
    notify(
        application.job.created_by,
        kind="candidate_message",
        title=f"Message from {who} about {application.job.title}",
        body="A candidate sent a message through Ask HIRA. Open the application to read it.",
        link=f"/recruiter/jobs/{application.job_id}/applications",
    )
    audit(request, "applications.candidate_message", actor=candidate, target=application)
    return note


def withdraw_application(application, actor):
    """Only the candidate can withdraw (enforced by policy and by the view's queryset)."""
    if application.status not in WITHDRAWABLE:
        raise ValidationError({"status": "This application can no longer be withdrawn."})
    old = application.status
    _record(application, old, S.WITHDRAWN, actor)
    broadcast_board(application)
    _coordinate(application, old, S.WITHDRAWN, actor, silent=True)
    return application


def staff_visible_applications(user):
    qs = Application.objects.select_related("job", "candidate", "candidate__profile")
    if user.role == Role.HR:
        return qs
    if user.role == Role.RECRUITER:
        return qs.filter(job__created_by=user)
    if user.role == Role.MANAGER:
        return qs.filter(job__hiring_manager=user).exclude(job__status=JobStatus.DRAFT)
    return qs.none()


def visible_applications(user):
    if user.role == Role.CANDIDATE:
        return Application.objects.select_related("job", "job__department", "job__location").filter(
            candidate=user
        )
    return staff_visible_applications(user)
