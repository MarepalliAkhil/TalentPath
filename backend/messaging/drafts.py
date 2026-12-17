"""D-175, D-178, D-183: message templates and "Draft with HIRA".

Templates. Each one has its own purpose, subject and body, filled from real data on the server: the
person's first name (as "[first name]" until sent, so blind screening holds), the job title, the
company, the application reference, the stage, the next interview or HR round, the assignment
deadline, the offer deadline, outstanding joining documents, the joining date, leave dates and a link.
A fact the data does not have is written as a visible placeholder such as "[confirm interview time]",
never guessed. Pay, scores and internal notes are never used.

Context for "Draft with HIRA" (and nothing else): the selected thread's previous messages (latest
first, trimmed, names replaced), the person's current stage and job, upcoming events (interview time,
deadlines) and the chosen template's purpose.

- With the AI provider on, HIRA writes from that context and must reply to what the last incoming
  message actually said; the result is checked (no new numbers or dates, placeholders kept, nothing
  about scores or personal details for candidates) or the rule-based draft is used.
- With the AI off (or the fake provider), the draft is rule-based: the template (or a general reply)
  plus one reply line chosen by simple intent detection on the last incoming message (reschedule,
  salary, document, withdraw, question, thanks). Drafts therefore still differ by context.
- Quick rewrites: Shorter, More formal, Friendlier (AI when on, rules otherwise).

A draft is only ever shown to the writer to edit; it is never sent by itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import ThreadKind

PLACEHOLDER = "[first name]"
FILL_RE = re.compile(r"\[(?!first name\])[^\[\]\n]{2,60}\]")
MAX_CONTEXT_MESSAGES = 6
MAX_MESSAGE_CHARS = 400


# ---------------------------------------------------------------- context
@dataclass
class Context:
    kind: str
    first_name: str = PLACEHOLDER
    job_title: str = ""
    company: str = ""
    sender: str = ""
    reference: str = ""
    stage: str = ""
    applied_on: str = ""
    interview_time: str = ""
    interview_round: str = ""
    meeting_link: str = ""
    hr_round_time: str = ""
    assignment_deadline: str = ""
    offer_deadline: str = ""
    joining_date: str = ""
    pending_documents: list[str] = field(default_factory=list)
    leave_from: str = ""
    leave_to: str = ""
    leave_status: str = ""
    link: str = ""
    subject: str = ""
    # latest first: [{"from": "them" | "us", "text": ...}]
    messages: list[dict] = field(default_factory=list)
    last_incoming: str = ""

    def facts(self) -> dict:
        """What the model may use (no names, no pay, no scores, no internal notes)."""
        values = {
            "job": self.job_title,
            "company": self.company,
            "reference": self.reference,
            "stage": self.stage,
            "applied_on": self.applied_on,
            "interview_time": self.interview_time,
            "interview_round": self.interview_round,
            "meeting_link": self.meeting_link,
            "hr_round_time": self.hr_round_time,
            "assignment_deadline": self.assignment_deadline,
            "offer_deadline": self.offer_deadline,
            "joining_date": self.joining_date,
            "documents_still_to_upload": ", ".join(self.pending_documents),
            "leave_dates": f"{self.leave_from} to {self.leave_to}" if self.leave_from else "",
            "leave_status": self.leave_status,
            "link": self.link,
            "conversation_latest_first": self.messages,
        }
        return {k: v for k, v in values.items() if v}


def _date(value) -> str:
    from datetime import date, datetime

    if not value:
        return ""
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return ""
    if isinstance(value, datetime):
        value = timezone.localtime(value).date()
    return f"{value:%a %d %b %Y}"


def _scrub(text: str, person) -> str:
    """The person's name becomes "[first name]" (the model and blind screening never see it)."""
    names = {person.full_name or "", *(person.full_name or "").split()}
    for part in sorted(names, key=len, reverse=True):
        if len(part) > 1:
            text = re.sub(rf"\b{re.escape(part)}\b", PLACEHOLDER, text)
    return text


