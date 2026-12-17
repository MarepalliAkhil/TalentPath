"""D-185: translation (English, Hindi, Telugu) through the AI layer: hidden when the AI is off, keeps
numbers, dates, links and placeholders, never sends names to the model, logged, caps respected."""

import pytest

from ai import control
from ai.models import AICall
from ai.providers import fake
from messaging.models import Message, Thread

pytestmark = pytest.mark.django_db

HINDI_OK = "नमस्ते [first name],\n\nआपका इंटरव्यू Sat 19 Dec 2026, 10:00 IST पर है: https://meet.example/abc"
DRAFT = "Hi Asha,\n\nYour interview is on Sat 19 Dec 2026, 10:00 IST: https://meet.example/abc"


@pytest.fixture
def ai_on(users):
    from ai import agents

    control.update_settings(
        {
            "enabled": True,
            "agents": dict.fromkeys(agents.PURPOSE, True),
            "per_user_daily_requests": 500,
            "global_daily_requests": 5000,
            "monthly_budget_inr": "1000",
        },
        actor=None,
    )
    for user in users.values():
        control.give_consent(user)
    fake.reset()
    yield
    fake.reset()


@pytest.fixture
def asha(users, application):
    users["candidate"].full_name = "Asha Rao"
    users["candidate"].save()
    application.job.blind_screening = False
    application.job.save()
    return application


def translate(client, **body):
    return client.post("/api/messages/translate", body, format="json")


def test_translation_is_not_offered_when_the_ai_is_off(users, client_for, asha):
    info = client_for("recruiter").get("/api/messages/translate").data
    assert info["available"] is False and info["reason"] == "Translation needs the AI provider to be on."
    assert [lang["code"] for lang in info["languages"]] == ["en", "hi", "te"]
    r = translate(client_for("recruiter"), to=f"application:{asha.id}", text=DRAFT, target="hi")
    assert r.status_code == 409 and "AI provider" in str(r.data["detail"])
    assert not AICall.objects.exists()


def test_translation_keeps_numbers_dates_links_and_names(users, client_for, asha, ai_on):
    assert client_for("recruiter").get("/api/messages/translate").data["available"] is True
    fake.script(HINDI_OK)
    r = translate(client_for("recruiter"), to=f"application:{asha.id}", text=DRAFT, target="hi")
    assert r.status_code == 200, r.data
    assert r.data["text"].startswith("नमस्ते Asha,") and "https://meet.example/abc" in r.data["text"]
    assert "19 Dec 2026" in r.data["text"] and r.data["language"] == "Hindi"
    sent = "\n".join(m.content for m in fake.LAST)
    assert "Asha" not in sent and "[first name]" in sent  # the model never sees the name
    call = AICall.objects.get()
    assert call.outcome == "ok" and call.user == users["recruiter"]  # logged in the AI usage log


@pytest.mark.parametrize(
    "bad",
    [
        "नमस्ते [first name], आपका इंटरव्यू शनिवार को है: https://meet.example/abc",  # dropped the date numbers
        "नमस्ते [first name], Sat 19 Dec 2026, 10:00 IST",  # dropped the link
        "नमस्ते, Sat 19 Dec 2026, 10:00 IST https://meet.example/abc",  # dropped the placeholder
        "नमस्ते [first name], Sat 20 Dec 2026, 10:00 IST https://meet.example/abc",  # changed a number
    ],
)
def test_a_translation_that_changes_facts_is_refused(users, client_for, asha, ai_on, bad):
    fake.script(bad)
    r = translate(client_for("recruiter"), to=f"application:{asha.id}", text=DRAFT, target="hi")
    assert r.status_code == 400
    assert AICall.objects.get().outcome == "template"


def test_incoming_messages_can_be_translated_for_reading_only(users, client_for, asha, ai_on):
    client_for("recruiter").post("/api/messages/threads", {"to": f"application:{asha.id}", "body": "Hello"})
    thread = Thread.objects.get()
    incoming = Message.objects.create(
        thread=thread, author=users["candidate"], body="నేను సోమవారం 11 గంటలకు రాగలను", direction="incoming"
    )
    fake.script("I can come on Monday at 11.")
    r = translate(client_for("recruiter"), message=str(incoming.id), target="en")
    assert r.status_code == 200 and r.data["text"] == "I can come on Monday at 11."
    incoming.refresh_from_db()
    assert incoming.body == "నేను సోమవారం 11 గంటలకు రాగలను"  # the original is always kept
    # The candidate can translate their own thread; someone outside it cannot.
    fake.script("Hello")
    assert (
        translate(client_for("candidate"), message=str(thread.messages.first().id), target="te").status_code
        == 200
    )
    assert translate(client_for("employee"), message=str(incoming.id), target="en").status_code in (403, 404)
    # Candidates translate what they receive, not drafts.
    assert (
        translate(client_for("candidate"), to=f"application:{asha.id}", text="x", target="hi").status_code
        == 403
    )


def test_translation_respects_the_ai_caps(users, client_for, asha, ai_on):
    control.update_settings({"per_user_daily_requests": 1}, actor=None)
    fake.script(HINDI_OK)
    assert (
        translate(client_for("recruiter"), to=f"application:{asha.id}", text=DRAFT, target="hi").status_code
        == 200
    )
    info = client_for("recruiter").get("/api/messages/translate").data
    assert info["available"] is False and "limits" in info["reason"]
    assert (
        translate(client_for("recruiter"), to=f"application:{asha.id}", text=DRAFT, target="hi").status_code
        == 409
    )


def test_bad_language_and_empty_text(users, client_for, asha, ai_on):
    target = f"application:{asha.id}"
    assert translate(client_for("recruiter"), to=target, text=DRAFT, target="fr").status_code == 400
    assert translate(client_for("recruiter"), to=target, text="  ", target="hi").status_code == 400
