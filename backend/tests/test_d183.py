"""D-183: every template is different and carries its facts; HIRA drafts follow the conversation and
the context; placeholders for missing facts; rule-based drafts differ by intent; quick rewrites;
the 20-thread evaluation (docs/AI_EVALS.md)."""

import json
import os
from datetime import date, timedelta

import pytest
from django.utils import timezone

from ai import control
from ai.providers import fake
from messaging.models import Message, Thread

pytestmark = pytest.mark.django_db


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
    fake._SCRIPT.clear()


def schedule(
    application, *, stage="technical", name="Technical interview", days=2, link="https://meet.example/abc"
):
    from interviews.models import Interview, InterviewPlan, InterviewRound

    plan, _ = InterviewPlan.objects.get_or_create(job=application.job)
    round_ = InterviewRound.objects.create(plan=plan, order=plan.rounds.count() + 1, name=name, stage=stage)
    start = timezone.now() + timedelta(days=days)
    return Interview.objects.create(
        application=application,
        round=round_,
        status="scheduled",
        starts_at=start,
        ends_at=start + timedelta(hours=1),
        meeting_link=link,
    )


def documents(application, kinds=("pan", "degree")):
    from hr.models import OnboardingDocument

    for kind in kinds:
        OnboardingDocument.objects.create(application=application, kind=kind)


def say(thread, author, text):
    message = Message.objects.create(
        thread=thread,
        author=author,
        body=text,
        direction="incoming" if author == thread.person else "outgoing",
    )
    Thread.objects.filter(pk=thread.pk).update(last_message_at=message.created_at)
    return message


def candidate_thread(client_for, application, opening="Hello from the hiring team."):
    client_for("recruiter").post(
        "/api/messages/threads", {"to": f"application:{application.id}", "body": opening}
    )
    return Thread.objects.get(application=application)


def draft(client, **body):
    r = client.post("/api/messages/draft", body, format="json")
    assert r.status_code == 200, r.data
    return r.data


# ---------------------------------------------------------------- templates
def test_every_template_is_different_and_has_its_facts(users, client_for, application):
    application.job.blind_screening = False
    application.job.save()
    schedule(application)
    schedule(application, stage="hr", name="HR round", days=4)
    documents(application)
    target = f"application:{application.id}"
    keys = [
        t["key"] for t in client_for("recruiter").get(f"/api/messages/templates?to={target}").data["results"]
    ]
    assert set(keys) == {
        "ack_followup",
        "shortlist_assignment",
        "interview_invite",
        "interview_reschedule",
        "hr_round",
        "offer_followup",
        "onboarding_documents",
        "gentle_rejection",
        "general_reply",
    }
    out = {k: draft(client_for("recruiter"), to=target, template=k) for k in keys}
    bodies = [d["body"] for d in out.values()]
    subjects = [d["subject"] for d in out.values()]
    assert len(set(bodies)) == len(bodies) and len(set(subjects)) == len(subjects)
    first = users["candidate"].full_name.split()[0]
    job = application.job.title
    for key, d in out.items():
        assert d["body"].startswith(f"Hi {first},") and d["sent"] is False
        assert d["ai_generated"] is False and d["template"] == key
    assert (
        application.reference in out["ack_followup"]["body"]
        and application.reference in out["ack_followup"]["subject"]
    )
    assert (
        "Applied" in out["ack_followup"]["body"]
        or application.get_status_display() in out["ack_followup"]["body"]
    )
    assert (
        "IST" in out["interview_invite"]["body"]
        and "https://meet.example/abc" in out["interview_invite"]["body"]
    )
    assert "Technical interview" in out["interview_invite"]["body"]
    assert "HR round" in out["hr_round"]["subject"] and "IST" in out["hr_round"]["body"]
    assert (
        "PAN card" in out["onboarding_documents"]["body"] and "Degree" in out["onboarding_documents"]["body"]
    )
    assert "[confirm new interview time]" in out["interview_reschedule"]["body"]
    assert (
        "[confirm offer deadline]" in out["offer_followup"]["body"]
    )  # no offer sent: a placeholder, not a date
    assert "[confirm assignment deadline]" in out["shortlist_assignment"]["placeholders"]
    for key in keys:
        assert job in out[key]["subject"] or job in out[key]["body"]


