"""Prompt 4: the contact form on /for-recruiters and HIRA's first-login tour (server side)."""

import time

import pytest
from rest_framework.test import APIClient

from accounts.models import TourState
from core.brand import get_brand
from core.contact import looks_automated
from core.models import AuditLog
from notifications.models import EmailOutbox


def message(**over):
    data = {
        "name": "Riya Sen",
        "email": "riya@example.org",
        "message": "Hello, I liked the payroll flow. Can we talk about a frontend role?",
        "website": "",
        "started_at": str(int((time.time() - 30) * 1000)),
    }
    data.update(over)
    return data


@pytest.mark.django_db
def test_contact_form_sends_to_the_brand_address_through_the_email_service():
    response = APIClient().post("/api/contact", message(), format="json")
    assert response.status_code == 202
    email = EmailOutbox.objects.get(kind="contact_message")
    assert email.to_email == get_brand()["author"]["email"] == "akhimarepalli666@gmail.com"
    assert "Riya Sen" in email.subject and "riya@example.org" in email.body and "payroll flow" in email.body
    log = AuditLog.objects.get(action="contact.sent")
    assert "riya" not in str(log.meta).lower()  # the audit log never holds the message or the sender


@pytest.mark.django_db
def test_contact_form_checks_fields():
    response = APIClient().post(
        "/api/contact", message(name="R", email="not-an-email", message="hi"), format="json"
    )
    assert response.status_code == 400 and {"name", "email", "message"} <= set(response.data)
    assert not EmailOutbox.objects.exists()


@pytest.mark.django_db
def test_contact_form_anti_spam_drops_bots_quietly():
    client = APIClient()
    filled = client.post("/api/contact", message(website="https://spam.example"), format="json")
    too_fast = client.post("/api/contact", message(started_at=str(int(time.time() * 1000))), format="json")
    no_start = client.post("/api/contact", message(started_at=""), format="json")
    assert {filled.status_code, too_fast.status_code, no_start.status_code} == {202}
    assert not EmailOutbox.objects.exists()
    assert AuditLog.objects.filter(action="contact.blocked").count() == 3
    assert looks_automated(message(), now=time.time()) is False


@pytest.mark.django_db
def test_contact_form_is_rate_limited():
    client = APIClient()
    codes = [client.post("/api/contact", message(), format="json").status_code for _ in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429
    assert EmailOutbox.objects.filter(kind="contact_message").count() == 5


@pytest.mark.django_db
def test_the_tour_is_offered_once_per_role_and_stored_on_the_server(users):
    client = APIClient()
    client.force_authenticate(users["recruiter"])
    assert client.get("/api/tour").data == {"role": "recruiter", "status": "", "step": 0, "offer": True}
    assert client.post("/api/tour", {"action": "skip", "step": 2}).data["status"] == "skipped"
    assert client.get("/api/tour").data["offer"] is False
    assert TourState.objects.get(user=users["recruiter"]).step == 2
    restarted = client.post("/api/tour", {"action": "restart"}).data
    assert restarted["offer"] is True and restarted["status"] == ""
    assert client.post("/api/tour", {"action": "complete", "step": 6}).data["status"] == "completed"
    assert client.post("/api/tour", {"action": "dance"}).status_code == 400
    # A new role gets its own tour (for example a candidate hired as an employee).
    user = users["recruiter"]
    user.role = "employee"
    user.save()
    assert client.get("/api/tour").data == {"role": "employee", "status": "", "step": 0, "offer": True}
    assert APIClient().get("/api/tour").status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["candidate", "recruiter", "manager", "employee", "hr", "admin"])
def test_every_role_has_a_tour(users, role):
    client = APIClient()
    client.force_authenticate(users[role])
    assert client.get("/api/tour").data["offer"] is True


def test_emails_use_the_logo_file_when_present_and_the_text_logo_otherwise(tmp_path, settings):
    from notifications.templates import render

    settings.SHARED_DIR = tmp_path / "shared"
    settings.SITE_URL = "https://talentpath.example"
    _plain, html = render(kind="registration", subject="Welcome", body="Hello")
    assert "<img" not in html and get_brand()["name"] in html
    (tmp_path / "frontend" / "public" / "brand").mkdir(parents=True)
    (tmp_path / "frontend" / "public" / "brand" / "logo.svg").write_text("<svg/>")
    assert (
        "<img" not in render(kind="registration", subject="Welcome", body="Hello")[1]
    )  # SVG: text logo in email
    (tmp_path / "frontend" / "public" / "brand" / "logo.png").write_bytes(b"\x89PNG")
    html = render(kind="registration", subject="Welcome", body="Hello")[1]
    assert '<img src="https://talentpath.example/brand/logo.png"' in html