def build_context(user, *, kind, person, job, company: str, application=None, thread=None) -> Context:
    """Everything a template or HIRA may use, from the database, for this writer and person."""
    from django.conf import settings

    from interviews.models import Interview, InterviewStatus, RoundStage
    from interviews.timeutil import fmt

    ctx = Context(
        kind=str(kind),
        job_title=job.title if job is not None else "",
        company=(company or "").rstrip("."),
        sender=user.full_name,
        subject=thread.subject if thread is not None else "",
    )
    site = settings.SITE_URL.rstrip("/")
    ctx.link = f"{site}/messages/{thread.id}" if thread is not None else site
    now = timezone.now()
    if application is not None:
        ctx.reference = application.reference
        ctx.stage = application.get_status_display()
        ctx.applied_on = _date(application.created_at)
        if thread is None:
            ctx.link = f"{site}/applications"
        upcoming = list(
            Interview.objects.filter(
                application=application, status=InterviewStatus.SCHEDULED, starts_at__gte=now
            )
            .select_related("round")
            .order_by("starts_at")
        )
        technical = next((i for i in upcoming if i.round.stage != RoundStage.HR), None)
        hr = next((i for i in upcoming if i.round.stage == RoundStage.HR), None)
        if technical is not None:
            ctx.interview_time = fmt(technical.starts_at)
            ctx.interview_round = technical.round.name
            ctx.meeting_link = technical.meeting_link
        if hr is not None:
            ctx.hr_round_time = fmt(hr.starts_at)
            ctx.meeting_link = ctx.meeting_link or hr.meeting_link
        from assessments.models import AssignmentAttempt

        attempt = AssignmentAttempt.objects.filter(application=application, submitted_at__isnull=True).first()
        if attempt is not None:
            ctx.assignment_deadline = fmt(attempt.deadline_at or attempt.window_end)
        offer = application.offers.order_by("-created_at").first()
        if offer is not None and offer.sent_at and offer.status == "sent":
            ctx.offer_deadline = _date(offer.expires_on)
        if offer is not None and offer.status in ("sent", "accepted"):
            ctx.joining_date = _date((offer.data or {}).get("joining_date"))
        from hr.models import RESOLVED_DOC_STATUSES

        ctx.pending_documents = [
            d.get_kind_display()
            for d in application.documents.exclude(status__in=RESOLVED_DOC_STATUSES).order_by("created_at")
        ]
    elif str(kind) in (ThreadKind.EMPLOYEE, ThreadKind.DIRECT):
        from hr.models import Employee, LeaveRequest

        employee = Employee.objects.filter(user=person).first()
        if employee is not None:
            leave = LeaveRequest.objects.filter(employee=employee).order_by("-created_at").first()
            if leave is not None:
                ctx.leave_from, ctx.leave_to = _date(leave.start), _date(leave.end)
                ctx.leave_status = leave.get_status_display()
            if employee.joined_on and employee.joined_on >= timezone.localdate():
                ctx.joining_date = _date(employee.joined_on)
    if thread is not None:
        rows = list(thread.messages.order_by("-created_at")[:MAX_CONTEXT_MESSAGES])
        ctx.messages = [
            {
                "from": "them" if m.author_id == person.pk else "us",
                "text": _scrub(m.body, person)[:MAX_MESSAGE_CHARS],
            }
            for m in rows
        ]
        # Only an answer still waiting counts: if we wrote after it, there is nothing to reply to.
        if rows and rows[0].author_id == person.pk:
            ctx.last_incoming = _scrub(rows[0].body, person)[:MAX_MESSAGE_CHARS]
    return ctx


# ---------------------------------------------------------------- intent (rule-based)
INTENT_WORDS = [
    (
        "withdraw",
        r"withdraw|no longer interested|not interested any ?more|accepted (another|an other) offer|"
        r"decline (the|this) (offer|role|position)|pull out",
    ),
    (
        "reschedule",
        r"reschedul|another (time|slot|day)|different (time|slot|day)|change the (time|date|slot)|"
        r"move (the|my|it|our) ?(interview|call|round)?|shift (it|the)|postpone|"
        r"can'?t make it|cannot make it|not available (on|at|then)|clash|prepone",
    ),
    (
        "document",
        r"document|upload|aadhaar|aadhar|\bpan\b|certificate|marksheet|relieving|payslip|bank details|"
        r"passport",
    ),
    ("salary", r"salary|\bctc\b|compensation|package|\bpay\b|hike|stipend"),
    ("question", r"\?|^(what|when|how|where|which|who|can|could|is|are|do|does|will|would|should)\b"),
    ("thanks", r"\bthank|\bthanks\b|appreciate|grateful"),
]


