"""Demo fast track for HR (D-168): Selected → Onboarding and Onboarding → Employee with one button each."""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from applications.services import move_application
from core.models import AuditLog
from hr.models import DocStatus, Employee
from offers.models import OfferStatus

pytestmark = pytest.mark.django_db

ON = override_settings(DEMO_MODE=True, DEMO_FAST_TRACK=True)


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def selected(app):
    for step in ("shortlisted", "assignment", "technical", "selected"):
        move_application(app, step, app.job.created_by, silent=True, checks=False)
    return app


def to_onboarding(user, app, **body):
    return as_user(user).post(
        f"/api/applications/{app.id}/fast-track/onboarding", {"confirm": True, **body}, format="json"
    )


def complete(user, app, **body):
    return as_user(user).post(
        f"/api/applications/{app.id}/fast-track/complete", {"confirm": True, **body}, format="json"
    )


@ON
def test_hr_moves_a_selected_candidate_to_onboarding_with_one_button(application, users):
    selected(application)
    response = to_onboarding(users["hr"], application)
    assert response.status_code == 200, response.data
    application.refresh_from_db()
    assert application.status == "onboarding" and application.hr_outcome == "passed"
    offer = application.offers.get()
    assert offer.status == OfferStatus.ACCEPTED and offer.letter_id is not None
    assert offer.data["designation"] == application.job.title
    assert application.documents.exists()  # the joining documents are listed as usual
    row = AuditLog.objects.get(action="hr.fast_track", meta__to="onboarding")
    assert "HR round interview" in row.meta["skipped"]


@ON
def test_then_hr_completes_onboarding_without_documents(application, users, make_user):
    from accounts.models import Role

    boss = make_user(Role.MANAGER, name="Real Manager")
    selected(application)
    to_onboarding(users["hr"], application)
    response = complete(users["hr"], application, manager_id=str(boss.id))
    assert response.status_code == 201, response.data
    employee = Employee.objects.get(user=application.candidate)
    assert employee.manager.user == boss and employee.hr_contact == users["hr"]
    application.candidate.refresh_from_db()
    assert application.candidate.role == "employee"
    docs = list(application.documents.all())
    assert docs and all(d.status in (DocStatus.EXCUSED, DocStatus.APPROVED) for d in docs)
    assert AuditLog.objects.filter(action="hr.fast_track", meta__to="employee").exists()


@ON
def test_without_a_manager_the_employee_reports_to_hr(application, users):
    selected(application)
    to_onboarding(users["hr"], application)
    assert complete(users["hr"], application, manager_id="none").status_code == 201
    employee = Employee.objects.get(user=application.candidate)
    assert employee.manager is None and employee.hr_contact == users["hr"]


@ON
def test_confirmation_and_hr_only(application, users):
    selected(application)
    assert (
        as_user(users["hr"])
        .post(f"/api/applications/{application.id}/fast-track/onboarding", {}, format="json")
        .status_code
        == 400
    )
    for role in ("recruiter", "manager", "employee", "candidate", "admin"):
        assert to_onboarding(users[role], application).status_code == 403, role
    application.refresh_from_db()
    assert application.status == "selected"


@ON
def test_not_from_too_early_a_stage(application, users):
    response = to_onboarding(users["hr"], application)  # still Applied
    assert response.status_code == 400
    assert complete(users["hr"], application).status_code == 400


@override_settings(DEMO_MODE=False, DEMO_FAST_TRACK=True)
def test_off_without_demo_mode(application, users):
    selected(application)
    assert to_onboarding(users["hr"], application).status_code == 400
    application.refresh_from_db()
    assert application.status == "selected"
