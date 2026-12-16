"""D-172: official company-style candidate emails and application reference numbers."""

import re
from datetime import UTC, date, timedelta
from types import SimpleNamespace as NS

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Role
from applications import models as app_models
from applications.models import REFERENCE_RE, Application, ApplicationNote
from applications.services import move_application
from interviews import coordinator
from notifications import candidate_emails as ce
from notifications.models import EmailOutbox
from org.models import Company

EVIL = '<script>alert("x")</script> & <b>'
ESCAPED = "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &lt;b&gt;"


def _all_emails(application):
    """Every candidate template, rendered for this application."""
    now = timezone.now()
    start = now + timedelta(days=2)
    interview = NS(
        id=application.id,
        application=application,
        round=NS(name=f"Technical {EVIL}", duration_minutes=60),
        mode="video",
        get_mode_display=lambda: "Video",
        starts_at=start,
        ends_at=start + timedelta(hours=1),
    )
    offer = NS(id=application.id, application=application, expires_on=date.today() + timedelta(days=7))
    employee = NS(
        company=application.job.company,
        company_id=application.job.company_id,
        hired_from_id=offer.id,
        hired_from=offer,
        designation=f"Engineer {EVIL}",
        department=NS(name="Engineering"),
        joined_on=date.today() + timedelta(days=20),
        code="EMP-0001",
        user=application.candidate,
    )
    return [
        ce.application_received(application),
        ce.assignment_invitation(
            application,
            opens=now,
            closes=now + timedelta(hours=8),
            minutes=90,
            link="https://site.example/a/x",
        ),
        ce.interview_invitation(interview, location=f"https://meet.example/{EVIL}", note=f"Video {EVIL}"),
        ce.interview_invitation(interview, location="Phone call", note="", hr_round=True),
        ce.offer_letter(offer),
        ce.onboarding_welcome(employee),
        ce.rejection(application, [NS(title=f"Similar {EVIL}")]),
        ce.status_update(application, f"Stage {EVIL}"),
    ]


@pytest.fixture
def evil_application(application):
    """Every value a template shows holds markup: a company, a job title and a name."""
    company = Company.objects.create(name=f"Acme {EVIL}", logo_color="red;}x{", logo_initials="<i>")
    job = application.job
    job.title = f"Engineer {EVIL}"
    job.company = company
    job.save()
    candidate = application.candidate
    candidate.full_name = '<img src=x onerror="1"> Priya'
    candidate.save()
    application.refresh_from_db()
    return application


# ---------------------------------------------------------------- rendering and escaping
@pytest.mark.django_db
def test_every_template_renders_html_and_text_with_escaped_values(evil_application):
    emails = _all_emails(evil_application)
    assert {e.template for e in emails} == {
        "application_received",
        "assignment",
        "interview",
        "hr_round",
        "offer",
        "onboarding_welcome",
        "rejection",
        "status_update",
    }
    for email in emails:
        assert email.subject and email.text.startswith("Dear ") and email.html.startswith("<!DOCTYPE html>")
        # Markup from data never reaches the HTML unescaped...
        assert "<script" not in email.html and "<img src=x" not in email.html and "<i>" not in email.html
        assert ESCAPED in email.html or "&lt;img src=x" in email.html
        # ...and the plain text carries the values as written (it is never rendered as HTML).
        assert EVIL in email.text or "<img src=x" in email.text
        # An unsafe colour falls back to the brand colour; it never reaches a style attribute.
        assert "red;}" not in email.html


@pytest.mark.django_db
def test_layout_is_email_client_safe_and_signed_by_the_fictional_company(application):
    company = Company.objects.create(name="Northwind Analytics", logo_color="#5B4B8A", logo_initials="NA")
    application.job.company = company
    application.job.save()
    for email in _all_emails(application):
        page = email.html
        assert 'role="presentation"' in page and "max-width:600px" in page and 'width="600"' in page
        assert "<script" not in page and "<link" not in page.lower()  # no scripts, no external CSS
        assert "prefers-color-scheme: dark" in page and 'name="color-scheme"' in page
        assert "#5B4B8A" in page  # the company's colour
        for text in (page, email.text):
            assert "Talent Acquisition Team" in text and "Northwind Analytics" in text
            assert "fictional company for demonstration" in text
            assert "This is an automated message; to reply, use the link above." in text
            assert "equal-opportunity employer" in text and "/privacy" in text
        for href in re.findall(r'href="([^"]+)"', page):
            assert href.startswith(("http://", "https://"))


