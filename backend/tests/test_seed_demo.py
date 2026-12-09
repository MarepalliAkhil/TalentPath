"""Demo data prompt: `seed_demo` builds complete demo data, `--reset` touches demo rows only, and a reset
that would delete or change a real account (or anything it owns) changes nothing at all."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import Role, User
from accounts.services import create_user
from applications.models import Application
from applications.models import ApplicationStatus as S
from applications.services import apply_to_job, move_application
from hr import onboarding
from hr.models import Employee
from jobs.models import Job
from org.models import Department, Location
from seeding import demo_safety
from seeding.demo_status import demo_status
from seeding.docgen import make_pdf

MY_ADMIN = "akhimarepalli666@gmail.com"


def _row(model, pk):
    return model.objects.filter(pk=pk).values().first()


def _real_world():
    """The developer's own admin, a real candidate whose application to a demo job a demo recruiter
    moved, and a real employee who reports to a demo manager."""
    admin = create_user(
        email=MY_ADMIN, full_name="Akhil Marepalli", role=Role.ADMIN, password="Correct-Horse-42!"
    )
    candidate = create_user(
        email="real.candidate@company.test",
        full_name="Real Candidate",
        role=Role.CANDIDATE,
        password="Correct-Horse-42!",
    )
    job = (
        Job.objects.filter(created_by__email="recruiter@demo.example", status="open")
        .order_by("title")
        .first()
    )
    application = apply_to_job(
        candidate=candidate,
        job=job,
        filename="cv.pdf",
        data=make_pdf(["Real Candidate", "Python"]),
        silent=True,
    )
    move_application(application, S.SHORTLISTED, job.created_by, silent=True, checks=False)
    worker = create_user(
        email="real.employee@company.test",
        full_name="Real Employee",
        role=Role.EMPLOYEE,
        password="Correct-Horse-42!",
    )
    demo_manager = Employee.objects.get(user__email="manager@demo.example")
    employee = Employee.objects.create(
        user=worker,
        code=onboarding.next_code(),
        designation="Engineer",
        department=Department.objects.get(name="Engineering"),
        location=Location.objects.get(name="Hyderabad"),
        joined_on=demo_manager.joined_on,
        manager=demo_manager,
    )
    return admin, candidate, application, employee


@pytest.mark.django_db
def test_seed_demo_is_complete_idempotent_and_reset_keeps_real_accounts():
    call_command("seed_demo")
    status = demo_status()
    assert status["complete"], [r for r in status["rows"] if not r["ok"]]
    demo_count = demo_safety.demo_users().count()

    admin, candidate, application, employee = _real_world()
    before = {
        "admin": _row(User, admin.pk),
        "candidate": _row(User, candidate.pk),
        "application": _row(Application, application.pk),
        "employee": _row(Employee, employee.pk),
    }

    call_command("seed_demo")  # again: nothing duplicated
    assert demo_safety.demo_users().count() == demo_count

    call_command("seed_demo", "--reset")
    assert _row(User, admin.pk) == before["admin"]  # my admin account: not deleted, not changed
    assert _row(User, candidate.pk) == before["candidate"]
    assert _row(Application, application.pk) == before["application"]
    assert _row(Employee, employee.pk) == before["employee"]  # still reports to the same demo manager
    assert Job.objects.filter(pk=application.job_id).exists()  # the demo job it points at was kept
    assert demo_status()["complete"]
    assert User.objects.get(email=MY_ADMIN).role == Role.ADMIN


@pytest.mark.django_db
def test_a_reset_that_would_change_a_real_row_changes_nothing(monkeypatch):
    call_command("seed")
    admin = create_user(
        email=MY_ADMIN, full_name="Akhil Marepalli", role=Role.ADMIN, password="Correct-Horse-42!"
    )
    before = _row(User, admin.pk)
    demo_count = demo_safety.demo_users().count()
    original = demo_safety._delete_demo_rows

    def faulty(keep_users, keep_jobs):  # a future bug that touches a real account
        original(keep_users, keep_jobs)
        User.objects.filter(pk=admin.pk).update(full_name="Changed by mistake")

    monkeypatch.setattr(demo_safety, "_delete_demo_rows", faulty)
    with pytest.raises(CommandError, match="nothing was changed"):
        call_command("seed", "--reset")
    assert _row(User, admin.pk) == before
    assert demo_safety.demo_users().count() == demo_count  # rolled back: the demo data is still there


@pytest.mark.django_db
def test_demo_tag_is_the_reserved_example_domain():
    real = create_user(
        email=MY_ADMIN, full_name="Akhil Marepalli", role=Role.ADMIN, password="Correct-Horse-42!"
    )
    demo = create_user(
        email="x@demo.example", full_name="Demo X", role=Role.CANDIDATE, password="Correct-Horse-42!"
    )
    assert list(demo_safety.demo_users()) == [demo]
    assert list(demo_safety.real_users()) == [real]


@pytest.mark.django_db
def test_status_only_reads(capsys):
    call_command("seed_demo", "--status")
    out = capsys.readouterr().out
    assert "MISSING" in out and "Companies" in out
    assert not User.objects.exists()


@pytest.fixture
def admin_client(make_user):
    from rest_framework.test import APIClient

    def _client(email):
        client = APIClient()
        client.force_authenticate(make_user(Role.ADMIN, email=email))
        return client

    return _client


@pytest.mark.django_db
def test_demo_data_box_reports_and_guards_the_reset(admin_client, settings, monkeypatch):
    from core import demo

    started = []
    monkeypatch.setattr(demo, "start_demo_reset_in_background", lambda: started.append(1) or "started")
    settings.DEMO_MODE = False
    mine = admin_client(MY_ADMIN)
    box = mine.get("/api/admin/demo-data").data
    assert (
        box["demo_mode"] is False
        and box["can_reset"] is False
        and "Demo mode is off" in box["blocked_reason"]
    )
    assert {r["key"] for r in box["rows"]} >= {"companies", "candidates", "finalised_months", "payroll_flags"}
    assert mine.post("/api/admin/demo-data", {"confirm": "RESET"}, format="json").status_code == 409

    settings.DEMO_MODE = True
    assert mine.get("/api/admin/demo-data").data["can_reset"] is True
    assert mine.post("/api/admin/demo-data", {}, format="json").status_code == 400  # confirmation needed
    response = mine.post("/api/admin/demo-data", {"confirm": "RESET"}, format="json")
    assert response.status_code == 202 and response.data["state"] == "started" and started == [1]

    shared = admin_client("admin@demo.example")  # the shared demo admin cannot wipe it for everyone
    assert shared.get("/api/admin/demo-data").data["can_reset"] is False
    assert shared.post("/api/admin/demo-data", {"confirm": "RESET"}, format="json").status_code == 409
    assert started == [1]


@pytest.mark.django_db
def test_a_failed_background_reset_is_reported(monkeypatch, settings):
    from core import demo

    settings.DEMO_MODE = True

    def boom():
        raise CommandError("Reset stopped, nothing was changed: 1 hr.Employee row(s) would be changed.")

    class Now:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(demo, "reset_demo_data", boom)
    monkeypatch.setattr("threading.Thread", Now)
    assert demo.start_demo_reset_in_background() == "started"
    state = demo.last_reset()
    assert state["state"] == "failed" and "nothing was changed" in state["message"]
