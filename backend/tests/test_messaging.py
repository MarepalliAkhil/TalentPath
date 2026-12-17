"""D-175, D-178: message threads, who may contact whom, signed reply addresses, the inbound webhook,
quoted-text stripping, attachment limits, delivery events and the fallback button."""

import base64
import hashlib
import hmac
import json
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.models import Role
from applications.models import ApplicationNote
from messaging import replies
from messaging.models import Message, Participant, Thread
from notifications.models import EmailOutbox, Notification

pytestmark = pytest.mark.django_db
SECRET = "inbound-secret-for-tests-0123456789"
EVENTS_SECRET = "events-secret-for-tests-9876543210"
DOMAIN = "reply.talentpath.example"


@pytest.fixture
def inbound(settings):
    settings.INBOUND_DOMAIN = DOMAIN
    settings.INBOUND_WEBHOOK_SECRET = SECRET
    settings.THREAD_TOKEN_SECRET = "thread-token-secret-for-tests-000111222"
    settings.EMAIL_EVENTS_SECRET = EVENTS_SECRET
    return settings


def start(client, to, body="Hello, could we talk this week?"):
    return client.post("/api/messages/threads", {"to": to, "body": body})


def candidate_email(application):
    return EmailOutbox.objects.filter(to_email=application.candidate.email, kind="thread_message").latest(
        "created_at"
    )


# ---------------------------------------------------------------- who may contact whom
def test_recruiter_messages_a_candidate_on_their_job_and_the_candidate_replies(
    users, client_for, application, settings
):
    recipients = client_for("recruiter").get("/api/messages/recipients").data["results"]
    assert f"application:{application.id}" in [r["key"] for r in recipients]
    created = start(client_for("recruiter"), f"application:{application.id}")
    assert created.status_code == 201
    thread = Thread.objects.get()
    assert thread.person == users["candidate"] and thread.job == application.job
    email = candidate_email(application)
    assert "Reply in TalentPath" in email.html_body and f"/messages/{thread.id}" in email.body
    # Inbound parsing is not set up: the no-reply sender, and the button is the way back.
    assert email.reply_to_address == settings.EMAIL_FROM_ADDRESS and "reply+" not in email.reply_to_address
    assert "do not reply to this email" in email.body
    assert Notification.objects.filter(user=users["candidate"], kind="thread_message").exists()
    mine = client_for("candidate").get("/api/messages/threads").data
    assert mine["unread"] == 1 and mine["results"][0]["id"] == str(thread.id) and mine["can_start"] is False
    reply = client_for("candidate").post(
        f"/api/messages/threads/{thread.id}", {"body": "Yes, Tuesday works."}
    )
    assert reply.status_code == 201
    assert Notification.objects.filter(user=users["recruiter"], kind="thread_message").exists()
    assert client_for("candidate").get("/api/messages/threads").data["unread"] == 0


def test_candidates_cannot_start_threads_or_see_others(
    users, client_for, application, make_user, open_job, apply_as
):
    start(client_for("recruiter"), f"application:{application.id}")
    thread = Thread.objects.get()
    assert start(client_for("candidate"), f"application:{application.id}").status_code == 403
    stranger = make_user(Role.CANDIDATE)
    apply_as(stranger, open_job)
    client = APIClient()
    client.force_authenticate(stranger)
    assert client.get("/api/messages/threads").data["results"] == []
    assert client.get(f"/api/messages/threads/{thread.id}").status_code == 404
    assert client.post(f"/api/messages/threads/{thread.id}", {"body": "hi"}).status_code == 404


def test_recruiters_cannot_contact_candidates_on_other_recruiters_jobs(
    client_for, make_user, make_job, apply_as
):
    other = make_job(owner=make_user(Role.RECRUITER), title="Data Engineer")
    theirs = apply_as(make_user(Role.CANDIDATE), other)
    keys = [r["key"] for r in client_for("recruiter").get("/api/messages/recipients").data["results"]]
    assert f"application:{theirs.id}" not in keys
    assert start(client_for("recruiter"), f"application:{theirs.id}").status_code == 403
    assert start(client_for("recruiter"), "application:not-a-uuid").status_code == 403


