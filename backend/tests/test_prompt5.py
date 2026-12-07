"""Prompt 5: real email delivery and forgot password for every role (allowed and denied)."""

import hashlib
import re
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

import pytest
from django.core.mail import EmailMultiAlternatives
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import tokens
from accounts.models import PasswordToken, Role, TokenPurpose, User
from accounts.views import RESET_SENT
from core.brand import get_brand
from core.models import AuditLog
from notifications import delivery
from notifications.models import EmailOutbox, EmailStatus
from notifications.services import notify, queue_email
from notifications.templates import TEMPLATES

from .conftest import PASSWORD, ROLES

pytestmark = pytest.mark.django_db
BACKEND = Path(__file__).resolve().parents[1]
SECRET = "abcd efgh ijkl mnop"
REAL = dict(
    EMAIL_PROVIDER="smtp",
    EMAIL_HOST_USER="sender@gmail.test",
    EMAIL_HOST_PASSWORD=SECRET,
    EMAIL_FROM_ADDRESS="sender@gmail.test",
    EMAIL_FROM_NAME="TalentPath",
    EMAIL_ALLOWLIST="",
)
NEW = "Brand-New-Pass-2026!"
LINK = re.compile(r"uid=([^&\s]+)&token=(\S+)")


def real(settings, **extra):
    for key, value in {**REAL, **extra}.items():
        setattr(settings, key, value)


def write(to="person@mailbox.in", kind="application_status"):
    return queue_email(to_email=to, subject="Hello", body="Hi,\n\nNews.\n\nhttps://careers.in/x", kind=kind)


# ---------------------------------------------------------------- 1. every operation emails
OPERATIONS = {
    "registration welcome": "registration",
    "application received": "application_received",
    "shortlisted and other stage changes": "application_status",
    "assignment link": "assignment_link",
    "assignment submitted (candidate)": "assignment_received",
    "assignment submitted (recruiter)": "assignment_submitted",
    "technical interview or HR round scheduled": "interview_scheduled",
    "interview rescheduled": "interview_moved",
    "interview reminders": "interview_reminder",
    "selected and sent to HR": "sent_to_hr",
    "offer sent": "offer_sent",
    "offer accepted": "offer_accepted",
    "offer declined": "offer_declined",
    "onboarding document requests": "onboarding_request",
    "re-upload requests": "document_review",
    "onboarding completed": "welcome",
    "staff invite": "staff_invite",
    "leave applied": "leave_approval",
    "leave approved or rejected": "leave_decided",
    "payslip ready": "payslip_ready",
    "password reset": "password_reset",
    "password changed": "password_changed",
}
APPS = [
    "accounts",
    "analytics",
    "applications",
    "assessments",
    "core",
    "files",
    "growth",
    "hira",
    "hr",
    "interviews",
    "jobs",
    "matching",
    "notifications",
    "offers",
    "org",
    "payroll",
]


def _app_sources():
    for app in APPS:
        for path in (BACKEND / app).rglob("*.py"):
            if "migrations" not in path.parts and "tests" not in path.parts:
                yield path, path.read_text(encoding="utf-8")


def test_every_listed_operation_has_a_template_and_is_wired_to_an_email():
    code = "\n".join(text for _, text in _app_sources())
    for operation, kind in OPERATIONS.items():
        assert kind in TEMPLATES, operation
        assert f'kind="{kind}"' in code, f"{operation}: nothing sends {kind}"


def test_no_in_app_notification_skips_its_email():
    offenders = [str(path) for path, text in _app_sources() if re.search(r"\bemail=False\b", text)]
    assert offenders == []


def test_a_notification_to_a_real_address_is_sent_after_commit_in_the_background(
    settings, make_user, django_capture_on_commit_callbacks
):
    real(settings)
    person = make_user(Role.EMPLOYEE, email="riya.sen@mailbox.in")
    threads = []
    with mock.patch.object(delivery, "_deliver_in_thread", side_effect=threads.append):
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            notify(person, kind="payslip_ready", title="Your payslip is ready", body="October 2026.")
        email = EmailOutbox.objects.get(to_email="riya.sen@mailbox.in")
        assert email.status == EmailStatus.QUEUED and threads == []  # nothing before the commit
        for callback in callbacks:
            callback()
    assert threads == [email.pk]  # handed to a background thread, so the request never waits
    with mock.patch.object(delivery, "send_smtp") as send:
        assert delivery.deliver(email.pk) == EmailStatus.SENT
    send.assert_called_once()
    email.refresh_from_db()
    assert email.kind == "payslip_ready" and email.provider == "smtp"
    assert "Download your payslip" in email.html_body