def detect_intent(text: str) -> str:
    low = (text or "").strip().lower()
    if not low:
        return ""
    for intent, pattern in INTENT_WORDS:
        if re.search(pattern, low, re.M):
            return intent
    return "other"


def _question_topic(text: str) -> str:
    first = next((s.strip() for s in re.split(r"(?<=\?)\s+|\n", text or "") if "?" in s), "")
    first = first or (text or "").strip().split("\n")[0]
    return re.sub(r"\s+", " ", first)[:80].rstrip("?").strip()


def reply_line(ctx: Context, intent: str) -> str:
    """One passage that answers the last incoming message, from the data only."""
    candidate = ctx.kind == ThreadKind.CANDIDATE
    if intent == "reschedule":
        if not candidate:
            return (
                "Thanks for letting me know. Please share the dates that work for you and I will adjust "
                "the plan."
            )
        current = (
            f" Your {ctx.interview_round or 'interview'} is currently on {ctx.interview_time}."
            if ctx.interview_time
            else ""
        )
        return (
            f"Thank you for letting us know that you need a different time.{current} Please share two or "
            "three slots that suit you and we will confirm [confirm new interview time]."
        )
    if intent == "salary":
        return (
            "On pay: the details are in the offer letter, and HR walks you through the salary process at the "
            "HR round. I am not able to share figures in a message."
        )
    if intent == "document":
        if ctx.pending_documents:
            listed = ", ".join(ctx.pending_documents[:4])
            return (
                f"About the documents: these are still to upload: {listed}. You can upload them in your "
                "TalentPath account under Onboarding, and reply here if one is not available yet."
            )
        return (
            "About the documents: you can upload them in your TalentPath account under Onboarding. "
            "[confirm which document they asked about]"
        )
    if intent == "withdraw":
        what = f"the {ctx.job_title} process" if ctx.job_title else "the process"
        return (
            f"Thank you for letting us know. We have noted that you would like to withdraw from {what}; "
            "we wish you all the best."
        )
    if intent == "question":
        topic = _question_topic(ctx.last_incoming)
        return f'Thank you for your question about "{topic}". [answer their question]'
    if intent == "thanks":
        return "You are welcome, and thank you for your time."
    if intent == "other":
        return "Thank you for your message; I have noted it. [reply to their message]"
    return ""


# ---------------------------------------------------------------- templates
def _or(value: str, placeholder: str) -> str:
    return value or f"[{placeholder}]"


def _docs(ctx: Context) -> str:
    return (
        ", ".join(ctx.pending_documents) if ctx.pending_documents else "[confirm which documents are pending]"
    )


@dataclass(frozen=True)
class Template:
    key: str
    label: str
    purpose: str
    kinds: tuple


C, E, D = ThreadKind.CANDIDATE, ThreadKind.EMPLOYEE, ThreadKind.DIRECT
TEMPLATE_LIST = [
    Template(
        "ack_followup",
        "Application received: follow-up",
        "Confirm the application is with the team and say where it stands; no promises about outcomes.",
        (C,),
    ),
    Template(
        "shortlist_assignment",
        "Shortlisted: assignment",
        "Tell them they are shortlisted and explain the assignment and its deadline.",
        (C,),
    ),
    Template(
        "interview_invite",
        "Interview invitation",
        "Invite them to the interview with its time, round and joining link.",
        (C,),
    ),
    Template(
        "interview_reschedule",
        "Interview reschedule",
        "Move the interview to a new time and ask them to confirm.",
        (C,),
    ),
    Template("hr_round", "HR round", "Invite them to the HR round and say what to keep ready.", (C,)),
    Template(
        "offer_followup",
        "Offer follow-up",
        "Follow up on the offer that was sent: deadline, where to read it, questions welcome; no figures.",
        (C,),
    ),
    Template(
        "onboarding_documents",
        "Onboarding document reminder",
        "Remind them which joining documents are still to upload, before the joining date.",
        (C, E),
    ),
    Template(
        "gentle_rejection",
        "Gentle rejection",
        "Tell them kindly that we will not move forward; no reasons, scores or comparisons.",
        (C,),
    ),
    Template(
        "leave_reply",
        "Leave approval reply",
        "Reply about their leave request: its dates and status.",
        (E, D),
    ),
    Template("general_reply", "General reply", "Reply to their last message.", (C, E, D)),
    Template(
        "attendance",
        "Attendance or leave question",
        "Ask them to fix a gap in their attendance or leave records.",
        (E, D),
    ),
    Template("check_in", "Check-in", "A short friendly check-in.", (E, D)),
    Template("welcome", "Welcome", "Welcome a new joiner and point them to their welcome page.", (E,)),
]
BY_KEY = {t.key: t for t in TEMPLATE_LIST}
SIGN_OFF = {C: "Best regards", E: "Thanks", D: "Thanks"}


