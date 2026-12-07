"""Prompt 7: email delivery diagnosis and local queue worker, bootstrap_admin, and admin-only pages."""

import io
import json
import sys
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import CommandError, call_command
from rest_framework.test import APIClient

from accounts.models import Role, User
from applications.services import apply_to_job, move_application
from core.models import AuditLog
from notifications import apps as notification_apps
from notifications import delivery
from notifications.models import EmailOutbox, EmailStatus
from seeding.management.commands import bootstrap_admin

from .conftest import PASSWORD

SECRET = "abcd efgh ijkl mnop"
POLICY = json.loads((Path(__file__).resolve().parents[2] / "shared" / "policy.json").read_text())


def smtp(settings, **extra):
    values = {
        "EMAIL_PROVIDER": "smtp",
        "EMAIL_HOST_USER": "owner@gmail.test",
        "EMAIL_HOST_PASSWORD": SECRET,
        "EMAIL_FROM_ADDRESS": "owner@gmail.test",
        "EMAIL_ALLOWLIST": "",
        "EMAIL_MAX_PER_RECIPIENT_PER_HOUR": 50,
        "EMAIL_MAX_PER_HOUR": 500,
        "EMAIL_DAILY_CAP": 500,
        **extra,
    }
    for key, value in values.items():
        setattr(settings, key, value)


# ---------------------------------------------------------------- 3. email setup and the queue
def test_dotenv_loader_reads_a_file_saved_with_a_byte_order_mark(tmp_path, monkeypatch):
    from config import settings as config_settings

    (tmp_path / ".env").write_text("﻿P7_FIRST_KEY=one\nP7_SECOND=two\n", encoding="utf-8")
    monkeypatch.setattr(config_settings, "BASE_DIR", tmp_path)
    monkeypatch.setenv("DJANGO_LOAD_DOTENV", "1")
    monkeypatch.delenv("P7_FIRST_KEY", raising=False)
    monkeypatch.delenv("P7_SECOND", raising=False)
    try:
        assert config_settings._load_dotenv() is True
        import os

        assert os.environ["P7_FIRST_KEY"] == "one" and os.environ["P7_SECOND"] == "two"
    finally:
        import os

        os.environ.pop("P7_FIRST_KEY", None)
        os.environ.pop("P7_SECOND", None)


def test_config_report_says_set_or_missing_and_never_holds_a_secret(settings):
    smtp(settings, EMAIL_ALLOWLIST="someone@gmail.test")
    report = delivery.config_report()
    assert report["provider"] == "smtp"
    assert report["host_user"] == "set" and report["host_password"] == "set"
    assert report["from_matches_account"] is True and report["tls"] is True and report["port"] == 587
    assert report["allowlist_count"] == 1
    assert any("EMAIL_ALLOWLIST is set" in w for w in report["warnings"])
    text = json.dumps(report)
    assert SECRET not in text and SECRET.replace(" ", "") not in text
    assert "owner@gmail.test" not in text and "someone@gmail.test" not in text


def test_config_report_warns_when_the_sender_is_not_the_gmail_account(settings):
    smtp(settings, EMAIL_FROM_ADDRESS="no-reply@talentpath.in")
    report = delivery.config_report()
    assert report["from_matches_account"] is False
    assert any("EMAIL_FROM differs" in w for w in report["warnings"])


def test_send_test_email_reports_the_setup_without_values(settings, db):
    smtp(settings, EMAIL_ALLOWLIST="someone@gmail.test")
    out = io.StringIO()
    with mock.patch.object(delivery, "send_smtp"):
        with pytest.raises(CommandError, match="Not on EMAIL_ALLOWLIST"):
            call_command("send_test_email", "--to", "akhil@mailbox.in", stdout=out)
    printed = out.getvalue()
    assert "EMAIL_PROVIDER: smtp" in printed
    assert "EMAIL_HOST_USER: set" in printed and "EMAIL_HOST_PASSWORD: set" in printed
    assert "EMAIL_ALLOWLIST: 1" in printed
    assert SECRET not in printed and "owner@gmail.test" not in printed


def test_runserver_detection_only_in_the_serving_process():
    serving = notification_apps.serving_runserver
    assert serving(["manage.py", "runserver"], {"RUN_MAIN": "true"})
    assert serving(["manage.py", "runserver", "--noreload"], {})
    assert not serving(["manage.py", "runserver"], {})  # the autoreloader's parent
    assert not serving(["manage.py", "migrate"], {"RUN_MAIN": "true"})
    assert not serving(["pytest"], {})