def test_employee_templates_use_leave_and_joining_facts(users, client_for, team):
    from hr.models import LeaveRequest, LeaveType

    leave_type = LeaveType.objects.create(location=team["me"].location, code="CL", name="Casual leave")
    LeaveRequest.objects.create(
        employee=team["me"], leave_type=leave_type, start=date(2027, 1, 4), end=date(2027, 1, 6), days=3
    )
    target = f"employee:{team['me'].id}"
    keys = [
        t["key"] for t in client_for("manager").get(f"/api/messages/templates?to={target}").data["results"]
    ]
    out = {k: draft(client_for("manager"), to=target, template=k) for k in keys}
    assert len({d["body"] for d in out.values()}) == len(out)
    assert "Mon 04 Jan 2027" in out["leave_reply"]["body"] and "Wed 06 Jan 2027" in out["leave_reply"]["body"]
    assert "pending" in out["leave_reply"]["body"]


# ---------------------------------------------------------------- drafts follow the conversation
@pytest.mark.parametrize(
    ("text", "intent", "expected"),
    [
        ("Could we reschedule my interview to another day?", "reschedule", "different time"),
        ("What is the salary for this role?", "salary", "offer letter"),
        ("Where do I upload my PAN card?", "document", "PAN card"),
        ("I have accepted another offer and want to withdraw.", "withdraw", "withdraw"),
        ("When will I hear back?", "question", "When will I hear back"),
        ("Thanks a lot for the update!", "thanks", "You are welcome"),
    ],
)
def test_rule_based_draft_answers_the_last_message(users, client_for, application, text, intent, expected):
    schedule(application)
    documents(application, ("pan",))
    thread = candidate_thread(client_for, application)
    say(thread, users["candidate"], text)
    d = draft(client_for("recruiter"), thread=str(thread.id))
    assert d["intent"] == intent and d["template"] == "general_reply" and expected in d["body"]
    if intent == "reschedule":
        assert "IST" in d["body"] and "[confirm new interview time]" in d["placeholders"]
    if intent == "salary":
        assert not any(ch.isdigit() for ch in d["body"].split("\n\n")[1])  # never a figure


def test_drafts_differ_by_intent(users, client_for, application):
    thread = candidate_thread(client_for, application)
    bodies = set()
    for text in ("Can we move it to Friday?", "Thank you!", "Is the role remote?", "I want to withdraw."):
        say(thread, users["candidate"], text)
        bodies.add(draft(client_for("recruiter"), thread=str(thread.id))["body"])
    assert len(bodies) == 4


def test_no_previous_messages_writes_the_opening_for_the_stage(users, client_for, application):
    schedule(application)
    d = draft(client_for("recruiter"), to=f"application:{application.id}")
    assert d["template"] == "interview_invite" and d["intent"] == ""
    assert "Thank you for your message" not in d["body"]


def test_when_we_wrote_last_there_is_nothing_to_answer(users, client_for, application):
    thread = candidate_thread(client_for, application)
    say(thread, users["candidate"], "Can I reschedule?")
    say(thread, users["recruiter"], "Sure, I will check.")
    d = draft(client_for("recruiter"), thread=str(thread.id))
    assert d["intent"] == "" and d["template"] == "ack_followup"


def test_drafts_never_include_internal_notes_scores_or_the_blind_name(users, client_for, application):
    from applications.models import ApplicationNote

    users["candidate"].full_name = "Priyanka Sharma"
    users["candidate"].save()
    job = application.job
    job.blind_screening = True
    job.save()
    ApplicationNote.objects.create(
        application=application, author=users["recruiter"], body="SECRET-NOTE strong maybe"
    )
    thread = candidate_thread(client_for, application)
    say(thread, users["candidate"], "Hi, this is Priyanka Sharma. Can we move the interview?")
    d = draft(client_for("recruiter"), thread=str(thread.id))
    assert "Priyanka" not in json.dumps(d) and "Sharma" not in json.dumps(d)
    assert d["body"].startswith("Hi [first name],")
    assert "SECRET-NOTE" not in d["body"] and "score" not in d["body"].lower()