def _subject(key: str, c: Context) -> str:
    general = c.subject or (f"Your application for {c.job_title}" if c.job_title else "your message")
    return {
        "ack_followup": f"Your application for {c.job_title} ({_or(c.reference, 'reference')})",
        "shortlist_assignment": f"Next step for {c.job_title}: your assignment",
        "interview_invite": (
            f"Interview for {c.job_title} on {_or(c.interview_time, 'confirm interview time')}"
        ),
        "interview_reschedule": f"New time for your {c.job_title} interview",
        "hr_round": f"HR round for {c.job_title} on {_or(c.hr_round_time, 'confirm HR round time')}",
        "offer_followup": f"Your offer for {c.job_title}",
        "onboarding_documents": "Joining documents still to upload"
        + (f" for {c.job_title}" if c.job_title else ""),
        "gentle_rejection": f"Update on your application for {c.job_title}",
        "leave_reply": f"Your leave from {_or(c.leave_from, 'confirm leave dates')}",
        "general_reply": general if general.startswith("Re:") else f"Re: {general}",
        "check_in": "Checking in",
        "attendance": "Your attendance this month",
        "welcome": f"Welcome to {_or(c.company, 'company')}",
    }[key]


def _body(key: str, c: Context) -> str:
    applied = f" on {c.applied_on}" if c.applied_on else ""
    moved_from = f" from {c.interview_time}" if c.interview_time else ""
    first_day = f", and your first day is {c.joining_date}" if c.joining_date else ""
    status = c.leave_status.lower() if c.leave_status else ""
    return {
        "ack_followup": (
            f"Thank you for applying for the {c.job_title} role at {c.company}{applied}. Your "
            "application (reference "
            f"{_or(c.reference, 'reference')}) is with our recruitment team and is currently at the "
            f'"{_or(c.stage, "confirm stage")}" stage. We will email you at each step, and you can '
            "follow it any "
            f"time at {c.link}."
        ),
        "shortlist_assignment": (
            f"Good news: you have been shortlisted for the {c.job_title} role. The next step is a "
            "short online "
            "assignment in your TalentPath account; please complete it by "
            f"{_or(c.assignment_deadline, 'confirm assignment deadline')}. You will find it under "
            "application "
            f"{_or(c.reference, 'reference')} at {c.link}."
        ),
        "interview_invite": (
            f"We would like to invite you to the {_or(c.interview_round, 'interview round')} for "
            f"the {c.job_title} "
            f"role on {_or(c.interview_time, 'confirm interview time')}. Join here: "
            f"{_or(c.meeting_link, 'add the meeting link')}. Please reply if the time does not suit you."
        ),
        "interview_reschedule": (
            f"We need to move your {_or(c.interview_round, 'interview')} for the {c.job_title} "
            f"role{moved_from} "
            "to [confirm new interview time]. Please reply to confirm the new time works for you, "
            "or share two "
            "other slots. We are sorry for the change."
        ),
        "hr_round": (
            f"Thank you for your time in the interviews for {c.job_title}. We would like to invite "
            "you to the HR "
            f"round on {_or(c.hr_round_time, 'confirm HR round time')}. Please keep a government "
            "photo ID ready; "
            "the HR team will go through the joining process and answer your questions."
        ),
        "offer_followup": (
            f"We sent you an offer for the {c.job_title} role at {c.company}. You can read it and "
            "respond in your "
            "TalentPath account; it is valid until "
            f"{_or(c.offer_deadline, 'confirm offer deadline')}. If anything "
            "in it is unclear, reply here and we will set up a call."
        ),
        "onboarding_documents": (
            f"A reminder to upload your joining documents: still to upload are {_docs(c)}. Please "
            "add them in "
            "your TalentPath account under Onboarding before your joining date "
            f"({_or(c.joining_date, 'confirm joining date')}). Reply here if a document is not available yet."
        ),
        "gentle_rejection": (
            f"Thank you for your interest in the {c.job_title} role at {c.company} and for the "
            "time you gave us. "
            "After careful thought, we will not be moving forward with your application this "
            "time. We would be "
            "glad to see you apply for future roles that match your experience."
        ),
        "leave_reply": (
            f"About your leave from {_or(c.leave_from, 'confirm start date')} to "
            f"{_or(c.leave_to, 'confirm end date')}: it is {_or(status, 'confirm status')} in "
            "TalentPath. Please "
            "hand over anything urgent before you go."
        ),
        "general_reply": "Thank you for your message; I have noted it. [reply to their message]",
        "check_in": "How are things going this week? Let me know if there is anything I can help with.",
        "attendance": (
            "I noticed a gap in your attendance or leave for this month. Could you take a look and raise a "
            "correction or a leave request in TalentPath if needed?"
        ),
        "welcome": (
            f"Welcome to {_or(c.company, 'company')}! Your checklist and first-week plan are on your welcome "
            f"page{first_day}. Reply here if you have any questions."
        ),
    }[key]


