"""Demo fast track (DEMO_FAST_TRACK): the job's recruiter moves a candidate on without the assignment or the
technical feedback, confirmed and audited. Off when DEMO_MODE is off."""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from applications.models import ApplicationEvent
from applications.services import move_application
from core.models import AuditLog

pytestmark = pytest.mark.django_db

ON = override_settings(DEMO_MODE=True, DEMO_FAST_TRACK=True)


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def fast(user, app, status, **extra):
    body = {"status": status, "fast_track": True, "confirm": True, **extra}
    return as_user(user).post(f"/api/applications/{app.id}/status", body, format="json")


def shortlist(app):
    move_application(app, "shortlisted", app.job.created_by, silent=True)
    return app


@ON
def test_shortlisted_to_technical_skips_the_assignment_and_is_audited(application):
    shortlist(application)
    response = fast(application.job.created_by, application, "technical")
    assert response.status_code == 200, response.data
    application.refresh_from_db()
    assert application.status == "technical"
    steps = list(ApplicationEvent.objects.filter(application=application).values_list("to_status", flat=True))
    assert steps[-2:] == ["assignment", "technical"]  # the order is kept, one step at a time
    rows = AuditLog.objects.filter(action="applications.fast_track", target_id=str(application.pk))
    assert {r.meta["new"] for r in rows} == {"assignment", "technical"}
    assert rows.get(meta__new="assignment").meta["skipped"] == "Send assignment"


@ON
def test_technical_to_selected_without_feedback(application):
    shortlist(application)
    fast(application.job.created_by, application, "technical")
    response = fast(application.job.created_by, application, "selected")
    assert response.status_code == 200, response.data
    application.refresh_from_db()
    assert application.status == "selected"
    row = AuditLog.objects.get(action="applications.fast_track", meta__new="selected")
    assert "feedback" in row.meta["skipped"]


@ON
def test_the_normal_move_still_waits_for_feedback(application):
    shortlist(application)
    fast(application.job.created_by, application, "technical")
    response = as_user(application.job.created_by).post(
        f"/api/applications/{application.id}/status", {"status": "selected", "confirm": True}, format="json"
    )
    assert response.status_code == 400 and "feedback" in str(response.data)


@ON
def test_fast_track_needs_confirmation_and_the_right_person(application, users):
    shortlist(application)
    body = {"status": "technical", "fast_track": True}
    unconfirmed = as_user(application.job.created_by).post(
        f"/api/applications/{application.id}/status", body, format="json"
    )
    assert unconfirmed.status_code == 400
    assert fast(users["hr"], application, "technical").status_code == 403  # HR does not run this stage
    application.refresh_from_db()
    assert application.status == "shortlisted"


@ON
def test_fast_track_never_skips_offers_or_onboarding(application):
    shortlist(application)
    for target in ("offer", "hired", "onboarding", "hr_round"):
        assert fast(application.job.created_by, application, target).status_code == 400


@override_settings(DEMO_MODE=False, DEMO_FAST_TRACK=True)
def test_off_without_demo_mode(application):
    shortlist(application)
    response = fast(application.job.created_by, application, "technical")
    assert response.status_code == 400 and "fast track is off" in str(response.data)


@override_settings(DEMO_MODE=True, DEMO_FAST_TRACK=False)
def test_off_when_switched_off(application, client_for):
    shortlist(application)
    assert fast(application.job.created_by, application, "technical").status_code == 400
    assert client_for("anonymous").get("/api/demo/config").data["fast_track"] is False
