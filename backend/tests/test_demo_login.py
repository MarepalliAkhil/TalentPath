"""One-click demo sign-in (D-161): anonymous visitors and signed-in people can switch to any of the six
seeded demo accounts; a real account can never be reached; DEMO_LOGIN_ENABLED hides it; rate limited and
audited; HIRA's first-login tour is offered again."""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import TourState, TourStatus
from core.models import AuditLog
from tests.conftest import PASSWORD

ROLES = ("candidate", "recruiter", "manager", "employee", "hr", "admin")
on = override_settings(DEMO_MODE=True, DEMO_LOGIN_ENABLED=True)


@pytest.fixture
def demo_users(make_user):
    return {role: make_user(role, email=f"{role}@demo.example") for role in ROLES}


def demo_login(client, role, **extra):
    return client.post("/api/auth/demo-login", {"role": role, **extra}, format="json")


def signed_in(user):
    """A client signed in the real way (cookies), as the browser is."""
    client = APIClient()
    response = client.post("/api/auth/login", {"email": user.email, "password": PASSWORD}, format="json")
    assert response.status_code == 200, response.data
    return client


@pytest.mark.django_db
@on
@pytest.mark.parametrize("role", ROLES)
def test_anonymous_visitor_signs_in_to_each_demo_role(demo_users, role):
    client = APIClient()
    response = demo_login(client, role)
    assert response.status_code == 200
    assert response.data["user"]["email"] == f"{role}@demo.example"
    assert response.data["user"]["role"] == role
    assert "tp_access" in response.cookies and "tp_refresh" in response.cookies
    assert client.get("/api/auth/me").data["user"]["email"] == f"{role}@demo.example"
    log = AuditLog.objects.filter(action="auth.demo_login").latest("created_at")
    assert log.actor == demo_users[role] and log.meta.get("switched_from") == ""


@pytest.mark.django_db
@on
@pytest.mark.parametrize("role", ROLES)
def test_signed_in_person_is_signed_out_first_then_switched(demo_users, users, role):
    real = users["admin"]  # e.g. the owner's own admin account
    client = signed_in(real)
    old_refresh = client.cookies["tp_refresh"].value
    response = demo_login(client, role)
    assert response.status_code == 200, response.data
    assert response.data["user"]["email"] == f"{role}@demo.example"
    # The previous session was revoked, and both steps were audited.
    assert BlacklistedToken.objects.filter(token__jti=RefreshToken(old_refresh, verify=False)["jti"]).exists()
    logout = AuditLog.objects.filter(action="auth.logout", actor=real).latest("created_at")
    assert logout.meta.get("reason") == "demo_switch"
    log = AuditLog.objects.filter(action="auth.demo_login").latest("created_at")
    assert log.meta.get("switched_from") == "admin"
    # The browser now holds the demo account, never the real one.
    assert client.get("/api/auth/me").data["user"]["email"] == f"{role}@demo.example"
    real.refresh_from_db()
    assert real.is_active and real.email.endswith("@test.example")


@pytest.mark.django_db
@on
def test_switching_between_demo_roles(demo_users):
    client = APIClient()
    assert demo_login(client, "hr").status_code == 200
    assert demo_login(client, "candidate").status_code == 200
    assert client.get("/api/auth/me").data["user"]["role"] == "candidate"


@pytest.mark.django_db
@on
def test_never_signs_in_to_a_real_account(demo_users, users):
    client = APIClient()
    # Extra fields are ignored: the role alone picks one of the six fixed demo addresses.
    response = demo_login(client, "admin", email=users["admin"].email, user_id=str(users["admin"].id))
    assert response.status_code == 200 and response.data["user"]["email"] == "admin@demo.example"
    assert client.post("/api/auth/demo-login", {"email": users["hr"].email}, format="json").status_code == 400
    assert demo_login(APIClient(), "superuser").status_code == 400


@pytest.mark.django_db
@on
def test_missing_demo_account_is_refused_not_replaced(users):
    # No demo accounts at all: a real account with the same role is never used instead.
    response = demo_login(APIClient(), "recruiter")
    assert response.status_code == 409 and response.data["code"] == "demo_accounts_missing"
    config = APIClient().get("/api/demo/config").data
    assert config["demo_login"] is True and all(a["ready"] is False for a in config["accounts"])
    from seeding.demo_status import demo_status

    assert demo_status()["try_accounts_missing"] == list(ROLES)


@pytest.mark.django_db
@on
def test_demo_address_with_the_wrong_role_is_refused(make_user):
    make_user("candidate", email="hr@demo.example")
    assert demo_login(APIClient(), "hr").status_code == 409


@pytest.mark.django_db
def test_disabled_setting_hides_buttons_and_refuses(demo_users):
    with override_settings(DEMO_MODE=True, DEMO_LOGIN_ENABLED=False):
        config = APIClient().get("/api/demo/config").data
        assert config["demo_mode"] is True and config["demo_login"] is False and config["accounts"] == []
        assert demo_login(APIClient(), "hr").status_code == 404
    # The demo restrictions need demo mode, so DEMO_LOGIN_ENABLED alone is not enough.
    with override_settings(DEMO_MODE=False, DEMO_LOGIN_ENABLED=True):
        assert APIClient().get("/api/demo/config").data["demo_login"] is False
        assert demo_login(APIClient(), "hr").status_code == 404


@pytest.mark.django_db
@on
def test_rate_limited(demo_users):
    client = APIClient()  # 30 an hour per IP by default (THROTTLE_DEMO_LOGIN)
    codes = [demo_login(client, "candidate").status_code for _ in range(31)]
    assert set(codes[:30]) == {200}
    assert codes[30] == 429


@pytest.mark.django_db
@on
def test_tour_is_offered_again_and_restrictions_stay(demo_users):
    TourState.objects.create(user=demo_users["hr"], role="hr", status=TourStatus.COMPLETED, step=3)
    client = APIClient()
    assert demo_login(client, "hr").status_code == 200
    assert client.get("/api/tour").data["offer"] is True
    change = client.post(
        "/api/profile/password",
        {"current_password": PASSWORD, "new_password": "Another-Horse-43!"},
        format="json",
    )
    assert change.status_code == 403 and "Demo accounts" in str(change.data)
