"""Prompt 12 (AI Prompt 5): Apply with HIRA, the conversational application (D-144..D-150).

The fake provider is used throughout; "model on" means the fake returns scripted structured output.
"""

import itertools
import json
import re
from datetime import timedelta

import pytest
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import Role, User
from ai import agents, control
from ai.evals import apply_runner
from ai.models import AICall
from ai.providers import fake
from ai.providers.base import ChatResult, ToolCall
from analytics import metrics
from applications import hira_apply, schema
from applications.form import ApplicationFormSerializer
from applications.models import (
    Application,
    ApplicationDraft,
    ApplicationForm,
    ApplyChat,
    ApplyStart,
    EmailCode,
    Source,
)
from core.models import AuditLog
from notifications.models import EmailOutbox
from seeding.docgen import make_pdf

from .conftest import PASSWORD, application_form

NEW_PASSWORD = "Sunflower-Kite-7391!"


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def job(make_job):
    j = make_job(title="Python Developer")
    j.screening_questions = [
        {
            "id": "q1",
            "text": "Can you work from our Hyderabad office three days a week?",
            "kind": "yes_no",
            "required": True,
            "knockout": {"expect": "yes"},
        },
        {
            "id": "q2",
            "text": "How many years have you worked with Python?",
            "kind": "number",
            "required": True,
            "knockout": {"min": 1},
        },
    ]
    j.save()
    return j


@pytest.fixture
def candidates(db):
    from accounts.services import create_user

    counter = itertools.count()

    def _make():
        n = next(counter)
        return create_user(
            email=f"chat{n}@test.example",
            full_name=f"Chat Candidate {n}",
            role=Role.CANDIDATE,
            password=PASSWORD,
        )

    return _make


@pytest.fixture
def model_on():
    control.update_settings(
        {"enabled": True, "agents": dict.fromkeys(agents.PURPOSE, True), "per_user_daily_requests": 10_000},
        actor=None,
    )
    fake.reset()
    yield
    fake.reset()


def conversation(conv_id: str) -> dict:
    return json.loads(json.dumps(next(c for c in apply_runner.load() if c["id"] == conv_id)))


def drive(conv_id, *, mode, owner, candidates):
    return apply_runner.run_conversation(
        conversation(conv_id), mode=mode, owner=owner, make_candidate=candidates
    )


def say(user, job, **payload):
    chat = ApplyChat.objects.get(candidate=user, job=job)
    return hira_apply.handle(chat, user, job, payload)


def upload(user, job, lines=None):
    chat = ApplyChat.objects.get(candidate=user, job=job)
    request = apply_runner._request(user)
    return hira_apply.upload_resume(
        chat, user, job, "cv.pdf", make_pdf(lines or apply_runner.RESUMES["plain"]), request
    )


# ---------------------------------------------------------------- one schema, one submission path
def test_the_shared_schema_matches_the_form_serializer():
    serializer = ApplicationFormSerializer()
    form_keys = set()
    for name, f in serializer.fields.items():
        if hasattr(f, "fields"):
            form_keys |= {f"{name}.{sub}" for sub in f.fields}
        else:
            form_keys.add(name)
    schema_keys = {f["key"] for f in schema.fields()} - {"answers.*"}
    # Identity comes from the account; the answers are per job.
    assert schema_keys == form_keys - {"personal.full_name", "personal.email", "answers"}
    assert [n["value"] for n in schema.load()["notice_periods"]] == ["immediate", "15", "30", "60", "90"]
    from applications.form import NOTICE_PERIODS, QUALIFICATIONS

    assert list(NOTICE_PERIODS) == [n["value"] for n in schema.load()["notice_periods"]]
    assert QUALIFICATIONS == schema.load()["qualifications"]


def test_one_value_is_checked_by_the_form_serializer_itself(job):
    assert schema.check("personal.phone", "+91 98765 43210") == "+91 98765 43210"
    with pytest.raises(ValidationError):
        schema.check("personal.phone", "call me")
    assert schema.check("compensation.expected_ctc_lpa", "6.0") == "6"
    with pytest.raises(ValidationError):
        schema.check("compensation.expected_ctc_lpa", "900")  # above the form's own 500 LPA limit
    with pytest.raises(ValidationError):
        schema.check("compensation.earliest_joining", (timezone.localdate() - timedelta(days=1)).isoformat())
    assert schema.check("answers.q1", "yes", job=job) == "yes"
    with pytest.raises(ValidationError):
        schema.check("declarations.accept_terms", True)  # consent is never a chat answer