@pytest.mark.parametrize(
    "address",
    [
        "a@example.com",
        "b@example.org",
        "c@example.net",
        "d@example",
        "e@test",
        "f@invalid",
        "g@localhost",
        "h@shop.test",
        "candidate@demo.example",
        "i@sub.example",
    ],
)
def test_fake_and_reserved_domains_stay_in_the_outbox(settings, address):
    real(settings)
    email = write(to=address)
    with mock.patch.object(delivery, "send_smtp") as send:
        assert delivery.deliver(email.pk) == EmailStatus.HELD
    send.assert_not_called()


def test_real_addresses_typed_by_people_are_sent(settings):
    real(settings)
    with mock.patch.object(delivery, "send_smtp") as send:
        for address in ("someone@gmail.com", "hr@lumina.co.in", "me@example.company.in"):
            assert delivery.deliver(write(to=address).pk) == EmailStatus.SENT
    assert send.call_count == 3


def test_allowlist_only_sends_listed_addresses(settings):
    real(settings, EMAIL_ALLOWLIST="me@gmail.com")
    with mock.patch.object(delivery, "send_smtp"):
        assert delivery.deliver(write(to="ME@gmail.com").pk) == EmailStatus.SENT
        assert delivery.deliver(write(to="other@gmail.com").pk) == EmailStatus.HELD


def test_from_shows_the_product_name_and_replies_go_to_the_reply_to(settings):
    real(settings)
    sent = []
    with mock.patch.object(EmailMultiAlternatives, "send", lambda self, **kw: sent.append(self)):
        assert delivery.deliver(write(to="someone@gmail.com").pk) == EmailStatus.SENT
    assert sent[0].from_email == "TalentPath <sender@gmail.test>"
    assert sent[0].reply_to == [get_brand()["author"]["email"]]
    settings.EMAIL_REPLY_TO = "careers@lumina.co.in"
    assert delivery._api_payload(write(), "brevo")["replyTo"] == {"email": "careers@lumina.co.in"}
    assert delivery._api_payload(write(), "resend")["reply_to"] == "careers@lumina.co.in"


def test_settings_build_the_from_header():
    from django.conf import settings

    assert settings.DEFAULT_FROM_EMAIL == f"{settings.EMAIL_FROM_NAME} <{settings.EMAIL_FROM_ADDRESS}>"


def test_errors_and_logs_never_hold_the_password(settings, caplog):
    real(settings)
    email = write(to="someone@gmail.com")
    boom = RuntimeError(f"535 Username and Password not accepted: {SECRET}")
    with mock.patch.object(delivery, "send_smtp", side_effect=boom):
        assert delivery.deliver(email.pk) == EmailStatus.QUEUED
    email.refresh_from_db()
    assert SECRET not in email.last_error and "535" in email.last_error
    assert SECRET not in caplog.text


# ---------------------------------------------------------------- send_test_email
def test_send_test_email_with_the_console_provider_says_nothing_left():
    out = StringIO()
    call_command("send_test_email", "--to", "me@gmail.com", stdout=out)
    assert "console" in out.getvalue()
    email = EmailOutbox.objects.get(kind="test_email")
    assert email.status == EmailStatus.SENT and email.provider == "console"


def test_send_test_email_sends_through_smtp_and_prints_success(settings):
    real(settings)
    out = StringIO()
    with mock.patch.object(delivery, "send_smtp") as send:
        call_command("send_test_email", "--to", "me@gmail.com", stdout=out)
    send.assert_called_once()
    assert "Sent through smtp" in out.getvalue() and SECRET not in out.getvalue()


def test_send_test_email_prints_the_exact_error_without_secrets(settings):
    real(settings, EMAIL_MAX_ATTEMPTS=1)
    boom = RuntimeError(f"535 5.7.8 Username and Password not accepted. password={SECRET}")
    with mock.patch.object(delivery, "send_smtp", side_effect=boom), pytest.raises(CommandError) as err:
        call_command("send_test_email", "--to", "me@gmail.com", stdout=StringIO())
    assert "535 5.7.8" in str(err.value) and SECRET not in str(err.value)


