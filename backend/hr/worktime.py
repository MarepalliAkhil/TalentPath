"""Login and work time (Prompt 3, D-95 and D-96).

Sign-in and sign-out times come from `LoginSession` rows written by the auth views; check-in and
check-out come from the existing attendance records. Nothing about location, IP address or device is
stored. One row per person per IST calendar day:

* **first login** is the earliest session that started that day; **last logout** is the latest end of
  those sessions (the sign-out, or the last token refresh when the person never signed out);
* **hours** are check-out minus check-in when both exist; otherwise the span from first login to last
  logout; otherwise zero;
* the **status** of a day is holiday, weekly off, on leave (approved leave; half days are marked), present
  (a check-in or a sign-in), absent (a past working day with none of these) or today (nothing yet).

Who sees what: everyone sees their own days; a person sees the days of their direct reports (the reporting
line, as for leave approvals); admin sees everyone. HR sees only their own and their reports here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from interviews.timeutil import IST, ist, today_ist

from .calendar_rules import DayBook, date_range
from .models import AttendanceRecord, Employee, LeaveRequest, LeaveStatus, LoginSession, SessionEnd

SID_CLAIM = "sid"
MAX_RANGE_DAYS = 62
STATUSES = ("present", "absent", "leave", "holiday", "weekly_off", "today", "upcoming")
STATUS_LABELS = {
    "present": "Present",
    "absent": "Absent",
    "leave": "On leave",
    "holiday": "Holiday",
    "weekly_off": "Weekly off",
    "today": "Today",
    "upcoming": "Upcoming",
}


# ---------------------------------------------------------------- sessions (called by the auth views)
def employee_of(user) -> Employee | None:
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return Employee.objects.filter(user=user).first()


def start_session(user, refresh, now=None) -> LoginSession | None:
    """Record a sign-in for anyone with an employee record and tag the refresh token with its id."""
    if employee_of(user) is None:
        return None
    now = now or timezone.now()
    session = LoginSession.objects.create(user=user, started_at=now, last_seen_at=now)
    refresh[SID_CLAIM] = str(session.id)
    return session


def _session_from(token) -> LoginSession | None:
    try:
        sid = token.get(SID_CLAIM) if token is not None else None
    except AttributeError:
        return None
    if not sid:
        return None
    return LoginSession.objects.filter(id=sid).first()


def touch_session(token, now=None) -> None:
    """A token refresh shows the person is still signed in (every 15 minutes while the app is open)."""
    session = _session_from(token)
    if session is not None and session.ended_at is None:
        session.last_seen_at = now or timezone.now()
        session.save(update_fields=["last_seen_at"])


def end_session(token, now=None, reason: str = SessionEnd.LOGOUT) -> None:
    session = _session_from(token)
    if session is not None and session.ended_at is None:
        session.ended_at = now or timezone.now()
        session.ended_reason = reason
        session.save(update_fields=["ended_at", "ended_reason"])


def end_all_sessions(user, now=None) -> int:
    """When an administrator ends someone's sessions (deactivation, role change)."""
    return LoginSession.objects.filter(user=user, ended_at__isnull=True).update(
        ended_at=now or timezone.now(), ended_reason=SessionEnd.REVOKED
    )


# ---------------------------------------------------------------- scope
def people_in_scope(user, viewer: Employee | None):
    """Admin: everyone. Others: themselves and their direct reports."""
    from accounts.models import Role

    qs = Employee.objects.select_related("user", "department", "location", "manager__user").filter(
        user__is_active=True
    )
    if user.role == Role.ADMIN:
        return qs
    if viewer is None:
        return qs.none()
    return qs.filter(Q(id=viewer.id) | Q(manager=viewer))


def scope_label(user, viewer) -> str:
    from accounts.models import Role

    if user.role == Role.ADMIN:
        return "all"
    if viewer is not None and Employee.objects.filter(manager=viewer).exists():
        return "team"
    return "own"


