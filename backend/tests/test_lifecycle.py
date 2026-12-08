"""The person lifecycle (Prompt 8, D-119): one record per human moving from Applied to Exited, the hiring
record that carries into the employee profile, and the recruiter-only part that only HR (or someone HR
grants, audited) can open."""

from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import lifecycle
from accounts.models import HiringRecordGrant, LifecycleStatus, PersonExit, Role
from applications.models import ApplicationStatus as S
from applications.services import apply_to_job
from core.models import AuditLog
from hr import documents
from hr.models import OnboardingDocument
from interviews.timeutil import today_ist
from offers.models import Offer, OfferStatus
from seeding.docgen import make_pdf

pytestmark = pytest.mark.django_db


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def status(user):
    user.refresh_from_db()
    return user.lifecycle_status


def move(application, to):
    application.status = to
    application.save(update_fields=["status"])


@pytest.fixture
def applicant(users, make_job, pdf_bytes):
    job = make_job(title="Platform Engineer")
    return apply_to_job(candidate=users["candidate"], job=job, filename="cv.pdf", data=pdf_bytes)


def accept_offer(application, users):
    offer = Offer(
        application=application,
        status=OfferStatus.ACCEPTED,
        expires_on=today_ist(timezone.now()) + timedelta(days=5),
        created_by=users["hr"],
        responded_at=timezone.now(),
    )
    offer.data = {
        "designation": "Platform Engineer",
        "joining_date": (today_ist(timezone.now()) + timedelta(days=21)).isoformat(),
        "reporting_manager_id": str(users["manager"].id),
        "fixed_pay": 2400000,
    }
    offer.save()
    move(application, S.ONBOARDING)
    documents.start_onboarding(application)
    return offer


def test_staff_and_employees_start_active_and_candidates_applied(users):
    assert status(users["candidate"]) == LifecycleStatus.APPLIED
    for role in ("employee", "manager", "recruiter", "hr", "admin"):
        assert status(users[role]) == LifecycleStatus.ACTIVE
    assert users["hr"].role == Role.HR  # the role (permissions) is unchanged


def test_pre_hire_status_follows_the_application_and_can_go_back(applicant, users):
    candidate = users["candidate"]
    assert status(candidate) == LifecycleStatus.APPLIED
    move(applicant, S.SHORTLISTED)
    assert status(candidate) == LifecycleStatus.SCREENED
    move(applicant, S.TECHNICAL)
    assert status(candidate) == LifecycleStatus.INTERVIEW
    move(applicant, S.OFFER)
    assert status(candidate) == LifecycleStatus.OFFER
    move(applicant, S.REJECTED)
    assert status(candidate) == LifecycleStatus.APPLIED  # no open application left
    moves = AuditLog.objects.filter(action="people.lifecycle", target_id=str(candidate.id))
    assert moves.count() == 4
    assert all(set(m.meta) >= {"from", "to", "why"} for m in moves)


def test_offer_accepted_hires_documents_onboard_and_complete_activates(applicant, users, team):
    candidate = users["candidate"]
    accept_offer(applicant, users)
    assert status(candidate) == LifecycleStatus.HIRED  # automatic on acceptance
    first = OnboardingDocument.objects.filter(application=applicant, kind="address_proof").first()
    response = as_user(candidate).post(
        f"/api/onboarding/documents/{first.id}",
        {"file": SimpleUploadedFile("a.pdf", make_pdf(["A"]))},
        format="multipart",
    )
    assert response.status_code == 200, response.data
    assert status(candidate) == LifecycleStatus.ONBOARDING
    move(applicant, S.TECHNICAL)  # after hiring the status never moves back
    assert status(candidate) == LifecycleStatus.ONBOARDING
    move(applicant, S.ONBOARDING)
    OnboardingDocument.objects.filter(application=applicant).update(status="approved")
    done = as_user(users["hr"]).post(
        f"/api/applications/{applicant.id}/onboarding/complete", {"confirm": True}, format="json"
    )
    assert done.status_code == 201, done.data
    assert status(candidate) == LifecycleStatus.ACTIVE
    candidate.refresh_from_db()
    assert candidate.role == Role.EMPLOYEE


def test_only_hr_records_an_exit_with_a_date_and_reason(users, team):
    me = users["employee"]
    url = f"/api/people/{me.id}/exit"
    body = {"exit_date": "2027-01-31", "reason": "Resigned to pursue higher studies.", "confirm": True}
    for role in ("employee", "manager", "recruiter", "admin", "candidate"):
        assert as_user(users[role]).post(url, body, format="json").status_code == 403
    assert APIClient().post(url, body, format="json").status_code in (401, 403)
    assert as_user(users["hr"]).post(url, {**body, "confirm": False}, format="json").status_code == 400
    assert as_user(users["hr"]).post(url, {**body, "exit_date": "soon"}, format="json").status_code == 400
    assert as_user(users["hr"]).post(url, {**body, "reason": "bye"}, format="json").status_code == 400
    ok = as_user(users["hr"]).post(url, body, format="json")
    assert ok.status_code == 201 and ok.data["lifecycle_status"] == "exited"
    record = PersonExit.objects.get(user=me)
    assert record.exit_date == date(2027, 1, 31) and record.previous_status == "active"
    assert record.recorded_by == users["hr"]
    assert as_user(users["hr"]).post(url, body, format="json").status_code == 400  # only once
    logged = AuditLog.objects.get(action="people.exit")
    assert "higher studies" not in str(logged.meta)  # the reason is encrypted, not logged


