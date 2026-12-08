"""Manager insights (Prompt 11, D-139): a fixed list of approved, parameterised reports over the manager's
own direct reports, workload signals and the pending-approvals summary.

There is no free-form query anywhere: HIRA maps a question to one of REPORTS and its validated
parameters, and the report functions below read the data with the ORM. Workload signals are numbers with
their usual range; they never label a person (no "burnout" or "attrition risk") and nothing happens
automatically because of them. Each employee sees their own signals.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from hr import worktime
from hr.models import Employee, LeaveRequest, LeaveStatus
from interviews.timeutil import IST, today_ist

from . import services
from .models import Goal, Review, ReviewStatus

LONG_DAY_MINUTES = 10 * 60
LATE_LOGOUT = time(21, 0)
SHIFT_MINUTES = 9 * 60  # when a location has no work policy


def shift_minutes(employee) -> int:
    """The location's shift length (start to end, breaks included): time beyond it counts as overtime."""
    from hr.calendar_rules import policy_for

    try:
        policy = policy_for(employee.location)
        start = policy.shift_start.hour * 60 + policy.shift_start.minute
        end = policy.shift_end.hour * 60 + policy.shift_end.minute
        return end - start if end > start else SHIFT_MINUTES
    except Exception:  # noqa: BLE001 - a missing policy falls back to the default shift
        return SHIFT_MINUTES