def templates_for(kind) -> list[Template]:
    kind = ThreadKind(kind)
    return [t for t in TEMPLATE_LIST if kind in t.kinds]


def template_list(kind) -> list[dict]:
    return [{"key": t.key, "label": t.label, "purpose": t.purpose} for t in templates_for(kind)]


def compose(ctx: Context, key: str, intent: str = "") -> tuple[str, str]:
    """(subject, body) from a template and, when there is something to answer, a reply line."""
    template = BY_KEY.get(key)
    if template is None or ThreadKind(ctx.kind) not in template.kinds:
        raise ValidationError({"template": "Unknown template."})
    body = _body(key, ctx)
    line = reply_line(ctx, intent) if intent else ""
    if key == "general_reply":
        body = line or body
    elif line:
        body = f"{line}\n\n{body}"
    sign = SIGN_OFF.get(ThreadKind(ctx.kind), "Thanks")
    return _subject(key, ctx), f"Hi {ctx.first_name},\n\n{body}\n\n{sign},\n{ctx.sender}"


def placeholders(text: str) -> list[str]:
    """Facts the writer must fill in before sending ("[confirm interview time]")."""
    return list(dict.fromkeys(m.group(0) for m in FILL_RE.finditer(text or "")))


# ---------------------------------------------------------------- the draft
def default_template(ctx: Context) -> str:
    """No template chosen: a reply when they wrote last, else the opening for where they are."""
    if ctx.last_incoming:
        return "general_reply"
    if ctx.kind != ThreadKind.CANDIDATE:
        return "check_in"
    for key, fact in (
        ("offer_followup", ctx.offer_deadline),
        ("onboarding_documents", ctx.pending_documents),
        ("hr_round", ctx.hr_round_time),
        ("interview_invite", ctx.interview_time),
        ("shortlist_assignment", ctx.assignment_deadline),
    ):
        if fact:
            return key
    return "ack_followup"


def _checker(kind, must_keep, known, sender: str = ""):
    def ok(candidate: str) -> bool:
        if any(p not in candidate for p in must_keep):
            return False
        if kind == ThreadKind.CANDIDATE:
            from ai.copilot import message_problem

            # The writer's own name in the sign-off is not the candidate's personal detail.
            text = (
                candidate.replace(PLACEHOLDER, "").replace(sender, "")
                if sender
                else candidate.replace(PLACEHOLDER, "")
            )
            return not message_problem(text, known)
        return True

    return ok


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
    application=None,
) -> dict:
    """{"subject", "body", "ai_generated", "template", "intent", "placeholders"}. Rule-based first; with
    AI mode on HIRA writes from the same context and its text is kept only if it passes the checks."""
    from ai import drafting

    ctx = build_context(
        user, kind=kind, person=person, job=job, company=company, application=application, thread=thread
    )
    key = template or default_template(ctx)
    intent = detect_intent(ctx.last_incoming)
    subject, base = compose(ctx, key, intent)
    purpose = (
        f"Write the message for this purpose: {BY_KEY[key].purpose} "
        + (
            "It must reply to what their last message (the first 'them' item in the conversation) "
            "actually says. "
            if ctx.last_incoming
            else "There are no earlier messages to answer: write the opening message. "
        )
        + "Use only the facts given; never invent dates, times, numbers, pay or promises. Keep every "
        f"bracketed placeholder exactly, including '{PLACEHOLDER}'. "
        "Kind, clear, plain English, under 150 words."
    )
    check = _checker(kind, [PLACEHOLDER, *placeholders(base)], known, user.full_name)
    agent = "hiring" if kind == ThreadKind.CANDIDATE else "employee"
    body, ai = drafting.polish(user, agent=agent, purpose=purpose, draft=base, facts=ctx.facts(), check=check)
    if not blind:
        parts = (person.full_name or "").split()
        first = parts[0] if parts else "there"
        body, subject = body.replace(PLACEHOLDER, first), subject.replace(PLACEHOLDER, first)
    return {
        "subject": subject,
        "body": body,
        "template": key,
        "intent": intent,
        "ai_generated": ai,
        "placeholders": placeholders(body),
    }