def test_exit_needs_an_active_person(users):
    response = as_user(users["hr"]).post(
        f"/api/people/{users['candidate'].id}/exit",
        {"exit_date": "2027-01-31", "reason": "Not an employee yet.", "confirm": True},
        format="json",
    )
    assert response.status_code == 400


def test_exited_people_get_no_ai_agents(users, team):
    from ai import agents

    lifecycle.record_exit(
        users["employee"], exit_date=date(2027, 1, 31), reason="Contract ended.", actor=users["hr"]
    )
    users["employee"].refresh_from_db()
    assert agents.allowed_agents(users["employee"]) == []


@pytest.fixture
def hired(applicant, users, team):
    """The candidate went through screening and got an offer; recruiter-only notes exist."""
    from applications.models import ApplicationNote

    applicant.rejection_note = "Considered for another role first"
    applicant.save(update_fields=["rejection_note"])
    ApplicationNote.objects.create(application=applicant, author=users["recruiter"], body="Strong on Django")
    accept_offer(applicant, users)
    return applicant


def record(viewer, person):
    return as_user(viewer).get(f"/api/people/{person.id}/hiring-record")


def test_the_hiring_record_carries_over_and_recruiter_data_is_hidden(hired, users):
    candidate = users["candidate"]
    own = record(candidate, candidate)
    assert own.status_code == 200 and own.data["restricted_hidden"] is True
    app = own.data["applications"][0]
    assert app["resume_filename"] == "cv.pdf" and "restricted" not in app
    assert (
        own.data["offer"]["designation"] == "Platform Engineer" and own.data["offer"]["fixed_pay"] == 2400000
    )
    assert "Strong on Django" not in str(own.data)
    full = record(users["hr"], candidate)
    assert full.status_code == 200 and full.data["scope"] == "full"
    assert full.data["applications"][0]["restricted"]["recruiter_notes"] == ["Strong on Django"]
    # D-80: admin does not open hiring data; the recruiter uses the pipeline, not the person record.
    for role in ("admin", "recruiter", "employee"):
        assert record(users[role], candidate).status_code == 404


def test_line_manager_sees_the_basic_record_without_pay(users, team, make_employee):
    report = users["employee"]
    basic = record(users["manager"], report)
    assert basic.status_code == 200 and basic.data["scope"] == "basic" and basic.data["restricted_hidden"]
    peer = team["peers"][1].user
    assert record(peer, report).status_code == 404


def test_hr_grants_access_to_the_restricted_part_and_reads_are_audited(hired, users):
    candidate, manager = users["candidate"], users["manager"]
    url = f"/api/people/{candidate.id}/hiring-record/grants"
    body = {
        "grantee": str(manager.id),
        "reason": "Second opinion on the panel notes",
        "days": 3,
        "confirm": True,
    }
    for role in ("manager", "recruiter", "admin", "employee", "candidate"):
        assert as_user(users[role]).post(url, body, format="json").status_code == 403
    assert as_user(users["hr"]).post(url, {**body, "reason": "short"}, format="json").status_code == 400
    assert as_user(users["hr"]).post(url, {**body, "days": 90}, format="json").status_code == 400
    granted = as_user(users["hr"]).post(url, body, format="json")
    assert granted.status_code == 201, granted.data
    assert AuditLog.objects.filter(action="hiring_record.grant").count() == 1
    seen = record(manager, candidate)
    assert seen.status_code == 200 and seen.data["scope"] == "full"
    assert "fixed_pay" not in seen.data["offer"]  # a grant opens recruiter notes, not pay
    assert AuditLog.objects.filter(action="hiring_record.restricted_read", actor=manager).count() == 1
    grant = HiringRecordGrant.objects.get()
    assert as_user(users["hr"]).delete(f"{url}/{grant.id}").status_code == 204
    assert AuditLog.objects.filter(action="hiring_record.revoke").count() == 1
    assert record(manager, candidate).status_code == 404  # revoked: back to nothing


def test_expired_grants_stop_working(hired, users):
    from accounts.hiring_record import grant

    g = grant(
        users["candidate"], users["manager"], actor=users["hr"], reason="Checking the panel notes", days=1
    )
    HiringRecordGrant.objects.filter(pk=g.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert record(users["manager"], users["candidate"]).status_code == 404


def test_backfill_maps_existing_people(users, applicant):
    from accounts.models import User

    User.objects.filter(pk=users["candidate"].pk).update(lifecycle_status="applied")
    User.objects.filter(pk=users["employee"].pk).update(lifecycle_status="applied")
    applicant.__class__.objects.filter(pk=applicant.pk).update(status=S.HR_ROUND)
    lifecycle.backfill()
    assert status(users["candidate"]) == LifecycleStatus.INTERVIEW
    assert status(users["employee"]) == LifecycleStatus.ACTIVE


def test_me_reports_the_lifecycle_status(users):
    data = as_user(users["candidate"]).get("/api/auth/me").data["user"]
    assert data["lifecycle_status"] == "applied" and data["lifecycle_label"] == "Applied"