def _month_start(day: date, back: int = 0) -> date:
    m = day.month - 1 - back
    return date(day.year + m // 12, m % 12 + 1, 1)


def _month_end(first: date) -> date:
    return _month_start(first, -1) - timedelta(days=1)


def _late(day) -> bool:
    out = day.check_out or day.last_logout
    return bool(out) and out.astimezone(IST).time() >= LATE_LOGOUT


@dataclass
class Param:
    name: str
    label: str
    kind: str  # "int" or "month"
    default: object
    low: int = 1
    high: int = 12


def _clean(report: dict, params: dict, today: date) -> dict:
    out = {}
    for p in report["params"]:
        value = (params or {}).get(p.name, None)
        if value in (None, ""):
            value = p.default(today) if callable(p.default) else p.default
        if p.kind == "int":
            try:
                value = int(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError({p.name: f"{p.label}: a whole number."}) from exc
            if not p.low <= value <= p.high:
                raise ValidationError({p.name: f"{p.label}: from {p.low} to {p.high}."})
        elif p.kind == "month":
            try:
                value = date.fromisoformat(f"{str(value)[:7]}-01")
            except ValueError as exc:
                raise ValidationError({p.name: f"{p.label}: a month as YYYY-MM."}) from exc
            if value > today:
                raise ValidationError({p.name: "That month has not started."})
        out[p.name] = value
    return out


# ---------------------------------------------------------------- reports
def r_attendance(team, p, today):
    start = p["month"]
    end = min(_month_end(start), today)
    days = worktime.team_days(team, start, end, today=today)
    rows = []
    for emp in team:
        ds = days[emp.id]
        worked = [d for d in ds if d.worked]
        rows.append(
            [
                emp.name,
                len(worked),
                f"{sum(d.leave for d in ds):g}",
                sum(1 for d in ds if d.status == "absent"),
                sum(1 for d in ds if d.late),
                worktime.hours_text(sum(d.minutes for d in worked) // max(1, len(worked))),
            ]
        )
    return ["Person", "Days worked", "Leave days", "Absent days", "Late check-ins", "Average hours"], rows


def r_leave(team, p, today):
    since = _month_start(today, p["months"] - 1)
    rows = []
    for emp in team:
        reqs = LeaveRequest.objects.filter(
            employee=emp, status=LeaveStatus.APPROVED, start__gte=since, start__lte=today
        )
        rows.append([emp.name, f"{sum((r.days for r in reqs), Decimal('0')):g}", reqs.count()])
    return ["Person", "Leave days taken", "Requests"], rows


def r_overtime(team, p, today):
    months = [_month_start(today, i) for i in range(p["months"] - 1, -1, -1)]
    start = months[0]
    days = worktime.team_days(team, start, today, today=today)
    rows = []
    for emp in team:
        per = []
        shift = shift_minutes(emp)
        for m in months:
            mins = sum(
                max(0, d.minutes - shift)
                for d in days[emp.id]
                if d.worked and d.date.month == m.month and d.date.year == m.year
            )
            per.append(worktime.hours_text(mins))
        rows.append([emp.name, *per])
    return ["Person", *[m.strftime("%b %Y") for m in months]], rows


def r_leave_not_taken(team, p, today):
    rows = []
    for emp in team:
        last = (
            LeaveRequest.objects.filter(employee=emp, status=LeaveStatus.APPROVED, start__lte=today)
            .order_by("-end")
            .first()
        )
        since = last.end if last else emp.joined_on
        months = (today.year - since.year) * 12 + today.month - since.month
        rows.append([emp.name, last.end.isoformat() if last else "none since joining", months])
    return ["Person", "Last leave ended", "Months since"], rows


def r_late_logouts(team, p, today):
    start = today - timedelta(days=p["days"])
    days = worktime.team_days(team, start, today - timedelta(days=1), today=today)
    rows = [[emp.name, sum(1 for d in days[emp.id] if _late(d))] for emp in team]
    return ["Person", "Days with a logout after 21:00"], rows


def r_goal_progress(team, p, today):
    cycle = services.current_cycle(today)
    if cycle is None:
        return ["Person", "Goals", "Weighted progress", "Review"], []
    rows = []
    for emp in team:
        goals = list(Goal.objects.filter(employee=emp, cycle=cycle))
        weight = sum(g.weight for g in goals) or 1
        progress = round(sum(g.progress * g.weight for g in goals) / weight) if goals else 0
        review = Review.objects.filter(cycle=cycle, employee=emp).first()
        rows.append(
            [emp.name, len(goals), f"{progress} %", review.get_status_display() if review else "Not started"]
        )
    return ["Person", "Goals", "Weighted progress", "Review"], rows


def r_headcount(team, p, today):
    since = today - timedelta(days=90)
    rows = [
        [emp.name, emp.designation, emp.joined_on.isoformat(), "yes" if emp.joined_on >= since else ""]
        for emp in team
    ]
    return ["Person", "Designation", "Joined", "Joined in the last 90 days"], rows


REPORTS = {
    "team_attendance": {
        "title": "Team attendance for a month",
        "params": [Param("month", "Month", "month", lambda t: _month_start(t))],
        "fn": r_attendance,
        "explain": "Days worked, leave, absences and late check-ins per person, from attendance and sign-ins.",  # noqa: E501
    },
    "team_leave": {
        "title": "Leave taken",
        "params": [Param("months", "Months back", "int", 3)],
        "fn": r_leave,
        "explain": "Approved leave that started in the period.",
    },
    "overtime_trend": {
        "title": "Overtime trend",
        "params": [Param("months", "Months", "int", 3, 1, 6)],
        "fn": r_overtime,
        "explain": "Time worked beyond the location's shift length each day, per month (hours:minutes).",
    },
    "leave_not_taken": {
        "title": "Leave not taken",
        "params": [],
        "fn": r_leave_not_taken,
        "explain": "When each person's last approved leave ended.",
    },
    "late_logouts": {
        "title": "Late logouts",
        "params": [Param("days", "Days back", "int", 30, 7, 90)],
        "fn": r_late_logouts,
        "explain": "Days whose last check-out or sign-out was at or after 21:00 IST.",
    },
    "goal_progress": {
        "title": "Goal progress this cycle",
        "params": [],
        "fn": r_goal_progress,
        "explain": "Weighted progress of each person's goals and where their review stands.",
    },
    "headcount": {
        "title": "Team members",
        "params": [],
        "fn": r_headcount,
        "explain": "Your direct reports, their designation and joining date.",
    },
}


def catalogue() -> list[dict]:
    return [
        {
            "id": key,
            "title": r["title"],
            "explain": r["explain"],
            "params": [{"name": p.name, "label": p.label, "kind": p.kind} for p in r["params"]],
        }
        for key, r in REPORTS.items()
    ]


def run_report(user, report_id: str, params: dict | None = None, today: date | None = None) -> dict:
    """Run one approved report over the user's own direct reports."""
    today = today or today_ist(timezone.now())
    report = REPORTS.get(report_id)
    if report is None:
        raise ValidationError({"report": "Pick one of the listed reports."})
    p = _clean(report, params or {}, today)
    team = list(services.team(user).select_related("location", "user"))
    columns, rows = report["fn"](team, p, today)
    return {
        "report": report_id,
        "title": report["title"],
        "explain": report["explain"],
        "params": {k: (v.strftime("%Y-%m") if isinstance(v, date) else v) for k, v in p.items()},
        "columns": columns,
        "rows": rows,
        "team_size": len(team),
    }


# ---------------------------------------------------------------- workload signals
SIGNALS = {
    "overtime": ("Overtime per month (last 3 months)", "up to 10 h a month"),
    "long_days": ("Longest run of 10-hour days (last 30 days)", "0 to 2 days in a row"),
    "leave_gap": ("Months since the last leave", "up to 3 months"),
    "late_logouts": ("Days with a logout after 21:00 (last 30 days)", "0 to 4 days"),
}
LIMITS = {"overtime": 600, "long_days": 2, "leave_gap": 3, "late_logouts": 4}


def signals(employee: Employee, today: date | None = None) -> list[dict]:
    """Four numbers with their usual range. `outside` only says the number is above the range; it is
    not a judgement about the person."""
    today = today or today_ist(timezone.now())
    start = _month_start(today, 2)
    days = worktime.employee_days(employee, start, today - timedelta(days=1), today=today)
    months = [_month_start(today, i) for i in (2, 1, 0)]
    shift = shift_minutes(employee)
    overtime = [
        sum(
            max(0, d.minutes - shift)
            for d in days
            if d.worked and (d.date.year, d.date.month) == (m.year, m.month)
        )
        for m in months
    ]
    recent = [d for d in days if d.date >= today - timedelta(days=30)]
    streak = best = 0
    for d in recent:
        if d.worked and d.minutes >= LONG_DAY_MINUTES:
            streak += 1
            best = max(best, streak)
        elif d.kind == "working":
            streak = 0
    last = (
        LeaveRequest.objects.filter(employee=employee, status=LeaveStatus.APPROVED, start__lte=today)
        .order_by("-end")
        .first()
    )
    since = last.end if last else employee.joined_on
    gap = max(0, (today.year - since.year) * 12 + today.month - since.month)
    late = sum(1 for d in recent if _late(d))
    values = {
        "overtime": (max(overtime), " / ".join(worktime.hours_text(v) for v in overtime)),
        "long_days": (best, str(best)),
        "leave_gap": (gap, str(gap)),
        "late_logouts": (late, str(late)),
    }
    out = []
    for code, (label, usual) in SIGNALS.items():
        raw, text = values[code]
        out.append(
            {
                "code": code,
                "label": label,
                "value": text,
                "usual_range": usual,
                "outside": raw > LIMITS[code],
            }
        )
    return out


def team_signals(user, today: date | None = None) -> list[dict]:
    return [
        {"employee": {"id": str(emp.id), "name": emp.name}, "signals": signals(emp, today)}
        for emp in services.team(user).select_related("location")
    ]


# ---------------------------------------------------------------- pending approvals
def pending_approvals(user) -> dict:
    from hr import attendance, leave
    from payroll.models import PayrollRun, RunStatus

    leaves = leave.approvals_for(user)
    regs = attendance.regularisations_for(user)
    runs = PayrollRun.objects.filter(manager__user=user, status__in=[RunStatus.DRAFT])
    me = Employee.objects.filter(user=user).first()
    reviews = Review.objects.filter(
        employee__manager__user=user,
        status__in=[ReviewStatus.NOT_STARTED, ReviewStatus.SELF_DONE, ReviewStatus.RETURNED],
    )
    month_done = [
        r
        for r in runs
        if (r.month.replace(day=28) + timedelta(days=4)).replace(day=1) <= today_ist(timezone.now())
    ]
    return {
        "leave": leaves.count() if hasattr(leaves, "count") else len(leaves),
        "regularisations": regs.count(),
        "payroll_to_submit": len(month_done) if me else 0,
        "reviews_to_write": reviews.count(),
        "links": {
            "leave": "/leave/approvals",
            "regularisations": "/attendance",
            "payroll_to_submit": "/payroll",
            "reviews_to_write": "/performance",
        },
    }


def _at(day: date, t: time) -> datetime:
    return datetime.combine(day, t, tzinfo=IST)