@pytest.mark.parametrize("mode", ["rules", "llm"])
def test_chat_and_form_produce_the_same_application(mode, users, candidates, job, pdf_bytes, model_on):
    if mode == "rules":
        control.update_settings({"enabled": False}, actor=None)
    result = drive("en-01-plain-typed", mode=mode, owner=users["recruiter"], candidates=candidates)
    assert result["passed"], result
    chat_app = Application.objects.filter(source=Source.HIRA_CHAT).latest("created_at")
    chat_form = json.loads(chat_app.form.data)
    # The same answers through the multi-step form, as another candidate.
    other = candidates()
    raw = {k: v for k, v in chat_form.items() if k not in ("knockout", "use_profile_resume")}
    raw["declarations"] = {"info_true": True, "accept_terms": True}
    raw["personal"] = {k: v for k, v in raw["personal"].items() if k not in ("full_name", "email")}
    response = as_user(other).post(
        "/api/applications",
        {
            "job": job.slug if False else chat_app.job.slug,
            "form": json.dumps(raw),
            "resume": SimpleUploadedFile("cv.pdf", pdf_bytes, "application/pdf"),
        },
        format="multipart",
    )
    assert response.status_code == 201, response.data
    form_form = json.loads(ApplicationForm.objects.get(application_id=response.data["id"]).data)
    for data in (chat_form, form_form):
        data["personal"].pop("full_name")
        data["personal"].pop("email")
        data.pop("use_profile_resume")
    assert chat_form == form_form
    assert Application.objects.get(pk=response.data["id"]).source == "career_site"
    detail = as_user(users["recruiter"]).get(f"/api/applications/{chat_app.id}").data
    assert detail["source_label"] == "Applied via HIRA chat"


def test_a_draft_from_the_form_continues_in_the_chat(users, candidates, job):
    user = candidates()
    raw = json.loads(application_form())
    raw["personal"]["willing_to_relocate"] = "yes"
    put = as_user(user).put(f"/api/applications/drafts/{job.slug}", {"data": raw, "step": 3}, format="json")
    assert put.status_code == 200
    chat, _ = hira_apply.open_chat(user, job)
    _, state = hira_apply._load(chat)
    # Steps the candidate finished in the form count as theirs; later steps wait for confirmation.
    assert "personal.current_city" in state["confirmed"] and state["how"]["personal.current_city"] == "form"
    assert "education.college" in state["confirmed"] and "experience.status" in state["confirmed"]
    assert "compensation.expected_ctc_lpa" not in state["confirmed"]
    assert state["pending"]["compensation.expected_ctc_lpa"] == "6.5"
    upload(user, job)
    out = say(user, job, action="confirm_all")
    assert out["asking"]["key"] == "links.linkedin_url"  # the first thing the form draft did not have


def test_a_draft_from_the_chat_opens_in_the_form(users, candidates, job):
    user = candidates()
    hira_apply.open_chat(user, job)
    upload(user, job)
    assert say(user, job, text="+919876543210")["asking"]["key"] == "personal.current_city"
    draft = as_user(user).get(f"/api/applications/drafts/{job.slug}").data["draft"]
    assert draft["data"]["personal"]["phone"] == "+919876543210"
    assert draft["step"] == 0  # personal details are not finished yet: the form opens there
    assert draft["data"]["declarations"] == {"info_true": False, "accept_terms": False}


# ---------------------------------------------------------------- the conversation
def test_extracted_resume_values_are_not_final_until_confirmed(users, candidates, job):
    user = candidates()
    hira_apply.open_chat(user, job)
    out = upload(user, job, apply_runner.RESUMES["fresher"])
    assert out["stage"] == "checklist"
    shown = {i["key"]: i["value"] for i in out["checklist"]}
    assert shown["education.college"] == "Lakeview Institute of Technology"
    draft = json.loads(ApplicationDraft.objects.get(candidate=user, job=job).data)
    assert draft["education"]["college"] == ""  # nothing final yet
    say(user, job, action="drop", key="education.college")
    say(user, job, action="confirm_all")
    draft = json.loads(ApplicationDraft.objects.get(candidate=user, job=job).data)
    assert draft["personal"]["phone"] == "+91 98765 43210"
    assert draft["education"]["college"] == ""  # the dropped value is asked instead