def test_employee_threads_follow_the_reporting_line(users, client_for, team):
    me, boss, peer = team["me"], team["boss"], team["peers"][1]
    manager_keys = {r["key"] for r in client_for("manager").get("/api/messages/recipients").data["results"]}
    assert f"employee:{me.id}" in manager_keys and f"employee:{team['junior'].id}" not in manager_keys
    assert start(client_for("manager"), f"employee:{me.id}").status_code == 201
    assert start(client_for("manager"), f"employee:{team['junior'].id}").status_code == 403
    employee_keys = {r["key"] for r in client_for("employee").get("/api/messages/recipients").data["results"]}
    assert employee_keys == {f"employee:{boss.id}"}  # only their own manager
    assert start(client_for("employee"), f"employee:{peer.id}").status_code == 403
    # Same pair, same thread; HR is not in it and cannot see it.
    assert start(client_for("employee"), f"employee:{boss.id}", "Thanks!").status_code == 201
    assert Thread.objects.count() == 1
    assert client_for("hr").get("/api/messages/threads").data["results"] == []
    assert start(client_for("hr"), f"employee:{me.id}").status_code == 201  # HR may contact any employee
    # Admin: only their own conversations by default; the audit view lists every thread, read only.
    admin = client_for("admin")
    assert admin.get("/api/messages/threads").data["results"] == []
    audit = admin.get("/api/messages/threads?audit=1").data["results"]
    assert len(audit) == 2
    detail = admin.get(f"/api/messages/threads/{audit[0]['id']}").data
    assert detail["audit_view"] is True and detail["can_reply"] is False
    assert admin.post(f"/api/messages/threads/{audit[0]['id']}", {"body": "hi"}).status_code == 403


def test_the_candidate_card_and_the_employee_profile_list_the_same_threads(
    users, client_for, application, team
):
    start(client_for("recruiter"), f"application:{application.id}")
    card = client_for("recruiter").get(f"/api/messages/threads?application={application.id}").data["results"]
    hr_card = client_for("hr").get(f"/api/messages/threads?application={application.id}").data["results"]
    assert [t["id"] for t in card] == [t["id"] for t in hr_card] and len(card) == 1
    start(client_for("manager"), f"employee:{team['me'].id}")
    profile = client_for("manager").get(f"/api/messages/threads?employee={team['me'].id}").data["results"]
    assert len(profile) == 1 and profile[0]["kind"] == "employee"


# ---------------------------------------------------------------- what a thread may contain
def test_internal_notes_and_scores_never_appear_in_threads(users, client_for, application):
    ApplicationNote.objects.create(
        application=application, author=users["recruiter"], body="Internal: weak on SQL"
    )
    start(client_for("recruiter"), f"application:{application.id}")
    thread = Thread.objects.get()
    for role in ("recruiter", "candidate"):
        blob = json.dumps(client_for(role).get(f"/api/messages/threads/{thread.id}").data)
        assert "weak on SQL" not in blob
    refused = client_for("recruiter").post(
        f"/api/messages/threads/{thread.id}", {"body": "You scored 87% on the test."}
    )
    assert refused.status_code == 400
    assert Message.objects.count() == 1


def test_blind_candidates_stay_blind_in_drafts_and_threads(users, client_for, application):
    job = application.job
    job.blind_screening = True
    job.save()
    users["candidate"].full_name = "Priyanka Sharma"
    users["candidate"].save()
    first = "Priyanka"
    draft = (
        client_for("recruiter")
        .post("/api/messages/draft", {"to": f"application:{application.id}", "template": "ack_followup"})
        .data
    )
    assert "[first name]" in draft["body"] and first not in draft["body"]
    assert draft["sent"] is False and not Message.objects.exists()  # a draft is never sent
    keys = client_for("recruiter").get("/api/messages/recipients").data["results"]
    assert all(first not in r["label"] for r in keys)
    start(client_for("recruiter"), f"application:{application.id}", draft["body"])
    thread = Thread.objects.get()
    staff_view = client_for("recruiter").get(f"/api/messages/threads/{thread.id}").data
    assert first not in json.dumps(staff_view) and staff_view["messages"][0]["body"].startswith(
        "Hi [first name]"
    )
    candidate_view = client_for("candidate").get(f"/api/messages/threads/{thread.id}").data
    assert candidate_view["messages"][0]["body"].startswith(f"Hi {first}")
    assert f"Hi {first}" in candidate_email(application).body


