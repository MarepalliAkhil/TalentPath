"""Joining documents and Complete onboarding (Prompt 2, D-93 and D-94): file checks by bytes,
encryption, masking, review and re-upload, excused documents need a reason and a due date, Complete
onboarding only when everything is resolved, and the employee is created atomically."""

import json
from datetime import timedelta
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from applications.models import ApplicationStatus as S
from applications.services import apply_to_job
from core.models import AuditLog
from hr import documents
from hr.models import Employee, OnboardingDocument, OnboardingTask
from interviews.timeutil import today_ist
from notifications.models import EmailOutbox
from offers.models import Offer, OfferStatus
from seeding.docgen import make_pdf, make_png

pytestmark = pytest.mark.django_db


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def joining(users, make_job, team, pdf_bytes):
    """An accepted offer at Onboarding, with the document list created as on acceptance."""
    job = make_job(title="Platform Engineer")
    application = apply_to_job(candidate=users["candidate"], job=job, filename="cv.pdf", data=pdf_bytes)
    application.status = S.ONBOARDING
    application.save(update_fields=["status"])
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
    documents.start_onboarding(application)
    return application


def doc(application, kind):
    return OnboardingDocument.objects.get(application=application, kind=kind)


def upload(user, d, data=None, name="file.pdf", **fields):
    payload = dict(fields)
    if data is not None:
        payload["file"] = SimpleUploadedFile(name, data)
    return as_user(user).post(f"/api/onboarding/documents/{d.id}", payload, format="multipart")


def review(user, d, decision, **extra):
    body = {"decision": decision, "confirm": True, **extra}
    return as_user(user).post(f"/api/onboarding/documents/{d.id}/review", body, format="json")


def resolve_all(application):
    OnboardingDocument.objects.filter(application=application).update(status="approved")


def test_the_list_follows_the_candidate(joining, users):
    kinds = list(joining.documents.values_list("kind", flat=True))
    assert kinds == [
        "photo_id",
        "address_proof",
        "pan",
        "marksheet_10",
        "marksheet_12",
        "degree",
        "bank_details",
        "passport_photo",
    ]
    mail = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="onboarding_request")
    assert "PDF, JPG or PNG, up to 5 MB" in mail.body
    data = as_user(users["candidate"]).get("/api/onboarding/documents").data["results"][0]
    assert all(d["instructions"] for d in data["documents"]) and data["summary"]["ready"] is False


def test_experienced_joiners_add_offer_and_relieving_letters(joining):
    from applications.models import ApplicationForm

    form = ApplicationForm(application=joining, declared_at=timezone.now(), terms_version="t")
    form.data = json.dumps({"experience": {"status": "experienced"}})
    form.save()
    assert {"previous_offer", "relieving_letter"} <= set(documents.required_kinds(joining))


def test_files_are_checked_by_their_bytes_and_size(joining, users):
    candidate = users["candidate"]
    address = doc(joining, "address_proof")
    assert upload(candidate, address, b"MZ\x90\x00 not a pdf", name="proof.pdf").status_code == 400
    assert upload(candidate, address, b"%PDF-" + b"0" * (5 * 1024 * 1024 + 1)).status_code == 400
    assert upload(candidate, address).status_code == 400  # no file at all
    ok = upload(candidate, address, make_pdf(["Address proof"]))
    assert ok.status_code == 200 and ok.data["status"] == "submitted"
    photo = doc(joining, "passport_photo")
    assert upload(candidate, photo, make_png(), name="me.png").status_code == 200
    jpeg = doc(joining, "marksheet_10")
    assert upload(candidate, jpeg, b"\xff\xd8\xff\xe0" + b"0" * 100, name="m.jpg").status_code == 200


