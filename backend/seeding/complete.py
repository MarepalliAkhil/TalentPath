"""Demo data prompt: the last gaps so every operation has something to show (`seed_demo`).

Runs after `seed`. Each step is idempotent and touches demo accounts only:

- one candidate taken all the way to Employee (the only stage `seed` did not reach), through the same
  offer and hire services the app uses;
- payroll: one manager's draft for last month submitted to HR with a one-off bonus, so HR's queue shows
  a run waiting with an open flag (three months are finalised by `seed`);
- assistant history: basic-mode assistant turns for the demo roles (hash of a fictional question only,
  the same shape a real turn leaves; no prompt text and no personal data).
"""

from __future__ import annotations

import hashlib
from datetime import timedelta

from django.utils import timezone

from accounts.models import Role, User
from applications.models import Application
from applications.models import ApplicationStatus as S
from applications.services import apply_to_job
from interviews.timeutil import today_ist
from jobs.models import Audience, Job, JobStatus

from . import demo_data as D

HIRED = ("tara.bhatt", "Tara Bhatt")
HIRED_LINES = [
    "Tara Bhatt",
    "Data Analyst | Hyderabad",
    "SKILLS",
    "SQL, Python, Pandas, Power BI, Statistics, Excel",
    "EXPERIENCE",
    "Data Analyst, Riverbend Insights (fictional), 2023 - 2026",
    "Built weekly dashboards and cleaned messy sales data for regional teams.",
    "Synthetic resume for the TalentPath demo.",
]

# Fictional questions; only their hash is stored, as for a real assistant turn.
AI_TURNS = {
    "candidate": ["what is my application status", "jobs that match my skills", "is the screening fair"],
    "recruiter": ["who needs me today", "summarise the java backend pipeline"],
    "manager": ["who is on leave this week", "pending approvals"],
    "employee": ["how many leaves do i have left", "upcoming holidays", "what is the sandwich rule"],
    "hr": ["offers waiting for me", "payroll runs to approve"],
    "admin": ["how many people joined this month"],
}


def _demo(email_local: str) -> User | None:
    return User.objects.filter(email=f"{email_local}@{D.DEMO_DOMAIN}").first()


def seed_hired(today) -> dict:
    """A candidate who went through the whole pipeline and is now an employee (stage: Employee)."""
    from hr import onboarding
    from offers import services as offers
    from seeding.docgen import make_pdf
    from seeding.hiring import pass_all_rounds
    from seeding.people import _user, demo_joining_date
    from seeding.pipeline import advance, past_hr_round

    email = f"{HIRED[0]}@{D.DEMO_DOMAIN}"
    if User.objects.filter(email=email).exists():
        return {"skipped": True}
    hr, manager = _demo("hr"), _demo("neha.kulkarni")
    # An open career-site job with openings to spare, so hiring one person keeps it open.
    job = (
        Job.objects.filter(
            status=JobStatus.OPEN,
            created_by__email__endswith=D.DEMO_DOMAIN,
            openings__gte=2,
        )
        .exclude(audience=Audience.INTERNAL)
        .order_by("-openings", "title")
        .first()
    )
    if hr is None or job is None:
        return {"skipped": True}
    reporting = job.hiring_manager or manager or _demo("manager")
    # hr.password is the stored hash of the shared demo password, so this account signs in the same way.
    candidate = _user(email, HIRED[1], Role.CANDIDATE, hr.password)
    application = apply_to_job(
        candidate=candidate, job=job, filename="tara-bhatt.pdf", data=make_pdf(HIRED_LINES), silent=True
    )
    recruiter = job.created_by
    advance(application, S.TECHNICAL, recruiter)
    pass_all_rounds(application, start_days_ago=12)
    advance(application, S.HR_ROUND, recruiter)
    past_hr_round(application, days_ago=6, outcome="passed")
    application.refresh_from_db()
    joining = demo_joining_date(today, job.location)
    offer = offers.create_draft(
        application,
        hr,
        {
            "designation": job.title,
            "reporting_manager_id": str(reporting.id),
            "joining_date": joining.isoformat(),
            "expires_on": (today + timedelta(days=4)).isoformat(),
            "fixed_pay": 1200000,
            "variable_pay": 120000,
            "joining_bonus": 0,
        },
    )
    offers.submit(offer, hr)
    if job.hiring_manager:
        offers.approve(offer, job.hiring_manager)
    offers.approve(offer, hr)
    offers.send(offer, hr)
    offers.accept(offer, candidate, candidate.full_name)
    offer.refresh_from_db()
    employee = onboarding.hire(offer, hr, manager_user=reporting)
    Application.objects.filter(pk=application.pk).update(updated_at=timezone.now())
    return {"hired": HIRED[1], "email": email, "job": job.title, "employee": employee.code}