def test_draft_with_hira_works_with_ai_off_and_uses_templates(users, client_for, team):
    templates = (
        client_for("manager").get(f"/api/messages/templates?to=employee:{team['me'].id}").data["results"]
    )
    assert {
        "onboarding_documents",
        "leave_reply",
        "general_reply",
        "attendance",
        "check_in",
        "welcome",
    } == {t["key"] for t in templates}
    draft = (
        client_for("manager")
        .post("/api/messages/draft", {"to": f"employee:{team['me'].id}", "template": "attendance"})
        .data
    )
    assert draft["ai_generated"] is False and draft["template"] == "attendance"
    assert (
        draft["body"].startswith(f"Hi {users['employee'].full_name.split()[0]}")
        and "correction" in draft["body"]
    )
    assert (
        client_for("manager")
        .post("/api/messages/draft", {"to": f"employee:{team['me'].id}", "template": "nope"})
        .status_code
        == 400
    )


# ---------------------------------------------------------------- reply addresses and the webhook
def test_reply_addresses_are_signed_and_cannot_be_guessed_or_changed(inbound, client_for, application):
    start(client_for("recruiter"), f"application:{application.id}")
    email = candidate_email(application)
    member = Participant.objects.get(user=application.candidate)
    assert email.reply_to_address == replies.reply_address(member)
    local, _, domain = email.reply_to_address.partition("@")
    assert local.startswith("reply+") and domain == DOMAIN and len(local) <= 64
    # The token names nothing: no thread, member, user or application id appears in it.
    for value in (member.pk, member.thread_id, member.user_id, application.pk):
        assert str(value).replace("-", "") not in local and str(value) not in local
    assert replies.key_from_address(email.reply_to_address) == member.reply_key
    tampered = local[:-1] + ("0" if local[-1] != "0" else "1")
    assert replies.key_from_address(f"{tampered}@{domain}") is None
    forged = "reply+" + uuid.uuid4().hex[:20] + local[-20:]
    assert replies.key_from_address(f"{forged}@{domain}") is None
    assert replies.key_from_address(f"{local}@other.example") is None
    # A different THREAD_TOKEN_SECRET makes every earlier address invalid.
    inbound.THREAD_TOKEN_SECRET = "another-secret-0000000000000000000"
    assert replies.key_from_address(email.reply_to_address) is None
    assert "Reply to this email" in email.body


def _inbound_item(to, sender, text, attachments=()):
    return {
        "From": {"Name": "Someone", "Address": sender},
        "To": [{"Name": "", "Address": to}],
        "Subject": "Re: your application",
        "RawTextBody": text,
        "Attachments": list(attachments),
    }


def _post(payload, **headers):
    return APIClient().post(
        "/api/email/inbound", data=json.dumps(payload), content_type="application/json", **headers
    )


def test_inbound_webhook_needs_the_secret(inbound, settings):
    assert _post({"items": []}).status_code == 403
    assert _post({"items": []}, HTTP_X_INBOUND_SECRET="wrong").status_code == 403
    assert _post({"items": []}, HTTP_X_INBOUND_SECRET=SECRET).status_code == 200
    basic = base64.b64encode(f"brevo:{SECRET}".encode()).decode()
    assert _post({"items": []}, HTTP_AUTHORIZATION=f"Basic {basic}").status_code == 200
    body = json.dumps({"items": []}).encode()
    signature = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    signed = APIClient().post(
        "/api/email/inbound",
        data=body,
        content_type="application/json",
        HTTP_X_TALENTPATH_SIGNATURE=f"sha256={signature}",
    )
    assert signed.status_code == 200
    assert _post({"items": []}, HTTP_AUTHORIZATION=f"Bearer {SECRET}").status_code == 200
    assert _post({"items": []}, HTTP_X_INBOUND_SECRET=EVENTS_SECRET).status_code == 403  # the other secret
    settings.INBOUND_WEBHOOK_SECRET = ""
    assert _post({"items": []}, HTTP_X_INBOUND_SECRET=SECRET).status_code == 404  # not set up


