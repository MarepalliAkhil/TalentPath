"""Payroll (Prompt 3, B): rates, paid days, loss of pay, holidays, overtime switch, rounding,
adjustments with reasons, finalise locks, admin-approved corrections, read-only payslips,
encryption and who may see what."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from rest_framework.test import APIClient

from core.models import AuditLog
from hr.models import AttendanceRecord, Holiday, LeaveRequest, LeaveStatus, LeaveType
from interviews.timeutil import IST
from notifications.models import Notification
from payroll import rules, services
from payroll.models import PayPolicy, PayProfile, PayrollLine, PayrollRun, RunStatus

MARCH = date(2026, 3, 1)  # 22 working days (Mon-Fri), Sunday the 1st
APRIL_15 = date(2026, 4, 15)
CONFIRM = {"confirm": True}


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def at(day, hh, mm):
    return datetime.combine(day, time(hh, mm), tzinfo=IST)


def working_days(month=MARCH):
    day, out = month, []
    while day.month == month.month:
        if day.isoweekday() <= 5:
            out.append(day)
        day += timedelta(days=1)
    return out


@pytest.fixture
def march(team):
    """`me` in March 2026: holiday on the 10th, paid leave on the 3rd, unpaid leave on the 4th, absent on
    the 5th, a half day of casual leave on the 6th (worked the other half), worked 09:30-18:30 otherwise."""
    me = team["me"]
    Holiday.objects.filter(location=me.location).delete()
    Holiday.objects.create(location=me.location, date=date(2026, 3, 10), name="Test holiday")
    casual = LeaveType.objects.get(location=me.location, code="casual")
    lop = LeaveType.objects.get(location=me.location, code="lop")
    for start, kind, days, half in (
        (date(2026, 3, 3), casual, 1, ""),
        (date(2026, 3, 4), lop, 1, ""),
        (date(2026, 3, 6), casual, Decimal("0.5"), "first"),
    ):
        LeaveRequest.objects.create(
            employee=me,
            leave_type=kind,
            start=start,
            end=start,
            days=days,
            half=half,
            status=LeaveStatus.APPROVED,
        )
    for day in working_days():
        if day.day in (3, 4, 5, 10):
            continue
        AttendanceRecord.objects.create(
            employee=me, date=day, check_in=at(day, 9, 30), check_out=at(day, 18, 30)
        )
    return me


def set_pay(team, amount="44000"):
    return services.set_pay(team["me"], team["boss"].user, amount)


# ---------------------------------------------------------------- rules and rounding
def test_rates_and_rounding_are_half_up_to_the_paisa():
    assert rules.to_paise("44000") == 4_400_000 and rules.to_paise("1,250.50") == 125_050
    with pytest.raises(ValueError):
        rules.to_paise("10.005")
    assert rules.daily_rate(4_400_000, 22) == 200_000  # INR 2,000.00
    assert rules.hourly_rate(4_400_000, 22, Decimal("8")) == 25_000  # INR 250.00
    assert (
        rules.round_paise(Decimal("1.5")) == 2 and rules.round_paise(Decimal("2.5")) == 3
    )  # half up, not even
    assert rules.round_paise(Decimal("2.49")) == 2
    assert rules.lop_deduction(33, Decimal("1"), 22) == 2  # 1.5 paise -> 2
    assert rules.lop_deduction(3_333_333, Decimal("0.5"), 22) == 75_758  # 75,757.57 -> 75,758
    assert rules.lop_deduction(4_400_000, Decimal("30"), 22) == 4_400_000  # never more than the month
    assert rules.net_pay(100, 500, 0, 0) == 0  # never below zero
    assert rules.rupees_text(4_512_345) == "INR 45,123.45" and rules.rupees_text(-5_000) == "-INR 50.00"
    assert rules.rupees_text(1_00_00_000_00) == "INR 1,00,00,000.00"


@pytest.mark.django_db
def test_paid_days_loss_of_pay_and_holidays(team, march):
    set_pay(team)
    f = services.compute(march, MARCH, today=APRIL_15)
    assert f["calendar_working_days"] == 21  # 22 weekdays, one of them a holiday
    assert Decimal(f["worked_days"]) == Decimal("17.5")
    assert Decimal(f["paid_leave_days"]) == Decimal("1.5")
    assert Decimal(f["holidays_days"]) == 1
    assert Decimal(f["paid_days"]) == 20
    assert Decimal(f["unpaid_leave_days"]) == 1 and Decimal(f["absent_days"]) == 1
    assert Decimal(f["lop_days"]) == 2
    assert f["minutes_worked"] == 18 * 540
    assert f["monthly"] == 4_400_000 and f["daily_rate"] == 200_000 and f["hourly_rate"] == 25_000
    assert f["lop"] == 400_000 and f["overtime"] == 0 and f["net"] == 4_000_000


@pytest.mark.django_db
def test_a_mid_month_joiner_loses_the_days_before_joining(team, make_employee):
    joiner = make_employee(manager=team["boss"], joined=date(2026, 3, 16), name="New Joiner")
    Holiday.objects.filter(location=joiner.location).delete()
    services.set_pay(joiner, team["boss"].user, "22000")
    f = services.compute(joiner, MARCH, today=APRIL_15)
    assert Decimal(f["before_joining_days"]) == 10  # 2-6 and 9-13 March
    assert Decimal(f["absent_days"]) == 12 and Decimal(f["lop_days"]) == 22
    assert f["net"] == 0


@pytest.mark.django_db
def test_upcoming_days_are_neither_paid_nor_loss_of_pay(team, march):
    peer = team["peers"][1]  # nothing recorded in March
    services.set_pay(peer, team["boss"].user, "44000")
    f = services.compute(peer, MARCH, today=date(2026, 3, 16))
    assert f["upcoming_days"] == "12"  # 16 to 31 March
    assert f["absent_days"] == "9" and f["lop_days"] == "9"  # 2 to 13 March without the holiday
    assert f["paid_days"] == "1"  # the holiday on the 10th


@pytest.mark.django_db
def test_the_manager_sees_the_rates_before_saving_and_only_their_reports(team, users):
    boss = as_user(users["manager"])
    preview = boss.post(f"/api/payroll/pay/{team['me'].id}/preview", {"monthly_in_hand": "44000"})
    assert preview.status_code == 200
    assert (preview.data["daily_rate"], preview.data["hourly_rate"]) == (200_000, 25_000)
    assert (
        preview.data["hourly_text"] == "INR 250.00" and preview.data["policy"]["working_days_per_month"] == 22
    )
    assert not PayProfile.objects.exists()  # preview saves nothing
    assert boss.put(f"/api/payroll/pay/{team['me'].id}", {"monthly_in_hand": "44000"}).status_code == 400
    saved = boss.put(f"/api/payroll/pay/{team['me'].id}", {"monthly_in_hand": "44000", **CONFIRM})
    assert saved.status_code == 200 and PayProfile.objects.get(employee=team["me"]).paise == 4_400_000
    assert AuditLog.objects.filter(action="payroll.pay_set").exists()
    # Not my report: the junior reports to the lead, not to the boss; employees cannot set their own pay.
    for client, emp in (
        (boss, team["junior"]),
        (as_user(users["employee"]), team["me"]),
        (as_user(users["hr"]), team["me"]),
    ):
        response = client.put(f"/api/payroll/pay/{emp.id}", {"monthly_in_hand": "1", **CONFIRM})
        assert response.status_code == 403 and response.data["detail"].code == "not_your_payroll"
    assert (
        as_user(users["admin"])
        .put(f"/api/payroll/pay/{team['junior'].id}", {"monthly_in_hand": "30000", **CONFIRM})
        .status_code
        == 200
    )
    assert (
        boss.put(f"/api/payroll/pay/{team['me'].id}", {"monthly_in_hand": "500", **CONFIRM}).status_code
        == 400
    )


@pytest.mark.django_db
def test_rates_follow_the_location_settings(team):
    PayPolicy.objects.update_or_create(
        location=team["me"].location, defaults={"working_days_per_month": 20, "hours_per_day": Decimal("7.5")}
    )
    preview = services.rate_preview(team["me"], 4_500_000)
    assert preview["daily_rate"] == 225_000 and preview["hourly_rate"] == 30_000


@pytest.mark.django_db
def test_overtime_is_off_by_default_and_paid_only_when_switched_on_and_approved(team, users, march):
    set_pay(team)
    boss = as_user(users["manager"])
    run = services.runs_for(users["manager"], MARCH, APRIL_15)[0]
    line = run.lines.get(employee=march)
    assert line.data["overtime_minutes"] == 0 and line.data["overtime"] == 0
    assert boss.patch(f"/api/payroll/lines/{line.id}", {"overtime_hours": "2"}).status_code == 400
    PayPolicy.objects.filter(location=march.location).update(overtime_enabled=True)
    services.runs_for(users["manager"], MARCH, APRIL_15)
    line.refresh_from_db()
    assert line.data["overtime_minutes"] == 18 * 60  # 1 hour beyond 8 on each of 18 days worked
    assert boss.patch(f"/api/payroll/lines/{line.id}", {"overtime_hours": "99"}).status_code == 400
    response = boss.patch(f"/api/payroll/lines/{line.id}", {"overtime_hours": "2"})
    assert response.status_code == 200
    assert response.data["overtime"] == 50_000 and response.data["net"] == 4_050_000


@pytest.mark.django_db
def test_adjustments_need_a_reason_and_are_audited(team, users, march):
    set_pay(team)
    boss = as_user(users["manager"])
    line = services.runs_for(users["manager"], MARCH, APRIL_15)[0].lines.get(employee=march)
    assert boss.patch(f"/api/payroll/lines/{line.id}", {"adjustment": "500"}).status_code == 400
    assert (
        boss.patch(f"/api/payroll/lines/{line.id}", {"adjustment": "500", "reason": "too short"}).status_code
        == 400
    )
    ok = boss.patch(
        f"/api/payroll/lines/{line.id}", {"adjustment": "-500", "reason": "Laptop damage recovery"}
    )
    assert ok.status_code == 200 and ok.data["adjustment"] == -50_000 and ok.data["net"] == 3_950_000
    assert AuditLog.objects.filter(action="payroll.line_adjusted").count() == 1
    assert "Laptop" not in str(AuditLog.objects.get(action="payroll.line_adjusted").meta)


@pytest.mark.django_db
def test_finalise_needs_an_ended_month_every_pay_and_ok_then_locks(
    team, users, march, django_capture_on_commit_callbacks
):
    """Prompt 11 (D-141): the manager submits, HR approves, admin finalises and locks."""
    boss = as_user(users["manager"])
    today = date.today()
    current = services.runs_for(users["manager"], today.replace(day=1), today)[0]
    assert boss.post(f"/api/payroll/runs/{current.id}/submit", CONFIRM).status_code == 400  # month not over
    run = services.runs_for(users["manager"], MARCH, APRIL_15)[0]
    blocked = boss.post(f"/api/payroll/runs/{run.id}/submit", CONFIRM)
    assert blocked.status_code == 400 and "monthly pay" in str(blocked.data)
    for emp in [march, *team["peers"]]:
        services.set_pay(emp, users["manager"], "44000")
    assert boss.post(f"/api/payroll/runs/{run.id}/submit", {}).status_code == 400  # needs OK
    assert boss.post(f"/api/payroll/runs/{run.id}/finalise", CONFIRM).status_code == 403  # admin only
    submitted = boss.post(f"/api/payroll/runs/{run.id}/submit", CONFIRM)
    assert submitted.status_code == 200 and submitted.data["status"] == "submitted"
    admin = as_user(users["admin"])
    assert admin.post(f"/api/payroll/runs/{run.id}/finalise", CONFIRM).status_code == 400  # HR first
    hr = as_user(users["hr"])
    approved = hr.post(f"/api/payroll/runs/{run.id}/hr-decision", {"decision": "approve", "confirm": True})
    assert approved.status_code == 200 and approved.data["status"] == "approved", approved.data
    assert not Notification.objects.filter(user=march.user, kind="payslip_ready").exists()
    with django_capture_on_commit_callbacks(execute=True):
        done = admin.post(f"/api/payroll/runs/{run.id}/finalise", CONFIRM)
    assert done.status_code == 200 and done.data["status"] == "finalised"
    assert Notification.objects.filter(user=march.user, kind="payslip_ready").exists()
    line = PayrollLine.objects.get(run=run, employee=march)
    before = line.data
    # Locked: no edits, and later attendance does not change it.
    assert (
        boss.patch(
            f"/api/payroll/lines/{line.id}", {"adjustment": "1", "reason": "One more thing"}
        ).status_code
        == 400
    )
    AttendanceRecord.objects.create(
        employee=march, date=date(2026, 3, 5), check_in=at(date(2026, 3, 5), 9, 30)
    )
    services.runs_for(users["manager"], MARCH, APRIL_15)
    line.refresh_from_db()
    assert line.data == before
    assert boss.post(f"/api/payroll/runs/{run.id}/submit", CONFIRM).status_code == 400
    assert admin.post(f"/api/payroll/runs/{run.id}/finalise", CONFIRM).status_code == 400


@pytest.mark.django_db
def test_corrections_after_finalising_need_admin_approval(team, users, march):
    for emp in [march, *team["peers"]]:
        services.set_pay(emp, users["manager"], "44000")
    run = services.runs_for(users["manager"], MARCH, APRIL_15)[0]
    line = run.lines.get(employee=march)
    boss = as_user(users["manager"])
    assert (
        boss.post(
            f"/api/payroll/lines/{line.id}/corrections", {"amount": "100", "reason": "Missed shift allowance"}
        ).status_code
        == 400
    )
    services.complete_run(run, users["manager"], users["hr"], users["admin"], today=APRIL_15)
    assert (
        boss.post(
            f"/api/payroll/lines/{line.id}/corrections", {"amount": "100", "reason": "short"}
        ).status_code
        == 400
    )
    created = boss.post(
        f"/api/payroll/lines/{line.id}/corrections", {"amount": "1000", "reason": "Missed shift allowance"}
    )
    assert created.status_code == 201 and created.data["status"] == "pending"
    employee = as_user(users["employee"])
    assert (
        employee.post(
            f"/api/payroll/lines/{line.id}/corrections", {"amount": "1000", "reason": "I want more money"}
        ).status_code
        == 403
    )
    decide = f"/api/payroll/corrections/{created.data['id']}/decide"
    assert boss.post(decide, {"decision": "approve", **CONFIRM}).status_code == 403  # only admin
    admin = as_user(users["admin"])
    assert admin.post(decide, {"decision": "approve"}).status_code == 400  # needs OK
    assert admin.post(decide, {"decision": "approve", **CONFIRM}).status_code == 200
    slip = employee.get(f"/api/payroll/payslips/{line.id}").data
    assert slip["net"] == 4_000_000 and slip["corrections_total"] == 100_000
    assert slip["net_after_corrections"] == 4_100_000
    assert (
        admin.post(decide, {"decision": "reject", "note": "Already decided once", **CONFIRM}).status_code
        == 400
    )


@pytest.mark.django_db
def test_employees_read_their_own_finalised_payslips_and_can_never_edit(team, users, march):
    for emp in [march, *team["peers"]]:
        services.set_pay(emp, users["manager"], "44000")
    run = services.runs_for(users["manager"], MARCH, APRIL_15)[0]
    line = run.lines.get(employee=march)
    employee = as_user(users["employee"])
    assert employee.get("/api/payroll/payslips").data["results"] == []  # drafts are not payslips
    assert employee.get(f"/api/payroll/payslips/{line.id}").status_code == 403
    services.complete_run(run, users["manager"], users["hr"], users["admin"], today=APRIL_15)
    slips = employee.get("/api/payroll/payslips").data["results"]
    assert [s["id"] for s in slips] == [str(line.id)] and slips[0]["month_label"] == "March 2026"
    detail = employee.get(f"/api/payroll/payslips/{line.id}").data
    assert detail["paid_days"] == "20" and len(detail["days"]) == 31  # the attendance behind it
    # Read only: every write is refused to the employee.
    assert employee.patch(f"/api/payroll/lines/{line.id}", {"adjustment": "1"}).status_code == 403
    assert employee.post(f"/api/payroll/runs/{run.id}/finalise", CONFIRM).status_code == 403
    assert (
        employee.put(f"/api/payroll/pay/{march.id}", {"monthly_in_hand": "99999", **CONFIRM}).status_code
        == 403
    )
    # A colleague, HR (not the manager) and a candidate cannot read it.
    peer = PayrollLine.objects.get(run=run, employee=team["peers"][1])
    assert as_user(team["peers"][1].user).get(f"/api/payroll/payslips/{line.id}").status_code == 403
    assert as_user(users["hr"]).get(f"/api/payroll/payslips/{line.id}").status_code == 403
    assert as_user(users["candidate"]).get(f"/api/payroll/payslips/{line.id}").status_code == 403
    assert as_user(users["manager"]).get(f"/api/payroll/payslips/{peer.id}").status_code == 200
    assert as_user(users["admin"]).get(f"/api/payroll/payslips/{peer.id}").status_code == 200


@pytest.mark.django_db
def test_payroll_is_visible_only_to_the_manager_and_admin(team, users, march):
    set_pay(team)
    boss_runs = as_user(users["manager"]).get("/api/payroll", {"month": "2026-03"}).data["runs"]
    assert {line["employee"]["name"] for line in boss_runs[0]["lines"]} == {
        march.name,
        *(p.name for p in team["peers"]),
    }
    assert (
        as_user(users["hr"]).get("/api/payroll", {"month": "2026-03"}).data["runs"][0]["manager"]
        == team["hr"].name
    )
    hr_view = as_user(users["hr"]).get("/api/payroll", {"month": "2026-03"}).data
    assert march.name not in str(hr_view)  # HR sees only the people who report to HR
    assert as_user(users["employee"]).get("/api/payroll", {"month": "2026-03"}).data["runs"] == []
    admin = as_user(users["admin"]).get("/api/payroll", {"month": "2026-03"}).data
    assert admin["scope"] == "all" and len(admin["runs"]) >= 3  # boss, lead, hr (+ people without a manager)
    assert as_user(users["candidate"]).get("/api/payroll").status_code == 403


@pytest.mark.django_db
def test_pay_and_payroll_figures_are_encrypted_at_rest(team, users, march):
    set_pay(team)
    services.runs_for(users["manager"], MARCH, APRIL_15)
    with connection.cursor() as cursor:
        cursor.execute("SELECT monthly_in_hand FROM payroll_payprofile")
        (raw_pay,) = cursor.fetchone()
        cursor.execute("SELECT figures, adjustment FROM payroll_payrollline")
        raw_lines = cursor.fetchall()
    assert "4400000" not in raw_pay
    assert all('"net"' not in figures and "paid_days" not in figures for figures, _adj in raw_lines)
    assert PayProfile.objects.get(employee=march).paise == 4_400_000


@pytest.mark.django_db
def test_payslip_pdf_is_a_demo_document(team, users, march):
    for emp in [march, *team["peers"]]:
        services.set_pay(emp, users["manager"], "44000")
    run = services.runs_for(users["manager"], MARCH, APRIL_15)[0]
    services.complete_run(run, users["manager"], users["hr"], users["admin"], today=APRIL_15)
    line = run.lines.get(employee=march)
    response = as_user(users["employee"]).get(f"/api/payroll/payslips/{line.id}/pdf")
    assert response.status_code == 200 and response["Content-Type"] == "application/pdf"
    assert response["Cache-Control"] == "no-store"
    assert response.content.startswith(b"%PDF") and b"DEMO DOCUMENT" in response.content
    assert b"INR 40,000.00" in response.content and march.name.encode() in response.content
    assert AuditLog.objects.filter(action="payroll.payslip_downloaded").exists()


@pytest.mark.django_db
def test_history_charts_and_settings(team, users, march):
    set_pay(team)
    months = as_user(users["manager"]).get("/api/payroll/history", {"months": 3}).data["months"]
    assert len(months) == 3 and {"cost", "paid_days", "lop_days", "hours", "label"} <= set(months[0])
    settings_url = f"/api/payroll/policies/{march.location.id}"
    assert as_user(users["manager"]).put(settings_url, {"working_days_per_month": 21}).status_code == 403
    response = as_user(users["hr"]).put(
        settings_url, {"working_days_per_month": 21, "overtime_enabled": True}
    )
    assert response.status_code == 200 and response.data["working_days_per_month"] == 21
    assert response.data["overtime_enabled"] is True
    assert as_user(users["hr"]).put(settings_url, {"working_days_per_month": 40}).status_code == 400


@pytest.mark.django_db
def test_runs_are_unique_per_manager_and_month(team, users, march):
    services.runs_for(users["manager"], MARCH, APRIL_15)
    services.runs_for(users["manager"], MARCH, APRIL_15)
    assert PayrollRun.objects.filter(month=MARCH, manager=team["boss"]).count() == 1
    assert PayrollRun.objects.get(month=MARCH, manager=team["boss"]).status == RunStatus.DRAFT
