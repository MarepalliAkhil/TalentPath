"""Counts of demo data per area, and whether each area meets the demo plan (`seed_demo --status`,
the admin dashboard's Demo data box). Read-only. Only demo-tagged rows are counted (seeding/demo_safety.py).
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

# (key, label, minimum) in the order the demo guide lists them.
PLAN = [
    ("companies", "Companies", 5),
    ("admins", "Admin accounts", 1),
    ("hr", "HR accounts", 2),
    ("recruiters", "Recruiters", 3),
    ("managers", "Managers", 4),
    ("employees", "Employees (with an employee record)", 25),
    ("unassigned", "Employees without a reporting manager (D-165)", 2),
    ("candidates", "Candidates", 40),
    ("open_jobs", "Open jobs on the career site", 25),
    ("closed_jobs", "Closed jobs", 1),
    ("draft_jobs", "Draft jobs", 1),
    ("internal_jobs", "Internal jobs", 1),
    ("stages_covered", "Application stages with at least one application (of 11)", 11),
    ("attendance_days", "Days of attendance history", 60),
    ("leave_states", "Leave request states (of 4)", 4),
    ("goals", "Performance goals", 1),
    ("reviews", "Performance reviews", 1),
    ("finalised_months", "Payroll months finalised", 3),
    ("draft_runs", "Draft payroll runs", 1),
    ("payroll_flags", "Payroll flags", 1),
    ("hira_history", "HIRA activity rows", 1),
    ("ai_history", "AI and assistant history rows", 1),
    ("notifications", "Notifications", 1),
    ("emails", "Emails in the outbox", 1),
    ("threads", "Message threads (D-178)", 3),
    ("incoming_replies", "Incoming replies in threads", 1),
    ("email_events", "Email activity events", 3),
    ("leads", "Sourcing leads", 2),
]


def demo_counts() -> dict:
    from accounts.models import Role
    from ai.models import AICall
    from applications.models import Application, ApplicationStatus
    from extension.models import SourcingLead
    from hira.models import HiraActivity
    from hr.models import AttendanceRecord, Employee, LeaveRequest
    from jobs.models import Audience, Job, JobStatus
    from messaging.models import Message, Thread
    from notifications.models import EmailEvent, EmailOutbox, Notification
    from org.models import Company
    from payroll.models import AnomalyFlag, PayrollLine, PayrollRun, RunStatus
    from performance.models import Goal, Review
    from seeding.companies import COMPANIES
    from seeding.demo_safety import DEMO_SUFFIX, demo_users

    users = demo_users()
    by_role = dict(users.values_list("role").annotate(n=Count("id")).values_list("role", "n"))
    jobs = Job.objects.filter(created_by__in=users)
    employees = Employee.objects.filter(user__in=users)
    apps = Application.objects.filter(candidate__in=users)
    stages = set(apps.values_list("status", flat=True))
    attendance = AttendanceRecord.objects.filter(employee__in=employees)
    first = attendance.order_by("date").values_list("date", flat=True).first()
    days = (timezone.localdate() - first).days + 1 if first else 0
    runs = PayrollRun.objects.filter(lines__employee__in=employees).distinct()
    finalised_months = runs.filter(status=RunStatus.FINALISED).values("month").distinct().count()
    return {
        "companies": Company.objects.filter(slug__in=[c["slug"] for c in COMPANIES]).count(),
        "admins": by_role.get(Role.ADMIN, 0),
        "hr": by_role.get(Role.HR, 0),
        "recruiters": by_role.get(Role.RECRUITER, 0),
        "managers": by_role.get(Role.MANAGER, 0),
        "employees": employees.count(),
        "unassigned": employees.filter(manager__isnull=True, user__role=Role.EMPLOYEE).count(),
        "candidates": by_role.get(Role.CANDIDATE, 0),
        "open_jobs": jobs.filter(status=JobStatus.OPEN).exclude(audience=Audience.INTERNAL).count(),
        "closed_jobs": jobs.filter(status=JobStatus.CLOSED).count(),
        "draft_jobs": jobs.filter(status=JobStatus.DRAFT).count(),
        "internal_jobs": jobs.filter(status=JobStatus.OPEN, audience=Audience.INTERNAL).count(),
        "applications": apps.count(),
        "stages_covered": len(stages & set(ApplicationStatus.values)),
        "missing_stages": sorted(set(ApplicationStatus.values) - stages),
        "attendance_days": days,
        "leave_states": LeaveRequest.objects.filter(employee__in=employees)
        .values("status")
        .distinct()
        .count(),
        "goals": Goal.objects.filter(employee__in=employees).count(),
        "reviews": Review.objects.filter(employee__in=employees).exclude(status="not_started").count(),
        "finalised_months": finalised_months,
        "draft_runs": runs.filter(status=RunStatus.DRAFT).count(),
        "payroll_lines": PayrollLine.objects.filter(employee__in=employees).count(),
        "payroll_flags": AnomalyFlag.objects.filter(run__in=runs).count(),
        "hira_history": HiraActivity.objects.filter(application__candidate__in=users).count(),
        "ai_history": AICall.objects.filter(user__in=users).count(),
        "notifications": Notification.objects.filter(user__in=users).count(),
        "emails": EmailOutbox.objects.filter(to_email__iendswith=DEMO_SUFFIX).count(),
        "threads": Thread.objects.filter(person__in=users).count(),
        "incoming_replies": Message.objects.filter(thread__person__in=users, direction="incoming").count(),
        "email_events": EmailEvent.objects.filter(email__to_email__iendswith=DEMO_SUFFIX).count(),
        "leads": SourcingLead.objects.filter(created_by__in=users).count(),
        "recent_emails": EmailOutbox.objects.filter(
            to_email__iendswith=DEMO_SUFFIX, created_at__gte=timezone.now() - timedelta(days=7)
        ).count(),
    }


def demo_status() -> dict:
    counts = demo_counts()
    rows = [
        {"key": key, "label": label, "count": counts[key], "minimum": minimum, "ok": counts[key] >= minimum}
        for key, label, minimum in PLAN
    ]
    from core.demo import missing_demo_roles

    return {
        "rows": rows,
        # The six "Try as" accounts on For recruiters; when any is missing the admin sees "Run seed_demo".
        "try_accounts_missing": missing_demo_roles(),
        "complete": all(r["ok"] for r in rows),
        "missing_stages": counts["missing_stages"],
        "applications": counts["applications"],
    }