def test_files_and_numbers_are_encrypted_and_numbers_only_ever_masked(joining, users):
    candidate = users["candidate"]
    pan = doc(joining, "pan")
    assert upload(candidate, pan, make_pdf(["PAN"]), id_number="12345").status_code == 400
    ok = upload(candidate, pan, make_pdf(["PAN"]), id_number="pqrsx6789k")
    assert ok.status_code == 200 and ok.data["id_number_masked"].endswith("789K")
    assert "PQRSX6789K" not in json.dumps(ok.data)
    photo_id = doc(joining, "photo_id")
    assert (
        upload(
            candidate, photo_id, make_pdf(["ID"]), id_type="aadhaar", id_number="1234 5678 9012"
        ).status_code
        == 200
    )
    bank = doc(joining, "bank_details")
    bad = as_user(candidate).post(
        f"/api/onboarding/documents/{bank.id}",
        {"holder": "A", "bank": "", "ifsc": "BAD", "account": "12"},
        format="json",
    )
    assert bad.status_code == 400 and {"holder", "bank", "ifsc", "account"} <= set(bad.data)
    good = as_user(candidate).post(
        f"/api/onboarding/documents/{bank.id}",
        {"holder": "Test Candidate", "bank": "Demo Bank", "ifsc": "demo0123456", "account": "123456789012"},
        format="json",
    )
    assert good.status_code == 200 and good.data["bank"]["account_masked"].endswith("9012")
    assert "123456789012" not in json.dumps(good.data)
    hr_view = as_user(users["hr"]).get(f"/api/hr/pipeline/{joining.id}").data
    assert "123456789012" not in json.dumps(hr_view) and "567890" not in json.dumps(hr_view)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id_number, form_data FROM hr_onboardingdocument "
            "WHERE application_id = %s AND kind IN ('pan', 'bank_details')",
            [joining.id.hex if connection.vendor == "sqlite" else joining.id],
        )
        rows = cursor.fetchall()
    assert all(not v or v.startswith("v1:") for row in rows for v in row)
    assert not any("PQRSX6789K" in (v or "") or "123456789012" in (v or "") for row in rows for v in row)
    stored = doc(joining, "pan").file
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT data FROM files_storedfile WHERE id = %s",
            [stored.id.hex if connection.vendor == "sqlite" else stored.id],
        )
        blob = bytes(cursor.fetchone()[0])
    assert b"%PDF-" not in blob  # compressed and encrypted, never the raw file


def test_only_the_candidate_uploads_and_only_their_own(joining, users, make_user):
    address = doc(joining, "address_proof")
    stranger = make_user(Role.CANDIDATE)
    assert upload(stranger, address, make_pdf(["x"])).status_code == 404
    for role in ("recruiter", "hr", "manager", "employee", "admin"):
        assert upload(users[role], address, make_pdf(["x"])).status_code == 403


def test_review_approve_reupload_and_excuse(joining, users):
    candidate, hr = users["candidate"], users["hr"]
    address = doc(joining, "address_proof")
    assert review(hr, address, "approve").status_code == 400  # nothing uploaded yet
    upload(candidate, address, make_pdf(["v1"]))
    assert (
        as_user(hr)
        .post(f"/api/onboarding/documents/{address.id}/review", {"decision": "approve"}, format="json")
        .status_code
        == 400
    )
    assert review(hr, address, "reupload", reason="blurry").status_code == 400  # reason too short
    asked = review(hr, address, "reupload", reason="The scan is blurry; please upload a clearer copy.")
    assert asked.status_code == 200 and asked.data["status"] == "reupload"
    mail = EmailOutbox.objects.filter(to_email=candidate.email, kind="document_review").latest("created_at")
    assert "blurry" in mail.body
    mine = as_user(candidate).get("/api/onboarding/documents").data["results"][0]["documents"]
    assert next(d for d in mine if d["kind"] == "address_proof")["reason"].startswith("The scan is blurry")
    again = upload(candidate, address, make_pdf(["v2"]))
    assert again.status_code == 200 and again.data["uploads"] == 2
    address.refresh_from_db()
    assert len(address.previous_files) == 1  # the first upload is kept, not deleted
    assert review(hr, address, "approve").data["status"] == "approved"
    assert upload(candidate, address, make_pdf(["v3"])).status_code == 400  # approved documents are final
    degree = doc(joining, "degree")
    assert (
        review(hr, degree, "excuse", reason="Issued next month by the university").status_code == 400
    )  # no date
    past = (timezone.localdate() - timedelta(days=1)).isoformat()
    assert (
        review(hr, degree, "excuse", reason="Issued next month by the university", due_on=past).status_code
        == 400
    )
    due = (timezone.localdate() + timedelta(days=30)).isoformat()
    assert review(hr, degree, "excuse", reason="short", due_on=due).status_code == 400
    ok = review(hr, degree, "excuse", reason="Issued next month by the university", due_on=due)
    assert ok.status_code == 200 and ok.data["status"] == "excused" and ok.data["due_on"] == due
    assert AuditLog.objects.filter(action="onboarding.document_reviewed").count() == 3
    assert review(users["recruiter"], degree, "approve").status_code == 403