def test_dev_worker_starts_once_and_only_when_enabled(settings, monkeypatch):
    monkeypatch.setattr(delivery, "_worker_started", False)
    started = []
    with mock.patch.object(delivery.threading, "Thread") as thread:
        thread.return_value.start.side_effect = lambda: started.append(1)
        settings.EMAIL_DEV_WORKER = False
        assert delivery.start_dev_worker() is False
        settings.EMAIL_DEV_WORKER = True
        assert delivery.start_dev_worker() is True
        assert delivery.start_dev_worker() is False  # already running
    assert started == [1]
    monkeypatch.setattr(delivery, "_worker_started", False)


def test_queued_emails_are_sent_by_the_worker_round(settings, db):
    """What the local worker does each round: a failed attempt that is due goes again."""
    smtp(settings)
    from notifications.services import queue_email

    email = queue_email(
        to_email="ravi.k@mailbox.in", kind="application_status", subject="Hi", body="x", schedule_send=False
    )
    with mock.patch.object(delivery, "send_smtp", side_effect=OSError("connection reset")):
        assert delivery.deliver(email.pk) == EmailStatus.QUEUED
    email.refresh_from_db()
    EmailOutbox.objects.filter(pk=email.pk).update(next_attempt_at=email.created_at)
    with mock.patch.object(delivery, "send_smtp") as send:
        assert delivery.retry_due() == 1
    send.assert_called_once()
    assert EmailOutbox.objects.get(pk=email.pk).status == EmailStatus.SENT


@pytest.mark.django_db
def test_every_main_flow_sends_a_real_email(
    settings, make_user, make_job, users, upload, pdf_bytes, django_capture_on_commit_callbacks
):
    """Registration, application, a stage change, password reset and a staff invite all reach the
    provider for a real address (sending is mocked; the background thread runs inline)."""
    smtp(settings)
    sent = []
    with (
        mock.patch.object(delivery, "_deliver_in_thread", side_effect=lambda pk: delivery.deliver(pk)),
        mock.patch.object(delivery, "send_smtp", side_effect=lambda e: sent.append((e.kind, e.to_email))),
        django_capture_on_commit_callbacks(execute=True),
    ):
        resp = APIClient().post(
            "/api/auth/register",
            {
                "full_name": "Asha Verma",
                "email": "asha.verma@mailbox.in",
                "password": "Sturdy-Pass-123",
                "accept_terms": "true",
                "resume": upload(pdf_bytes),
            },
            format="multipart",
        )
        assert resp.status_code == 201
        candidate = User.objects.get(email="asha.verma@mailbox.in")
        application = apply_to_job(candidate=candidate, job=make_job(), filename="cv.pdf", data=pdf_bytes)
        move_application(application, "shortlisted", users["recruiter"])
        assert (
            APIClient()
            .post("/api/auth/password-reset", {"email": candidate.email}, format="json")
            .status_code
            == 202
        )
        admin = APIClient()
        admin.post("/api/auth/login", {"email": users["admin"].email, "password": PASSWORD}, format="json")
        invite = admin.post(
            "/api/users",
            {"full_name": "Nisha Rao", "email": "nisha.rao@mailbox.in", "role": "hr"},
            format="json",
        )
        assert invite.status_code == 201
    kinds = {kind for kind, to in sent}
    assert {to for _, to in sent} >= {"asha.verma@mailbox.in", "nisha.rao@mailbox.in"}
    assert "password_reset" in kinds and "staff_invite" in kinds
    candidate_kinds = [kind for kind, to in sent if to == "asha.verma@mailbox.in"]
    assert len(candidate_kinds) >= 4, candidate_kinds  # welcome, application received, stage change, reset
    assert (
        not EmailOutbox.objects.exclude(status=EmailStatus.SENT)
        .filter(to_email__endswith="mailbox.in")
        .exists()
    )


# ---------------------------------------------------------------- 4. bootstrap_admin
class Terminal:
    """Stands in for the keyboard: answers for input() and getpass()."""

    def __init__(self, answers=(), passwords=()):
        self.answers, self.passwords = list(answers), list(passwords)
        self.prompts = []

    def input(self, prompt=""):
        self.prompts.append(prompt)
        return self.answers.pop(0)

    def getpass(self, prompt=""):
        self.prompts.append(prompt)
        return self.passwords.pop(0)