@pytest.mark.django_db
def test_application_received_has_the_agreed_content(application):
    email = ce.application_received(application)
    ref = application.reference
    assert email.subject == f"Application received: {application.job.title} (Ref {ref})"
    first = application.candidate.full_name.split()[0]
    assert email.text.startswith(f"Dear {first},")
    for line in (
        f"Position: {application.job.title}",
        f"Location: {application.job.location.name}",
        f"Reference: {ref}",
        "WHAT HAPPENS NEXT",
        "our team usually reviews applications within 5 to 7 working days",
        "Track your application: ",
        "Only shortlisted candidates move to the assignment round",
        "everyone who applies hears back from us either way",
    ):
        assert line in email.text
    assert len(re.findall(r"^\d\. ", email.text, flags=re.M)) == 3
    assert "Track your application</a>" in email.html


@pytest.mark.django_db
def test_button_text_stays_readable_on_a_light_company_colour():
    assert ce.on_color("#0B3048") == "#ffffff"
    assert ce.on_color("#B9F12F") == "#111827"  # lime: dark text, as on the site


# ---------------------------------------------------------------- reference numbers
@pytest.mark.django_db
def test_reference_format_and_uniqueness(open_job, make_user, apply_as):
    year = timezone.localtime().year
    refs = [apply_as(make_user(Role.CANDIDATE), open_job).reference for _ in range(25)]
    assert all(REFERENCE_RE.match(r) and r.startswith(f"APP-{year}-") for r in refs)
    assert len(set(refs)) == len(refs)


@pytest.mark.django_db
def test_a_reference_collision_is_retried_and_other_constraints_still_fail(
    application, make_user, open_job, monkeypatch, apply_as
):
    taken = application.reference
    year = int(taken[4:8])
    picks = iter([taken, taken, f"APP-{year}-11111"])
    monkeypatch.setattr(app_models, "new_reference", lambda _year: next(picks))
    other = apply_as(make_user(Role.CANDIDATE), open_job)
    assert other.reference == f"APP-{year}-11111"
    # One application per job and candidate is still enforced, not mistaken for a collision.
    monkeypatch.setattr(app_models, "new_reference", lambda _year: f"APP-{year}-22222")
    with pytest.raises(IntegrityError), transaction.atomic():
        Application.objects.create(job=application.job, candidate=application.candidate)


@pytest.mark.django_db
def test_reference_is_shown_to_candidate_and_staff_but_never_opens_an_application(
    application, client_for, users
):
    mine = client_for("candidate").get("/api/applications").data["results"][0]
    assert mine["reference"] == application.reference
    staff = client_for("recruiter").get(f"/api/applications/{application.id}").data
    assert staff["reference"] == application.reference
    # The reference is a label, not a key: it does not resolve to an application anywhere.
    assert client_for("candidate").get(f"/api/applications/{application.reference}").status_code == 404
    assert client_for("anonymous").get("/api/applications").status_code in (401, 403)


# ---------------------------------------------------------------- no internal data
@pytest.mark.django_db
def test_candidate_emails_never_carry_notes_scores_reasons_or_other_candidates(
    application, users, open_job, make_user, apply_as
):
    rival = make_user(Role.CANDIDATE, name="Rival Candidate")
    apply_as(rival, open_job)
    secret = "Weak on SQL, do not hire (internal)"
    ApplicationNote.objects.create(application=application, author=users["recruiter"], body=secret)
    move_application(application, "shortlisted", users["recruiter"])
    move_application(
        application,
        "rejected",
        users["recruiter"],
        reason="skills_gap",
        note="Interview was poor; internal only",
    )
    emails = EmailOutbox.objects.filter(to_email=application.candidate.email)
    assert emails.filter(kind="application_status").count() == 2
    rejection = emails.filter(subject__startswith="Your application for").get()
    assert f"(Ref {application.reference})" in rejection.subject and "See similar jobs" in rejection.html_body
    for email in emails:
        everything = f"{email.subject}\n{email.body}\n{email.html_body}".lower()
        for word in (
            secret.lower(),
            "internal only",
            "skills_gap",
            "skills gap",
            "fit score",
            "score:",
            "rival",
        ):
            assert word not in everything, (email.kind, word)
        assert rival.email not in everything


