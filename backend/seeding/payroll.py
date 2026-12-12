"""Prompt 3 demo data: three months of attendance, sign-in and sign-out times, monthly pay, two
finalised payroll months, last month as a draft, an adjustment and a correction waiting for admin.

Deterministic (fixed random seeds) and idempotent: a second run changes nothing.
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from accounts.models import Role, User
from hr import attendance as att
from hr.calendar_rules import DayBook, date_range
from hr.models import AttendanceRecord, Employee, LeaveRequest, LeaveStatus, LoginSession, WorkMode
from interviews.timeutil import IST, ist, today_ist
from payroll import services as payroll
from payroll.models import PayProfile, PayrollRun, RunStatus

from . import demo_data as D

BASE_PAY = {  # monthly in-hand pay by designation keyword (INR), fictional
    "Head": 260000,
    "Lead": 165000,
    "Manager": 150000,
    "Senior": 140000,
    "Engineer": 95000,
    "Designer": 90000,
    "Analyst": 70000,
    "Executive": 60000,
    "Associate": 45000,
    "Recruiter": 65000,
    "Specialist": 62000,
    "Partner": 110000,
}


def _pay_for(emp: Employee, rng: random.Random) -> int:
    base = next((v for k, v in BASE_PAY.items() if k in emp.designation), 80000)
    return base + rng.choice([0, 2500, 5000, 7500, 10000])


def _demo_employees():
    return list(
        Employee.objects.select_related("user", "location", "manager__user")
        .filter(user__email__endswith=f"@{D.DEMO_DOMAIN}", user__is_active=True)
        .order_by("code")
    )


def backfill_attendance(employees, start: date, end: date) -> int:
    """Attendance for working days the week 3B seed did not cover (it covers the last 30 days)."""
    rng = random.Random("attendance-prompt3")
    made = 0
    for emp in employees:
        book = DayBook(emp.location, start, end)
        have = set(
            AttendanceRecord.objects.filter(employee=emp, date__gte=start, date__lte=end).values_list(
                "date", flat=True
            )
        )
        leave = set()
        for req in LeaveRequest.objects.filter(
            employee=emp, status=LeaveStatus.APPROVED, start__lte=end, end__gte=start
        ):
            leave.update(date_range(req.start, req.end))
        rows = []
        for day in date_range(max(start, emp.joined_on), end):
            if not book.is_working(day) or day in have or day in leave or rng.random() < 0.03:
                continue
            check_in = datetime.combine(day, time(9, 0), tzinfo=IST) + timedelta(minutes=rng.randint(0, 70))
            check_out = datetime.combine(day, time(17, 50), tzinfo=IST) + timedelta(
                minutes=rng.randint(0, 95)
            )
            late, early = att.flags(emp, day, check_in, check_out)
            rows.append(
                AttendanceRecord(
                    employee=emp,
                    date=day,
                    check_in=check_in,
                    check_out=check_out,
                    mode=WorkMode.REMOTE if rng.random() < 0.3 else WorkMode.OFFICE,
                    late=late,
                    early=early,
                )
            )
        AttendanceRecord.objects.bulk_create(rows)
        made += len(rows)
    return made


def seed_today(employees, now) -> int:
    """This morning: most people checked in and signed in, a few late (only once the shift has begun)."""
    today = today_ist(now)
    if ist(now).time() < time(9, 45):
        return 0
    rng = random.Random(f"today-{today.isoformat()}")
    made = 0
    for emp in employees:
        if emp.joined_on > today or AttendanceRecord.objects.filter(employee=emp, date=today).exists():
            continue
        if not DayBook(emp.location, today, today).is_working(today) or rng.random() < 0.25:
            continue
        if LeaveRequest.objects.filter(
            employee=emp, status=LeaveStatus.APPROVED, start__lte=today, end__gte=today
        ).exists():
            continue
        check_in = datetime.combine(today, time(9, 5), tzinfo=IST) + timedelta(minutes=rng.randint(0, 50))
        late, _ = att.flags(emp, today, check_in, None)
        AttendanceRecord.objects.create(employee=emp, date=today, check_in=check_in, late=late)
        LoginSession.objects.create(
            user=emp.user,
            started_at=check_in - timedelta(minutes=4),
            last_seen_at=min(now, check_in + timedelta(hours=2)),
        )
        made += 1
    return made


def seed_sessions(employees, start: date, end: date) -> int:
    """A sign-in a few minutes before each check-in and a sign-out after the check-out; some people
    never sign out (their last token refresh counts), and a few days have a sign-in but no check-in."""
    rng = random.Random("sessions-prompt3")
    rows = []
    for emp in employees:
        records = AttendanceRecord.objects.filter(
            employee=emp, date__gte=start, date__lte=end, check_in__isnull=False
        )
        for rec in records:
            started = rec.check_in - timedelta(minutes=rng.randint(2, 20))
            end_at = (rec.check_out or rec.check_in + timedelta(hours=4)) + timedelta(
                minutes=rng.randint(1, 15)
            )
            signed_out = rng.random() < 0.85
            rows.append(
                LoginSession(
                    user=emp.user,
                    started_at=started,
                    last_seen_at=end_at,
                    ended_at=end_at if signed_out else None,
                    ended_reason="logout" if signed_out else "",
                )
            )
        # Two days with a sign-in but no check-in (hours then come from the sign-in times).
        book = DayBook(emp.location, start, end)
        checked = set(records.values_list("date", flat=True))
        spare = [
            d for d in date_range(max(start, emp.joined_on), end) if book.is_working(d) and d not in checked
        ]
        for day in rng.sample(spare, k=min(2, len(spare))):
            begin = datetime.combine(day, time(10, 0), tzinfo=IST) + timedelta(minutes=rng.randint(0, 40))
            stop = begin + timedelta(hours=rng.randint(3, 6))
            rows.append(
                LoginSession(
                    user=emp.user, started_at=begin, last_seen_at=stop, ended_at=stop, ended_reason="logout"
                )
            )
    LoginSession.objects.bulk_create(rows)
    return len(rows)


def seed_pay(employees, today: date) -> dict:
    """Monthly pay for everyone who joined more than 30 days ago; newer joiners wait for their manager."""
    rng = random.Random("pay-prompt3")
    admin = User.objects.filter(role=Role.ADMIN, email__endswith=D.DEMO_DOMAIN).first()
    made = waiting = 0
    for emp in employees:
        if (today - emp.joined_on).days < 30:
            waiting += 1
            continue
        PayProfile.objects.get_or_create(
            employee=emp,
            defaults={
                "monthly_in_hand": str(_pay_for(emp, rng) * 100),
                "set_by": emp.manager.user if emp.manager_id else admin,
            },
        )
        made += 1
    return {"set": made, "waiting_for_manager": waiting}


def seed_runs(today: date) -> dict:
    """Three months finalised by each manager (admin for people without a manager), last month a draft
    with one adjustment, and one correction waiting for admin. Only demo accounts prepare, approve and
    finalise (a real admin or HR person is never written into demo payroll)."""
    admin = User.objects.filter(role=Role.ADMIN, email__endswith=D.DEMO_DOMAIN).first()
    last = payroll.parse_month(None, today)
    older = [(last - timedelta(days=1)).replace(day=1)]
    for _ in range(2):
        older.insert(0, (older[0] - timedelta(days=1)).replace(day=1))
    finalised = 0
    for month in older:
        for run in payroll.runs_for(admin, month, today):
            if run.status != RunStatus.DRAFT:
                continue
            if not all(line.data.get("pay_set") for line in run.lines.all()):
                continue
            if month == older[-1] and run.manager_id and run.manager.user.email == f"manager@{D.DEMO_DOMAIN}":
                line = run.lines.select_related("employee").order_by("employee__code").first()
                payroll.adjust(
                    line, run.manager.user, adjustment="2500", reason="On-call allowance for the release week"
                )
            preparer = run.manager.user if run.manager_id else admin
            # D-165: HR never approves a run they prepared (or one with their own pay).
            hr = (
                User.objects.filter(role=Role.HR, is_active=True, email__endswith=D.DEMO_DOMAIN)
                .exclude(employee__payroll_lines__run=run)
                .exclude(pk=preparer.pk)
                .first()
            )
            if hr is not None:
                payroll.complete_run(run, preparer, hr, admin, today=today)
            else:
                # The run holds the only HR person's own pay and the demo has no second HR person: the seed
                # records the HR step itself (no approver name), then admin locks it as usual.
                from payroll import anomalies

                run = payroll.submit(run, preparer, today=today)
                for flag in anomalies.open_flags(run):
                    anomalies.decide(
                        flag, admin, decision="acknowledged", note="Demo data, checked by the seed."
                    )
                PayrollRun.objects.filter(pk=run.pk).update(
                    status=RunStatus.APPROVED, hr_approved_at=timezone.now()
                )
                run.refresh_from_db()
                payroll.finalise(run, admin, today=today)
            finalised += 1
    # A correction waiting for admin on the latest finalised month (manager@demo.example's team).
    correction = 0
    run = PayrollRun.objects.filter(
        month=older[-1], manager__user__email=f"manager@{D.DEMO_DOMAIN}", status=RunStatus.FINALISED
    ).first()
    if run is not None and not run.lines.filter(corrections__isnull=False).exists():
        line = run.lines.select_related("employee").order_by("-employee__code").first()
        if line is not None:  # a run kept by a reset can have lost its demo lines
            payroll.request_correction(
                line, run.manager.user, amount="1500", reason="Travel reimbursement missed in this month"
            )
            correction = 1
    drafts = len(payroll.runs_for(admin, last, today))
    return {
        "finalised_runs": finalised,
        "draft_runs": drafts,
        "pending_corrections": correction,
        "draft_month": last.strftime("%Y-%m"),
    }


def seed_prompt3(now=None) -> dict:
    now = now or timezone.now()
    today = today_ist(now)
    # Only demo employees without pay yet: after a reset that kept a demo manager (a real employee
    # reports to them), the rebuilt team still gets attendance, pay and payroll.
    # (New joiners wait for their manager to set pay, so "seeded" means pay or login history exists.)
    with_pay = set(PayProfile.objects.values_list("employee_id", flat=True))
    signed_in = set(LoginSession.objects.values_list("user_id", flat=True))
    employees = [e for e in _demo_employees() if e.id not in with_pay and e.user_id not in signed_in]
    if not employees:
        return {"skipped": True}
    last = payroll.parse_month(None, today)
    start = last
    for _ in range(3):  # attendance for the three finalised months before last month
        start = (start - timedelta(days=1)).replace(day=1)
    backfilled = backfill_attendance(employees, start, today - timedelta(days=31))
    today_rows = seed_today(employees, now)
    sessions = seed_sessions(employees, start, today - timedelta(days=1))
    pay = seed_pay(employees, today)
    runs = seed_runs(today)
    return {
        "attendance_backfilled": backfilled,
        "checked_in_today": today_rows,
        "sessions": sessions,
        "pay": pay,
        **runs,
    }