def run_bootstrap(terminal, *args, tty=True):
    out, err = io.StringIO(), io.StringIO()
    with (
        mock.patch.object(bootstrap_admin.Command, "input", staticmethod(terminal.input)),
        mock.patch.object(bootstrap_admin.Command, "getpass", staticmethod(terminal.getpass)),
        mock.patch.object(bootstrap_admin.Command, "interactive", lambda self: tty),
    ):
        call_command("bootstrap_admin", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


GOOD = "Lantern-Harbour-2026!"


@pytest.mark.django_db
def test_bootstrap_admin_creates_the_admin_with_a_hidden_prompt_and_audits():
    terminal = Terminal(answers=["Akhil Marepalli"], passwords=[GOOD, GOOD])
    out, _ = run_bootstrap(terminal, "--email", "Akhimarepalli666@gmail.com")
    user = User.objects.get(email="akhimarepalli666@gmail.com")
    assert user.role == Role.ADMIN and user.is_active and user.check_password(GOOD)
    assert "Admin account created" in out and GOOD not in out
    entry = AuditLog.objects.get(action="admin.bootstrap")
    assert entry.target_id == str(user.pk) and entry.meta["created"] is True
    assert GOOD not in json.dumps(entry.meta)
    assert (
        APIClient()
        .post("/api/auth/login", {"email": user.email, "password": GOOD}, format="json")
        .data["user"]["dashboard"]
        == "/admin"
    )


@pytest.mark.django_db
def test_bootstrap_admin_upgrades_an_existing_account_after_confirmation(make_user):
    person = make_user(Role.CANDIDATE, email="akhimarepalli666@gmail.com")
    run_bootstrap(Terminal(answers=["n"]), "--email", person.email)
    person.refresh_from_db()
    assert person.role == Role.CANDIDATE  # said no: nothing changed
    run_bootstrap(Terminal(answers=["y", "n"]), "--email", person.email)
    person.refresh_from_db()
    assert person.role == Role.ADMIN and person.check_password(PASSWORD)  # kept the old password
    entry = AuditLog.objects.get(action="admin.bootstrap")
    assert entry.meta == {"created": False, "previous_role": "candidate", "new_password": False}


@pytest.mark.django_db
def test_bootstrap_admin_enforces_the_password_rules_and_matching_entries():
    terminal = Terminal(
        answers=["Akhil Marepalli"], passwords=["short", "short", GOOD, "different-2026", GOOD, GOOD]
    )
    _, err = run_bootstrap(terminal, "--email", "akhil@mailbox.in")
    assert "too short" in err and "different" in err
    assert User.objects.get(email="akhil@mailbox.in").check_password(GOOD)


@pytest.mark.django_db
def test_bootstrap_admin_gives_up_after_three_bad_passwords():
    terminal = Terminal(answers=["Akhil Marepalli"], passwords=["password"] * 6)
    with pytest.raises(CommandError, match="Nothing was changed"):
        run_bootstrap(terminal, "--email", "akhil@mailbox.in")
    assert not User.objects.filter(email="akhil@mailbox.in").exists()


@pytest.mark.django_db
def test_bootstrap_admin_never_accepts_a_password_argument_or_environment_variable(monkeypatch):
    with pytest.raises(CommandError):  # argparse refuses the unknown option
        call_command("bootstrap_admin", "--email", "akhil@mailbox.in", "--password", GOOD)
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", GOOD)
    with pytest.raises(CommandError, match="Run this in a terminal"):
        run_bootstrap(Terminal(), "--email", "akhil@mailbox.in", tty=False)
    assert not User.objects.filter(email="akhil@mailbox.in").exists()
    source = Path(bootstrap_admin.__file__).read_text()
    assert "os.environ" not in source and 'add_argument("--password"' not in source


def test_bootstrap_admin_refuses_without_a_terminal_by_default(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert bootstrap_admin.Command().interactive() is False


# ---------------------------------------------------------------- admin pages
def test_only_admin_can_open_the_admin_pages_and_actions():
    admin_routes = {r: roles for r, roles in POLICY["routes"].items() if r.startswith("/admin")}
    assert admin_routes and all(roles == ["admin"] for roles in admin_routes.values())
    for name in ("users.list", "users.read", "users.create", "users.update", "audit.list", "outbox.list"):
        assert POLICY["actions"][name]["roles"] == ["admin"], name


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["candidate", "recruiter", "manager", "employee", "hr"])
def test_other_roles_are_refused_by_the_admin_api(client_for, role):
    client = client_for(role)
    for path in ("/api/users", "/api/audit", "/api/outbox"):
        assert client.get(path).status_code == 403, (role, path)


@pytest.mark.django_db
def test_admin_email_log_includes_the_setup_summary(client_for, settings):
    smtp(settings)
    data = client_for("admin").get("/api/outbox").data
    assert data["config"]["host_password"] == "set"
    assert SECRET not in json.dumps(data["config"])