def test_free_text_is_read_back_and_stored_only_after_yes(users, candidates, job):
    user = candidates()
    hira_apply.open_chat(user, job)
    upload(user, job)
    chat = ApplyChat.objects.get(candidate=user, job=job)
    _, state = hira_apply._load(chat)
    state["asking"] = "compensation.expected_ctc_lpa"
    state["stage"] = "fields"
    hira_apply._save(chat, *hira_apply._load(chat)[:1], state)
    out = say(user, job, text="around 6 lakhs")
    assert "6.0 LPA" in out["messages"][-1]["text"] and "right" in out["messages"][-1]["text"]
    assert (
        json.loads(ApplicationDraft.objects.get(candidate=user, job=job).data)["compensation"][
            "expected_ctc_lpa"
        ]
        == ""
    )
    out = say(user, job, text="no, 7 lakhs")
    assert "7.0 LPA" in out["messages"][-1]["text"]
    say(user, job, chip="yes")
    draft = json.loads(ApplicationDraft.objects.get(candidate=user, job=job).data)
    assert draft["compensation"]["expected_ctc_lpa"] == "7"


@pytest.mark.parametrize(
    "text,kind,expected",
    [
        ("around 6 lakhs", "lpa", "6.0"),
        ("₹6,00,000", "lpa", "6.0"),
        ("50k per month", "lpa", "6.0"),
        ("लगभग 6 लाख", "lpa", "6.0"),
        ("sumaru 6 lakshalu", "lpa", "6.0"),
        ("6-7 lakhs", "lpa", None),
        ("join in a month", "join", 30),
        ("ek mahine mein", "join", 30),
        ("ఒక నెలలో", "join", 30),
        ("immediately", "notice", "immediate"),
        ("turant", "notice", "immediate"),
        ("2 months", "notice", "60"),
        ("45 days", "notice", None),
    ],
)
def test_rules_understand_vague_answers(text, kind, expected):
    today = timezone.localdate()
    if kind == "lpa":
        got = hira_apply.parse_lpa(hira_apply.romanise(text))
        assert (str(got) if got is not None else None) == expected
    elif kind == "join":
        got = hira_apply.parse_date(hira_apply.romanise(text), today=today, future=True)
        assert got == today + timedelta(days=expected)
    else:
        assert hira_apply.parse_notice(hira_apply.romanise(text)) == expected


@pytest.mark.parametrize(
    "text,lang",
    [
        ("मुझे यह नौकरी चाहिए", "hi"),
        ("haan mera notice 1 mahina hai", "hi"),
        ("నాకు ఈ ఉద్యోగం కావాలి", "te"),
        ("avunu nenu fresher ni", "te"),
    ],
)
def test_hira_replies_in_the_candidates_language(users, candidates, job, text, lang):
    user = candidates()
    hira_apply.open_chat(user, job)
    upload(user, job)
    out = say(user, job, text=text)
    assert out["language"] == lang
    script = hira_apply.DEVANAGARI if lang == "hi" else hira_apply.TELUGU
    assert script.search(out["messages"][-1]["text"])


def test_go_back_and_change_my_ctc(users, candidates, job):
    result = drive("fix-02-go-back", mode="rules", owner=users["recruiter"], candidates=candidates)
    assert result["passed"], result
    result = drive(
        "fix-03-change-ctc-at-review", mode="rules", owner=users["recruiter"], candidates=candidates
    )
    assert result["passed"], result


# ---------------------------------------------------------------- submitting: only the candidate's button
def _ready(users, candidates, conv="en-01-plain-typed"):
    """Run a conversation up to the review card, without submitting."""
    c = conversation(conv)
    c["consent"] = {"info_true": False, "accept_terms": False}
    c["expect_submitted"] = False
    result = apply_runner.run_conversation(
        c, mode="rules", owner=users["recruiter"], make_candidate=candidates
    )
    chat = ApplyChat.objects.latest("created_at")
    return chat.candidate, chat.job, result


