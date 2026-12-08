"""HIRA's role briefing at login (Prompt 3, D-100): counts and categories only, never names.

Each role gets its own short report. HIRA is "she" in every sentence. The same text is shown and, when
the person presses Play, read aloud, so it must never contain a person's name, a job title or an amount.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from accounts.models import Role
from interviews.timeutil import IST, today_ist

LOOKAHEAD = timedelta(days=7)


def _item(key: str, label: str, count: int, link: str = "") -> dict:
    return {"key": key, "label": label, "count": int(count), "link": link}


def recruiter_items(user, since, now) -> list[dict]:
    from applications.models import Application
    from applications.models import ApplicationStatus as S
    from assessments.models import AssignmentAttempt, AttemptStatus
    from assessments.services import pending_review
    from interviews.models import Interview, InterviewStatus, RoundStage

    mine = Application.objects.filter(job__created_by=user)
    submitted = AssignmentAttempt.objects.filter(
        application__job__created_by=user, status=AttemptStatus.SUBMITTED
    ).select_related("application")
    waiting = sum(1 for a in submitted if a.application.status == S.ASSIGNMENT and pending_review(a))
    return [
        _item(
            "new_applications",
            "New applications",
            mine.filter(created_at__gt=since).count(),
            "/recruiter/jobs",
        ),
        _item(
            "shortlisted", "Shortlisted, waiting for an assignment", mine.filter(status=S.SHORTLISTED).count()
        ),
        _item(
            "assignments_submitted",
            "Assignments submitted",
            submitted.filter(submitted_at__gt=since).count(),
        ),
        _item("assignments_to_review", "Assignments waiting for your review", waiting),
        _item(
            "interviews",
            "Technical interviews in the next 7 days",
            Interview.objects.filter(
                application__job__created_by=user,
                round__stage=RoundStage.TECHNICAL,
                status=InterviewStatus.SCHEDULED,
                starts_at__gte=now,
                starts_at__lt=now + LOOKAHEAD,
            ).count(),
            "/interviews",
        ),
    ]


def hr_items(user, since, now) -> list[dict]:
    from hira.models import HiraAction, HiraActivity
    from hr.models import DocStatus, OnboardingDocument
    from interviews.models import Interview, InterviewStatus, RoundStage
    from offers.models import Offer, OfferStatus

    return [
        _item(
            "hr_rounds",
            "HR rounds in the next 7 days",
            Interview.objects.filter(
                round__stage=RoundStage.HR,
                status=InterviewStatus.SCHEDULED,
                starts_at__gte=now,
                starts_at__lt=now + LOOKAHEAD,
            ).count(),
            "/hr/pipeline",
        ),
        _item(
            "offers_to_approve",
            "Offers waiting for HR approval",
            Offer.objects.filter(status=OfferStatus.PENDING_APPROVAL, approval_step="hr").count(),
            "/offers",
        ),
        _item(
            "offers_out",
            "Offers waiting for the candidate",
            Offer.objects.filter(status=OfferStatus.SENT).count(),
        ),
        _item(
            "documents",
            "Joining documents waiting for review",
            OnboardingDocument.objects.filter(status=DocStatus.SUBMITTED).count(),
            "/hr/pipeline",
        ),
        _item(
            "onboarding_completed",
            "Onboardings completed",
            HiraActivity.objects.filter(action=HiraAction.ONBOARDING_COMPLETED, created_at__gt=since).count(),
        ),
    ]


def manager_items(user, since, now) -> list[dict]:
    from hr.models import AttendanceRecord, Employee, LeaveRequest, LeaveStatus, LoginSession
    from payroll import services as payroll
    from payroll.models import PayrollRun, RunStatus

    today = today_ist(now)
    team = Employee.objects.filter(manager__user=user, user__is_active=True, joined_on__lte=today)
    records = {r.employee_id: r for r in AttendanceRecord.objects.filter(employee__in=team, date=today)}
    start = datetime.combine(today, datetime.min.time(), tzinfo=IST)
    signed_in = set(
        LoginSession.objects.filter(user__employee__in=team, started_at__gte=start).values_list(
            "user__employee__id", flat=True
        )
    )
    on_leave = set(
        LeaveRequest.objects.filter(
            employee__in=team, status=LeaveStatus.APPROVED, start__lte=today, end__gte=today
        ).values_list("employee_id", flat=True)
    )
    present = {e for e, r in records.items() if r.check_in} | set(signed_in)
    last_month = payroll.parse_month(None, today)

    me = Employee.objects.filter(user=user).first()
    run_due = int(
        bool(me)
        and team.filter(joined_on__lte=payroll.month_end(last_month)).exists()
        and not PayrollRun.objects.filter(month=last_month, manager=me)
        .exclude(status=RunStatus.DRAFT)
        .exists()  # Prompt 11: the manager's step is submitting to HR
    )
    return [
        _item("present", "Team members present today", len(present - on_leave), "/worktime"),
        _item("late", "Late today", sum(1 for r in records.values() if r.late), "/worktime"),
        _item("on_leave", "On leave today", len(on_leave), "/team-calendar"),
        _item(
            "leave_approvals",
            "Leave requests waiting for you",
            LeaveRequest.objects.filter(status=LeaveStatus.PENDING, approver=user).count(),
            "/leave/approvals",
        ),
        _item("payroll_due", "Payroll to submit to HR", run_due, "/payroll"),
        _item("pay_missing", "New joiners without a monthly pay", payroll.needs_pay(user), "/payroll"),
    ]


TITLES = {
    Role.RECRUITER: "Your recruiting report",
    Role.HR: "Your HR report",
    Role.MANAGER: "Your team report",
}


def report_text(role: str, items: list[dict]) -> str:
    """Counts only, as "label: count." sentences; HIRA speaks of herself as "she" (never "it")."""
    who = {Role.RECRUITER: "recruiting", Role.HR: "HR", Role.MANAGER: "team"}.get(role, "")
    shown = [i for i in items if i["count"]]
    if not shown:
        return f"HIRA here. She checked your {who} work and nothing is waiting for you right now."
    return f"HIRA here. She checked your {who} work. " + " ".join(
        f"{i['label']}: {i['count']}." for i in shown
    )


def role_report(user, since, now=None) -> dict | None:
    now = now or timezone.now()
    builders = {Role.RECRUITER: recruiter_items, Role.HR: hr_items, Role.MANAGER: manager_items}
    builder = builders.get(user.role)
    if builder is None:
        return None
    items = builder(user, since, now)
    return {
        "role": user.role,
        "title": TITLES[user.role],
        "items": items,
        "text": report_text(user.role, items),
    }
