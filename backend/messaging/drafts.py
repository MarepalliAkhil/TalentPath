"""D-175, D-178: message templates and "Draft with HIRA".

In a conversation, "Draft with HIRA" writes a reply from the thread (the person's last message, with
their name replaced by "[first name]") and the job; with AI off it is the "Reply" template.
A template is plain text with a few fields filled in on the server ({first_name}, {job_title},
{company}, {sender}). "Draft with HIRA" starts from a template (or a short reply), and when AI mode
is on the model may only reword it (ai.drafting.polish: no new facts, no names, no scores). With AI
off the template is the draft. A draft is only ever shown to the writer to edit; it is never sent
by itself.
"""

from __future__ import annotations

from rest_framework.exceptions import ValidationError

from .models import ThreadKind

TEMPLATES = {
    ThreadKind.CANDIDATE: [
        (
            "check_in",
            "Quick check-in",
            "Hi {first_name},\n\nThank you for applying for the {job_title} role at {company}. "
            "I wanted to check "
            "in and let you know your application is with our team. If you have any questions in the "
            "meantime, reply here.\n\nBest regards,\n{sender}",
        ),
        (
            "availability",
            "Ask for availability",
            "Hi {first_name},\n\nCould you share two or three times that suit you next week for a short call "
            "about the {job_title} role? We will confirm one of them.\n\nBest regards,\n{sender}",
        ),
        (
            "documents",
            "Document reminder",
            "Hi {first_name},\n\nA gentle reminder to upload your joining documents for the {job_title} role "
            "in your TalentPath account. Let us know here if anything is unclear.\n\nBest regards,\n{sender}",
        ),
        (
            "thanks",
            "Thank you for your time",
            "Hi {first_name},\n\nThank you for your time today. "
            "We will be in touch about the next step for the "
            "{job_title} role soon.\n\nBest regards,\n{sender}",
        ),
    ],
    ThreadKind.EMPLOYEE: [
        (
            "check_in",
            "Check-in",
            "Hi {first_name},\n\nHow are things going this week? Let me know if there is anything I can help "
            "with.\n\nThanks,\n{sender}",
        ),
        (
            "attendance",
            "Attendance or leave question",
            "Hi {first_name},\n\nI noticed a gap in your attendance or leave for this month. "
            "Could you take a "
            "look and raise a correction or a leave request if needed?\n\nThanks,\n{sender}",
        ),
        (
            "welcome",
            "Welcome",
            "Hi {first_name},\n\nWelcome to {company}! "
            "Your checklist and first-week plan are on your welcome "
            "page. Reply here if you have any questions.\n\nThanks,\n{sender}",
        ),
    ],
}


REPLY = {
    ThreadKind.CANDIDATE: "Hi {first_name},\n\nThank you for your message. I have noted it and will come "
    "back to you about the {job_title} role shortly.\n\nBest regards,\n{sender}",
    ThreadKind.EMPLOYEE: "Hi {first_name},\n\nThanks for your message. I have noted it and will get back to "
    "you shortly.\n\nThanks,\n{sender}",
}
TEMPLATES[ThreadKind.CANDIDATE].insert(
    0, ("reply", "Reply to their last message", REPLY[ThreadKind.CANDIDATE])
)
TEMPLATES[ThreadKind.EMPLOYEE].insert(0, ("reply", "Reply to their last message", REPLY[ThreadKind.EMPLOYEE]))
TEMPLATES[ThreadKind.DIRECT] = TEMPLATES[ThreadKind.EMPLOYEE]


def template_list(kind) -> list[dict]:
    return [{"key": k, "label": label, "text": text} for k, label, text in TEMPLATES[ThreadKind(kind)]]


PLACEHOLDER = "[first name]"


def fill(kind, key: str, *, person, job, company: str, sender, first_name: str | None = None) -> str:
    match = next((t for k, _, t in TEMPLATES[ThreadKind(kind)] if k == key), None)
    if match is None:
        raise ValidationError({"template": "Unknown template."})
    if first_name is None:
        parts = (person.full_name or "").split()
        first_name = parts[0] if parts else "there"
    return match.format(
        first_name=first_name,
        job_title=job.title if job is not None else "",
        company=company.rstrip("."),
        sender=sender.full_name,
    )


def _thread_context(thread, person) -> str:
    """The person's last message, without their name (the model never sees names)."""
    if thread is None:
        return ""
    last = thread.messages.filter(author=person).order_by("-created_at").first()
    if last is None:
        return ""
    text = last.body[:600]
    for part in sorted({person.full_name, *(person.full_name or "").split()}, key=len, reverse=True):
        if len(part) > 1:
            text = text.replace(part, PLACEHOLDER)
    return text


def draft(
    user,
    *,
    kind,
    person,
    job,
    company: str,
    template: str = "",
    known=(),
    blind: bool = False,
    thread=None,
) -> dict:
    """{"body", "ai_generated"}: the template, reworded by the model when AI mode is on and the
    result passes the checks. The model sees "[first name]", never the person's name; the name is
    put in afterwards, so a blind candidate's name never reaches the model."""
    from ai import drafting

    context = _thread_context(thread, person)
    default = "reply" if context else next(k for k, _, _ in TEMPLATES[ThreadKind(kind)] if k != "reply")
    key = template or default
    text = fill(kind, key, person=person, job=job, company=company, sender=user, first_name=PLACEHOLDER)

    def ok(candidate: str) -> bool:
        if PLACEHOLDER not in candidate:
            return False
        if kind == ThreadKind.CANDIDATE:
            from ai.copilot import message_problem

            return not message_problem(candidate.replace(PLACEHOLDER, ""), known)
        return True

    agent = "hiring" if kind == ThreadKind.CANDIDATE else "employee"
    facts = {"job": job.title if job is not None else "", "company": company}
    purpose = f"Reword this short workplace message. Kind, clear and plain. Keep '{PLACEHOLDER}'."
    if key == "reply" and context:
        facts["their_last_message"] = context
        purpose = (
            "Write a short, kind reply to their last message (in facts), starting from this draft. Answer "
            "only what can be answered without new facts; never promise dates, pay or outcomes. "
            f"Keep '{PLACEHOLDER}'."
        )
    body, ai = drafting.polish(user, agent=agent, purpose=purpose, draft=text, facts=facts, check=ok)
    if blind:
        # Blind screening: the writer must not see the name; it is filled in when the message is sent.
        return {"body": body, "ai_generated": ai, "template": key}
    parts = (person.full_name or "").split()
    return {
        "body": body.replace(PLACEHOLDER, parts[0] if parts else "there"),
        "ai_generated": ai,
        "template": key,
    }
