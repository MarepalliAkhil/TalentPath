"""Admin audit agent (Prompt 11, D-143): approved report templates, the access review and payroll
monitoring. Admin only. Each template is a fixed ORM query with validated parameters; HIRA picks a
template and explains the result, it never writes a query. Reports show names, roles, dates and counts,
never passwords, tokens, pay or personal documents.
"""

from collections import Counter
from datetime import timedelta

from django.db.models import Count, Max, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.models import AuditLog

from .models import Role, User

SIGN_INS = ("auth.login", "auth.demo_login")


def _days(params, default, low=1, high=365):
    try:
        value = int((params or {}).get("days") or default)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"days": "A whole number of days."}) from exc
    if not low <= value <= high:
        raise ValidationError({"days": f"From {low} to {high} days."})
    return value


def roles_changed(params, now):
    days = _days(params, 7, 1, 90)
    since = now - timedelta(days=days)
    rows = []
    logs = AuditLog.objects.filter(action__in=["users.override", "users.update"], created_at__gte=since)
    for log in logs.select_related("actor").order_by("-created_at")[:200]:
        if "role" not in (log.meta or {}).get("fields", []):
            continue
        person = User.objects.filter(pk=log.target_id).first()
        rows.append(
            [
                log.created_at.isoformat(timespec="minutes"),
                person.full_name if person else "(removed)",
                person.get_role_display() if person else "",
                log.actor.full_name if log.actor_id else "system",
                (log.meta or {}).get("reason", ""),
            ]
        )
    return (
        f"Role changes in the last {days} days",
        ["When", "Person", "Role now", "Changed by", "Reason"],
        rows,
    )


def failed_logins(params, now):
    days = _days(params, 7, 1, 90)
    since = now - timedelta(days=days)
    logs = AuditLog.objects.filter(
        action__in=["auth.login_failed", "auth.login_locked"], created_at__gte=since
    )
    by_day = Counter()
    for log in logs:
        by_day[(log.created_at.date().isoformat(), log.action, (log.meta or {}).get("email_domain", ""))] += 1
    rows = [
        [d, "locked" if a.endswith("locked") else "failed", dom, n]
        for (d, a, dom), n in sorted(by_day.items(), reverse=True)
    ]
    return f"Failed sign-ins in the last {days} days", ["Day", "Kind", "Email domain", "Count"], rows


def no_login(params, now):
    days = _days(params, 60, 7, 365)
    since = now - timedelta(days=days)
    last = {
        row["target_id"]: row["last"]
        for row in AuditLog.objects.filter(action__in=SIGN_INS)
        .values("target_id")
        .annotate(last=Max("created_at"))
    }
    from hr.models import LoginSession

    for row in LoginSession.objects.values("user_id").annotate(last=Max("started_at")):
        key = str(row["user_id"])
        if key not in last or row["last"] > last[key]:
            last[key] = row["last"]
    rows = []
    for user in User.objects.filter(is_active=True).exclude(role=Role.CANDIDATE).order_by("full_name"):
        seen = last.get(str(user.id))
        if seen is None or seen < since:
            rows.append(
                [
                    user.full_name,
                    user.get_role_display(),
                    seen.isoformat(timespec="minutes") if seen else "never",
                ]
            )
    return f"Active staff with no sign-in for {days} days", ["Person", "Role", "Last sign-in"], rows


def ai_usage(params, now):
    from ai.models import AICall

    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = [
        [r["agent"] or "(none)", r["n"], str(r["cost"] or 0)]
        for r in AICall.objects.filter(created_at__gte=start)
        .values("agent")
        .annotate(n=Count("id"), cost=Sum("cost_inr"))
        .order_by("-n")
    ]
    return "HIRA AI usage and estimated cost this month", ["Agent", "Turns", "Estimated cost (INR)"], rows


def emails_failed(params, now):
    from notifications.models import EmailOutbox, EmailStatus

    days = _days(params, 30, 1, 180)
    since = now - timedelta(days=days)
    rows = [
        [
            e.created_at.isoformat(timespec="minutes"),
            e.kind,
            e.to_email.split("@")[-1],
            e.get_status_display(),
        ]
        for e in EmailOutbox.objects.filter(status=EmailStatus.FAILED, created_at__gte=since).order_by(
            "-created_at"
        )[:200]
    ]
    return f"Emails that failed in the last {days} days", ["When", "Kind", "Recipient domain", "Status"], rows


def users_by_role(params, now):
    counts = {
        (r["role"], r["is_active"]): r["n"]
        for r in User.objects.values("role", "is_active").annotate(n=Count("id"))
    }
    rows = [
        [label, counts.get((value, True), 0), counts.get((value, False), 0)] for value, label in Role.choices
    ]
    return "Accounts by role", ["Role", "Active", "Deactivated"], rows


def deactivated(params, now):
    rows = [
        [u.full_name, u.get_role_display(), u.email.split("@")[-1]]
        for u in User.objects.filter(is_active=False).order_by("full_name")[:200]
    ]
    return "Deactivated accounts", ["Person", "Role", "Email domain"], rows


def payroll_monitoring(params, now):
    from payroll.models import AnomalyFlag, PayrollRun
    from payroll.services import month_label

    rows = []
    for run in PayrollRun.objects.select_related("manager__user", "hr_approved_by", "finalised_by").order_by(
        "-month"
    )[:24]:
        rows.append(
            [
                month_label(run.month),
                run.manager.name if run.manager_id else "People without a manager",
                run.get_status_display(),
                run.hr_approved_by.full_name if run.hr_approved_by_id else "",
                run.finalised_by.full_name if run.finalised_by_id else "",
                AnomalyFlag.objects.filter(run=run, status="open").count(),
            ]
        )
    return (
        "Payroll runs, approvals and open anomaly flags",
        ["Month", "Team", "Status", "HR approval", "Locked by", "Open flags"],
        rows,
    )


TEMPLATES = {
    "roles_changed": ("Who changed roles", roles_changed, True),
    "failed_logins": ("Failed sign-ins", failed_logins, True),
    "no_login": ("Users with no sign-in", no_login, True),
    "ai_usage": ("AI usage and cost this month", ai_usage, False),
    "emails_failed": ("Emails that failed", emails_failed, True),
    "users_by_role": ("Accounts by role (access review)", users_by_role, False),
    "deactivated": ("Deactivated accounts (access review)", deactivated, False),
    "payroll_monitoring": ("Payroll runs and anomaly flags", payroll_monitoring, False),
}


def catalogue() -> list[dict]:
    return [{"id": k, "title": t, "takes_days": d} for k, (t, _, d) in TEMPLATES.items()]


def run(report_id: str, params: dict | None = None, now=None) -> dict:
    now = now or timezone.now()
    if report_id not in TEMPLATES:
        raise ValidationError({"report": "Pick one of the listed reports."})
    _, fn, _ = TEMPLATES[report_id]
    title, columns, rows = fn(params or {}, now)
    return {"report": report_id, "title": title, "columns": columns, "rows": rows, "count": len(rows)}
