"""D-175: the extension's quick actions per role.

Each item names the website policy action it relies on (for example "applications.status"). Listing
and doing both check that action in shared/policy.json for the person's role, then use the same
scoped lookups and services as the website pages, so the extension can never do more than the
website. Every change needs confirm=true (the popup's confirmation step) and is audited with
via=extension.

- Recruiter: new applications; shortlist, or reject with a reason.
- HR: joining documents waiting for review (approve, or ask for a re-upload with a reason);
  joiners with open onboarding tasks.
- Manager: leave and attendance corrections waiting for them; who in the team is in today.
- Employee: check in and check out, leave balance, a new payslip.
- Admin: failed emails (retry), open payroll anomaly flags, invites not yet accepted (read only:
  invites are user management, which a device token never does).
"""

from __future__ import annotations

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import Role
from core.audit import audit
from core.confirm import require_confirm
from core.policy import allowed_principals

LIMIT = 10


def _may(user, action: str) -> bool:
    return user.role in allowed_principals(action)


def _item(kind, id_, title, subtitle, open_url, actions=(), **extra) -> dict:
    return {
        "kind": kind,
        "id": str(id_),
        "title": title,
        "subtitle": subtitle,
        "open_url": open_url,
        "actions": list(actions),
        **extra,
    }


def _act(key, label, *, danger=False, reasons=None, reason_label="Reason", reason_required=False) -> dict:
    data = {"key": key, "label": label, "danger": danger}
    if reasons is not None or reason_required:
        data.update({"reason_required": True, "reason_label": reason_label, "reasons": reasons or []})
    return data


# ---------------------------------------------------------------- recruiter
def _recruiter(user) -> list[dict]:
    from applications.blind import is_blind
    from applications.models import ApplicationStatus as S
    from applications.models import RejectionReason
    from applications.services import visible_applications

    if not _may(user, "applications.status"):
        return []
    apps = (
        visible_applications(user)
        .filter(status=S.APPLIED)
        .select_related("job", "candidate")
        .order_by("-created_at")[:LIMIT]
    )
    reasons = [{"value": v, "label": label} for v, label in RejectionReason.choices]
    items = [
        _item(
            "application",
            a.id,
            a.candidate_code if is_blind(a) else a.candidate.full_name,
            f"{a.job.title} · {a.reference}",
            f"/recruiter/jobs/{a.job_id}/applications",
            [
                _act("shortlist", "Shortlist"),
                _act("reject", "Reject", danger=True, reasons=reasons, reason_label="Why not this time"),
            ],
        )
        for a in apps
    ]
    return [
        {"key": "new_applications", "label": "New applications", "items": items},
        _upcoming_interviews(user),
    ]


def _when(dt) -> str:
    from interviews.timeutil import ist

    local = ist(dt)
    return f"{local:%a %d %b, %H:%M} IST"


def _upcoming_interviews(user) -> dict:
    """D-178: the recruiter's scheduled interviews in the next 7 days (read only, open the page)."""
    from datetime import timedelta

    from django.utils import timezone

    from applications.blind import is_blind
    from applications.services import visible_applications
    from interviews.models import Interview, InterviewStatus, RoundStage

    now = timezone.now()
    rows = (
        Interview.objects.filter(
            application__in=visible_applications(user).values("pk"),
            status=InterviewStatus.SCHEDULED,
            round__stage=RoundStage.TECHNICAL,
            starts_at__gte=now,
            starts_at__lt=now + timedelta(days=7),
        )
        .select_related("application__candidate", "application__job", "round")
        .order_by("starts_at")[:LIMIT]
    )
    items = [
        _item(
            "interview",
            i.id,
            (i.application.candidate_code if is_blind(i.application) else i.application.candidate.full_name),
            f"{i.round.name} · {_when(i.starts_at)}",
            "/interviews",
        )
        for i in rows
    ]
    return {"key": "upcoming_interviews", "label": "Upcoming interviews (7 days)", "items": items}


