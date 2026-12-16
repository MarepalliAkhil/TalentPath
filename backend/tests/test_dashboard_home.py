"""D-164: GET /api/dashboard/home, the role dashboards. Read only, and scoped like the full pages:
recruiters see their own jobs, managers their own team, employees their own records, blind screening
holds, and nobody sees another role's dashboard data."""

from datetime import date, time, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from applications.services import apply_to_job

URL = "/api/dashboard/home"


def _get(user):
    client = APIClient()
    client.force_authenticate(user)
    response = client.get(URL)
    assert response.status_code == 200, response.content
    return response.json()


def _kinds(data):
    return {n["kind"] for n in data["needs"]}


def _kpi(data, key):
    return next(k for k in data["kpis"] if k["key"] == key)


@pytest.mark.django_db
def test_anonymous_is_refused():
    assert APIClient().get(URL).status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("role", [r.value for r in Role])
def test_every_role_gets_its_own_dashboard(users, role):
    data = _get(users[role])
    assert data["role"] == role
    assert set(data) >= {"kpis", "needs", "charts", "recent", "extra", "today"}
    for section in data["charts"]:
        assert set(section) >= {"key", "title", "summary", "columns", "rows"}


@pytest.mark.django_db
def test_read_only(users, application):
    from applications.models import Application

    before = list(Application.objects.values_list("status", flat=True))
    for role in ("recruiter", "hr", "manager", "admin", "candidate", "employee"):
        _get(users[role])
    assert list(Application.objects.values_list("status", flat=True)) == before


@pytest.mark.django_db
def test_recruiter_sees_only_own_jobs(users, make_user, make_job, pdf_bytes):
    other = make_user(Role.RECRUITER)
    mine = make_job(title="Mine Engineer")
    theirs = make_job(title="Theirs Engineer", owner=other)
    for job in (mine, theirs, theirs):
        apply_to_job(candidate=make_user(Role.CANDIDATE), job=job, filename="cv.pdf", data=pdf_bytes)
    data = _get(users["recruiter"])
    assert _kpi(data, "waiting_shortlist")["value"] == 1
    assert _kpi(data, "new_today")["value"] == 1
    titles = {j["title"] for j in data["extra"]["jobs"]}
    assert titles == {"Mine Engineer"}
    new = [n for n in data["needs"] if n["kind"] == "new_applicant"]
    assert len(new) == 1 and new[0]["meta"]["job"] == "Mine Engineer"
    # The other recruiter sees theirs only.
    other_data = _get(other)
    assert _kpi(other_data, "waiting_shortlist")["value"] == 2


@pytest.mark.django_db
def test_recruiter_needs_respect_blind_screening(users, make_job, pdf_bytes):
    job = make_job(title="Blind Engineer")
    job.blind_screening = True
    job.save(update_fields=["blind_screening"])
    app = apply_to_job(candidate=users["candidate"], job=job, filename="cv.pdf", data=pdf_bytes)
    data = _get(users["recruiter"])
    item = next(n for n in data["needs"] if n["kind"] == "new_applicant")
    assert item["title"] == app.candidate_code
    assert users["candidate"].full_name not in str(data)


@pytest.mark.django_db
def test_hiring_manager_and_hr_do_not_get_recruiter_needs(users, application):
    for role in ("manager", "hr"):
        assert "new_applicant" not in _kinds(_get(users[role]))


@pytest.mark.django_db
def test_manager_sees_own_team_only(users, team, make_employee, make_user):
    from hr.models import AttendanceRecord, LeaveRequest, LeaveType

    other_boss = make_employee(make_user(Role.MANAGER), designation="Other head")
    stranger = make_employee(manager=other_boss, name="Stranger")
    today = timezone.localdate()
    now = timezone.now()
    for emp in (team["me"], stranger):
        AttendanceRecord.objects.create(employee=emp, date=today, check_in=now - timedelta(hours=2))
    lt = LeaveType.objects.get(location=team["me"].location, code="casual")
    mine = LeaveRequest.objects.create(
        employee=team["me"],
        leave_type=lt,
        start=date(2030, 3, 4),
        end=date(2030, 3, 4),
        days=1,
        approver=users["manager"],
    )
    LeaveRequest.objects.create(
        employee=stranger,
        leave_type=lt,
        start=date(2030, 3, 4),
        end=date(2030, 3, 4),
        days=1,
        approver=other_boss.user,
    )
    data = _get(users["manager"])
    names = {p["name"] for p in data["extra"]["presence"]["people"]}
    assert team["me"].name in names and "Stranger" not in names
    leave = [n for n in data["needs"] if n["kind"] == "leave"]
    assert [n["target"] for n in leave] == [str(mine.id)]
    assert _kpi(data, "team")["value"] == len(names)