# ---------------------------------------------------------------- quick rewrites
STYLES = {
    "shorter": "Make it shorter: about half the length, same facts.",
    "formal": "Make it more formal and polite, same facts.",
    "friendly": "Make it warmer and friendlier, same facts.",
}
CONTRACTIONS = {
    "I'm": "I am",
    "can't": "cannot",
    "won't": "will not",
    "don't": "do not",
    "it's": "it is",
    "we're": "we are",
    "you're": "you are",
    "let's": "let us",
    "I'll": "I will",
    "we'll": "we will",
}
SIGN_RE = re.compile(r"^(best regards|kind regards|warm regards|regards|thanks|thank you|cheers)\b", re.I)


def _split(text: str) -> tuple[str, list[str], str]:
    """(greeting, body paragraphs, sign-off) of a message."""
    paragraphs = [p for p in (text or "").strip().split("\n\n") if p.strip()]
    greeting = paragraphs[0] if paragraphs and re.match(r"^(hi|hello|dear)\b", paragraphs[0], re.I) else ""
    sign = paragraphs[-1] if len(paragraphs) > 1 and SIGN_RE.match(paragraphs[-1]) else ""
    body = paragraphs[1 if greeting else 0 : len(paragraphs) - (1 if sign else 0)]
    return greeting, body, sign


def rewrite_rules(text: str, style: str) -> str:
    greeting, body, sign = _split(text)
    if style == "shorter":
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", " ".join(body).strip()) if s]
        keep = sentences[:2] + [s for s in sentences[2:] if FILL_RE.search(s) or PLACEHOLDER in s]
        body = [" ".join(keep)]
    elif style == "formal":
        greeting = re.sub(r"^(Hi|Hello)\b", "Dear", greeting)
        formal = []
        for p in body:
            for a, b in CONTRACTIONS.items():
                p = re.sub(rf"\b{re.escape(a)}\b", b, p)
            formal.append(p)
        body = formal
        sign = re.sub(r"^(Best regards|Thanks|Warm regards|Cheers),?", "Kind regards,", sign)
    elif style == "friendly":
        greeting = re.sub(r"^(Dear|Hi)\b", "Hello", greeting)
        if body and not body[0].startswith("I hope"):
            body = ["I hope you are doing well.", *body]
        sign = re.sub(r"^(Best regards|Kind regards|Thanks),?", "Warm regards,", sign)
    else:
        raise ValidationError({"style": "Choose shorter, formal or friendly."})
    return "\n\n".join(p for p in [greeting, *body, sign] if p)


def rewrite(user, *, text: str, style: str, kind, known=()) -> dict:
    """A quick rewrite of the writer's own text (never sent by itself)."""
    from ai import drafting

    if style not in STYLES:
        raise ValidationError({"style": "Choose shorter, formal or friendly."})
    text = (text or "").strip()[:5000]
    if not text:
        raise ValidationError({"text": "Write or draft something first."})
    base = rewrite_rules(text, style)
    check = _checker(
        kind, [p for p in [PLACEHOLDER, *placeholders(text)] if p in text], known, user.full_name
    )
    agent = "hiring" if kind == ThreadKind.CANDIDATE else "employee"
    purpose = f"{STYLES[style]} Keep every bracketed placeholder, name, date, number and link exactly."
    body, ai = drafting.polish(
        user, agent=agent, purpose=purpose, draft=base, facts={"original": text}, check=check
    )
    return {"body": body, "ai_generated": ai, "style": style, "placeholders": placeholders(body)}
