"""Login and work time (Prompt 3, A): sessions from sign-in and sign-out, daily hours, late, early,
absent and on leave, who sees whom, filters and CSV."""

from datetime import date, datetime, time, timedelta

import pytest
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from hr import worktime
from hr.models import AttendanceRecord, Holiday, LeaveRequest, LeaveStatus, LeaveType, LoginSession
from interviews.timeutil import IST

from .conftest import PASSWORD

MONDAY = date(2026, 3, 2)


def at(day, hh, mm):
    return datetime.combine(day, time(hh, mm), tzinfo=IST)


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def attend(emp, day, start=(9, 30), end=(18, 30), late=False, early=False):
    return AttendanceRecord.objects.create(
        employee=emp,
        date=day,
        check_in=at(day, *start) if start else None,
        check_out=at(day, *end) if end else None,
        late=late,
        early=early,
    )


@pytest.mark.django_db
def test_sign_in_and_sign_out_are_recorded_for_employees_only(team, users):
    client = APIClient()
    assert (
        client.post("/api/auth/login", {"email": users["employee"].email, "password": PASSWORD}).status_code
        == 200
    )
    session = LoginSession.objects.get(user=users["employee"])
    assert session.ended_at is None and session.started_at == session.last_seen_at
    refresh = RefreshToken(client.cookies[settings.REFRESH_COOKIE].value)
    assert refresh[worktime.SID_CLAIM] == str(session.id)
    assert client.post("/api/auth/refresh").status_code == 200
    session.refresh_from_db()
    assert session.last_seen_at >= session.started_at
    client.post("/api/auth/logout")
    session.refresh_from_db()
    assert session.ended_at is not None and session.ended_reason == "logout"
    # Candidates have no employee record: nothing is recorded.
    APIClient().post("/api/auth/login", {"email": users["candidate"].email, "password": PASSWORD})
    assert not LoginSession.objects.filter(user=users["candidate"]).exists()
    # Nothing about place, IP address or device is stored.
    fields = {f.name for f in LoginSession._meta.get_fields()}
    assert not fields & {"ip", "ip_address", "user_agent", "location", "latitude", "device"}


@pytest.mark.django_db
def test_daily_hours_late_early_absent_leave_and_holiday(team):
    me = team["me"]
    Holiday.objects.filter(location=me.location).delete()
    Holiday.objects.create(location=me.location, date=MONDAY + timedelta(days=4), name="Test holiday")
    attend(me, MONDAY, (9, 50), (18, 30), late=True)  # 8:40, late
    attend(me, MONDAY + timedelta(days=1), (9, 30), (17, 0), early=True)  # 7:30, early
    casual = LeaveType.objects.get(location=me.location, code="casual")
    LeaveRequest.objects.create(
        employee=me,
        leave_type=casual,
        start=MONDAY + timedelta(days=2),
        end=MONDAY + timedelta(days=2),
        days=1,
        status=LeaveStatus.APPROVED,
    )
    # Thursday: no check-in, but signed in 10:00-13:15 -> hours from logins.
    thursday = MONDAY + timedelta(days=3)
    LoginSession.objects.create(
        user=me.user, started_at=at(thursday, 10, 0), last_seen_at=at(thursday, 13, 15)
    )
    days = {
        d.date: d
        for d in worktime.employee_days(me, MONDAY, MONDAY + timedelta(days=15), today=date(2026, 3, 13))
    }
    monday = days[MONDAY]
    assert (monday.status, monday.minutes, monday.late, monday.hours_from) == (
        "present",
        520,
        True,
        "attendance",
    )
    assert worktime.hours_text(monday.minutes) == "8:40"
    assert days[MONDAY + timedelta(days=1)].early and days[MONDAY + timedelta(days=1)].minutes == 450
    assert days[MONDAY + timedelta(days=2)].status == "leave"
    assert (days[thursday].status, days[thursday].minutes, days[thursday].hours_from) == (
        "present",
        195,
        "logins",
    )
    assert days[MONDAY + timedelta(days=4)].status == "holiday"
    assert days[MONDAY + timedelta(days=5)].status == "weekly_off"
    assert days[MONDAY + timedelta(days=7)].status == "absent"  # next Monday, nothing recorded
    assert days[date(2026, 3, 13)].status == "today"
    assert days[MONDAY + timedelta(days=15)].status == "upcoming"