def test_hira_with_the_fake_provider_writes_from_the_context(users, client_for, application, ai_on):
    schedule(application)
    thread = candidate_thread(client_for, application)
    say(thread, users["candidate"], "Could we reschedule? Thursday is difficult.")
    d = draft(client_for("recruiter"), thread=str(thread.id))
    assert d["ai_generated"] is True and "different time" in d["body"]
    sent = "\n".join(m.content for m in fake.LAST)
    assert "Thursday is difficult" in sent  # the last message reached the model
    assert users["candidate"].full_name not in sent  # never the name
    assert "interview_time" in sent and "conversation_latest_first" in sent


def test_hira_text_that_invents_facts_or_drops_placeholders_is_not_used(
    users, client_for, application, ai_on
):
    thread = candidate_thread(client_for, application)
    say(thread, users["candidate"], "Can we reschedule?")
    fake.script("Hi [first name],\n\nSure, your interview is now on 14 March at 4 pm.\n\nBest regards")
    d = draft(client_for("recruiter"), thread=str(thread.id))
    assert d["ai_generated"] is False and "14 March" not in d["body"]  # invented date: rule-based draft
    assert "[confirm new interview time]" in d["body"]


def test_unknown_template_and_permissions(users, client_for, application, open_job, make_user, apply_as):
    from accounts.models import Role

    target = f"application:{application.id}"
    assert (
        client_for("recruiter").post("/api/messages/draft", {"to": target, "template": "nope"}).status_code
        == 400
    )
    other = apply_as(make_user(Role.CANDIDATE), open_job)
    assert (
        client_for("employee").post("/api/messages/draft", {"to": f"application:{other.id}"}).status_code
        == 403
    )
    assert client_for("candidate").post("/api/messages/draft", {"to": target}).status_code == 403


# ---------------------------------------------------------------- quick rewrites
def test_quick_rewrites_differ_and_keep_placeholders(users, client_for, application):
    target = f"application:{application.id}"
    base = draft(client_for("recruiter"), to=target, template="interview_reschedule")["body"]
    out = {}
    for style in ("shorter", "formal", "friendly"):
        r = client_for("recruiter").post(
            "/api/messages/rewrite", {"to": target, "text": base, "style": style}
        )
        assert r.status_code == 200 and r.data["sent"] is False
        out[style] = r.data["body"]
        assert "[confirm new interview time]" in out[style]
    assert len(set(out.values())) == 3 and base not in out.values()
    assert len(out["shorter"]) < len(base)
    assert out["formal"].startswith("Dear ") and "Kind regards," in out["formal"]
    assert out["friendly"].startswith("Hello ") and "I hope you are doing well." in out["friendly"]
    assert (
        client_for("recruiter")
        .post("/api/messages/rewrite", {"to": target, "text": base, "style": "x"})
        .status_code
        == 400
    )
    assert (
        client_for("recruiter")
        .post("/api/messages/rewrite", {"to": target, "text": "", "style": "formal"})
        .status_code
        == 400
    )


