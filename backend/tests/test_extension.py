"""D-175: browser extension pairing, device tokens, scopes, CORS and quick actions (allowed and denied)."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from core.models import AuditLog
from extension import tokens
from extension.auth import FORBIDDEN_ACTIONS, ExtensionAccess
from extension.models import DeviceToken, PairingCode

pytestmark = pytest.mark.django_db


def pair(client_for, role, name="Chrome on test laptop"):
    code = client_for(role).post("/api/ext/devices/pair-code").data["code"]
    response = APIClient().post("/api/ext/pair", {"code": code, "name": name})
    assert response.status_code == 201, response.data
    return response.data["token"], response.data


def ext(token) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


# ---------------------------------------------------------------- pairing
def test_pairing_code_is_six_digits_valid_five_minutes_and_gives_a_hashed_named_token(users, client_for):
    response = client_for("recruiter").post("/api/ext/devices/pair-code")
    assert response.status_code == 201
    code = response.data["code"]
    assert len(code) == 6 and code.isdigit() and response.data["minutes"] == 5
    row = PairingCode.objects.get(user=users["recruiter"])
    assert row.code_hash != code and code not in row.code_hash
    assert timedelta(minutes=4) < row.expires_at - timezone.now() <= timedelta(minutes=5)
    answer = APIClient().post("/api/ext/pair", {"code": code, "name": "Chrome on Akhil's laptop"})
    assert answer.status_code == 201
    raw = answer.data["token"]
    assert raw.startswith("tpx_") and len(raw) > 40
    token = DeviceToken.objects.get(user=users["recruiter"])
    assert token.token_hash == tokens.digest(raw) and raw not in token.token_hash
    assert token.name == "Chrome on Akhil's laptop" and token.prefix == raw[:8]
    assert sorted(token.scopes) == ["actions", "leads", "messages", "notifications"]  # recruiter: + leads
    assert timedelta(days=89) < token.expires_at - timezone.now() <= timedelta(days=90)
    devices = client_for("recruiter").get("/api/ext/devices").data["results"]
    assert (
        devices[0]["name"] == "Chrome on Akhil's laptop"
        and devices[0]["active"]
        and "token" not in devices[0]
    )


def test_a_code_works_once(client_for):
    code = client_for("hr").post("/api/ext/devices/pair-code").data["code"]
    assert APIClient().post("/api/ext/pair", {"code": code, "name": "A"}).status_code == 201
    again = APIClient().post("/api/ext/pair", {"code": code, "name": "B"})
    assert again.status_code == 400 and DeviceToken.objects.count() == 1


def test_an_expired_code_and_a_replaced_code_are_refused(users, client_for):
    first = client_for("manager").post("/api/ext/devices/pair-code").data["code"]
    second = client_for("manager").post("/api/ext/devices/pair-code").data["code"]
    assert APIClient().post("/api/ext/pair", {"code": first, "name": "x"}).status_code == 400  # replaced
    PairingCode.objects.filter(user=users["manager"]).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert APIClient().post("/api/ext/pair", {"code": second, "name": "x"}).status_code == 400  # expired


def test_code_creation_and_exchange_are_rate_limited(client_for):
    for _ in range(tokens.PAIR_CODES_PER_HOUR):
        assert client_for("employee").post("/api/ext/devices/pair-code").status_code == 201
    assert client_for("employee").post("/api/ext/devices/pair-code").status_code == 429
    statuses = [
        APIClient().post("/api/ext/pair", {"code": "000000", "name": "x"}).status_code for _ in range(11)
    ]
    assert statuses[-1] == 429  # per address


def test_many_wrong_codes_pause_pairing_for_everyone(client_for):
    code = client_for("admin").post("/api/ext/devices/pair-code").data["code"]
    cache.set("ext:pair:failed", tokens.FAILED_LIMIT, 300)
    assert APIClient().post("/api/ext/pair", {"code": code, "name": "x"}).status_code == 429
    cache.delete("ext:pair:failed")
    assert APIClient().post("/api/ext/pair", {"code": code, "name": "x"}).status_code == 201


def test_candidates_cannot_pair(users, client_for):
    assert client_for("candidate").post("/api/ext/devices/pair-code").status_code == 403
    assert client_for("candidate").get("/api/ext/devices").status_code == 403
    # Even a code made for a candidate by some other route is refused at the exchange.
    PairingCode.objects.create(
        user=users["candidate"],
        code_hash=tokens.digest("123456"),
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    assert APIClient().post("/api/ext/pair", {"code": "123456", "name": "x"}).status_code == 403
    assert not DeviceToken.objects.exists()


# ---------------------------------------------------------------- tokens
def test_a_token_reads_the_summary_and_is_recorded(users, client_for):
    raw, _ = pair(client_for, "recruiter")
    response = ext(raw).get("/api/ext/summary")
    assert response.status_code == 200
    assert response.data["user"]["role"] == "recruiter" and "badge" in response.data
    token = DeviceToken.objects.get()
    assert token.last_used_at is not None
    actions = set(AuditLog.objects.filter(actor=users["recruiter"]).values_list("action", flat=True))
    assert {"ext.pair_code", "ext.paired", "ext.token_used"} <= actions


@pytest.mark.parametrize(
    "spoil",
    [
        lambda t: DeviceToken.objects.filter(pk=t.pk).update(revoked_at=timezone.now()),
        lambda t: DeviceToken.objects.filter(pk=t.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        ),
        lambda t: type(t.user).objects.filter(pk=t.user_id).update(is_active=False),
    ],
    ids=["revoked", "expired", "deactivated"],
)
def test_revoked_expired_or_deactivated_tokens_stop_working(client_for, spoil):
    raw, _ = pair(client_for, "hr")
    spoil(DeviceToken.objects.get())
    assert ext(raw).get("/api/ext/summary").status_code == 401


def test_wrong_and_missing_tokens_are_refused(client_for):
    pair(client_for, "hr")
    assert ext("tpx_not-a-real-token").get("/api/ext/summary").status_code == 401
    assert APIClient().get("/api/ext/summary").status_code in (401, 403)


def test_revoke_from_the_profile_and_sign_out_from_the_extension(users, client_for):
    raw, data = pair(client_for, "manager")
    other, other_data = pair(client_for, "manager", name="Edge at home")
    denied = client_for("manager").post(f"/api/ext/devices/{data['device']['id']}/revoke")
    assert denied.status_code == 400  # confirm=true needed
    ok = client_for("manager").post(f"/api/ext/devices/{data['device']['id']}/revoke", {"confirm": True})
    assert ok.status_code == 200 and ok.data["active"] is False
    assert ext(raw).get("/api/ext/summary").status_code == 401
    assert ext(other).post("/api/ext/signout").status_code == 200
    assert ext(other).get("/api/ext/summary").status_code == 401
    revoked = AuditLog.objects.filter(action="ext.revoked").values_list("meta", flat=True)
    assert sorted(m["via"] for m in revoked) == ["extension", "profile"]
    # Someone else's device cannot be revoked (404, not 403: its existence is not confirmed).
    third, third_data = pair(client_for, "hr")
    assert (
        client_for("manager")
        .post(f"/api/ext/devices/{third_data['device']['id']}/revoke", {"confirm": True})
        .status_code
        == 404
    )


def test_scopes_are_enforced_on_every_extension_endpoint(client_for):
    raw, _ = pair(client_for, "recruiter")
    token = DeviceToken.objects.get()
    token.scopes = ["notifications"]
    token.save()
    client = ext(raw)
    assert client.get("/api/ext/summary").status_code == 200
    assert client.get("/api/ext/actions").status_code == 403
    assert client.post("/api/ext/leads", {"url": "https://example.com"}).status_code == 403
    assert client.get("/api/messages/threads").status_code == 403
    assert client.get("/api/messages/recipients").status_code == 403
    token.scopes = ["actions"]
    token.save()
    assert client.get("/api/ext/summary").status_code == 403
    assert client.get("/api/ext/actions").status_code == 200
    # The website (cookie) is not limited by token scopes.
    assert client_for("recruiter").get("/api/messages/threads").status_code == 200


def test_a_token_never_reaches_user_management_payroll_finalisation_or_role_changes(users, client_for):
    raw, _ = pair(client_for, "admin")
    client = ext(raw)
    for method, path in [
        ("get", "/api/users"),
        ("post", "/api/users"),
        ("patch", f"/api/users/{users['employee'].id}"),
        ("post", "/api/people/reporting-manager"),
        ("post", "/api/payroll/runs/00000000-0000-0000-0000-000000000001/finalise"),
        ("get", "/api/ext/devices"),
        ("post", "/api/ext/devices/pair-code"),
    ]:
        response = getattr(client, method)(path, {})
        assert response.status_code in (401, 403, 404), (path, response.status_code)
        assert response.status_code != 200
    users["employee"].refresh_from_db()
    assert users["employee"].role == Role.EMPLOYEE


def _token_views():
    def walk(patterns, prefix=""):
        for p in patterns:
            if hasattr(p, "url_patterns"):
                yield from walk(p.url_patterns, prefix + str(p.pattern))
            else:
                view = getattr(p.callback, "view_class", None)
                if view is not None:
                    yield prefix + str(p.pattern), view

    return [
        (path, view) for path, view in walk(get_resolver().url_patterns) if issubclass(view, ExtensionAccess)
    ]


def test_every_token_enabled_view_has_a_scope_and_no_forbidden_action():
    views = _token_views()
    assert len(views) >= 10
    for path, view in views:
        assert view.device_scope, path
        actions = set((getattr(view, "policy_actions", None) or {}).values()) | {
            getattr(view, "policy_action", None)
        }
        actions.discard(None)
        assert actions and not actions & FORBIDDEN_ACTIONS, path


# ---------------------------------------------------------------- CORS
@pytest.mark.parametrize(
    ("origin", "path", "allowed"),
    [
        ("chrome-extension://abcdefghijklmnop", "/api/ext/summary", True),
        ("chrome-extension://abcdefghijklmnop", "/api/messages/threads", True),
        ("chrome-extension://someoneelse", "/api/ext/summary", False),
        ("https://evil.example", "/api/ext/summary", False),
        ("chrome-extension://abcdefghijklmnop", "/api/users", False),
    ],
)
def test_cors_answers_only_the_configured_extension_on_the_extension_api(settings, origin, path, allowed):
    settings.EXTENSION_ID = "abcdefghijklmnop"
    response = APIClient().options(
        path,
        HTTP_ORIGIN=origin,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization",
    )
    if allowed:
        assert response.status_code == 204
        assert response["Access-Control-Allow-Origin"] == origin
        assert "Authorization" in response["Access-Control-Allow-Headers"]
    else:
        assert "Access-Control-Allow-Origin" not in response
    assert "Access-Control-Allow-Credentials" not in response  # never cookies


# ---------------------------------------------------------------- quick actions
def test_recruiter_quick_actions_need_confirmation_and_a_reason(users, client_for, application):
    from applications.models import ApplicationStatus as S

    raw, _ = pair(client_for, "recruiter")
    client = ext(raw)
    sections = client.get("/api/ext/actions").data["sections"]
    item = sections[0]["items"][0]
    assert item["id"] == str(application.id) and {a["key"] for a in item["actions"]} == {
        "shortlist",
        "reject",
    }
    assert item["open_url"].startswith("/recruiter/jobs/")
    url = f"/api/ext/actions/application/{application.id}"
    assert client.post(url, {"action": "shortlist"}).status_code == 400  # no confirm
    assert client.post(url, {"action": "reject", "confirm": True}).status_code == 400  # no reason
    application.refresh_from_db()
    assert application.status == S.APPLIED
    done = client.post(url, {"action": "reject", "reason": "skills_gap", "confirm": True})
    assert done.status_code == 200
    application.refresh_from_db()
    assert application.status == S.REJECTED and application.rejection_reason == "skills_gap"
    entry = AuditLog.objects.filter(action="ext.action").latest("created_at")
    assert entry.meta["via"] == "extension" and entry.meta["policy"] == "applications.status"


def test_quick_actions_respect_role_and_scope(users, client_for, application, make_job, make_user, apply_as):
    other_recruiter = make_user(Role.RECRUITER)
    other_job = make_job(owner=other_recruiter, title="Data Engineer")
    theirs = apply_as(make_user(Role.CANDIDATE), other_job)
    raw, _ = pair(client_for, "recruiter")
    assert (
        ext(raw)
        .post(f"/api/ext/actions/application/{theirs.id}", {"action": "shortlist", "confirm": True})
        .status_code
        == 404
    )
    manager, _ = pair(client_for, "manager")
    url = f"/api/ext/actions/application/{application.id}"
    assert ext(manager).post(url, {"action": "shortlist", "confirm": True}).status_code == 403
    employee, _ = pair(client_for, "employee")
    assert ext(employee).post(url, {"action": "shortlist", "confirm": True}).status_code == 403
    assert (
        ext(raw).post("/api/ext/actions/payroll_run/abc", {"action": "finalise", "confirm": True}).status_code
        == 404
    )


def test_manager_approves_leave_from_the_extension_but_never_their_own(users, client_for, team):
    from hr import leave as engine
    from hr.models import LeaveStatus
    from interviews.timeutil import today_ist

    start = today_ist(timezone.now()) + timedelta(days=21)
    while start.isoweekday() > 5:
        start += timedelta(days=1)
    leave = engine.apply(team["me"], users["employee"], {"leave_type": "lop", "start": start.isoformat()})
    raw, _ = pair(client_for, "manager")
    sections = {s["key"]: s for s in ext(raw).get("/api/ext/actions").data["sections"]}
    assert str(leave.id) in [i["id"] for i in sections["leave"]["items"]]
    assert "team_today" in sections
    url = f"/api/ext/actions/leave/{leave.id}"
    assert ext(raw).post(url, {"action": "reject", "confirm": True}).status_code == 400  # note needed
    assert ext(raw).post(url, {"action": "approve", "confirm": True}).status_code == 200
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.APPROVED
    own = engine.apply(
        team["boss"],
        users["manager"],
        {"leave_type": "lop", "start": (start + timedelta(days=7)).isoformat()},
    )
    response = ext(raw).post(f"/api/ext/actions/leave/{own.id}", {"action": "approve", "confirm": True})
    assert response.status_code in (403, 404)


def test_employee_checks_in_and_out_and_sees_balance(users, client_for, team):
    from hr import attendance

    raw, _ = pair(client_for, "employee")
    sections = {s["key"]: s for s in ext(raw).get("/api/ext/actions").data["sections"]}
    assert {"attendance", "leave_balance", "payslip"} <= set(sections)
    url = f"/api/ext/actions/attendance/{team['me'].id}"
    assert ext(raw).post(url, {"action": "check_in_remote", "confirm": True}).status_code == 200
    assert attendance.today_record(team["me"]).mode == "remote"
    assert ext(raw).post(url, {"action": "check_out", "confirm": True}).status_code == 200
    # Someone else's attendance: not found.
    assert (
        ext(raw)
        .post(f"/api/ext/actions/attendance/{team['junior'].id}", {"action": "check_out", "confirm": True})
        .status_code
        == 404
    )


def test_admin_retries_a_failed_email_but_invites_stay_read_only(users, client_for, make_user):
    from notifications.models import EmailOutbox, EmailStatus

    failed = EmailOutbox.objects.create(
        to_email="someone@test.example",
        kind="test_email",
        subject="Hello",
        body="x",
        status=EmailStatus.FAILED,
        attempts=4,
    )
    invited = make_user(Role.RECRUITER)
    invited.set_unusable_password()
    invited.save()
    raw, _ = pair(client_for, "admin")
    sections = {s["key"]: s for s in ext(raw).get("/api/ext/actions").data["sections"]}
    assert [i["id"] for i in sections["failed_emails"]["items"]] == [str(failed.id)]
    invite = next(i for i in sections["invites"]["items"] if i["id"] == str(invited.id))
    assert invite["actions"] == []  # user management is website-only
    assert (
        ext(raw).post(f"/api/ext/actions/email/{failed.id}", {"action": "retry", "confirm": True}).status_code
        == 200
    )
    failed.refresh_from_db()
    assert failed.status == EmailStatus.SENT
    hr, _ = pair(client_for, "hr")
    again = EmailOutbox.objects.create(
        to_email="x@test.example", kind="test_email", subject="x", body="x", status=EmailStatus.FAILED
    )
    assert (
        ext(hr).post(f"/api/ext/actions/email/{again.id}", {"action": "retry", "confirm": True}).status_code
        == 403
    )


def test_sourcing_leads_save_only_url_title_and_note(users, client_for):
    raw, _ = pair(client_for, "recruiter")
    saved = ext(raw).post(
        "/api/ext/leads",
        {
            "url": "https://www.example.com/in/someone",
            "title": "  A  profile  ",
            "note": "Strong Django work",
        },
    )
    assert saved.status_code == 201 and saved.data["title"] == "A profile"
    from extension.models import SourcingLead

    lead = SourcingLead.objects.get()
    # Only these fields exist on a lead: no page text, HTML, emails or phone numbers from the page.
    assert {f.name for f in SourcingLead._meta.get_fields()} == {
        "id",
        "created_by",
        "job",
        "url",
        "url_key",
        "title",
        "note",
        "status",
        "invited_at",
        "created_at",
        "updated_at",
    }
    assert lead.status == "new" and lead.job is None and lead.created_by == users["recruiter"]
    assert ext(raw).post("/api/ext/leads", {"url": "javascript:alert(1)"}).status_code == 400
    assert client_for("recruiter").get("/api/ext/leads").data["results"][0]["note"] == "Strong Django work"
    hr, _ = pair(client_for, "hr")
    assert ext(hr).post("/api/ext/leads", {"url": "https://example.com/in/b"}).status_code == 201  # HR too
    for role in ("manager", "employee", "admin"):
        token, _ = pair(client_for, role)
        assert ext(token).post("/api/ext/leads", {"url": "https://example.com/in/c"}).status_code == 403


def test_notifications_are_marked_read_from_the_extension(users, client_for):
    from notifications.models import Notification

    note = Notification.objects.create(user=users["hr"], kind="test", title="One")
    Notification.objects.create(user=users["hr"], kind="test", title="Two")
    other = Notification.objects.create(user=users["manager"], kind="test", title="Not yours")
    raw, _ = pair(client_for, "hr")
    # Two notes plus "A browser extension was connected to your account" from pairing.
    assert ext(raw).get("/api/ext/summary").data["counts"]["unread"] == 3
    assert Notification.objects.filter(user=users["hr"], kind="extension_connected").count() == 1
    assert ext(raw).post("/api/ext/notifications/read", {"id": "nope"}).status_code == 400
    assert ext(raw).post("/api/ext/notifications/read", {"id": str(other.id)}).data["marked"] == 0
    assert ext(raw).post("/api/ext/notifications/read", {"id": str(note.id)}).data["marked"] == 1
    assert ext(raw).post("/api/ext/notifications/read", {"all": True}, format="json").data["marked"] == 2
    other.refresh_from_db()
    assert other.read_at is None