def _hr_rounds_today(user) -> dict:
    """D-178: HR rounds scheduled for today (India time)."""
    from datetime import datetime, time, timedelta

    from django.utils import timezone

    from applications.blind import is_blind
    from interviews.models import Interview, InterviewStatus, RoundStage
    from interviews.timeutil import IST, today_ist

    day = today_ist(timezone.now())
    start = datetime.combine(day, time(0, 0), tzinfo=IST)
    rows = (
        Interview.objects.filter(
            status=InterviewStatus.SCHEDULED,
            round__stage=RoundStage.HR,
            starts_at__gte=start,
            starts_at__lt=start + timedelta(days=1),
        )
        .select_related("application__candidate", "application__job", "round")
        .order_by("starts_at")[:LIMIT]
    )
    items = [
        _item(
            "interview",
            i.id,
            (i.application.candidate_code if is_blind(i.application) else i.application.candidate.full_name),
            f"{i.application.job.title} · {_when(i.starts_at)}",
            f"/hr/pipeline/{i.application_id}",
        )
        for i in rows
    ]
    return {"key": "hr_rounds_today", "label": "HR rounds today", "items": items}


def _do_application(request, pk, action, data):
    from applications.models import ApplicationStatus as S
    from applications.models import RejectionReason
    from applications.pipeline import authorize
    from applications.services import move_application, visible_applications

    user = request.user
    if not _may(user, "applications.status"):
        raise PermissionDenied()
    app = get_object_or_404(visible_applications(user).select_related("job"), pk=pk)
    if app.status != S.APPLIED:
        raise ValidationError({"detail": "This application has already moved on. Open it in TalentPath."})
    if action == "shortlist":
        target, reason = S.SHORTLISTED, ""
    elif action == "reject":
        target, reason = S.REJECTED, str(data.get("reason") or "")
        if reason not in RejectionReason.values:
            raise ValidationError({"reason": "Choose a reason before rejecting."})
    else:
        raise ValidationError({"action": "Unknown action."})
    authorize(user, app, target)
    move_application(
        app, target, user, reason=reason, note=str(data.get("note") or "")[:500], request=request
    )
    return {
        "detail": "Shortlisted." if target == S.SHORTLISTED else "Rejected. The candidate gets a kind email."
    }


# ---------------------------------------------------------------- HR
def _hr(user) -> list[dict]:
    from applications.blind import is_blind
    from applications.models import ApplicationStatus as S
    from hr.models import DocStatus, Employee, OnboardingDocument, OnboardingTask

    out = []
    if _may(user, "onboarding.review"):
        docs = (
            OnboardingDocument.objects.filter(status=DocStatus.SUBMITTED, application__status=S.ONBOARDING)
            .select_related("application__candidate", "application__job")
            .order_by("uploaded_at")[:LIMIT]
        )
        out.append(
            {
                "key": "documents",
                "label": "Documents to review",
                "items": [
                    _item(
                        "document",
                        d.id,
                        f"{d.get_kind_display()}: "
                        + (
                            d.application.candidate_code
                            if is_blind(d.application)
                            else d.application.candidate.full_name
                        ),
                        d.application.job.title,
                        f"/hr/pipeline/{d.application_id}",
                        [
                            _act("approve", "Approve"),
                            _act(
                                "reupload",
                                "Ask for a re-upload",
                                danger=True,
                                reason_required=True,
                                reason_label="What needs fixing (sent to the joiner)",
                            ),
                        ],
                    )
                    for d in docs
                ],
            }
        )
    if _may(user, "onboarding.list"):
        joiners = (
            Employee.objects.filter(tasks__done_at__isnull=True)
            .select_related("user", "department")
            .distinct()
            .order_by("-joined_on")[:LIMIT]
        )
        rows = []
        for emp in joiners:
            open_tasks = OnboardingTask.objects.filter(employee=emp, done_at__isnull=True).count()
            rows.append(
                _item(
                    "joiner",
                    emp.id,
                    emp.user.full_name,
                    f"{emp.department.name} · {open_tasks} onboarding "
                    f"task{'s' if open_tasks != 1 else ''} open",
                    f"/onboarding/{emp.id}",
                )
            )
        out.append({"key": "onboarding", "label": "Onboarding in progress", "items": rows})
    if _may(user, "applications.status"):
        out.append(_hr_rounds_today(user))
    return out