def test_an_email_reply_lands_in_the_thread_without_quoted_history(inbound, users, client_for, application):
    start(client_for("recruiter"), f"application:{application.id}")
    address = candidate_email(application).reply_to_address
    text = (
        "Tuesday at 11 works for me.\n\nThanks,\nPriya\n-- \nPriya S | +91 90000 00000\n\n"
        "On Mon, 14 Dec 2026 at 10:00, TalentPath <noreply@x.example> wrote:\n"
        "> Hello, could we talk this week?"
    )
    pdf = b"%PDF-1.4 portfolio"
    attachments = [
        {
            "Name": "portfolio.pdf",
            "ContentType": "application/pdf",
            "ContentLength": len(pdf),
            "Content": base64.b64encode(pdf).decode(),
        },
        {"Name": "setup.exe", "ContentType": "application/x-msdownload", "ContentLength": 3000},
        {"Name": "huge.pdf", "ContentType": "application/pdf", "ContentLength": 9_000_000},
    ]
    response = _post(
        {"items": [_inbound_item(address, users["candidate"].email.upper(), text, attachments)]},
        HTTP_X_INBOUND_SECRET=SECRET,
    )
    assert response.data["results"][0]["status"] == "added"
    reply = Message.objects.latest("created_at")
    assert reply.author == users["candidate"] and reply.channel == "email"
    assert reply.body == "Tuesday at 11 works for me.\n\nThanks,\nPriya"
    assert reply.direction == "incoming" and "wrote:" in reply.raw_text  # the original is kept
    assert [a["accepted"] for a in reply.attachments] == [True, False, False]
    assert "file" in reply.attachments[0] and "file" not in reply.attachments[1]
    assert (
        "type is not accepted" in reply.attachments[1]["reason"] and "5 MB" in reply.attachments[2]["reason"]
    )
    assert Notification.objects.filter(
        user=users["recruiter"], kind="thread_message", title__startswith="Reply"
    ).exists()
    view = client_for("recruiter").get(f"/api/messages/threads/{reply.thread_id}").data
    assert view["messages"][-1]["status"] == "received" and view["messages"][-1]["direction"] == "incoming"
    assert "wrote:" in view["messages"][-1]["original"]
    url = view["messages"][-1]["attachments"][0]["url"]
    download = client_for("recruiter").get(url)
    assert download.status_code == 200 and b"".join(download) == pdf  # stored like other uploads
    assert client_for("candidate").get(url).status_code == 200  # their own thread
    assert client_for("employee").get(url).status_code in (403, 404)
    assert "original" not in json.dumps(
        [
            m
            for m in client_for("candidate").get(f"/api/messages/threads/{reply.thread_id}").data["messages"]
            if m["original"]
        ]
    )


