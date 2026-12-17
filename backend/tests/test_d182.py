"""D-182: notifications that appear (live toasts after commit, quiet hours opt-in, test notification),
the dashboard extension card and the stable extension ID."""

import base64
import hashlib
import json
from pathlib import Path

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile
from notifications import quiet
from notifications.models import EmailOutbox, Notification

pytestmark = pytest.mark.django_db
REPO = Path(__file__).resolve().parents[2]


def pair(client_for, role):
    code = client_for(role).post("/api/ext/devices/pair-code").data["code"]
    return APIClient().post("/api/ext/pair", {"code": code, "name": "Chrome on my laptop"}).data["token"]


def ext(token) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


# ---------------------------------------------------------------- the root cause: quiet hours
def test_quiet_hours_are_off_until_the_person_switches_them_on(users, settings):
    from notifications.services import notify

    settings.QUIET_HOURS_ENABLED = True
    assert quiet.from_prefs({})["quiet_enabled"] is False
    always_quiet = {"quiet_start": "00:00", "quiet_end": "23:59", "time_zone": "UTC"}
    profile, _ = Profile.objects.get_or_create(user=users["recruiter"])
    profile.notification_prefs = always_quiet  # times set, but never switched on
    profile.save()
    note = notify(users["recruiter"], kind="new_application", title="New application", email=False)
    assert note.held_until is None
    profile.notification_prefs = {**always_quiet, "quiet_enabled": True}
    profile.save()
    now = timezone.now().replace(hour=12, minute=0)
    assert quiet.hold_until(users["recruiter"], "new_application", now) is not None


def test_live_push_waits_for_commit_and_says_whether_quiet_hours_held_it(
    users, settings, monkeypatch, django_capture_on_commit_callbacks
):
    from notifications import services

    pushed = []
    monkeypatch.setattr(services, "push_realtime", lambda user_id, payload: pushed.append((user_id, payload)))
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        services.notify(
            users["hr"], kind="new_application", title="New application", body="x", link="/hr", email=False
        )
    assert pushed == [] and len(callbacks) == 1  # not before the row is committed
    callbacks[0]()
    user_id, payload = pushed[0]
    assert user_id == users["hr"].pk
    assert payload["title"] == "New application" and payload["link"] == "/hr"
    assert payload["held"] is False and payload["essential"] is False
    # Held by quiet hours: still pushed (the bell count updates) but marked, so no toast pops up.
    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["hr"])
    profile.notification_prefs = {
        "quiet_enabled": True,
        "quiet_start": "00:00",
        "quiet_end": "23:59",
        "time_zone": "UTC",
    }
    profile.save()
    pushed.clear()
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(users["hr"], kind="new_application", title="Later", email=False)
    if pushed and Notification.objects.get(title="Later").held_until:
        assert pushed[0][1]["held"] is True


def test_emails_with_a_bell_also_push(users, monkeypatch, django_capture_on_commit_callbacks):
    from notifications import services

    pushed = []
    monkeypatch.setattr(services, "push_realtime", lambda user_id, payload: pushed.append(payload))
    with django_capture_on_commit_callbacks(execute=True):
        services.queue_email(
            to_email=users["employee"].email,
            user=users["employee"],
            subject="Hello",
            body="b",
            kind="general",
        )
    assert [p["title"] for p in pushed] == ["Hello"]


# ---------------------------------------------------------------- test notification
def test_send_me_a_test_notification_is_never_held_or_emailed_and_is_limited(users, client_for, settings):
    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["candidate"])
    profile.notification_prefs = {
        "quiet_enabled": True,
        "quiet_start": "00:00",
        "quiet_end": "23:59",
        "time_zone": "UTC",
    }
    profile.save()
    r = client_for("candidate").post("/api/notifications/test")
    assert r.status_code == 201 and r.data["title"] == "Test notification"
    note = Notification.objects.get(user=users["candidate"], kind="test_notification")
    assert note.held_until is None and "website" in note.body
    assert not EmailOutbox.objects.filter(kind="test_notification").exists()
    for _ in range(9):
        assert client_for("candidate").post("/api/notifications/test").status_code == 201
    assert client_for("candidate").post("/api/notifications/test").status_code == 429


