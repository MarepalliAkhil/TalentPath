"""HR's onboarding tracker, document checker and compliance flags (Prompt 10). Rules only, no AI.

Nothing here reads a document's file or ID number for anyone but HR, and nothing here is ever sent to an AI
provider whole: HIRA's tools pass on document labels, statuses, dates and the flag text only (no file, no
ID or account number, no typed name).
"""

import re
from datetime import date, timedelta

from applications.models import Application
from applications.models import ApplicationStatus as S

from .defaults import PROBATION_MONTHS
from .models import (
    DocKind,
    DocStatus,
    Employee,
    EmployeeStatus,
    LeaveRequest,
    LeaveStatus,
    OnboardingDocument,
)

IMAGE_TYPES = {"image/jpeg", "image/png"}
ALLOWED_TYPES = {"application/pdf", *IMAGE_TYPES}
# The passport-size photo must be an image; everything else may be a PDF or an image.
KIND_TYPES = {DocKind.PASSPORT_PHOTO: IMAGE_TYPES}
EXTENSIONS = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
EXPIRY_WARNING_DAYS = 60
JOINING_SOON_DAYS = 7


def _joining_date(application) -> date | None:
    from .documents import accepted_offer

    offer = accepted_offer(application)
    value = (offer.data or {}).get("joining_date") if offer else None
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _name_tokens(value: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", (value or "").lower()) if len(t) > 1}


def names_match(profile_name: str, typed: str) -> bool:
    """Same person if one name's words contain the other's ("Sneha Iyer" = "IYER SNEHA" = "Sneha R Iyer")."""
    a, b = _name_tokens(profile_name), _name_tokens(typed)
    if not a or not b:
        return True
    return a <= b or b <= a


def check_documents(application, today: date) -> list[dict]:
    """Every rule that fails for one joiner's documents. Each flag: kind, label, code, message."""
    joining = _joining_date(application)
    profile_name = application.candidate.full_name
    flags = []
    for doc in application.documents.select_related("file").order_by("created_at"):
        label = DocKind(doc.kind).label

        def flag(code, message, doc=doc, label=label):
            flags.append(
                {
                    "document_id": str(doc.id),
                    "kind": doc.kind,
                    "label": label,
                    "code": code,
                    "message": message,
                }
            )

        if doc.status in (DocStatus.PENDING, DocStatus.REUPLOAD):
            if joining and joining <= today:
                flag(
                    "overdue",
                    f"{label}: still not received and the joining date ({joining.isoformat()}) has passed.",
                )
            elif joining and joining <= today + timedelta(days=JOINING_SOON_DAYS):
                flag("overdue", f"{label}: still not received; joining on {joining.isoformat()}.")
            else:
                word = "re-upload requested" if doc.status == DocStatus.REUPLOAD else "not uploaded yet"
                flag("missing", f"{label}: {word}.")
        if doc.status == DocStatus.EXCUSED and doc.due_on and doc.due_on < today:
            flag("overdue", f"{label}: allowed after joining, due {doc.due_on.isoformat()}, not received.")
        if doc.file_id:
            ctype = doc.file.content_type
            allowed = KIND_TYPES.get(doc.kind, ALLOWED_TYPES)
            name = doc.filename or doc.file.original_name
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ctype not in allowed:
                flag("wrong_type", f"{label}: {ctype} is not accepted here ({', '.join(sorted(allowed))}).")
            elif ext and EXTENSIONS.get(ext) not in (None, ctype):
                flag("wrong_type", f"{label}: the file name ends in {ext} but the file is {ctype}.")
        if doc.expires_on:
            if doc.expires_on < today:
                flag("expired", f"{label}: expired on {doc.expires_on.isoformat()}.")
            elif doc.expires_on <= today + timedelta(days=EXPIRY_WARNING_DAYS):
                flag("expiring", f"{label}: expires on {doc.expires_on.isoformat()}.")
        typed = doc.name_on_document
        if not typed and doc.kind == DocKind.BANK_DETAILS and doc.form_data:
            import json

            typed = json.loads(doc.form_data).get("holder", "")
        if typed and not names_match(profile_name, typed):
            flag(
                "name_mismatch", f"{label}: the name typed for this document does not match the profile name."
            )
    return flags


def onboarding_tracker(today: date) -> list[dict]:
    """Joiners who are stuck: documents pending or re-upload requested, items allowed after joining with
    their due dates, and overdue checklist tasks. Each row links to the page where HR acts."""
    rows = []
    apps = (
        Application.objects.filter(status=S.ONBOARDING)
        .select_related("candidate", "job")
        .order_by("created_at")
    )
    for app in apps:
        docs = list(app.documents.all())
        pending = [DocKind(d.kind).label for d in docs if d.status == DocStatus.PENDING]
        reupload = [DocKind(d.kind).label for d in docs if d.status == DocStatus.REUPLOAD]
        waiting = [DocKind(d.kind).label for d in docs if d.status == DocStatus.SUBMITTED]
        later = [
            {"document": DocKind(d.kind).label, "due_on": d.due_on.isoformat() if d.due_on else None}
            for d in docs
            if d.status == DocStatus.EXCUSED
        ]
        joining = _joining_date(app)
        if pending or reupload or waiting or later:
            rows.append(
                {
                    "kind": "joiner",
                    "name": app.candidate.full_name,
                    "job": app.job.title,
                    "joining_date": joining.isoformat() if joining else None,
                    "pending": pending,
                    "reupload": reupload,
                    "waiting_for_hr": waiting,
                    "after_joining": later,
                    "overdue_tasks": [],
                    "link": f"/hr/pipeline/{app.id}",
                }
            )
    for emp in (
        Employee.objects.filter(status=EmployeeStatus.ONBOARDING)
        .select_related("user", "hired_from")
        .order_by("joined_on")
    ):
        overdue = [
            {"task": t.title, "due_on": t.due_on.isoformat()}
            for t in emp.tasks.filter(done_at__isnull=True, due_on__lt=today).order_by("due_on")
        ]
        later = []
        if emp.hired_from_id:
            later = [
                {"document": DocKind(d.kind).label, "due_on": d.due_on.isoformat() if d.due_on else None}
                for d in OnboardingDocument.objects.filter(
                    application_id=emp.hired_from.application_id, status=DocStatus.EXCUSED
                )
            ]
        if overdue or later:
            rows.append(
                {
                    "kind": "employee",
                    "name": emp.user.full_name,
                    "job": emp.designation,
                    "joining_date": emp.joined_on.isoformat(),
                    "pending": [],
                    "reupload": [],
                    "waiting_for_hr": [],
                    "after_joining": later,
                    "overdue_tasks": overdue,
                    "link": f"/onboarding/{emp.id}",
                }
            )
    return rows


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    import calendar

    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def compliance_flags(today: date, now=None) -> list[dict]:
    """HR's list: overdue documents, probation ending within 30 days, missing bank details and leave
    waiting longer than the location's escalation limit."""
    from django.utils import timezone

    now = now or timezone.now()
    flags = []
    for app in Application.objects.filter(status=S.ONBOARDING).select_related("candidate", "job"):
        for f in check_documents(app, today):
            if f["code"] in ("overdue", "expired"):
                flags.append(
                    {
                        "code": "overdue_document",
                        "person": app.candidate.full_name,
                        "message": f["message"],
                        "link": f"/hr/pipeline/{app.id}",
                    }
                )
    for doc in OnboardingDocument.objects.filter(
        status=DocStatus.EXCUSED, due_on__lt=today, application__status=S.HIRED
    ).select_related("application__candidate"):
        flags.append(
            {
                "code": "overdue_document",
                "person": doc.application.candidate.full_name,
                "message": f"{DocKind(doc.kind).label}: allowed after joining, due "
                f"{doc.due_on.isoformat()}, not received.",
                "link": f"/hr/pipeline/{doc.application_id}",
            }
        )
    active = Employee.objects.filter(
        status__in=[EmployeeStatus.ACTIVE, EmployeeStatus.ONBOARDING]
    ).select_related("user", "hired_from")
    for emp in active.filter(user__is_active=True):
        if emp.user.lifecycle_status == "exited":
            continue
        ends = _add_months(emp.joined_on, PROBATION_MONTHS)
        if today <= ends <= today + timedelta(days=30):
            flags.append(
                {
                    "code": "probation_ending",
                    "person": emp.user.full_name,
                    "message": f"Probation ends on {ends.isoformat()} (joined {emp.joined_on.isoformat()}).",
                    "link": f"/onboarding/{emp.id}",
                }
            )
        if emp.hired_from_id:
            app_id = emp.hired_from.application_id
            bank = OnboardingDocument.objects.filter(application_id=app_id, kind=DocKind.BANK_DETAILS).first()
            internal_move = (
                bank is None and not OnboardingDocument.objects.filter(application_id=app_id).exists()
            )
            if not internal_move and (bank is None or bank.status != DocStatus.APPROVED):
                flags.append(
                    {
                        "code": "missing_bank_details",
                        "person": emp.user.full_name,
                        "message": "No approved bank details on record.",
                        "link": f"/hr/pipeline/{app_id}",
                    }
                )
    pending = LeaveRequest.objects.filter(status=LeaveStatus.PENDING).select_related(
        "employee__user", "employee__location__work_policy", "leave_type"
    )
    for leave in pending:
        policy = getattr(leave.employee.location, "work_policy", None)
        limit = policy.escalate_after_hours if policy else 48
        since = leave.assigned_at or leave.created_at
        hours = int((now - since).total_seconds() // 3600)
        if hours > limit:
            flags.append(
                {
                    "code": "stale_leave",
                    "person": leave.employee.user.full_name,
                    "message": f"{leave.leave_type.name} from {leave.start.isoformat()} has waited "
                    f"{hours} hours (limit {limit}).",
                    "link": "/leave/approvals",
                }
            )
    return flags


FLAG_LABELS = {
    "overdue_document": "Overdue documents",
    "probation_ending": "Probation ending within 30 days",
    "missing_bank_details": "Missing bank details",
    "stale_leave": "Leave waiting past the escalation limit",
}


# ---------------------------------------------------------------- reminders (Prompt 10)
REMINDER_EVERY_DAYS = 3


def send_onboarding_reminders(now=None) -> int:
    """Nightly: remind joiners of what is still pending, at most once every REMINDER_EVERY_DAYS days per
    person. Uses the normal notification service (bell plus the simulated email, with the person's email
    preferences). No AI involved."""
    from django.utils import timezone

    from interviews.timeutil import today_ist
    from notifications.models import Notification
    from notifications.services import notify

    now = now or timezone.now()
    today = today_ist(now)
    since = now - timedelta(days=REMINDER_EVERY_DAYS)
    pending: dict = {}  # user -> (items, link)

    for app in Application.objects.filter(status=S.ONBOARDING).select_related("candidate"):
        items = [
            DocKind(d.kind).label
            for d in app.documents.all()
            if d.status in (DocStatus.PENDING, DocStatus.REUPLOAD)
        ]
        if items:
            pending.setdefault(app.candidate, ([], "/candidate/onboarding"))[0].extend(items)
    for doc in OnboardingDocument.objects.filter(
        status=DocStatus.EXCUSED, due_on__lte=today + timedelta(days=3)
    ).select_related("application__candidate"):
        user = doc.application.candidate
        link = "/welcome" if user.role != "candidate" else "/candidate/onboarding"
        pending.setdefault(user, ([], link))[0].append(
            f"{DocKind(doc.kind).label} (due {doc.due_on.isoformat()})"
        )
    for emp in Employee.objects.filter(status=EmployeeStatus.ONBOARDING).select_related("user"):
        tasks = emp.tasks.filter(
            done_at__isnull=True, owner_kind="employee", due_on__lte=today + timedelta(days=1)
        )
        items = [f"{t.title} (due {t.due_on.isoformat()})" for t in tasks.order_by("due_on")[:5]]
        if items:
            pending.setdefault(emp.user, ([], "/welcome"))[0].extend(items)

    sent = 0
    for user, (items, link) in pending.items():
        if not user.is_active:
            continue
        if Notification.objects.filter(user=user, kind="onboarding_reminder", created_at__gte=since).exists():
            continue
        notify(
            user,
            kind="onboarding_reminder",
            title="A reminder: a few joining items are still open",
            body="Still open: " + "; ".join(items[:6]) + ".",
            link=link,
        )
        sent += 1
    return sent