def _do_document(request, pk, action, data):
    from hr import documents
    from hr.models import OnboardingDocument

    if not _may(request.user, "onboarding.review"):
        raise PermissionDenied()
    doc = get_object_or_404(OnboardingDocument.objects.select_related("application"), pk=pk)
    if action == "approve":
        documents.review(doc, request.user, decision="approve", request=request)
        return {"detail": "Approved."}
    if action == "reupload":
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Say what needs fixing; the joiner gets it by email."})
        documents.review(doc, request.user, decision="reupload", reason=reason[:300], request=request)
        return {"detail": "Re-upload requested."}
    raise ValidationError({"action": "Unknown action."})


# ---------------------------------------------------------------- manager
def _manager(user) -> list[dict]:
    from hr import attendance
    from hr import leave as engine
    from hr.models import Employee
    from interviews.timeutil import today_ist

    out = []
    if _may(user, "leave.approve"):
        engine.refresh_delegations()
        leave = [r for r in engine.approvals_for(user) if r.employee.user_id != user.id][:LIMIT]
        out.append(
            {
                "key": "leave",
                "label": "Leave to approve",
                "items": [
                    _item(
                        "leave",
                        r.id,
                        r.employee.name,
                        f"{r.leave_type.name}: {r.start:%d %b} to {r.end:%d %b} "
                        f"({r.days:g} day{'s' if r.days != 1 else ''})",
                        "/leave/approvals",
                        [
                            _act("approve", "Approve"),
                            _act(
                                "reject",
                                "Reject",
                                danger=True,
                                reason_required=True,
                                reason_label="Note for them",
                            ),
                        ],
                    )
                    for r in leave
                ],
            }
        )
        regs = [r for r in attendance.regularisations_for(user) if r.employee.user_id != user.id][:LIMIT]
        out.append(
            {
                "key": "regularisations",
                "label": "Attendance corrections",
                "items": [
                    _item(
                        "regularisation",
                        r.id,
                        r.employee.name,
                        f"{r.date:%a %d %b}: {r.check_in:%H:%M} to {r.check_out:%H:%M}",
                        "/leave/approvals",
                        [
                            _act("approve", "Approve"),
                            _act(
                                "reject",
                                "Reject",
                                danger=True,
                                reason_required=True,
                                reason_label="Note for them",
                            ),
                        ],
                    )
                    for r in regs
                ],
            }
        )
    if _may(user, "attendance.team_days"):
        viewer = Employee.objects.filter(user=user).first()
        today = today_ist(timezone.now())
        rows = []
        for emp in (
            attendance.employees_in_scope(user, viewer)
            .select_related("user")
            .order_by("user__full_name")[:20]
        ):
            rec = attendance.today_record(emp)
            if rec is not None and rec.check_in:
                state = "Checked in" + (f" ({rec.mode})" if rec.mode else "")
            elif engine_on_leave(emp, today):
                state = "On leave"
            else:
                state = "Not checked in yet"
            rows.append(_item("teammate", emp.id, emp.name, state, "/attendance"))
        out.append({"key": "team_today", "label": "Team today", "items": rows})
    return out


def engine_on_leave(emp, day) -> bool:
    from hr.models import LeaveRequest, LeaveStatus

    return LeaveRequest.objects.filter(
        employee=emp, status=LeaveStatus.APPROVED, start__lte=day, end__gte=day
    ).exists()


