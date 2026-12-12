"""Resend invite (admin) and the read-only people_report command."""

from io import StringIO

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import Role
from core.models import AuditLog
from notifications.models import EmailOutbox

pytestmark = pytest.mark.django_db


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def invited(make_user, role=Role.HR, email="new.hr@corp.test"):
    user = make_user(role, email=email)
    user.set_unusable_password()
    user.save(update_fields=["password"])
    return user


def resend(actor, person, confirm=True):
    body = {"confirm": True} if confirm else {}
    return as_user(actor).post(f"/api/people/{person.id}/resend-invite", body, format="json")


def test_admin_resends_a_pending_invite_with_a_fresh_link(users, make_user):
    person = invited(make_user)
    response = resend(users["admin"], person)
    assert response.status_code == 200, response.data
    mail = EmailOutbox.objects.filter(to_email=person.email, kind="staff_invite").latest("created_at")
    assert "http" in mail.body
    assert AuditLog.objects.filter(action="people.invite_resent", target_id=str(person.pk)).exists()


def test_resend_needs_confirmation(users, make_user):
    person = invited(make_user)
    assert resend(users["admin"], person, confirm=False).status_code == 400
    assert not EmailOutbox.objects.filter(to_email=person.email, kind="staff_invite").exists()


def test_resend_is_refused_for_accepted_deactivated_and_candidate_accounts(users, make_user):
    accepted = make_user(Role.RECRUITER, email="accepted@corp.test")
    gone = invited(make_user, Role.MANAGER, "gone@corp.test")
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    candidate = invited(make_user, Role.CANDIDATE, "cand@corp.test")
    for person in (accepted, gone, candidate):
        assert resend(users["admin"], person).status_code == 400, person.email
    assert not EmailOutbox.objects.filter(kind="staff_invite").exists()


@pytest.mark.parametrize("role", ["hr", "recruiter", "manager", "employee", "candidate"])
def test_only_admin_can_resend(users, make_user, role):
    person = invited(make_user)
    assert resend(users[role], person).status_code == 403


def test_people_report_shows_status_and_dropdowns_without_secrets(users, make_user):
    person = invited(make_user, Role.HR, "pending.hr@corp.test")
    make_user(Role.MANAGER, email="ready.manager@corp.test")
    out = StringIO()
    call_command("people_report", stdout=out)
    text = out.getvalue()
    assert "pending.hr@corp.test" in text and "Invite pending" in text
    assert "not choosable yet in HR contact" in text
    assert "ready.manager@corp.test" in text and "can be chosen in: Hiring manager" in text
    assert person.password not in text
    assert "token" not in text.lower()