def test_documents_can_be_viewed_by_the_candidate_and_hr_only(joining, users, make_user):
    address = doc(joining, "address_proof")
    upload(users["candidate"], address, make_pdf(["Address"]))
    url = f"/api/onboarding/documents/{address.id}/file"
    own = as_user(users["candidate"]).get(url)
    assert own.status_code == 200 and own.content.startswith(b"%PDF-") and own["Cache-Control"] == "no-store"
    assert as_user(users["hr"]).get(url).status_code == 200
    assert as_user(make_user(Role.CANDIDATE)).get(url).status_code == 404
    for role in ("recruiter", "manager", "admin"):
        assert as_user(users[role]).get(url).status_code == 403
    assert AuditLog.objects.filter(action="onboarding.document_viewed").count() == 2


def complete(user, application, **body):
    return as_user(user).post(
        f"/api/applications/{application.id}/onboarding/complete", {"confirm": True, **body}, format="json"
    )


def test_complete_onboarding_only_when_every_document_is_resolved(joining, users):
    response = complete(users["hr"], joining)
    assert response.status_code == 400 and "Still open" in str(response.data)
    resolve_all(joining)
    OnboardingDocument.objects.filter(application=joining, kind="pan").update(status="submitted")
    assert complete(users["hr"], joining).status_code == 400
    resolve_all(joining)
    page = as_user(users["hr"]).get(f"/api/hr/pipeline/{joining.id}").data
    assert page["can_complete"] is True and page["default_manager"]["id"] == str(users["manager"].id)
    done = complete(users["hr"], joining)
    assert done.status_code == 201, done.data
    joining.refresh_from_db()
    assert joining.status == S.HIRED
    employee = Employee.objects.get(user=users["candidate"])
    assert employee.code.startswith("LW") and employee.manager.user == users["manager"]
    users["candidate"].refresh_from_db()
    assert users["candidate"].role == Role.EMPLOYEE


def test_hr_chooses_the_reporting_manager(joining, users, make_employee):
    resolve_all(joining)
    lead = make_employee(designation="Team Lead")
    assert complete(users["hr"], joining, manager_id=str(users["admin"].id)).status_code == 400  # not staff
    assert complete(users["hr"], joining, manager_id=str(lead.user_id)).status_code == 201
    assert Employee.objects.get(user=users["candidate"]).manager == lead


def test_excused_documents_stay_on_the_joiners_checklist(joining, users):
    resolve_all(joining)
    due = timezone.localdate() + timedelta(days=30)
    OnboardingDocument.objects.filter(application=joining, kind="degree").update(
        status="excused", reason="Issued next month by the university", due_on=due
    )
    assert complete(users["hr"], joining).status_code == 201
    task = OnboardingTask.objects.get(employee__user=users["candidate"], title__icontains="degree")
    assert task.due_on == due and task.kind == "upload" and task.owner == users["candidate"]


def test_employee_creation_is_atomic(joining, users):
    resolve_all(joining)
    with mock.patch("hr.onboarding.generate_first_week", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            complete(users["hr"], joining)
    joining.refresh_from_db()
    users["candidate"].refresh_from_db()
    assert joining.status == S.ONBOARDING and users["candidate"].role == Role.CANDIDATE
    assert not Employee.objects.filter(user=users["candidate"]).exists()
    assert not OnboardingTask.objects.exists()


def test_only_hr_sees_the_queue_and_completes(joining, users):
    for role in ("recruiter", "manager", "employee", "candidate", "admin"):
        assert complete(users[role], joining).status_code == 403
        assert as_user(users[role]).get("/api/hr/pipeline?stage=onboarding").status_code == 403
    queue = as_user(users["hr"]).get("/api/hr/pipeline?stage=onboarding").data
    row = queue["results"][0]
    assert row["id"] == str(joining.id) and row["documents"]["total"] == 8


def test_uploads_tell_hira_and_hr_sees_them_in_needs_you(joining, users):
    from hira import activity

    upload(users["candidate"], doc(joining, "address_proof"), make_pdf(["Address"]))
    items = activity.needs_you(users["hr"])
    assert [i.action for i in items] == ["document_submitted"]
    assert activity.needs_you(users["recruiter"]) == []  # documents are HR's
    review(users["hr"], doc(joining, "address_proof"), "approve")
    assert activity.needs_you(users["hr"]) == []