def seed_payroll_flag(today) -> dict:
    """Submit one manager's draft for last month with a one-off bonus: HR sees it waiting with a flag."""
    from payroll import anomalies
    from payroll import services as payroll
    from payroll.models import AnomalyFlag, PayrollRun, RunStatus

    last = payroll.parse_month(None, today)
    demo_runs = PayrollRun.objects.filter(month=last, lines__employee__user__email__endswith=D.DEMO_DOMAIN)
    if AnomalyFlag.objects.filter(run__in=demo_runs).exists():
        return {"skipped": True}
    admin = _demo("admin")
    if admin is None:
        return {"skipped": True}
    payroll.runs_for(admin, last, today)  # makes sure last month's drafts exist
    for local in ("neha.kulkarni", "rohan.das", "priya.menon", "farhan.ali", "manager"):
        manager = _demo(local)
        run = PayrollRun.objects.filter(month=last, manager__user=manager, status=RunStatus.DRAFT).first()
        if manager is None or run is None:
            continue
        lines = list(run.lines.select_related("employee").order_by("employee__code"))
        if not lines or not all(x.data.get("pay_set") for x in lines):
            continue
        reason = "One-off bonus for the analytics platform launch"
        payroll.adjust(lines[0], manager, adjustment="60000", reason=reason)
        run = payroll.submit(run, manager, today=today)
        return {
            "submitted": str(run.month),
            "manager": manager.full_name,
            "open_flags": anomalies.open_flags(run).count(),
        }
    return {"skipped": True}


def seed_ai_history(now) -> int:
    """Basic-mode assistant turns over the last two weeks, for the AI usage views (idempotent)."""
    from ai.models import AICall

    users = {
        "candidate": _demo("candidate"),
        "recruiter": _demo("recruiter"),
        "manager": _demo("manager"),
        "employee": _demo("employee"),
        "hr": _demo("hr"),
        "admin": _demo("admin"),
    }
    made = 0
    for role, questions in AI_TURNS.items():
        user = users.get(role)
        if user is None or AICall.objects.filter(user=user).exists():
            continue
        for k, question in enumerate(questions):
            for day in (1, 4, 9):
                call = AICall.objects.create(
                    user=user,
                    role=role,
                    lifecycle_status=user.lifecycle_status,
                    agent="hira",
                    outcome="off",
                    latency_ms=40 + 7 * k,
                    input_hash=hashlib.sha256(f"demo:{role}:{question}".encode()).hexdigest(),
                )
                when = now - timedelta(days=day + k, hours=2 + k)
                AICall.objects.filter(pk=call.pk).update(created_at=when)
                made += 1
    return made


# D-165: demo employees without a reporting manager (they go to their HR contact). Never real accounts.
UNASSIGNED = ("sameer.khan", "anjali.desai", "varun.mehra")


def seed_unassigned() -> dict:
    """Remove the reporting manager of a few demo employees, once. Someone an admin later gave a manager
    (an audited people.manager_assigned) is left alone, so a re-run never undoes the admin's choice."""
    from core.models import AuditLog
    from hr.models import Employee

    hr = _demo("hr")
    cleared = 0
    for local in UNASSIGNED:
        user = _demo(local)
        emp = Employee.objects.filter(user=user).first() if user else None
        if emp is None:
            continue
        if emp.hr_contact_id is None and hr is not None:
            emp.hr_contact = hr
            emp.save(update_fields=["hr_contact"])
        if emp.manager_id is None:
            continue
        if AuditLog.objects.filter(
            action__in=["people.manager_assigned", "people.manager_removed"], target_id=str(emp.pk)
        ).exists():
            continue
        AuditLog.objects.create(
            action="people.manager_removed",
            target_type="employee",
            target_id=str(emp.pk),
            meta={
                "previous_manager": str(emp.manager.user_id),
                "reason": "demo seed: employee without a manager",
            },
        )
        emp.manager = None
        emp.save(update_fields=["manager"])
        cleared += 1
    return {
        "unassigned": Employee.objects.filter(
            user__email__in=[f"{u}@{D.DEMO_DOMAIN}" for u in UNASSIGNED], manager__isnull=True
        ).count(),
        "cleared_now": cleared,
    }


def complete_demo(now=None) -> dict:
    now = now or timezone.now()
    today = today_ist(now)
    return {
        "unassigned": seed_unassigned(),
        "hired": seed_hired(today),
        "payroll_flag": seed_payroll_flag(today),
        "ai_history": seed_ai_history(now),
        # D-178: message threads (with an incoming email reply), email activity and sourcing leads
        "messages": _messages(now),
        "leads": _leads(now),
    }


def _messages(now):
    from .messaging import seed_messages

    return seed_messages(now)


def _leads(now):
    from .messaging import seed_leads

    return seed_leads(now)