def test_send_test_email_refuses_reserved_addresses_and_bad_input(settings):
    real(settings)
    with pytest.raises(CommandError, match="Reserved demo address"):
        call_command("send_test_email", "--to", "someone@example.com", stdout=StringIO())
    with pytest.raises(CommandError, match="not a valid email"):
        call_command("send_test_email", "--to", "not-an-email", stdout=StringIO())


def test_the_email_log_is_admin_only(client_for):
    assert client_for("admin").get("/api/outbox").status_code == 200
    for role in ROLES:
        if role != "admin":
            assert client_for(role).get("/api/outbox").status_code == 403, role
    assert client_for("anonymous").get("/api/outbox").status_code in (401, 403)


# ---------------------------------------------------------------- 2. forgot password
def _ask(email, ip="10.0.0.1"):
    return APIClient().post("/api/auth/password-reset", {"email": email}, format="json", REMOTE_ADDR=ip)


def _link(user):
    mail = EmailOutbox.objects.filter(to_email=user.email, kind="password_reset").latest("created_at")
    return LINK.search(mail.body).groups()


def _confirm(uid, token, password=NEW):
    return APIClient().post(
        "/api/auth/password-reset/confirm", {"uid": uid, "token": token, "password": password}, format="json"
    )


def _login(email, password):
    client = APIClient()
    return client, client.post("/api/auth/login", {"email": email, "password": password}, format="json")


@pytest.mark.parametrize("role", ROLES)
def test_forgot_password_works_for_every_role(users, role):
    user = users[role]
    resp = _ask(user.email)
    assert resp.status_code == 202 and resp.data["detail"] == RESET_SENT
    uid, token = _link(user)
    assert _confirm(uid, token).status_code == 200
    assert _login(user.email, NEW)[1].status_code == 200
    assert EmailOutbox.objects.filter(to_email=user.email, kind="password_changed").exists()
    assert AuditLog.objects.filter(action="auth.password_reset_completed", target_id=str(user.id)).exists()


def test_staff_created_by_admin_set_and_later_reset_their_password(client_for):
    resp = client_for("admin").post(
        "/api/users", {"full_name": "Nisha Rao", "email": "nisha.rao@mailbox.in", "role": "hr"}, format="json"
    )
    assert resp.status_code == 201
    staff = User.objects.get(email="nisha.rao@mailbox.in")
    invite = EmailOutbox.objects.get(to_email=staff.email, kind="staff_invite")
    assert _confirm(*LINK.search(invite.body).groups()).status_code == 200
    assert _login(staff.email, NEW)[1].status_code == 200
    _ask(staff.email)
    assert _confirm(*_link(staff), password="Another-Pass-2027!").status_code == 200
    assert _login(staff.email, "Another-Pass-2027!")[1].status_code == 200


def test_the_answer_is_the_same_for_known_unknown_and_deactivated_emails(users):
    gone = users["employee"]
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    emails = [users["hr"].email, "ghost@mailbox.in", gone.email]
    answers = [_ask(e, ip=f"10.0.1.{i}") for i, e in enumerate(emails)]
    assert {(a.status_code, a.data["detail"]) for a in answers} == {(202, RESET_SENT)}
    assert EmailOutbox.objects.filter(kind="password_reset").count() == 1  # only the real, active account


def test_deactivated_people_cannot_use_a_link_they_already_had(users):
    user = users["recruiter"]
    _ask(user.email)
    uid, token = _link(user)
    user.is_active = False
    user.save(update_fields=["is_active"])
    resp = _confirm(uid, token)
    assert resp.status_code == 400 and resp.data["code"] == "invalid"


def test_reset_requests_are_limited_per_email_quietly(users, settings):
    settings.PASSWORD_RESET_PER_EMAIL_PER_HOUR = 2
    user = users["manager"]
    answers = [_ask(user.email, ip=f"10.0.2.{i}") for i in range(4)]
    assert all(a.status_code == 202 and a.data["detail"] == RESET_SENT for a in answers)
    assert EmailOutbox.objects.filter(to_email=user.email, kind="password_reset").count() == 2