# ---------------------------------------------------------------- daily rows
@dataclass
class Day:
    employee: Employee
    date: date
    kind: str  # working, holiday, weekly_off
    status: str
    holiday: str
    first_login: datetime | None
    last_logout: datetime | None
    check_in: datetime | None
    check_out: datetime | None
    minutes: int
    hours_from: str  # "attendance", "logins" or ""
    late: bool
    early: bool
    leave: Decimal  # 0, 0.5 or 1
    leave_unpaid: bool
    leave_type: str
    worked: bool
    before_joining: bool
    missing_checkout: bool

    def as_dict(self, *, with_person: bool = True) -> dict:
        row = {
            "date": self.date.isoformat(),
            "status": self.status,
            "status_label": STATUS_LABELS[self.status]
            + (" (half day)" if self.status == "leave" and self.leave == Decimal("0.5") else ""),
            "holiday": self.holiday,
            "first_login": _hm(self.first_login),
            "last_logout": _hm(self.last_logout),
            "check_in": _hm(self.check_in),
            "check_out": _hm(self.check_out),
            "hours": hours_text(self.minutes),
            "minutes": self.minutes,
            "hours_from": self.hours_from,
            "late": self.late,
            "early": self.early,
            "on_leave": self.leave > 0,
            "half_day_leave": self.leave == Decimal("0.5"),
            "missing_checkout": self.missing_checkout,
        }
        if with_person:
            row.update(
                {
                    "employee": str(self.employee.id),
                    "name": self.employee.name,
                    "code": self.employee.code,
                    "department": self.employee.department.name,
                }
            )
        return row


def _hm(value: datetime | None) -> str | None:
    return ist(value).strftime("%H:%M") if value else None


def hours_text(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


def _leave_by_day(employee, start: date, end: date) -> dict[date, tuple[Decimal, bool, str]]:
    """Approved leave per calendar day: (days, unpaid, type name)."""
    out: dict[date, tuple[Decimal, bool, str]] = {}
    for req in LeaveRequest.objects.filter(
        employee=employee, status=LeaveStatus.APPROVED, start__lte=end, end__gte=start
    ).select_related("leave_type"):
        amount = Decimal("0.5") if req.half and req.start == req.end else Decimal("1")
        for day in date_range(max(req.start, start), min(req.end, end)):
            out[day] = (amount, bool(req.leave_type.unpaid), req.leave_type.name)
    return out


def _sessions_by_day(employee, start: date, end: date) -> dict[date, list[LoginSession]]:
    lower = datetime.combine(start, datetime.min.time(), tzinfo=IST)
    upper = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=IST)
    out: dict[date, list[LoginSession]] = {}
    for s in LoginSession.objects.filter(user=employee.user, started_at__gte=lower, started_at__lt=upper):
        out.setdefault(ist(s.started_at).date(), []).append(s)
    return out


def employee_days(employee: Employee, start: date, end: date, *, today: date | None = None) -> list[Day]:
    """Every calendar day from `start` to `end` (inclusive) for one person."""
    today = today or today_ist(timezone.now())
    book = DayBook(employee.location, start, end)
    records = {
        r.date: r for r in AttendanceRecord.objects.filter(employee=employee, date__gte=start, date__lte=end)
    }
    leave = _leave_by_day(employee, start, end)
    sessions = _sessions_by_day(employee, start, end)
    return _build_days(employee, start, end, today, book, records, leave, sessions)


def team_days(employees, start: date, end: date, *, today: date | None = None) -> dict:
    """`employee_days` for many people at once: the same days, with one query per kind of record
    instead of one per person (payroll drafts read a whole team for a month)."""
    today = today or today_ist(timezone.now())
    people = list(employees)
    if not people:
        return {}
    ids = [e.id for e in people]
    books: dict = {}
    records: dict = {}
    for r in AttendanceRecord.objects.filter(employee_id__in=ids, date__gte=start, date__lte=end):
        records.setdefault(r.employee_id, {})[r.date] = r
    leave: dict = {}
    for req in LeaveRequest.objects.filter(
        employee_id__in=ids, status=LeaveStatus.APPROVED, start__lte=end, end__gte=start
    ).select_related("leave_type"):
        amount = Decimal("0.5") if req.half and req.start == req.end else Decimal("1")
        per = leave.setdefault(req.employee_id, {})
        for day in date_range(max(req.start, start), min(req.end, end)):
            per[day] = (amount, bool(req.leave_type.unpaid), req.leave_type.name)
    lower = datetime.combine(start, datetime.min.time(), tzinfo=IST)
    upper = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=IST)
    by_user = {e.user_id: e.id for e in people}
    sessions: dict = {}
    for s in LoginSession.objects.filter(
        user_id__in=list(by_user), started_at__gte=lower, started_at__lt=upper
    ):
        sessions.setdefault(by_user[s.user_id], {}).setdefault(ist(s.started_at).date(), []).append(s)
    out = {}
    for emp in people:
        if emp.location_id not in books:
            books[emp.location_id] = DayBook(emp.location, start, end)
        out[emp.id] = _build_days(
            emp,
            start,
            end,
            today,
            books[emp.location_id],
            records.get(emp.id, {}),
            leave.get(emp.id, {}),
            sessions.get(emp.id, {}),
        )
    return out