def _do_leave(request, pk, action, data):
    from hr import leave as engine
    from hr.views import leave_scope

    user = request.user
    if not _may(user, "leave.approve"):
        raise PermissionDenied()
    req = get_object_or_404(leave_scope(user), pk=pk)
    if req.employee.user_id == user.id:
        raise PermissionDenied("You cannot approve or reject your own leave.")
    note = str(data.get("reason") or data.get("note") or "")[:300]
    if action == "approve":
        engine.approve(req, user, note, request=request)
        return {"detail": "Leave approved."}
    if action == "reject":
        if not note.strip():
            raise ValidationError({"reason": "Add a short note for them."})
        engine.reject(req, user, note, request=request)
        return {"detail": "Leave rejected."}
    raise ValidationError({"action": "Unknown action."})


def _do_regularisation(request, pk, action, data):
    from hr import attendance
    from hr.models import Regularisation

    user = request.user
    if not _may(user, "attendance.approve"):
        raise PermissionDenied()
    reg = get_object_or_404(
        Regularisation.objects.select_related("employee", "employee__user", "approver"), pk=pk
    )
    if not (reg.approver_id == user.id or user.role == Role.HR):
        raise NotFound()
    if reg.employee.user_id == user.id:
        raise PermissionDenied("You cannot approve your own attendance correction.")
    if action not in ("approve", "reject"):
        raise ValidationError({"action": "Unknown action."})
    note = str(data.get("reason") or data.get("note") or "")[:300]
    if action == "reject" and not note.strip():
        raise ValidationError({"reason": "Add a short note for them."})
    attendance.decide(reg, user, action == "approve", note, request=request)
    return {"detail": "Correction approved." if action == "approve" else "Correction rejected."}


# ---------------------------------------------------------------- employee
def _employee(user) -> list[dict]:
    from hr import attendance
    from hr.leave import balances
    from hr.models import Employee
    from interviews.timeutil import fmt

    emp = Employee.objects.select_related("location").filter(user=user).first()
    if emp is None:
        return []
    out = []
    if _may(user, "attendance.check"):
        rec = attendance.today_record(emp)
        if rec is None or not rec.check_in:
            title, actions = (
                "Not checked in yet",
                [_act("check_in_office", "Check in (office)"), _act("check_in_remote", "Check in (remote)")],
            )
        elif not rec.check_out:
            title, actions = f"Checked in at {fmt(rec.check_in)}", [_act("check_out", "Check out")]
        else:
            title, actions = f"Done for today: {fmt(rec.check_in)} to {fmt(rec.check_out)}", []
        out.append(
            {
                "key": "attendance",
                "label": "Today",
                "items": [_item("attendance", emp.id, title, emp.location.name, "/attendance", actions)],
            }
        )
    if _may(user, "leave.read"):
        rows = [
            _item(
                "balance",
                b["type"],
                b["name"],
                "Unpaid leave" if b["available"] is None else f"{b['available']:g} days available",
                "/leave",
            )
            for b in balances(emp)
        ]
        out.append({"key": "leave_balance", "label": "Leave balance", "items": rows})
    if _may(user, "payroll.payslips"):
        from payroll import services as payroll

        latest = next(iter(payroll.my_payslips(user)), None)
        rows = []
        if latest is not None:
            rows.append(
                _item(
                    "payslip",
                    latest.id,
                    f"Payslip for {payroll.month_label(latest.run.month)} is ready",
                    "Open it in TalentPath to see the figures.",
                    f"/payroll/payslips/{latest.id}",
                )
            )
        out.append({"key": "payslip", "label": "Payslip", "items": rows})
    return out


def _do_attendance(request, pk, action, data):
    from hr import attendance
    from hr.models import Employee

    user = request.user
    if not _may(user, "attendance.check"):
        raise PermissionDenied()
    emp = Employee.objects.filter(user=user, pk=pk).first()
    if emp is None:
        raise NotFound()
    if action in ("check_in_office", "check_in_remote"):
        attendance.check_in(emp, "remote" if action.endswith("remote") else "office", request=request)
        return {"detail": "Checked in."}
    if action == "check_out":
        attendance.check_out(emp, request=request)
        return {"detail": "Checked out."}
    raise ValidationError({"action": "Unknown action."})