# ---------------------------------------------------------------- the 20-thread evaluation
def _eval_cases(users, client_for, application, team, make_user, make_job, apply_as):
    """(name, writer client, draft request, [texts that must appear], [texts that must not])."""
    from accounts.models import Role
    from applications.models import Application
    from hr.models import LeaveRequest, LeaveType

    def fresh_app(title, status="shortlisted"):
        job = make_job(owner=users["recruiter"], title=title)
        app = apply_as(make_user(Role.CANDIDATE), job)
        Application.objects.filter(pk=app.pk).update(status=status)
        app.refresh_from_db()
        return app

    def thread_with(app, *texts):
        client_for("recruiter").post(
            "/api/messages/threads", {"to": f"application:{app.id}", "body": "Hello."}
        )
        thread = Thread.objects.get(application=app)
        for text in texts:
            say(thread, app.candidate, text)
        return {"thread": str(thread.id)}

    rec, mgr = client_for("recruiter"), client_for("manager")
    cases = []
    a = fresh_app("Data Analyst")
    i = schedule(a)
    from interviews.timeutil import fmt

    cases.append(
        (
            "Reschedule request",
            rec,
            thread_with(a, "Can we move my interview? I have an exam."),
            ["different time", fmt(i.starts_at), "[confirm new interview time]"],
            [],
        )
    )
    a = fresh_app("Backend Engineer")
    cases.append(
        (
            "Salary question",
            rec,
            thread_with(a, "What is the CTC for this role?"),
            ["offer letter", "HR round"],
            ["lakh", "LPA"],
        )
    )
    a = fresh_app("QA Engineer", "selected")
    documents(a, ("pan", "relieving_letter"))
    cases.append(
        (
            "Document question",
            rec,
            thread_with(a, "Do I need to upload a relieving letter?"),
            ["Relieving letter", "PAN card", "Onboarding"],
            [],
        )
    )
    a = fresh_app("Support Lead")
    cases.append(
        (
            "Withdrawal",
            rec,
            thread_with(a, "I am no longer interested, please withdraw me."),
            ["withdraw", "Support Lead"],
            ["[answer their question]"],
        )
    )
    a = fresh_app("UX Designer")
    cases.append(
        (
            "General question",
            rec,
            thread_with(a, "Is this role open to freshers?"),
            ["Is this role open to freshers", "[answer their question]"],
            [],
        )
    )
    a = fresh_app("SRE")
    cases.append(
        (
            "Thanks",
            rec,
            thread_with(a, "Thank you so much for the quick reply."),
            ["You are welcome"],
            ["[answer their question]"],
        )
    )
    a = fresh_app("Product Analyst")
    i = schedule(a, name="Case study round", link="https://meet.example/case")
    cases.append(
        (
            "Interview invitation, scheduled",
            rec,
            {"to": f"application:{a.id}", "template": "interview_invite"},
            ["Case study round", fmt(i.starts_at), "https://meet.example/case"],
            ["[confirm interview time]"],
        )
    )
    a = fresh_app("Mobile Developer")
    cases.append(
        (
            "Interview invitation, no time yet",
            rec,
            {"to": f"application:{a.id}", "template": "interview_invite"},
            ["[confirm interview time]", "[add the meeting link]"],
            [],
        )
    )
    a = fresh_app("Frontend Engineer", "applied")
    cases.append(
        (
            "Acknowledgement follow-up",
            rec,
            {"to": f"application:{a.id}", "template": "ack_followup"},
            [a.reference, "Applied", "Frontend Engineer"],
            [],
        )
    )
    a = fresh_app("Data Engineer")
    cases.append(
        (
            "Shortlist and assignment",
            rec,
            {"to": f"application:{a.id}", "template": "shortlist_assignment"},
            ["shortlisted", a.reference, "[confirm assignment deadline]"],
            [],
        )
    )
    a = fresh_app("Platform Engineer", "hr_round")
    i = schedule(a, stage="hr", name="HR round")
    cases.append(
        (
            "HR round",
            rec,
            {"to": f"application:{a.id}", "template": "hr_round"},
            [fmt(i.starts_at), "photo ID"],
            ["[confirm HR round time]"],
        )
    )
    a = fresh_app("Security Analyst", "offer")
    cases.append(
        (
            "Offer follow-up without a sent offer",
            rec,
            {"to": f"application:{a.id}", "template": "offer_followup"},
            ["[confirm offer deadline]", "Security Analyst"],
            [],
        )
    )
    a = fresh_app("Business Analyst", "selected")
    documents(a, ("photo_id", "bank_details"))
    cases.append(
        (
            "Document reminder",
            rec,
            {"to": f"application:{a.id}", "template": "onboarding_documents"},
            ["Photo ID proof", "Bank details", "[confirm joining date]"],
            [],
        )
    )
    a = fresh_app("Content Writer", "technical")
    cases.append(
        (
            "Gentle rejection",
            rec,
            {"to": f"application:{a.id}", "template": "gentle_rejection"},
            ["Content Writer", "not be moving forward"],
            ["score", "ranked"],
        )
    )
    leave_type = LeaveType.objects.create(location=team["me"].location, code="CL", name="Casual leave")
    LeaveRequest.objects.create(
        employee=team["me"],
        leave_type=leave_type,
        start=date(2027, 2, 1),
        end=date(2027, 2, 2),
        days=2,
        status="approved",
    )
    cases.append(
        (
            "Leave reply with a request",
            mgr,
            {"to": f"employee:{team['me'].id}", "template": "leave_reply"},
            ["Mon 01 Feb 2027", "Tue 02 Feb 2027", "approved"],
            ["[confirm"],
        )
    )
    cases.append(
        (
            "Leave reply without a request",
            mgr,
            {"to": f"employee:{team['peers'][1].id}", "template": "leave_reply"},
            ["[confirm start date]", "[confirm end date]"],
            [],
        )
    )
    mgr.post("/api/messages/threads", {"to": f"employee:{team['peers'][2].id}", "body": "Hi"})
    peer_thread = Thread.objects.get(person=team["peers"][2].user)
    say(peer_thread, team["peers"][2].user, "Can we move our 1:1 to next week?")
    cases.append(
        (
            "Employee reschedule",
            mgr,
            {"thread": str(peer_thread.id)},
            ["dates that work for you"],
            ["interview"],
        )
    )
    mgr.post("/api/messages/threads", {"to": f"employee:{team['me'].id}", "body": "Hi"})
    me_thread = Thread.objects.get(person=users["employee"])
    say(me_thread, users["employee"], "Is Friday a company holiday?")
    cases.append(
        (
            "Employee question",
            mgr,
            {"thread": str(me_thread.id)},
            ["Is Friday a company holiday", "[answer their question]"],
            [],
        )
    )
    a = fresh_app("ML Engineer")
    job = a.job
    job.blind_screening = True
    job.save()
    a.candidate.full_name = "Lakshmi Narayanan"
    a.candidate.save()
    cases.append(
        (
            "Blind screening",
            rec,
            thread_with(a, "This is Lakshmi Narayanan, can I reschedule?"),
            ["[first name]", "different time"],
            ["Lakshmi", "Narayanan"],
        )
    )
    a = fresh_app("Cloud Engineer", "offer")
    cases.append(
        (
            "Template plus their question",
            rec,
            {**thread_with(a, "Could I get two more days to decide?"), "template": "offer_followup"},
            ["Could I get two more days to decide", "[confirm offer deadline]"],
            [],
        )
    )
    return cases


def test_draft_evaluation_twenty_threads(users, client_for, application, team, make_user, make_job, apply_as):
    cases = _eval_cases(users, client_for, application, team, make_user, make_job, apply_as)
    assert len(cases) >= 20
    rows, failures = [], []
    for name, client, body, must, must_not in cases:
        d = draft(client, **body)
        missing = [m for m in must if m not in d["body"] and m not in d["subject"]]
        extra = [m for m in must_not if m in d["body"]]
        ok = not missing and not extra
        rows.append(f"| {name} | {d['template']} | {d['intent'] or '-'} | {'pass' if ok else 'FAIL'} |")
        if not ok:
            failures.append((name, missing, extra, d["body"]))
    report = os.environ.get("TP_DRAFT_EVAL_REPORT")
    if report:
        with open(report, "w") as out:
            out.write(
                "| Thread | Template | Intent | Result |\n| --- | --- | --- | --- |\n"
                + "\n".join(rows)
                + "\n"
            )
    assert failures == []