def _build_days(employee, start, end, today, book, records, leave, sessions) -> list[Day]:
    days = []
    for day in date_range(start, end):
        kind = book.kind(day)
        rec = records.get(day)
        day_sessions = sessions.get(day, [])
        first = min((s.started_at for s in day_sessions), default=None)
        last = max((s.end for s in day_sessions), default=None)
        check_in = rec.check_in if rec else None
        check_out = rec.check_out if rec else None
        if check_in and check_out and check_out > check_in:
            minutes, source = int((check_out - check_in).total_seconds() // 60), "attendance"
        elif not check_in and first and last and last > first:
            minutes, source = int((last - first).total_seconds() // 60), "logins"
        else:
            minutes, source = 0, ""
        amount, unpaid, leave_type = leave.get(day, (Decimal("0"), False, ""))
        if kind != "working":
            amount = Decimal("0")  # leave never counts on a holiday or weekly off
        worked = bool(check_in or day_sessions)
        before_joining = day < employee.joined_on
        if kind == "holiday":
            status = "holiday"
        elif kind == "weekly_off":
            status = "weekly_off"
        elif amount == 1 or (amount and not worked):
            status = "leave"  # a full day, or a half day with nothing for the other half
        elif worked:
            status = "present"  # includes a half-day leave with the other half worked
        elif day > today:
            status = "upcoming"
        elif day == today:
            status = "today"
        else:
            status = "absent"
        missing = bool(check_in and not check_out and day < today)
        days.append(
            Day(
                employee=employee,
                date=day,
                kind=kind,
                status=status,
                holiday=book.holiday(day) or "",
                first_login=first,
                last_logout=last,
                check_in=check_in,
                check_out=check_out,
                minutes=minutes,
                hours_from=source,
                late=bool(rec and rec.late),
                early=bool(rec and rec.early),
                leave=amount,
                leave_unpaid=unpaid,
                leave_type=leave_type,
                worked=worked,
                before_joining=before_joining,
                missing_checkout=missing,
            )
        )
    return days


def parse_range(params, today: date) -> tuple[date, date]:
    """`from` and `to` as ISO dates; default the last 7 days; at most 62 days."""

    def parse(value, field):
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            raise ValidationError({field: "Use a date like 2026-11-02."}) from None

    end = parse(params.get("to"), "to") if params.get("to") else today
    start = parse(params.get("from"), "from") if params.get("from") else end - timedelta(days=6)
    if start > end:
        raise ValidationError({"from": "The start date is after the end date."})
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValidationError({"from": f"Choose at most {MAX_RANGE_DAYS} days."})
    return start, end


def rows(people, start: date, end: date, *, status: str = "", today: date | None = None) -> list[dict]:
    """One row per person per day, newest day first, people by name; days before joining are left out."""
    out = []
    for emp in people:
        first_day = max(start, emp.joined_on)
        if first_day > end:
            continue
        for day in employee_days(emp, first_day, end, today=today):
            if status == "late" and not day.late:
                continue
            if status == "early" and not day.early:
                continue
            if status in STATUSES and day.status != status:
                continue
            out.append(day.as_dict())
    out.sort(key=lambda r: (r["date"], r["name"]), reverse=False)
    out.sort(key=lambda r: r["date"], reverse=True)
    return out


def totals(row_list: list[dict]) -> dict:
    return {
        "rows": len(row_list),
        "present": sum(1 for r in row_list if r["status"] == "present"),
        "absent": sum(1 for r in row_list if r["status"] == "absent"),
        "on_leave": sum(1 for r in row_list if r["on_leave"]),
        "late": sum(1 for r in row_list if r["late"]),
        "early": sum(1 for r in row_list if r["early"]),
        "hours": hours_text(sum(r["minutes"] for r in row_list)),
    }


CSV_COLUMNS = [
    ("date", "Date"),
    ("name", "Employee"),
    ("code", "Employee ID"),
    ("department", "Department"),
    ("status_label", "Status"),
    ("first_login", "First login (IST)"),
    ("last_logout", "Last logout (IST)"),
    ("check_in", "Check-in (IST)"),
    ("check_out", "Check-out (IST)"),
    ("hours", "Hours"),
    ("late", "Late"),
    ("early", "Early"),
    ("on_leave", "On leave"),
]