# ---------------------------------------------------------------- admin
def _admin(user) -> list[dict]:
    from accounts.models import User
    from notifications.models import EmailOutbox, EmailStatus
    from payroll.models import AnomalyFlag, FlagStatus

    out = []
    if _may(user, "outbox.retry"):
        failed = EmailOutbox.objects.filter(status=EmailStatus.FAILED).order_by("-created_at")[:LIMIT]
        out.append(
            {
                "key": "failed_emails",
                "label": "Failed emails",
                "items": [
                    _item(
                        "email",
                        e.id,
                        e.subject,
                        f"{e.kind} · {e.last_error[:80]}",
                        "/admin/outbox",
                        [_act("retry", "Retry")],
                    )
                    for e in failed
                ],
            }
        )
    if _may(user, "payroll.queue"):
        flags = (
            AnomalyFlag.objects.filter(status=FlagStatus.OPEN)
            .select_related("run")
            .order_by("-run__month")[:LIMIT]
        )
        out.append(
            {
                "key": "anomalies",
                "label": "Payroll anomaly flags",
                "items": [
                    _item("anomaly", f.id, f.message[:120], f"Run {f.run.month}", "/payroll") for f in flags
                ],
            }
        )
    if _may(user, "users.list"):
        # Listed only: resending an invite is user management, which a device token never does.
        pending = (
            User.objects.filter(is_active=True)
            .exclude(role=Role.CANDIDATE)
            .filter(Q(password="") | Q(password__startswith="!"))
            .order_by("-created_at")[:LIMIT]
        )
        out.append(
            {
                "key": "invites",
                "label": "Invites not accepted yet",
                "items": [
                    _item("invite", u.id, u.full_name, u.get_role_display(), "/admin/staff") for u in pending
                ],
            }
        )
    return out


def _do_email(request, pk, action, data):
    from notifications.delivery import retry_failed
    from notifications.models import EmailOutbox

    if not _may(request.user, "outbox.retry"):
        raise PermissionDenied()
    if action != "retry":
        raise ValidationError({"action": "Unknown action."})
    email = get_object_or_404(EmailOutbox, pk=pk)
    try:
        status = retry_failed(email)
    except ValueError as exc:
        raise ValidationError({"detail": str(exc)}) from None
    return {"detail": f"Retried: {status or 'queued'}."}


# ---------------------------------------------------------------- dispatch
SECTIONS = {
    Role.RECRUITER: _recruiter,
    Role.HR: _hr,
    Role.MANAGER: _manager,
    Role.EMPLOYEE: _employee,
    Role.ADMIN: _admin,
}

# kind -> (handler, the website policy action it relies on)
HANDLERS = {
    "application": (_do_application, "applications.status"),
    "document": (_do_document, "onboarding.review"),
    "leave": (_do_leave, "leave.approve"),
    "regularisation": (_do_regularisation, "attendance.approve"),
    "attendance": (_do_attendance, "attendance.check"),
    "email": (_do_email, "outbox.retry"),
}


def sections_for(user) -> list[dict]:
    build = SECTIONS.get(user.role)
    return build(user) if build else []


def count_for(user) -> int:
    return sum(len(item["actions"]) > 0 for section in sections_for(user) for item in section["items"])


def perform(request, kind: str, pk, action: str) -> dict:
    """Run one quick action: role allowed by the policy, confirmed, then the website's own service."""
    import uuid

    from .auth import FORBIDDEN_ACTIONS, via

    entry = HANDLERS.get(kind)
    if entry is None:
        raise NotFound()
    try:
        pk = uuid.UUID(str(pk))
    except ValueError:
        raise NotFound() from None
    handler, policy_action = entry
    if policy_action in FORBIDDEN_ACTIONS or not _may(request.user, policy_action):
        raise PermissionDenied("Your role is not allowed to perform this action.")
    require_confirm(request)
    result = handler(request, pk, action, request.data)
    audit(
        request,
        "ext.action",
        kind=kind,
        step=action,
        via=via(request),
        policy=policy_action,
        target_id=str(pk),
    )
    return result