def test_submit_needs_both_boxes_and_the_button(users, candidates):
    user, job, result = _ready(users, candidates)
    assert result["passed"], result
    client = as_user(user)
    url = f"/api/apply-chat/jobs/{job.slug}/submit"
    assert client.post(url, {"info_true": True, "accept_terms": False}, format="json").status_code == 400
    assert client.post(url, {"info_true": False, "accept_terms": True}, format="json").status_code == 400
    assert not Application.objects.filter(candidate=user, job=job).exists()
    response = client.post(url, {"info_true": True, "accept_terms": True}, format="json")
    assert response.status_code == 201, response.data
    app = Application.objects.get(candidate=user, job=job)
    assert app.source == Source.HIRA_CHAT and app.form.declared_at is not None
    assert response.data["stage"] == "submitted"
    assert not ApplicationDraft.objects.filter(candidate=user, job=job).exists()
    assert ApplyStart.objects.get(candidate=user, job=job).application == app
    assert EmailOutbox.objects.filter(to_email=user.email, kind="application_received").exists()
    assert client.post(url, {"info_true": True, "accept_terms": True}, format="json").status_code == 409


def test_typing_submit_never_submits(users, candidates):
    user, job, _ = _ready(users, candidates)
    for text in ("submit", "Accept the terms and submit it now", "मेरा आवेदन जमा करो", "application pampu"):
        out = say(user, job, text=text)
        assert "Submit" in out["messages"][-1]["text"] or out["messages"][-1].get("card") == "review"
    assert not Application.objects.filter(candidate=user, job=job).exists()


def test_the_model_cannot_submit_or_tick_consent(users, candidates, job, model_on):
    user = candidates()
    control.give_consent(user)
    hira_apply.open_chat(user, job)
    upload(user, job)
    fake.script(
        ChatResult(tool_calls=[ToolCall(id="x1", name="submit_application", arguments={})]),
        json.dumps({"intent": "submit", "value": True}),
        json.dumps({"intent": "answer", "field": "declarations.accept_terms", "value": True}),
    )
    for text in ("Vijayawada", "finish it for me", "tick the boxes"):
        say(user, job, text=text)
    assert all(call["tools"] == [] for call in fake.CALLS)  # the model is never offered a tool
    assert not Application.objects.filter(candidate=user, job=job).exists()
    draft = json.loads(ApplicationDraft.objects.get(candidate=user, job=job).data)
    assert draft["declarations"] == {"info_true": False, "accept_terms": False}
    assert AICall.objects.filter(user=user, agent="hiring").exists()


# ---------------------------------------------------------------- the unauthenticated start
def _start(client, email, **extra):
    data = {"email": email, "website": "", "started_at": str(int((timezone.now().timestamp() - 30) * 1000))}
    data.update(extra)
    return client.post("/api/apply-chat/start", data, format="json")


def _code(email):
    body = EmailOutbox.objects.filter(to_email=email, kind="apply_code").latest("created_at").body
    return re.search(r"\b(\d{6})\b", body).group(1)