@pytest.mark.django_db
def test_half_day_leave_with_the_other_half_worked_is_present(team):
    me = team["me"]
    casual = LeaveType.objects.get(location=me.location, code="casual")
    LeaveRequest.objects.create(
        employee=me,
        leave_type=casual,
        start=MONDAY,
        end=MONDAY,
        days=0.5,
        half="first",
        status=LeaveStatus.APPROVED,
    )
    attend(me, MONDAY, (14, 0), (18, 30))
    day = worktime.employee_days(me, MONDAY, MONDAY, today=date(2026, 4, 1))[0]
    assert day.status == "present" and day.as_dict()["half_day_leave"] is True and day.minutes == 270
    other = team["peers"][1]
    LeaveRequest.objects.create(
        employee=other,
        leave_type=casual,
        start=MONDAY,
        end=MONDAY,
        days=0.5,
        half="second",
        status=LeaveStatus.APPROVED,
    )
    row = worktime.employee_days(other, MONDAY, MONDAY, today=date(2026, 4, 1))[0].as_dict(with_person=False)
    assert row["status"] == "leave" and row["status_label"] == "On leave (half day)"


@pytest.mark.django_db
def test_managers_see_only_their_team_employees_their_own_admin_everyone(team, users):
    for emp in [team["me"], *team["peers"], team["junior"], team["boss"], team["recruiter"]]:
        attend(emp, MONDAY)
    query = {"from": MONDAY.isoformat(), "to": MONDAY.isoformat()}
    names = lambda user: {r["name"] for r in as_user(user).get("/api/worktime", query).data["rows"]}  # noqa: E731
    boss_view = names(users["manager"])
    assert boss_view == {team["boss"].name, team["me"].name, *(p.name for p in team["peers"])}
    assert team["junior"].name not in boss_view  # a report's report is not mine
    assert names(users["employee"]) == {team["me"].name}
    assert names(team["lead"].user) == {team["lead"].name, team["junior"].name}  # the reporting line decides
    assert team["boss"].name in names(users["admin"]) and team["junior"].name in names(users["admin"])
    # HR is not special here: their own days and their direct reports' (the recruiter reports to HR).
    assert names(users["hr"]) == {team["hr"].name, team["recruiter"].name}
    # Asking for someone outside my scope gives nothing rather than their data.
    data = as_user(users["employee"]).get("/api/worktime", {**query, "employee": str(team["boss"].id)}).data
    assert data["rows"] == []
    assert as_user(users["candidate"]).get("/api/worktime").status_code == 403
    assert APIClient().get("/api/worktime").status_code == 401


@pytest.mark.django_db
def test_filters_and_csv_export(team, users):
    attend(team["me"], MONDAY, (9, 55), (18, 30), late=True)
    attend(team["peers"][1], MONDAY)
    client = as_user(users["manager"])
    query = {"from": MONDAY.isoformat(), "to": MONDAY.isoformat()}
    late = client.get("/api/worktime", {**query, "status": "late"}).data
    assert [r["name"] for r in late["rows"]] == [team["me"].name] and late["totals"]["late"] == 1
    one = client.get("/api/worktime", {**query, "employee": str(team["peers"][1].id)}).data["rows"]
    assert [r["name"] for r in one] == [team["peers"][1].name]
    response = client.get("/api/worktime.csv", query)
    assert response.status_code == 200 and response["Content-Type"].startswith("text/csv")
    body = response.content.decode()
    assert body.splitlines()[0].startswith("Date,Employee,Employee ID,Department,Status,First login (IST)")
    assert team["me"].name in body and team["junior"].name not in body
    assert response["Cache-Control"] == "no-store"
    too_long = client.get("/api/worktime", {"from": "2026-01-01", "to": "2026-03-31"})
    assert too_long.status_code == 400
