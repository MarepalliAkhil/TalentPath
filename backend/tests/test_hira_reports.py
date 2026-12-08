"""HIRA's role briefings (Prompt 3, C): correct counts per role, counts and categories only (no names),
and HIRA is "she"."""

from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from hira.reports import report_text, role_report
from hr.models import AttendanceRecord, LeaveRequest, LeaveStatus, LeaveType, LoginSession, OnboardingDocument
from interviews.timeutil import IST, today_ist
from payroll import services as payroll


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def counts(report):
    return {i["key"]: i["count"] for i in report["items"]}


def no_names(text, *names):
    return not any(part in text for name in names for part in name.split() if len(part) > 2)


@pytest.mark.django_db
def test_manager_briefing_counts_the_team_today(team, users):
    today = today_ist(timezone.now())
    late_in = datetime.combine(today, time(10, 5), tzinfo=IST)
    AttendanceRecord.objects.create(employee=team["me"], date=today, check_in=late_in, late=True)
    LoginSession.objects.create(user=team["peers"][1].user, started_at=late_in, last_seen_at=late_in)
    casual = LeaveType.objects.get(location=team["me"].location, code="casual")
    LeaveRequest.objects.create(
        employee=team["peers"][2],
        leave_type=casual,
        start=today,
        end=today,
        days=1,
        status=LeaveStatus.APPROVED,
    )
    LeaveRequest.objects.create(
        employee=team["me"],
        leave_type=casual,
        start=today + timedelta(days=30),
        end=today + timedelta(days=30),
        days=1,
        status=LeaveStatus.PENDING,
        approver=users["manager"],
    )
    payroll.set_pay(team["me"], users["manager"], "44000")
    report = as_user(users["manager"]).get("/api/hira/briefing").data["report"]
    c = counts(report)
    assert c["present"] == 2 and c["late"] == 1 and c["on_leave"] == 1 and c["leave_approvals"] == 1
    assert c["payroll_due"] == 1  # last month is not submitted
    assert c["pay_missing"] == 3  # three peers still need a monthly pay
    text = report["text"]
    assert text.startswith("HIRA here. She checked your team work.")
    assert "Late today: 1." in text and "Payroll to submit to HR: 1." in text
    assert no_names(text, team["me"].name, *(p.name for p in team["peers"]))


@pytest.mark.django_db
def test_recruiter_briefing_counts_their_jobs_only(users, application, make_user):
    report = as_user(users["recruiter"]).get("/api/hira/briefing").data
    c = counts(report["report"])
    assert set(c) == {
        "new_applications",
        "shortlisted",
        "assignments_submitted",
        "assignments_to_review",
        "interviews",
    }
    assert c["new_applications"] == 1  # the application fixture, on this recruiter's job
    other = role_report(make_user("recruiter"), timezone.now() - timedelta(days=7))
    assert counts(other)["new_applications"] == 0
    assert no_names(report["message"], application.candidate.full_name, application.job.title)
    assert report["spoken"] == report["message"]


@pytest.mark.django_db
def test_hr_briefing_counts_documents_and_offers(users, application):
    OnboardingDocument.objects.create(application=application, kind="pan", status="submitted")
    OnboardingDocument.objects.create(application=application, kind="degree", status="approved")
    report = as_user(users["hr"]).get("/api/hira/briefing").data
    c = counts(report["report"])
    assert c["documents"] == 1
    assert {"hr_rounds", "offers_to_approve", "offers_out", "onboarding_completed"} <= set(c)
    assert "Joining documents waiting for review: 1." in report["message"]
    assert no_names(report["message"], application.candidate.full_name)


def test_hira_is_she_and_an_empty_report_says_so():
    empty = report_text("manager", [{"key": "late", "label": "Late today", "count": 0, "link": ""}])
    assert empty == "HIRA here. She checked your team work and nothing is waiting for you right now."
    full = report_text("hr", [{"key": "documents", "label": "Documents", "count": 2, "link": ""}])
    assert " she " in f" {full.lower()} " and " it " not in f" {full.lower()} "


@pytest.mark.django_db
def test_candidates_and_employees_get_no_briefing(users):
    assert as_user(users["candidate"]).get("/api/hira/briefing").status_code == 403
    assert as_user(users["employee"]).get("/api/hira/briefing").status_code == 403
    assert role_report(users["admin"], timezone.now()) is None