@pytest.mark.django_db
def test_regularisation_waiting_for_manager(users, team):
    from hr.models import Regularisation

    reg = Regularisation.objects.create(
        employee=team["me"],
        date=date(2026, 1, 5),
        check_in=time(9, 30),
        check_out=time(18, 30),
        reason="Forgot",
        approver=users["manager"],
    )
    data = _get(users["manager"])
    assert {"kind": "regularisation", "target": str(reg.id)}.items() <= next(
        n for n in data["needs"] if n["kind"] == "regularisation"
    ).items()
    # The employee themself never sees their own request as something to approve.
    assert "regularisation" not in _kinds(_get(users["employee"]))


@pytest.mark.django_db
def test_employee_sees_own_records_only(users, team):
    from hr.models import AttendanceRecord, OnboardingTask

    now = timezone.now()
    AttendanceRecord.objects.create(
        employee=team["me"], date=timezone.localdate(), check_in=now - timedelta(hours=3), check_out=now
    )
    AttendanceRecord.objects.create(employee=team["junior"], date=timezone.localdate(), check_in=now)
    OnboardingTask.objects.create(
        employee=team["me"],
        title="Upload ID",
        category="documents",
        owner_kind="employee",
        owner=users["employee"],
        kind="upload",
        due_on=date(2030, 1, 2),
    )
    OnboardingTask.objects.create(
        employee=team["junior"],
        title="Somebody else's task",
        category="documents",
        owner_kind="employee",
        owner=team["junior"].user,
        kind="upload",
        due_on=date(2030, 1, 2),
    )
    data = _get(users["employee"])
    assert _kpi(data, "days_present")["value"] == 1
    titles = [n["title"] for n in data["needs"]]
    assert "Upload ID" in titles and "Somebody else's task" not in titles
    assert "presence" not in data["extra"]


@pytest.mark.django_db
def test_employee_without_record(users):
    data = _get(users["employee"])
    assert data["extra"]["has_employee"] is False


@pytest.mark.django_db
def test_candidate_sees_own_applications_only(users, make_user, open_job, pdf_bytes):
    apply_to_job(candidate=users["candidate"], job=open_job, filename="cv.pdf", data=pdf_bytes)
    apply_to_job(candidate=make_user(Role.CANDIDATE), job=open_job, filename="cv.pdf", data=pdf_bytes)
    data = _get(users["candidate"])
    assert _kpi(data, "active")["value"] == 1
    assert _kpi(data, "applied_week")["value"] == 1


@pytest.mark.django_db
def test_admin_sees_system_numbers_not_hiring(users, application):
    from core.models import AuditLog

    AuditLog.objects.create(action="auth.login_failed")
    data = _get(users["admin"])
    assert _kpi(data, "failed_logins")["value"] == 1
    assert data["extra"]["users_by_role"]["admin"] >= 1
    assert "new_applicant" not in _kinds(data)
    assert application.candidate.full_name not in str(data)


@pytest.mark.django_db
def test_change_versus_last_week(users, make_user, open_job, pdf_bytes):
    from applications.models import ApplicationEvent
    from applications.models import ApplicationStatus as S

    app = apply_to_job(candidate=make_user(Role.CANDIDATE), job=open_job, filename="cv.pdf", data=pdf_bytes)
    old = ApplicationEvent.objects.create(application=app, from_status=S.TECHNICAL, to_status=S.SELECTED)
    ApplicationEvent.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=9))
    ApplicationEvent.objects.create(application=app, from_status=S.TECHNICAL, to_status=S.SELECTED)
    kpi = _kpi(_get(users["recruiter"]), "sent_to_hr")
    assert (kpi["value"], kpi["previous"]) == (1, 1)


@pytest.mark.django_db
def test_manager_dashboard_lists_assigned_jobs_with_counts(users, make_user, make_job, application):
    """D-172: the hiring manager's dashboard lists the published jobs assigned to them, so the
    board is reachable from the page they land on. Drafts and other managers' jobs stay out."""
    from jobs.models import JobStatus

    make_job(title="Draft role", status=JobStatus.DRAFT)
    make_job(title="Someone else's role", manager=make_user(Role.MANAGER))
    rows = _get(users["manager"])["extra"]["jobs"]
    assert [r["title"] for r in rows] == [application.job.title]
    assert rows[0]["id"] == str(application.job.id)
    assert rows[0]["applications"] == 1 and rows[0]["new"] == 1
    assert set(rows[0]) == {"id", "title", "status", "status_label", "applications", "new"}