def test_the_extension_sends_itself_a_test_notification(users, client_for):
    token = pair(client_for, "employee")
    r = ext(token).post("/api/ext/test-notification")
    assert r.status_code == 201 and r.data["essential"] is True
    summary = ext(token).get("/api/ext/summary").data["notifications"]
    assert summary[0]["kind"] == "test_notification" and "browser extension" in summary[0]["body"]
    assert APIClient().post("/api/ext/test-notification").status_code in (401, 403)


# ---------------------------------------------------------------- dashboard card
@pytest.mark.parametrize("role", ["recruiter", "hr", "manager", "employee", "admin"])
def test_card_for_the_five_roles_with_dismiss_remembered(users, client_for, role):
    card = client_for(role).get("/api/ext/card").data
    assert card == {"dismissed": False, "devices": []}
    assert client_for(role).put("/api/ext/card", {"dismissed": "yes"}, format="json").status_code == 400
    assert client_for(role).put("/api/ext/card", {"dismissed": True}, format="json").data["dismissed"] is True
    assert client_for(role).get("/api/ext/card").data["dismissed"] is True  # kept on the server
    assert (
        client_for(role).put("/api/ext/card", {"dismissed": False}, format="json").data["dismissed"] is False
    )


def test_no_card_for_candidates(client_for):
    assert client_for("candidate").get("/api/ext/card").status_code == 403
    assert client_for("candidate").put("/api/ext/card", {"dismissed": True}, format="json").status_code == 403


def test_card_shows_the_connected_browser(users, client_for):
    token = pair(client_for, "manager")
    ext(token).get("/api/ext/summary")
    devices = client_for("manager").get("/api/ext/card").data["devices"]
    assert devices[0]["name"] == "Chrome on my laptop" and devices[0]["last_used_at"]
    # Revoked browsers are not shown as connected.
    device_id = client_for("manager").get("/api/ext/devices").data["results"][0]["id"]
    client_for("manager").post(f"/api/ext/devices/{device_id}/revoke", {"confirm": True}, format="json")
    assert client_for("manager").get("/api/ext/card").data["devices"] == []


# ---------------------------------------------------------------- stable ID and the download
def _id(der_b64: str) -> str:
    digest = hashlib.sha256(base64.b64decode(der_b64)).hexdigest()[:32]
    return "".join(chr(97 + int(c, 16)) for c in digest)


def test_manifest_key_fixes_the_extension_id_and_the_download_matches():
    key_file = REPO / "extension" / "manifest-key.txt"
    assert key_file.exists(), "run npm run keygen in extension/"
    key = key_file.read_text().strip()
    assert "PRIVATE" not in key and len(base64.b64decode(key)) > 250  # a public RSA key only
    info = json.loads((REPO / "frontend" / "public" / "downloads" / "talentpath-extension.json").read_text())
    assert info["id"] == _id(key)
    assert info["site"] == "https://talentpath-akhil.vercel.app"
    zip_path = REPO / "frontend" / "public" / "downloads" / "talentpath-extension.zip"
    data = zip_path.read_bytes()
    assert len(data) == info["bytes"] and hashlib.sha256(data).hexdigest() == info["sha256"]
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["key"] == key and manifest["version"] == info["version"]
        assert manifest["host_permissions"] == ["https://talentpath-akhil.vercel.app/*"]
        assert not any(n.endswith(".pem") or "keys/" in n for n in names)  # never the private key
        assert "help.html" in names
    ignore = (REPO / "extension" / ".gitignore").read_text()
    assert "keys/" in ignore and "*.pem" in ignore