def test_reset_requests_are_limited_per_ip(users):
    codes = [_ask(f"person{i}@mailbox.in", ip="10.0.3.9").status_code for i in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429


def test_the_token_is_stored_hashed_and_works_once(users):
    user = users["candidate"]
    _ask(user.email)
    uid, token = _link(user)
    row = PasswordToken.objects.get(user=user, purpose=TokenPurpose.RESET, used_at__isnull=True)
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest() and token not in row.token_hash
    assert timedelta(minutes=29) < row.expires_at - row.created_at <= timedelta(minutes=30)
    assert _confirm(uid, token).status_code == 200
    again = _confirm(uid, token, password="Another-Pass-2027!")
    assert again.status_code == 400 and again.data["code"] == "used"
    check = APIClient().get(f"/api/auth/password-reset/check?uid={uid}&token={token}")
    assert check.data["status"] == "used"


def test_a_newer_link_replaces_the_older_one(users):
    user = users["hr"]
    _ask(user.email, ip="10.0.4.1")
    first = _link(user)
    _ask(user.email, ip="10.0.4.2")
    second = _link(user)
    assert first != second
    assert _confirm(*first).data["code"] == "used"
    assert _confirm(*second).status_code == 200


def test_links_expire_after_30_minutes(users):
    user = users["employee"]
    _ask(user.email)
    uid, token = _link(user)
    check = APIClient().get(f"/api/auth/password-reset/check?uid={uid}&token={token}")
    assert check.status_code == 200 and check.data["status"] == "ok"
    PasswordToken.objects.filter(user=user).update(expires_at=timezone.now() - timedelta(seconds=1))
    resp = _confirm(uid, token)
    assert resp.status_code == 400 and resp.data["code"] == "expired"
    assert "30 minutes" in resp.data["detail"]
    assert not User.objects.get(pk=user.pk).check_password(NEW)


def test_tampered_links_are_refused(users):
    user, other = users["candidate"], users["recruiter"]
    _ask(user.email)
    uid, token = _link(user)
    other_uid = LINK.search(tokens.issue(other)).group(1)
    flipped = token[:-1] + ("A" if token[-1] != "A" else "B")
    for bad_uid, bad_token in [(uid, flipped), (other_uid, token), ("x", token), (uid, "-")]:
        resp = _confirm(bad_uid, bad_token)
        assert resp.status_code == 400 and resp.data["code"] == "invalid", (bad_uid, bad_token)
    assert _confirm(uid, token).status_code == 200  # the real link still works


def test_a_reset_signs_out_every_other_session(users):
    user = users["admin"]
    phone, ok = _login(user.email, PASSWORD)
    assert ok.status_code == 200
    _ask(user.email)
    assert _confirm(*_link(user)).status_code == 200
    assert phone.post("/api/auth/refresh").status_code == 401
    assert _login(user.email, PASSWORD)[1].status_code == 401


def test_the_new_password_must_follow_the_rules(users):
    user = users["candidate"]
    _ask(user.email)
    uid, token = _link(user)
    weak = _confirm(uid, token, password="password")
    assert weak.status_code == 400 and weak.data["password"]
    assert _confirm(uid, token).status_code == 200  # a failed attempt does not spend the link


def test_demo_accounts_cannot_reset_in_demo_mode(settings, make_user):
    settings.DEMO_MODE = True
    demo = make_user(Role.EMPLOYEE, email="employee@demo.example")
    assert _ask(demo.email).data["detail"] == RESET_SENT
    assert not EmailOutbox.objects.filter(to_email=demo.email).exists()
    uid, token = LINK.search(tokens.issue(demo)).groups()
    assert _confirm(uid, token).status_code == 403


def test_changing_the_password_from_profile_needs_the_current_one_and_emails(client_for, users):
    user = users["recruiter"]
    client = client_for("recruiter")
    wrong = client.post(
        "/api/profile/password", {"current_password": "nope-nope-1", "new_password": NEW}, format="json"
    )
    assert wrong.status_code == 400
    ok = client.post(
        "/api/profile/password", {"current_password": PASSWORD, "new_password": NEW}, format="json"
    )
    assert ok.status_code == 200
    assert EmailOutbox.objects.filter(to_email=user.email, kind="password_changed").exists()
    assert client_for("anonymous").post("/api/profile/password", {}, format="json").status_code in (401, 403)