def test_a_reply_from_another_address_is_rejected(inbound, users, client_for, application):
    start(client_for("recruiter"), f"application:{application.id}")
    address = candidate_email(application).reply_to_address
    response = _post(
        {"items": [_inbound_item(address, "attacker@evil.example", "Let me in")]},
        HTTP_X_INBOUND_SECRET=SECRET,
    )
    assert response.data["results"][0]["status"] == "rejected" and Message.objects.count() == 1
    bogus = _post(
        {"items": [_inbound_item(f"reply+{'a' * 40}@{DOMAIN}", users["candidate"].email, "x")]},
        HTTP_X_INBOUND_SECRET=SECRET,
    )
    assert bogus.data["results"][0]["status"] == "ignored" and Message.objects.count() == 1
    assert "reason" not in bogus.data["results"][0]  # dropped without details


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Sounds good.\n\nOn Tue, 15 Dec 2026, Meera <m@x.example> wrote:\n> earlier", "Sounds good."),
        (
            "Sounds good.\nOn Tue, 15 Dec 2026 at 09:12, Meera Iyer <m@x.example>\nwrote:\n> earlier",
            "Sounds good.",
        ),
        ("Thanks!\n\n-----Original Message-----\nFrom: HR\nSent: today", "Thanks!"),
        ("Thanks!\n________________________________\nFrom: HR <hr@x.example>", "Thanks!"),
        ("Yes.\n> quoted line\n> another", "Yes."),
        ("See you then.\n\nSent from my iPhone", "See you then."),
        ("Line one\nOn Monday I can join.\nLine three", "Line one\nOn Monday I can join.\nLine three"),
    ],
)
def test_quoted_history_and_signatures_are_stripped(raw, expected):
    assert replies.strip_reply(raw) == expected


def test_attachment_limits():
    checked = [replies.check_attachment(i, f"f{i}.pdf", "application/pdf", 10) for i in range(5)]
    assert [c == "" for c in checked] == [True, True, True, False, False]
    assert replies.check_attachment(0, "x.exe", "application/x-msdownload", 10) != ""
    assert replies.check_attachment(0, "big.pdf", "application/pdf", 6 * 1024 * 1024) != ""
    assert replies.check_attachment(0, "empty.pdf", "application/pdf", 0) != ""


# ---------------------------------------------------------------- delivery status and preferences
def test_delivery_events_move_status_forward_only(inbound, client_for, application):
    start(client_for("recruiter"), f"application:{application.id}")
    email = candidate_email(application)
    EmailOutbox.objects.filter(pk=email.pk).update(provider_message_id="<abc@brevo>")
    thread = Thread.objects.get()

    def status():
        return client_for("recruiter").get(f"/api/messages/threads/{thread.id}").data["messages"][0]["status"]

    assert status() in ("queued", "sent")  # sending runs after the transaction commits
    events = APIClient()
    for event in ("delivered", "opened", "delivered"):
        r = events.post(
            "/api/email/events",
            data=json.dumps({"event": event, "message-id": "<abc@brevo>"}),
            content_type="application/json",
            HTTP_X_WEBHOOK_SECRET=EVENTS_SECRET,
        )
        assert r.status_code == 200
    assert status() == "opened"
    assert events.post("/api/email/events", data="{}", content_type="application/json").status_code == 403
    assert (
        events.post(
            "/api/email/events", data="{}", content_type="application/json", HTTP_X_WEBHOOK_SECRET=SECRET
        ).status_code
        == 403
    )  # the inbound secret is not the events secret


def test_message_emails_respect_preferences_but_interviews_and_offers_always_go(
    users, client_for, application
):
    from notifications.services import wants_email

    profile = users["candidate"].profile
    profile.notification_prefs = {"messages": False, "interviews": False, "offers": False}
    profile.save()
    start(client_for("recruiter"), f"application:{application.id}")
    assert not EmailOutbox.objects.filter(kind="thread_message").exists()
    assert Notification.objects.filter(user=users["candidate"], kind="thread_message").exists()  # bell still
    for kind in ("interview_scheduled", "interview_slots", "offer_sent"):
        assert wants_email(users["candidate"], kind) is True
    assert wants_email(users["candidate"], "assignment_link") is False


def test_non_essential_emails_link_to_preferences_and_essential_ones_do_not(application):
    from notifications import candidate_emails as ce

    received = ce.application_received(application)
    assert "Choose which emails you get" in received.html
    assert "/profile#email-preferences" in received.text
    rows = {p["template"]: p for p in ce.previews()}
    for template in ("interview", "hr_round", "offer"):
        assert "Choose which emails you get" not in rows[template]["html"]
    for template in ("application_received", "rejection", "status_update", "message"):
        assert "Choose which emails you get" in rows[template]["html"]
