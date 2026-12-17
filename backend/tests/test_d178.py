"""D-178: pairing v2 (attempt limits per address, renewal, approximate browser, the connected-device
email), quiet hours and the Morning summary, sourcing leads, messaging rules, inbound email, and
email activity from the provider's events webhook. Allowed and denied paths."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Role
from core.models import AuditLog
from extension import tokens
from extension.models import DeviceToken, SourcingLead
from messaging.models import Thread
from notifications import quiet
from notifications.models import EmailEvent, EmailOutbox, EmailSuppression, Notification

pytestmark = pytest.mark.django_db
EVENTS_SECRET = "events-secret-for-tests-9876543210"
CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
EDGE_UA = CHROME_UA + " Edg/131.0.2903.70"


def code_for(client_for, role):
    return client_for(role).post("/api/ext/devices/pair-code").data["code"]


def pair(client_for, role, ua=CHROME_UA):
    response = APIClient().post(
        "/api/ext/pair", {"code": code_for(client_for, role), "name": "My laptop"}, HTTP_USER_AGENT=ua
    )
    assert response.status_code == 201, response.data
    return response.data["token"]


def ext(token) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


# ---------------------------------------------------------------- pairing v2
def test_five_wrong_codes_from_one_address_stop_that_address(client_for):
    good = code_for(client_for, "recruiter")
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(5):
        r = APIClient().post("/api/ext/pair", {"code": wrong, "name": "x"}, REMOTE_ADDR="10.0.0.5")
        assert r.status_code == 400
    blocked = APIClient().post("/api/ext/pair", {"code": good, "name": "x"}, REMOTE_ADDR="10.0.0.5")
    assert blocked.status_code == 429
    other = APIClient().post("/api/ext/pair", {"code": good, "name": "x"}, REMOTE_ADDR="10.0.0.6")
    assert other.status_code == 201  # another address is not affected


def test_pairing_records_the_browser_and_emails_a_revoke_link(users, client_for):
    pair(client_for, "manager", ua=EDGE_UA)
    token = DeviceToken.objects.get(user=users["manager"])
    assert token.browser == "Edge 131 on Windows"
    devices = client_for("manager").get("/api/ext/devices").data["results"]
    assert devices[0]["browser"] == "Edge 131 on Windows" and devices[0]["renew_due"] is False
    note = Notification.objects.get(user=users["manager"], kind="extension_connected")
    assert note.title == "A browser extension was connected to your account"
    assert note.link == "/profile#connected-devices"
    email = EmailOutbox.objects.get(to_email=users["manager"].email, kind="extension_connected")
    assert "/profile#connected-devices" in email.body and "revoke" in email.body.lower()
    assert AuditLog.objects.filter(action="ext.paired", actor=users["manager"]).exists()


def test_connected_device_email_is_never_held_or_switched_off(users, client_for, settings):
    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["hr"])
    profile.notification_prefs = {"team": False, **_quiet_now()}
    profile.save()
    pair(client_for, "hr")
    note = Notification.objects.get(user=users["hr"], kind="extension_connected")
    assert note.held_until is None  # an account email: never held by quiet hours
    assert EmailOutbox.objects.filter(to_email=users["hr"].email, kind="extension_connected").exists()


def test_renewal_swaps_the_token_only_near_expiry_and_is_audited(users, client_for):
    raw = pair(client_for, "employee")
    early = ext(raw).post("/api/ext/renew")
    assert early.status_code == 200 and early.data["renewed"] is False and "token" not in early.data
    token = DeviceToken.objects.get(user=users["employee"])
    DeviceToken.objects.filter(pk=token.pk).update(expires_at=timezone.now() + timedelta(days=5))
    assert ext(raw).get("/api/ext/summary").data["device"]["renew_due"] is True
    renewed = ext(raw).post("/api/ext/renew")
    assert renewed.data["renewed"] is True
    new = renewed.data["token"]
    assert new != raw and new.startswith("tpx_")
    assert ext(raw).get("/api/ext/summary").status_code == 401  # the old value stops at once
    assert ext(new).get("/api/ext/summary").status_code == 200
    token.refresh_from_db()
    assert token.expires_at - timezone.now() > timedelta(days=89) and token.renewed_at is not None
    assert token.token_hash == tokens.digest(new)
    assert AuditLog.objects.filter(action="ext.renewed", actor=users["employee"]).exists()
    # Renewing is the extension's own job; the website cannot renew with a cookie.
    assert client_for("employee").post("/api/ext/renew").status_code == 400


def test_leads_scope_only_for_recruiters_and_hr(users, client_for):
    for role, has_leads in (("recruiter", True), ("hr", True), ("manager", False), ("employee", False)):
        pair(client_for, role)
        token = DeviceToken.objects.get(user=users[role])
        assert ("leads" in token.scopes) is has_leads
        assert "notifications" in token.scopes and "actions" in token.scopes


def test_tokens_never_reach_pay_permission_or_ai_settings(client_for):
    from extension.auth import FORBIDDEN_ACTIONS

    for action in (
        "payroll.pay",
        "payroll.review",
        "payroll.config",
        "payroll.finalise",
        "users.update",
        "people.hiring_record_grant",
        "ai.settings",
        "org.manage",
    ):
        assert action in FORBIDDEN_ACTIONS
    raw = pair(client_for, "manager")
    # Not token-enabled views: the bearer token is not a login there.
    import uuid

    assert ext(raw).get("/api/payroll").status_code in (401, 403)
    assert ext(raw).post(f"/api/payroll/pay/{uuid.uuid4()}", {"in_hand": 1}).status_code in (401, 403)
    assert ext(raw).get("/api/users").status_code in (401, 403)


def test_cors_allows_the_dev_extension_only_in_debug(settings):
    settings.EXTENSION_ID = "a" * 32
    settings.EXTENSION_DEV_ID = "b" * 32
    settings.DEBUG = False
    dev = APIClient().options("/api/ext/summary", HTTP_ORIGIN=f"chrome-extension://{'b' * 32}")
    assert "Access-Control-Allow-Origin" not in dev
    settings.DEBUG = True
    dev = APIClient().options("/api/ext/summary", HTTP_ORIGIN=f"chrome-extension://{'b' * 32}")
    assert dev["Access-Control-Allow-Origin"] == f"chrome-extension://{'b' * 32}"
    assert "Access-Control-Allow-Credentials" not in dev  # the extension API uses no cookies


# ---------------------------------------------------------------- quiet hours and the Morning summary
def _quiet_now(zone="Asia/Kolkata"):
    """Quiet hours that started an hour ago and end in two hours (whatever the time now)."""
    local = timezone.now().astimezone(ZoneInfo(zone))
    return {
        "quiet_enabled": True,
        "quiet_start": (local - timedelta(hours=1)).strftime("%H:%M"),
        "quiet_end": (local + timedelta(hours=2)).strftime("%H:%M"),
        "time_zone": zone,
        "digest_time": "00:00",
    }


@pytest.mark.parametrize(
    ("zone", "local_time", "expected"),
    [
        ("Asia/Kolkata", "22:30", True),
        ("Asia/Kolkata", "07:59", True),
        ("Asia/Kolkata", "08:00", False),
        ("Asia/Kolkata", "20:59", False),
        ("America/New_York", "23:15", True),
        ("Europe/London", "12:00", False),
    ],
)
def test_quiet_hours_cross_midnight_in_the_persons_time_zone(zone, local_time, expected):
    conf = quiet.from_prefs({"time_zone": zone, "quiet_enabled": True})  # switched on (D-182: off by default)
    h, m = map(int, local_time.split(":"))
    now = datetime(2026, 12, 16, h, m, tzinfo=ZoneInfo(zone))
    assert quiet.in_quiet_hours(conf, now) is expected
    if expected:
        ends = quiet.quiet_ends_at(conf, now).astimezone(ZoneInfo(zone))
        assert ends.strftime("%H:%M") == "08:00" and ends > now


def test_defaults_are_9pm_to_8am_india_with_a_830_summary_switched_off():
    conf = quiet.from_prefs({})
    assert (conf["quiet_start"], conf["quiet_end"], conf["digest_time"], conf["time_zone"]) == (
        "21:00",
        "08:00",
        "08:30",
        "Asia/Kolkata",
    )
    # D-182: the window is ready but off until the person switches it on.
    assert conf["quiet_enabled"] is False and all(conf["desktop_types"].values())


def test_quiet_hours_hold_bell_and_non_essential_email_but_not_essential_ones(users, settings, client_for):
    from notifications.services import notify

    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["candidate"])
    profile.notification_prefs = _quiet_now()
    profile.save()
    held = notify(
        users["candidate"], kind="application_status", title="Stage update", body="x", link="/candidate"
    )
    urgent = notify(users["candidate"], kind="interview_reminder", title="Interview in 1 hour", body="y")
    offer_deadline = notify(users["candidate"], kind="offer_expired", title="Offer deadline", body="z")
    assert held.held_until is not None and held.held_until > timezone.now() + timedelta(minutes=90)
    assert urgent.held_until is None and offer_deadline.held_until is None
    bell = client_for("candidate").get("/api/notifications").data
    titles = [n["title"] for n in bell["results"]]
    assert "Stage update" not in titles and "Interview in 1 hour" in titles and bell["held_count"] == 1
    waiting = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="application_status")
    assert waiting.status == "queued" and waiting.next_attempt_at >= held.held_until - timedelta(seconds=1)
    from notifications.delivery import retry_due

    retry_due()
    waiting.refresh_from_db()
    assert waiting.status == "queued"  # not sent during quiet hours
    retry_due(now=held.held_until + timedelta(minutes=1))
    waiting.refresh_from_db()
    assert waiting.status == "sent"
    sent_now = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="interview_reminder")
    assert sent_now.status == "sent"  # essential: sent at once, not deferred
    # "Show now" releases them.
    assert client_for("candidate").post("/api/notifications/release").data["released"] == 1
    assert "Stage update" in [
        n["title"] for n in client_for("candidate").get("/api/notifications").data["results"]
    ]


def test_quiet_hours_off_or_switched_off_by_the_person_hold_nothing(users, settings):
    from notifications.services import notify

    profile, _ = Profile.objects.get_or_create(user=users["candidate"])
    profile.notification_prefs = _quiet_now()
    profile.save()
    settings.QUIET_HOURS_ENABLED = False
    assert notify(users["candidate"], kind="application_status", title="a").held_until is None
    settings.QUIET_HOURS_ENABLED = True
    profile.notification_prefs = {**_quiet_now(), "quiet_enabled": False}
    profile.save()
    assert notify(users["candidate"], kind="application_status", title="b").held_until is None


def test_morning_summary_counts_held_items_per_type_once(users, settings):
    from notifications.services import notify

    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["recruiter"])
    profile.notification_prefs = _quiet_now()
    profile.save()
    for _ in range(3):
        notify(users["recruiter"], kind="new_application", title="New application", email=False)
    notify(users["recruiter"], kind="thread_message", title="Message", email=False)
    held_until = Notification.objects.filter(user=users["recruiter"]).first().held_until
    assert quiet.send_digests(now=held_until - timedelta(minutes=5)) == 0  # still quiet
    assert quiet.send_digests(now=held_until + timedelta(minutes=1)) == 1
    summary = Notification.objects.get(user=users["recruiter"], kind="morning_summary")
    assert summary.title == "Morning summary"
    assert "3 new applications" in summary.body and "1 message" in summary.body
    assert summary.held_until is None
    assert quiet.send_digests(now=held_until + timedelta(minutes=10)) == 0  # once


def test_morning_summary_waits_for_the_digest_time(users, settings):
    from notifications.services import notify

    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["hr"])
    profile.notification_prefs = {**_quiet_now("UTC"), "digest_time": "23:59"}
    profile.save()
    note = notify(users["hr"], kind="document_review", title="Document to review", email=False)
    after_quiet = note.held_until + timedelta(minutes=1)
    expected = 1 if after_quiet.astimezone(ZoneInfo("UTC")).strftime("%H:%M") >= "23:59" else 0
    assert quiet.send_digests(now=after_quiet) == expected


def test_preferences_are_shared_by_the_profile_and_the_extension(users, client_for):
    raw = pair(client_for, "recruiter")
    got = ext(raw).get("/api/ext/preferences").data
    assert got["quiet_start"] == "21:00" and "applications" in got["type_labels"]
    saved = ext(raw).put(
        "/api/ext/preferences",
        {
            "quiet_start": "22:00",
            "digest_time": "09:15",
            "time_zone": "Europe/London",
            "desktop_types": {"payroll": False},
        },
        format="json",
    )
    assert saved.status_code == 200 and saved.data["desktop_types"]["payroll"] is False
    profile = client_for("recruiter").get("/api/profile").data["quiet_hours"]
    assert (profile["quiet_start"], profile["digest_time"], profile["time_zone"]) == (
        "22:00",
        "09:15",
        "Europe/London",
    )
    for bad in (
        {"quiet_start": "25:00"},
        {"time_zone": "Mars/Base"},
        {"desktop_types": {"nope": True}},
        {"quiet_enabled": "yes"},
    ):
        assert ext(raw).put("/api/ext/preferences", bad, format="json").status_code == 400
    # The website profile edits the same settings.
    r = client_for("recruiter").put(
        "/api/profile/notifications", {"quiet": {"quiet_enabled": False}}, format="json"
    )
    assert r.status_code == 200 and r.data["quiet_hours"]["quiet_enabled"] is False
    assert ext(raw).get("/api/ext/summary").data["preferences"]["quiet_enabled"] is False


def test_summary_groups_notifications_and_marks_essential_ones(users, client_for):
    from notifications.services import notify

    raw = pair(client_for, "recruiter")
    notify(users["recruiter"], kind="new_application", title="New application", email=False)
    notify(users["recruiter"], kind="interview_reminder", title="Interview soon", email=False)
    items = {n["title"]: n for n in ext(raw).get("/api/ext/summary").data["notifications"]}
    assert items["New application"]["group"] == "applications" and not items["New application"]["essential"]
    assert items["Interview soon"]["group"] == "interviews" and items["Interview soon"]["essential"]


# ---------------------------------------------------------------- sourcing leads
def test_leads_detect_duplicates_per_job_and_normalise_urls(users, client_for, open_job):
    raw = pair(client_for, "recruiter")
    first = ext(raw).post(
        "/api/ext/leads",
        {"url": "https://www.example.com/in/asha/?utm_source=x", "title": "Asha", "job": str(open_job.id)},
    )
    assert first.status_code == 201 and first.data["job"]["id"] == str(open_job.id)
    again = ext(raw).post("/api/ext/leads", {"url": "http://example.com/in/asha", "job": str(open_job.id)})
    assert (
        again.status_code == 200 and again.data["duplicate"] is True and again.data["id"] == first.data["id"]
    )
    other_job = ext(raw).post("/api/ext/leads", {"url": "https://example.com/in/asha"})
    assert other_job.status_code == 201  # the same person for no job (or another job) is a new lead
    assert SourcingLead.objects.count() == 2
    assert AuditLog.objects.filter(action="leads.saved").count() == 2


def test_leads_link_only_to_my_open_jobs_and_follow_scope(users, client_for, make_job, make_user):
    theirs = make_job(owner=make_user(Role.RECRUITER), title="Data Engineer")
    raw = pair(client_for, "recruiter")
    assert (
        ext(raw).post("/api/ext/leads", {"url": "https://example.com/a", "job": str(theirs.id)}).status_code
        == 400
    )
    other = make_user(Role.RECRUITER)
    lead = SourcingLead.objects.create(created_by=other, url="https://example.com/z", url_key="example.com/z")
    mine = client_for("recruiter").get("/api/ext/leads").data["results"]
    assert str(lead.id) not in [x["id"] for x in mine]
    assert (
        client_for("recruiter").patch(f"/api/ext/leads/{lead.id}", {"status": "contacted"}).status_code == 404
    )
    assert str(lead.id) in [x["id"] for x in client_for("hr").get("/api/ext/leads").data["results"]]
    for role in ("manager", "employee", "candidate", "admin"):
        assert client_for(role).get("/api/ext/leads").status_code == 403


def test_lead_status_and_invite_to_apply(users, client_for, open_job):
    lead = SourcingLead.objects.create(
        created_by=users["recruiter"], url="https://example.com/in/ravi", url_key="example.com/in/ravi"
    )
    recruiter = client_for("recruiter")
    assert recruiter.patch(f"/api/ext/leads/{lead.id}", {"status": "maybe"}).status_code == 400
    no_job = recruiter.post(
        f"/api/ext/leads/{lead.id}/invite", {"email": "ravi@example.com", "confirm": True}
    )
    assert no_job.status_code == 400  # the invitation needs a job link
    lead.job = open_job
    lead.save()
    assert (
        recruiter.post(f"/api/ext/leads/{lead.id}/invite", {"email": "ravi@example.com"}).status_code == 400
    )
    sent = recruiter.post(f"/api/ext/leads/{lead.id}/invite", {"email": "ravi@example.com", "confirm": True})
    assert sent.status_code == 200 and sent.data["status"] == "contacted" and sent.data["invited_at"]
    email = EmailOutbox.objects.get(kind="lead_invite")
    assert email.to_email == "ravi@example.com" and f"/jobs/{open_job.slug}" in email.body
    assert "Invitation to apply" in email.subject and "Talent Acquisition Team" in email.body
    log = AuditLog.objects.get(action="leads.invited")
    assert "ravi@example.com" not in json.dumps(log.meta)  # masked
    again = recruiter.post(f"/api/ext/leads/{lead.id}/invite", {"email": "ravi@example.com", "confirm": True})
    assert again.status_code == 400  # once a week at most
    assert (
        recruiter.patch(f"/api/ext/leads/{lead.id}", {"status": "not_a_fit"}).data["status_label"]
        == "Not a fit"
    )


def test_invite_refuses_an_address_that_bounced_or_opted_out(users, client_for, open_job):
    EmailSuppression.objects.create(address="gone@example.com", reason="hard_bounce")
    lead = SourcingLead.objects.create(
        created_by=users["recruiter"], job=open_job, url="https://example.com/x", url_key="example.com/x"
    )
    r = client_for("recruiter").post(
        f"/api/ext/leads/{lead.id}/invite", {"email": "gone@example.com", "confirm": True}
    )
    assert r.status_code == 400 and not EmailOutbox.objects.filter(kind="lead_invite").exists()


# ---------------------------------------------------------------- messaging rules
def test_hr_contacts_candidates_only_in_hr_stages(users, client_for, application):
    from applications.models import Application

    keys = [r["key"] for r in client_for("hr").get("/api/messages/recipients").data["results"]]
    assert f"application:{application.id}" not in keys
    r = client_for("hr").post("/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"})
    assert r.status_code == 403
    Application.objects.filter(pk=application.pk).update(status="hr_round")
    keys = [r["key"] for r in client_for("hr").get("/api/messages/recipients").data["results"]]
    assert f"application:{application.id}" in keys
    r = client_for("hr").post("/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"})
    assert r.status_code == 201


def test_employees_contact_their_manager_and_hr_contact(users, client_for, team):
    from hr.models import Employee

    Employee.objects.filter(pk=team["me"].pk).update(hr_contact=users["hr"])
    keys = {r["key"] for r in client_for("employee").get("/api/messages/recipients").data["results"]}
    assert keys == {f"employee:{team['boss'].id}", f"employee:{team['hr'].id}"}
    assert (
        client_for("employee")
        .post("/api/messages/threads", {"to": f"employee:{team['peers'][1].id}", "body": "Hi"})
        .status_code
        == 403
    )


def test_hiring_managers_read_candidate_threads_but_do_not_write(users, client_for, application, settings):
    from jobs.models import Job

    Job.objects.filter(pk=application.job_id).update(hiring_manager=users["manager"])
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"}
    )
    thread = Thread.objects.get()
    view = client_for("manager").get(f"/api/messages/threads/{thread.id}")
    assert view.status_code == 200 and view.data["can_reply"] is False
    assert client_for("manager").post(f"/api/messages/threads/{thread.id}", {"body": "x"}).status_code == 403


def test_admin_messages_any_user_and_the_candidate_sees_it(users, client_for):
    keys = {r["key"] for r in client_for("admin").get("/api/messages/recipients?q=").data["results"]}
    assert f"user:{users['candidate'].id}" in keys
    r = client_for("admin").post(
        "/api/messages/threads", {"to": f"user:{users['candidate'].id}", "body": "Hello"}
    )
    assert r.status_code == 201 and r.data["kind"] == "direct"
    mine = client_for("candidate").get("/api/messages/threads").data["results"]
    assert [t["id"] for t in mine] == [r.data["id"]]
    assert (
        client_for("recruiter")
        .post("/api/messages/threads", {"to": f"user:{users['candidate'].id}", "body": "x"})
        .status_code
        == 403
    )


def test_draft_with_hira_replies_from_the_thread_with_ai_off(users, client_for, application):
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"}
    )
    thread = Thread.objects.get()
    client_for("candidate").post(f"/api/messages/threads/{thread.id}", {"body": "Can we move it to Friday?"})
    draft = client_for("recruiter").post("/api/messages/draft", {"thread": str(thread.id)}).data
    assert draft["template"] == "general_reply" and draft["ai_generated"] is False and draft["sent"] is False
    assert draft["intent"] == "reschedule" and "different time" in draft["body"]
    assert thread.messages.count() == 2  # nothing sent


def test_message_bell_and_email_wait_for_quiet_hours(users, client_for, application, settings):
    settings.QUIET_HOURS_ENABLED = True
    profile, _ = Profile.objects.get_or_create(user=users["candidate"])
    profile.notification_prefs = _quiet_now()
    profile.save()
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"}
    )
    note = Notification.objects.get(user=users["candidate"], kind="thread_message")
    email = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="thread_message")
    assert note.held_until is not None and email.next_attempt_at >= note.held_until - timedelta(seconds=1)
    assert email.status == "queued"


# ---------------------------------------------------------------- email events and activity
def _events(payload, secret=EVENTS_SECRET):
    return APIClient().post(
        "/api/email/events",
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {secret}",
    )


@pytest.fixture
def sent_message(settings, users, client_for, application):
    settings.EMAIL_EVENTS_SECRET = EVENTS_SECRET
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"}
    )
    email = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="thread_message")
    EmailOutbox.objects.filter(pk=email.pk).update(
        provider_message_id="<m1@brevo>", status="sent", sent_at=timezone.now()
    )
    return email


def test_events_webhook_needs_its_own_secret_and_is_off_without_it(settings, sent_message):
    assert _events({"event": "delivered", "message-id": "<m1@brevo>"}, secret="wrong").status_code == 403
    assert _events({"event": "delivered", "message-id": "<m1@brevo>"}).status_code == 200
    settings.EMAIL_EVENTS_SECRET = ""
    assert _events({"event": "delivered", "message-id": "<m1@brevo>"}).status_code == 404


def test_events_are_idempotent_and_build_a_timeline(users, client_for, application, sent_message):
    base = {"message-id": "<m1@brevo>", "email": users["candidate"].email}
    for event, ts in (("delivered", 1797300000), ("opened", 1797300600), ("click", 1797300700)):
        assert _events({**base, "event": event, "ts_event": ts}).data["applied"] == 1
    assert _events({**base, "event": "opened", "ts_event": 1797300600}).data["duplicates"] == 1  # same event
    assert EmailEvent.objects.count() == 3
    assert _events({**base, "event": "delivered", "message-id": "<unknown>"}).data["ignored"] == 1
    activity = client_for("recruiter").get(f"/api/email/activity?application={application.id}").data
    row = activity["results"][0]
    assert row["label"] == "Message" and row["status_label"] == "Clicked"
    labels = [t["label"] for t in row["timeline"]]
    assert labels == ["Sent", "Delivered", "Opened (approximate)", "Clicked"]
    opened = row["timeline"][2]
    assert "automatically" in opened["note"] and "never decides" in opened["note"]
    assert "Hi" not in json.dumps(row)  # no subject or text: blind screening is respected
    # The admin email log shows the same events.
    log = client_for("admin").get("/api/outbox").data["results"]
    entry = next(e for e in log if e["id"] == str(sent_message.id))
    assert [t["label"] for t in entry["timeline"]] == labels


def test_hard_bounce_marks_the_address_undeliverable_and_warns_the_sender(
    users, client_for, application, sent_message
):
    _events({"event": "hard_bounce", "message-id": "<m1@brevo>", "ts_event": 1797300000})
    assert EmailSuppression.objects.get(address=users["candidate"].email).reason == "hard_bounce"
    warning = Notification.objects.get(user=users["recruiter"], kind="email_bounced")
    assert "bounced" in warning.title
    thread = Thread.objects.get()
    assert (
        "bounced" in client_for("recruiter").get(f"/api/messages/threads/{thread.id}").data["email_warning"]
    )
    activity = client_for("recruiter").get(f"/api/email/activity?application={application.id}").data
    assert activity["undeliverable"]["reason"] == "hard_bounce"
    from notifications.delivery import hold_reason

    later = EmailOutbox.objects.create(
        to_email=users["candidate"].email, kind="offer_sent", subject="s", body="b"
    )
    assert hold_reason(later) == "Address bounced: undeliverable"


@pytest.mark.parametrize("event", ["spam", "unsubscribed"])
def test_spam_or_unsubscribe_stops_non_essential_emails_only(users, sent_message, event):
    from notifications.services import wants_email

    _events({"event": event, "message-id": "<m1@brevo>", "ts_event": 1797300000})
    candidate = users["candidate"]
    assert wants_email(candidate, "thread_message") is False
    assert wants_email(candidate, "application_status") is False
    assert (
        wants_email(candidate, "interview_scheduled") is True and wants_email(candidate, "offer_sent") is True
    )
    assert wants_email(candidate, "password_reset") is True


def test_email_activity_follows_the_cards_scope(
    users, client_for, application, team, make_user, make_job, apply_as
):
    other = apply_as(make_user(Role.CANDIDATE), make_job(owner=make_user(Role.RECRUITER), title="Ops"))
    assert client_for("recruiter").get(f"/api/email/activity?application={other.id}").status_code == 404
    assert client_for("recruiter").get(f"/api/email/activity?application={application.id}").status_code == 200
    assert client_for("manager").get(f"/api/email/activity?employee={team['me'].id}").status_code == 200
    assert client_for("manager").get(f"/api/email/activity?employee={team['junior'].id}").status_code == 404
    assert client_for("hr").get(f"/api/email/activity?employee={team['junior'].id}").status_code == 200
    for role in ("employee", "candidate"):
        assert client_for(role).get(f"/api/email/activity?employee={team['me'].id}").status_code == 403


def test_without_the_events_webhook_statuses_stay_sent_or_failed(users, client_for, application):
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": "Hi"}
    )
    rows = client_for("recruiter").get(f"/api/email/activity?application={application.id}").data["results"]
    assert rows and [t["event"] for t in rows[0]["timeline"]] in (["sent"], ["queued"])


# ---------------------------------------------------------------- quick action sections
def test_recruiter_sees_upcoming_interviews_and_hr_sees_hr_rounds_today(client_for):
    recruiter = ext(pair(client_for, "recruiter")).get("/api/ext/actions").data["sections"]
    assert [s["key"] for s in recruiter] == ["new_applications", "upcoming_interviews"]
    hr = ext(pair(client_for, "hr")).get("/api/ext/actions").data["sections"]
    assert "hr_rounds_today" in [s["key"] for s in hr]
    # Read-only rows: nothing to act on, so they never count as actions waiting.
    for section in recruiter + hr:
        if section["key"] in ("upcoming_interviews", "hr_rounds_today"):
            assert all(item["actions"] == [] for item in section["items"])