# ---------------------------------------------------------------- the .ics attachment
def _ics_problems(text: str) -> list[str]:
    problems = []
    if not text.endswith("\r\n"):
        problems.append("must end with CRLF")
    lines = text.split("\r\n")[:-1]
    if any("\n" in line for line in lines):
        problems.append("bare LF")
    if any(len(line.encode()) > 75 for line in lines):
        problems.append("line longer than 75 octets")
    unfolded = re.sub(r"\r\n[ \t]", "", text).split("\r\n")
    if unfolded[0] != "BEGIN:VCALENDAR" or unfolded[-2] != "END:VCALENDAR":
        problems.append("not one VCALENDAR")
    if unfolded.count("BEGIN:VEVENT") != 1 or unfolded.count("END:VEVENT") != 1:
        problems.append("not one VEVENT")
    keys = {line.split(":", 1)[0].split(";", 1)[0] for line in unfolded if ":" in line}
    for key in ("VERSION", "PRODID", "METHOD", "UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"):
        if key not in keys:
            problems.append(f"missing {key}")
    for key in ("DTSTART", "DTEND", "DTSTAMP"):
        value = next((line.split(":", 1)[1] for line in unfolded if line.startswith(key + ":")), "")
        if not re.fullmatch(r"\d{8}T\d{6}Z", value):
            problems.append(f"{key} not a UTC date-time")
    return problems


@pytest.mark.django_db
def test_interview_invitation_is_official_and_carries_a_valid_ics(plan_job, users, apply_as):
    from interviews.models import Interview, InterviewPlan

    company = Company.objects.create(name="Harbor & Pine, Inc.", logo_color="#1B6B41")
    plan_job.company = company
    plan_job.save()
    application = apply_as(users["candidate"], plan_job)
    round_ = InterviewPlan.objects.get(job=plan_job).rounds.get(order=1)
    interview = Interview.objects.create(application=application, round=round_, mode=round_.mode)
    coordinator.propose(interview)
    slot = interview.slots.order_by("starts_at").first()
    coordinator.confirm(interview, slot.id)
    invite = EmailOutbox.objects.get(to_email=application.candidate.email, kind="interview_scheduled")
    assert invite.subject.startswith(f"Interview invitation: {plan_job.title}, ")
    assert invite.subject.endswith(f"(Ref {application.reference})")
    for label in ("Date: ", "Time: ", "Time zone: India Standard Time (IST, UTC+05:30)", "Mode: ", "Round: "):
        assert label in invite.body
    assert invite.attachment_name == "interview.ics" and invite.attachment_type == "text/calendar"
    assert _ics_problems(invite.attachment) == []
    unfolded = re.sub(r"\r\n[ \t]", "", invite.attachment)
    assert "Harbor & Pine\\, Inc." in unfolded  # the company, with the comma escaped per RFC 5545
    interview.refresh_from_db()
    stamp = interview.starts_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    assert f"DTSTART:{stamp}" in unfolded


# ---------------------------------------------------------------- admin previews
@pytest.mark.django_db
def test_admin_previews_every_template_with_sample_data_only(client_for, application):
    response = client_for("admin").get("/api/outbox/previews")
    assert response.status_code == 200
    rows = response.data["results"]
    assert [r["template"] for r in rows] == list(ce.LABELS)
    assert all(r["html"].startswith("<!DOCTYPE html>") and r["text"] and r["subject"] for r in rows)
    assert [r["template"] for r in rows if r["attachment"]] == ["interview", "hr_round"]
    assert all(_ics_problems(r["attachment"]["content"]) == [] for r in rows if r["attachment"])
    # Sample data only: no real candidate or application appears in a preview.
    blob = str(rows)
    assert application.candidate.email not in blob and application.reference not in blob
    for role in ("recruiter", "hr", "candidate", "anonymous"):
        assert client_for(role).get("/api/outbox/previews").status_code in (401, 403)