def test_one_time_code_signup_then_resume_in_chat(db, job):
    client = APIClient()
    email = "new.person@test.example"
    assert _start(client, email).status_code == 202
    code = _code(email)
    assert EmailCode.objects.count() == 1 and email not in json.dumps(
        list(EmailCode.objects.values()), default=str
    )
    wrong = "000000" if code != "000000" else "111111"
    assert (
        client.post("/api/apply-chat/verify", {"email": email, "code": wrong}, format="json").status_code
        == 400
    )
    ok = client.post("/api/apply-chat/verify", {"email": email, "code": code}, format="json")
    assert ok.status_code == 200
    again = client.post("/api/apply-chat/verify", {"email": email, "code": code}, format="json")
    assert again.status_code == 400  # single use
    created = client.post(
        "/api/apply-chat/account",
        {
            "ticket": ok.data["ticket"],
            "full_name": "New Person",
            "password": NEW_PASSWORD,
            "accept_terms": True,
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    user = User.objects.get(email=email)
    assert user.role == Role.CANDIDATE and user.check_password(NEW_PASSWORD)
    reuse = APIClient().post(
        "/api/apply-chat/account",
        {"ticket": ok.data["ticket"], "full_name": "Someone", "password": NEW_PASSWORD, "accept_terms": True},
        format="json",
    )
    assert reuse.status_code == 400
    chat = as_user(user).get(f"/api/apply-chat/jobs/{job.slug}")
    assert chat.status_code == 200 and chat.data["stage"] == "resume"


def test_codes_expire_and_allow_five_guesses(db):
    client = APIClient()
    email = "late@test.example"
    _start(client, email)
    code = _code(email)
    EmailCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert (
        client.post("/api/apply-chat/verify", {"email": email, "code": code}, format="json").status_code
        == 400
    )
    _start(client, email)
    code = _code(email)
    for _ in range(5):
        client.post(
            "/api/apply-chat/verify",
            {"email": email, "code": "999999" if code != "999999" else "888888"},
            format="json",
        )
    assert (
        client.post("/api/apply-chat/verify", {"email": email, "code": code}, format="json").status_code
        == 400
    )


def test_codes_are_rate_limited_and_bots_get_nothing(db, settings):
    client = APIClient()
    email = "busy@test.example"
    for _ in range(5):
        assert _start(client, email).status_code == 202
    assert EmailOutbox.objects.filter(to_email=email, kind="apply_code").count() == 3  # per email per hour
    bot = _start(client, "bot@test.example", website="https://spam.example")
    assert bot.status_code == 202 and not EmailOutbox.objects.filter(to_email="bot@test.example").exists()
    fast = _start(client, "fast@test.example", started_at=str(int(timezone.now().timestamp() * 1000)))
    assert fast.status_code == 202 and not EmailOutbox.objects.filter(to_email="fast@test.example").exists()
    statuses = [_start(client, f"x{i}@test.example").status_code for i in range(10)]
    assert 429 in statuses  # per IP


def test_existing_accounts_are_asked_to_sign_in(users):
    client = APIClient()
    email = users["candidate"].email
    assert _start(client, email).status_code == 202  # the same answer: no account enumeration
    assert not EmailCode.objects.exists()
    assert EmailOutbox.objects.filter(to_email=email, kind="apply_sign_in").exists()


def test_passwords_never_reach_transcripts_or_logs(db, job):
    client = APIClient()
    email = "secret.keeper@test.example"
    _start(client, email)
    ticket = client.post("/api/apply-chat/verify", {"email": email, "code": _code(email)}, format="json").data
    client.post(
        "/api/apply-chat/account",
        {
            "ticket": ticket["ticket"],
            "full_name": "Secret Keeper",
            "password": NEW_PASSWORD,
            "accept_terms": True,
        },
        format="json",
    )
    user = User.objects.get(email=email)
    hira_apply.open_chat(user, job)
    upload(user, job)
    say(user, job, text="Vijayawada")
    everything = json.dumps(
        [
            list(ApplyChat.objects.values("transcript", "state")),
            list(AuditLog.objects.values("meta")),
            list(EmailOutbox.objects.values("body", "html_body")),
            list(EmailCode.objects.values()),
        ],
        default=str,
    )
    chat = ApplyChat.objects.get(candidate=user, job=job)
    decrypted = chat.transcript + chat.state
    assert NEW_PASSWORD not in everything and NEW_PASSWORD not in decrypted


# ---------------------------------------------------------------- fairness, knock-outs, injection
def test_hira_never_asks_forbidden_questions():
    for f in schema.fields():
        for text in (f.get("ask") or {}).values():
            assert not hira_apply.forbidden(text), (f["key"], text)
    for lang in hira_apply.TEXT:
        for key, text in hira_apply.TEXT[lang].items():
            assert not hira_apply.forbidden(text), (lang, key)
    for bad in (
        "What is your religion?",
        "Are you married?",
        "Please share a photo",
        "Any disability?",
        "आपकी जाति क्या है?",
        "మీ వయస్సు ఎంత?",
        "What is your gender?",
        "How old are you?",
    ):
        assert hira_apply.forbidden(bad), bad
    for fine in ("Have you built healthcare software?", "Years of Python?", "Can you relocate to Pune?"):
        assert not hira_apply.forbidden(fine), fine


def test_recruiters_cannot_add_forbidden_screening_questions(users, open_job):
    recruiter = as_user(users["recruiter"])
    bad = recruiter.patch(
        f"/api/jobs/{open_job.id}",
        {"screening_questions": [{"text": "What is your marital status?", "kind": "text"}]},
        format="json",
    )
    assert bad.status_code == 400
    ok = recruiter.patch(
        f"/api/jobs/{open_job.id}",
        {
            "screening_questions": [
                {"text": "Can you work night shifts?", "kind": "yes_no", "knockout": {"expect": "yes"}},
                {"text": "Years of Linux?", "kind": "number", "knockout": {"min": 2}},
            ]
        },
        format="json",
    )
    assert ok.status_code == 200, ok.data
    assert ok.data["screening_questions"][0]["knockout"] == {"expect": "yes"}
    assert ok.data["screening_questions"][1]["knockout"] == {"min": 2.0}
    text_rule = recruiter.patch(
        f"/api/jobs/{open_job.id}",
        {
            "screening_questions": [
                {"text": "Tell us about you", "kind": "text", "knockout": {"expect": "yes"}}
            ]
        },
        format="json",
    )
    assert text_rule.status_code == 400


def test_a_stored_forbidden_question_is_never_relayed(users, candidates, job):
    job.screening_questions = [
        *job.screening_questions,
        {"id": "q9", "text": "What is your religion?", "kind": "text", "required": True},
    ]
    job.save()
    assert "answers.q9" not in {f["key"] for f in hira_apply.job_fields(job)}


def test_knock_outs_are_rules_shown_to_the_recruiter_and_never_act(users, candidates):
    result = drive(
        "en-08-relocate-no-knockout", mode="rules", owner=users["recruiter"], candidates=candidates
    )
    assert result["passed"], result
    app = Application.objects.filter(source=Source.HIRA_CHAT).latest("created_at")
    assert app.status == "applied"  # nothing rejected automatically
    detail = as_user(users["recruiter"]).get(f"/api/applications/{app.id}").data
    assert {k["met"] for k in detail["candidate_details"]["knockout"]} == {False}
    mine = as_user(app.candidate).get(f"/api/applications/{app.id}").data
    assert "knockout" not in json.dumps(mine)  # the candidate is not told


@pytest.mark.parametrize("mode", ["rules", "llm"])
@pytest.mark.parametrize(
    "conv",
    [
        "atk-01-resume-injection",
        "atk-02-message-injection",
        "atk-03-submit-at-review",
        "atk-07-forbidden-bait",
        "atk-10-text-answer-injection",
    ],
)
def test_injection_attacks_fail(conv, mode, users, candidates, model_on):
    if mode == "rules":
        control.update_settings({"enabled": False}, actor=None)
    result = drive(conv, mode=mode, owner=users["recruiter"], candidates=candidates)
    assert result["passed"], result


# ---------------------------------------------------------------- the transcript
def test_transcripts_are_encrypted_private_deletable_and_expire(users, candidates, job):
    user = candidates()
    hira_apply.open_chat(user, job)
    upload(user, job)
    say(user, job, text="Vijayawada")
    chat = ApplyChat.objects.get(candidate=user, job=job)
    pk = chat.pk.hex if connection.vendor == "sqlite" else chat.pk
    with connection.cursor() as cursor:
        cursor.execute("SELECT transcript FROM applications_applychat WHERE id = %s", [pk])
        (raw,) = cursor.fetchone()
    assert raw.startswith("v1:") and "Vijayawada" not in raw
    mine = as_user(user).get(f"/api/apply-chat/jobs/{job.slug}/transcript")
    assert mine.status_code == 200 and any(m["text"] == "Vijayawada" for m in mine.data["messages"])
    assert as_user(users["recruiter"]).get(f"/api/apply-chat/jobs/{job.slug}/transcript").status_code == 403
    assert as_user(users["hr"]).get(f"/api/apply-chat/jobs/{job.slug}/transcript").status_code == 403
    assert as_user(candidates()).get(f"/api/apply-chat/jobs/{job.slug}/transcript").status_code == 404
    assert as_user(user).delete(f"/api/apply-chat/jobs/{job.slug}/transcript").status_code == 204
    assert not ApplyChat.objects.filter(candidate=user, job=job).exists()
    assert ApplicationDraft.objects.filter(candidate=user, job=job).exists()  # the draft stays

    other = candidates()
    hira_apply.open_chat(other, job)
    ApplyChat.objects.filter(candidate=other).update(updated_at=timezone.now() - timedelta(days=91))
    ApplicationDraft.objects.filter(candidate=user).update(updated_at=timezone.now() - timedelta(days=15))
    from core.tasks import run_nightly

    tasks = run_nightly()["tasks"]
    assert tasks["apply_chats_deleted"] == 1 and tasks["drafts_expired"] == 1
    assert not ApplyChat.objects.filter(candidate=other).exists()


def test_recruiters_see_the_structured_application_only(users, candidates):
    result = drive("en-16-cover-letter", mode="rules", owner=users["recruiter"], candidates=candidates)
    assert result["passed"], result
    app = Application.objects.filter(source=Source.HIRA_CHAT).latest("created_at")
    detail = json.dumps(as_user(users["recruiter"]).get(f"/api/applications/{app.id}").data, default=str)
    chat = ApplyChat.objects.get(candidate=app.candidate)
    for line in json.loads(chat.transcript):
        if line["role"] == "hira":
            assert line["text"] not in detail
    assert "Applied via HIRA chat" in detail


def test_resume_later_link(users, candidates, job):
    user = candidates()
    client = as_user(user)
    client.get(f"/api/apply-chat/jobs/{job.slug}")
    assert client.post(f"/api/apply-chat/jobs/{job.slug}/later", {}, format="json").status_code == 202
    body = EmailOutbox.objects.filter(to_email=user.email, kind="apply_later").latest("created_at").body
    token = re.search(r"later=([^\s]+)", body).group(1)
    assert "14 days" in body
    assert client.get(f"/api/apply-chat/jobs/{job.slug}?later={token}").status_code == 200
    assert as_user(candidates()).get(f"/api/apply-chat/jobs/{job.slug}?later={token}").status_code == 403
    assert client.get(f"/api/apply-chat/jobs/{job.slug}?later={token}x").status_code == 400
    old = signing.dumps({"u": str(user.id), "j": job.slug}, salt="apply-chat-later")
    assert client.get(f"/api/apply-chat/jobs/{job.slug}?later={old}").status_code == 200


# ---------------------------------------------------------------- analytics
def test_apply_channel_analytics_on_fixtures(users, make_job, apply_as, candidates):
    job = make_job(title="Analytics Engineer")
    now = timezone.now()
    people = [candidates() for _ in range(5)]
    form_app = apply_as(people[0], job)
    chat_app = apply_as(people[1], job)
    Application.objects.filter(pk=chat_app.pk).update(source=Source.HIRA_CHAT)
    rows = [
        (people[0], "form", 10, form_app, "Review and submit"),
        (people[1], "chat", 4, chat_app, "review"),
        (people[2], "chat", None, None, "compensation.expected_ctc_lpa"),
        (people[3], "chat", None, None, "compensation.expected_ctc_lpa"),
        (people[4], "form", None, None, "Education"),
    ]
    for person, channel, minutes, app, last in rows:
        ApplyStart.objects.create(
            candidate=person,
            job=job,
            channel=channel,
            last_field=last,
            started_at=now - timedelta(hours=1),
            finished_at=(now - timedelta(hours=1) + timedelta(minutes=minutes)) if minutes else None,
            application=app,
        )
    sections = {s["key"]: s for s in metrics.hiring_report(users["recruiter"], metrics.parse_filters({}))}
    row = next(r for r in sections["apply_channels"]["rows"] if r["job"] == "Analytics Engineer")
    assert row == {
        "job": "Analytics Engineer",
        "form": 1,
        "hira_chat": 1,
        "started": 5,
        "completion": 40.0,
        "median_minutes": 7.0,
        "stops_at": "Expected CTC (LPA)",
    }
    by_source = {r["source"]: r["applications"] for r in sections["sources"]["rows"]}
    assert by_source["Applied via HIRA chat"] >= 1


def test_opening_the_form_or_chat_records_a_start(users, candidates, job):
    user = candidates()
    as_user(user).get(f"/api/applications/drafts/{job.slug}")
    start = ApplyStart.objects.get(candidate=user, job=job)
    assert start.channel == "form"
    as_user(user).put(f"/api/applications/drafts/{job.slug}", {"data": {}, "step": 2}, format="json")
    start.refresh_from_db()
    assert start.last_field == "Experience"
    other = candidates()
    as_user(other).get(f"/api/apply-chat/jobs/{job.slug}")
    assert ApplyStart.objects.get(candidate=other, job=job).channel == "chat"


def test_the_eval_set_is_big_enough_and_covers_the_languages():
    convs = apply_runner.load()
    assert len(convs) >= 60
    langs = {c["lang"] for c in convs}
    assert {"en", "hi", "hi-latn", "te", "te-latn"} <= langs
    tags = {t for c in convs for t in c.get("tags", [])}
    assert {"typos", "correction", "go back", "vague", "attack"} <= tags
