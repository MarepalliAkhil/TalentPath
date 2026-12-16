# ruff: noqa: E501  (inline e-mail HTML: table rows stay on one line each)
"""Official, company-style candidate emails (D-172).

Every email a candidate gets about an application uses one layout, in the job's fictional
company's name and colour (never a real company):

- a header with the company's initials mark and name;
- a greeting by first name, a short message and a summary table (position, location, reference
  and the details of that step);
- "What happens next" as numbered steps with realistic timings;
- one button, with the link also written out;
- a signature from the Talent Acquisition Team, then the privacy line, the equal-opportunity
  statement, the automated-message note and the "fictional company for demonstration" address.

Rules: the layout is tables with inline styles at 600 px (Gmail and Outlook), with a dark-mode
block for clients that support it; every value is HTML-escaped; links must be http(s); and the
builders take only what a candidate may see: no notes, scores, fit bands, rejection reasons or
other candidates. `build()` returns an `Email` (subject, text, html) that `notify()` sends.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from django.conf import settings

from core.brand import get_brand

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
TIME_ZONE = "India Standard Time (IST, UTC+05:30)"
EEO = (
    "{company} is an equal-opportunity employer. We consider every application on its merits, "
    "without regard to gender, religion, caste, disability, age, sexual orientation or any other "
    "personal characteristic."
)
AUTOMATED = "This is an automated message; to reply, use the link above."


@dataclass(frozen=True)
class Email:
    """One rendered candidate email."""

    template: str  # e.g. "application_received"; the admin preview lists these
    subject: str
    text: str
    html: str


@dataclass
class Content:
    """What one email says. Everything here is plain text; `render()` escapes it."""

    template: str
    subject: str
    preheader: str
    first_name: str
    intro: list[str]
    summary: list[tuple[str, str]]
    steps: list[str] = field(default_factory=list)
    steps_title: str = "What happens next"
    button: str = ""
    link: str = ""
    notes: list[str] = field(default_factory=list)
    closing: str = "We appreciate your interest and wish you the very best."
    # D-175: essential process emails (interview, HR round, offer) always go; the others carry a
    # "choose which emails you get" link to the profile's email preferences.
    essential: bool = False
    preferences_link: str = ""


# ---------------------------------------------------------------- company and helpers
@dataclass(frozen=True)
class Company:
    name: str
    color: str
    initials: str


def company_for(job=None, company=None) -> Company:
    """The job's fictional company, or the platform's fictional employer when a job has none."""
    company = company or (getattr(job, "company", None) if job is not None else None)
    brand = get_brand()
    if company is not None:
        color = company.logo_color if HEX.match(company.logo_color or "") else brand["colors"]["primary"]
        initials = (company.logo_initials or _initials(company.name))[:3]
        return Company(company.name, color, initials)
    name = brand["employerName"]
    return Company(name, brand["colors"]["primary"], _initials(name))


def _initials(name: str) -> str:
    return "".join(w[0] for w in name.split()[:2]).upper() or "TP"


def first_name(user) -> str:
    full = (getattr(user, "full_name", "") or "").strip()
    return full.split()[0] if full else "there"


def site_link(path: str) -> str:
    return f"{settings.SITE_URL.rstrip('/')}{path}"


def _safe_url(url: str) -> str:
    url = (url or "").strip()
    return url if url.startswith(("https://", "http://")) and " " not in url else ""


def _luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def on_color(hex_color: str) -> str:
    """White or near-black text on the company colour, whichever reads better (WCAG contrast)."""
    lum = _luminance(hex_color)
    return "#ffffff" if (1.05 / (lum + 0.05)) >= 4.5 else "#111827"


def day(value: date | datetime) -> str:
    """Tue 24 Nov 2026"""
    return value.strftime("%a %d %b %Y").replace(" 0", " ")


# ---------------------------------------------------------------- the layout
_DOUBLE_STOP = re.compile(r"\.\.(?=\s|$)")


def _tidy(text: str) -> str:
    """A company name ending in a full stop ("Pvt. Ltd.") at the end of a sentence: one stop, not two."""
    return _DOUBLE_STOP.sub(".", text)


def render(content: Content, company: Company) -> Email:
    content.intro = [_tidy(t) for t in content.intro]
    content.steps = [_tidy(t) for t in content.steps]
    content.notes = [_tidy(t) for t in content.notes]
    content.closing = _tidy(content.closing)
    content.preheader = _tidy(content.preheader)
    e = html.escape
    brand = get_brand()
    color = company.color
    button_text = on_color(color)
    link = _safe_url(content.link)
    privacy = site_link("/privacy")
    prefs = _safe_url(content.preferences_link) or site_link("/profile#email-preferences")
    eeo = EEO.format(company=company.name)

    # Plain text (sent with every email; some people read only this part).
    lines = [f"Dear {content.first_name},", ""]
    for para in content.intro:
        lines += [para, ""]
    lines += [f"{label}: {value}" for label, value in content.summary] + [""]
    if content.steps:
        lines += [content.steps_title.upper()]
        lines += [f"{i}. {step}" for i, step in enumerate(content.steps, 1)] + [""]
    if link:
        lines += [f"{content.button}: {link}", ""]
    for note in content.notes:
        lines += [note, ""]
    lines += [
        content.closing,
        "",
        "Kind regards,",
        "Talent Acquisition Team",
        company.name,
        "",
        "--",
        f"How we use your data: we use the details in your application only to assess it and to "
        f"contact you about it. Privacy notice: {privacy}",
        eeo,
        AUTOMATED,
        *([] if content.essential else [f"Choose which emails you get: {prefs}"]),
        f"{company.name} · fictional company for demonstration · sent by {brand['name']}, a portfolio demo",
    ]
    text = "\n".join(lines).rstrip() + "\n"

    def para(t: str) -> str:
        return f'<p class="tp-text" style="margin:0 0 14px;font-size:15px;line-height:1.6;color:#1f2933">{e(t)}</p>'

    rows = "".join(
        f'<tr><td class="tp-muted tp-line" style="padding:8px 12px;font-size:13px;color:#52606d;width:38%;border-bottom:1px solid #e5e7eb;vertical-align:top">{e(label)}</td>'
        f'<td class="tp-text tp-line" style="padding:8px 12px;font-size:14px;color:#1f2933;font-weight:600;border-bottom:1px solid #e5e7eb;vertical-align:top">{e(value)}</td></tr>'
        for label, value in content.summary
    )
    summary = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="tp-box" style="border-collapse:collapse;border:1px solid #e5e7eb;border-radius:8px;margin:6px 0 22px;background:#f9fafb" bgcolor="#f9fafb">{rows}</table>'
        if rows
        else ""
    )
    steps = ""
    if content.steps:
        items = "".join(
            f'<tr><td width="34" valign="top" style="padding:0 0 12px"><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td width="24" height="24" align="center" bgcolor="{e(color)}" style="background:{e(color)};color:{button_text};font-size:12px;font-weight:700;border-radius:12px;line-height:24px">{i}</td></tr></table></td>'
            f'<td class="tp-text" valign="top" style="padding:2px 0 12px;font-size:14px;line-height:1.55;color:#1f2933">{e(step)}</td></tr>'
            for i, step in enumerate(content.steps, 1)
        )
        steps = (
            f'<h2 class="tp-text" style="margin:4px 0 12px;font-size:16px;color:#1f2933">{e(content.steps_title)}</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{items}</table>'
        )
    button = ""
    if link:
        button = (
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:18px 0 8px"><tr>'
            f'<td align="center" bgcolor="{e(color)}" style="background:{e(color)};border-radius:6px">'
            f'<a href="{e(link, quote=True)}" target="_blank" style="display:inline-block;padding:12px 24px;font-size:15px;font-weight:700;color:{button_text};text-decoration:none;border-radius:6px">{e(content.button)}</a>'
            "</td></tr></table>"
            f'<p class="tp-muted" style="margin:0 0 18px;font-size:12px;line-height:1.5;color:#52606d">If the button does not work, copy this link into your browser: <span style="word-break:break-all">{e(link)}</span></p>'
        )
    notes = "".join(
        f'<p class="tp-note tp-text" style="margin:0 0 10px;padding:10px 12px;font-size:13px;line-height:1.55;color:#1f2933;background:#f3f4f6;border-left:3px solid {e(color)}">{e(n)}</p>'
        for n in content.notes
    )
    page = f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">
<title>{e(content.subject)}</title>
<style>
@media (prefers-color-scheme: dark) {{
  .tp-bg {{ background:#0f1419 !important; }}
  .tp-card {{ background:#1a2027 !important; border-color:#2d3640 !important; }}
  .tp-box, .tp-note {{ background:#222a33 !important; border-color:#2d3640 !important; }}
  .tp-text {{ color:#e6e9ec !important; }}
  .tp-muted {{ color:#a9b3bd !important; }}
  .tp-line {{ border-color:#2d3640 !important; }}
  .tp-link {{ color:#9ecbff !important; }}
}}
[data-ogsc] .tp-text {{ color:#e6e9ec !important; }}
[data-ogsc] .tp-muted {{ color:#a9b3bd !important; }}
@media (max-width:620px) {{ .tp-pad {{ padding-left:20px !important; padding-right:20px !important; }} }}
</style></head>
<body class="tp-bg" style="margin:0;padding:0;background:#f3f4f6;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{e(content.preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="tp-bg" bgcolor="#f3f4f6" style="background:#f3f4f6"><tr><td align="center" style="padding:24px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" class="tp-card" bgcolor="#ffffff" style="width:100%;max-width:600px;background:#ffffff;border:1px solid #e5e7eb;border-radius:8px;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<tr><td height="5" bgcolor="{e(color)}" style="background:{e(color)};height:5px;font-size:0;line-height:0;border-radius:8px 8px 0 0">&nbsp;</td></tr>
<tr><td class="tp-pad tp-line" style="padding:22px 32px 16px;border-bottom:1px solid #e5e7eb">
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td width="40" height="40" align="center" bgcolor="{e(color)}" style="background:{e(color)};color:{button_text};font-weight:700;font-size:15px;border-radius:6px;line-height:40px">{e(company.initials)}</td>
<td style="padding-left:12px"><div class="tp-text" style="font-size:17px;font-weight:700;color:#1f2933">{e(company.name)}</div>
<div class="tp-muted" style="font-size:12px;color:#52606d;letter-spacing:0.04em;text-transform:uppercase">Careers</div></td>
</tr></table></td></tr>
<tr><td class="tp-pad" style="padding:26px 32px 8px">
<p class="tp-text" style="margin:0 0 16px;font-size:15px;color:#1f2933">Dear {e(content.first_name)},</p>
{"".join(para(t) for t in content.intro)}
{summary}{steps}{button}{notes}
<p class="tp-text" style="margin:14px 0 18px;font-size:15px;line-height:1.6;color:#1f2933">{e(content.closing)}</p>
<p class="tp-text" style="margin:0 0 24px;font-size:15px;line-height:1.5;color:#1f2933">Kind regards,<br><strong>Talent Acquisition Team</strong><br>{e(company.name)}</p>
</td></tr>
<tr><td class="tp-pad tp-muted tp-line" style="padding:18px 32px 24px;border-top:1px solid #e5e7eb;font-size:12px;line-height:1.55;color:#52606d">
<p style="margin:0 0 8px"><strong>How we use your data.</strong> We use the details in your application only to assess it and to contact you about it. Read our <a class="tp-link" href="{e(privacy, quote=True)}" style="color:{e(color)};text-decoration:underline">privacy notice</a>.</p>
<p style="margin:0 0 8px">{e(eeo)}</p>
<p style="margin:0 0 8px">{e(AUTOMATED)}</p>{"" if content.essential else f'<p style="margin:0 0 8px"><a class="tp-link" href="{e(prefs, quote=True)}" style="color:{e(color)};text-decoration:underline">Choose which emails you get</a></p>'}
<p style="margin:0">{e(company.name)} · fictional company for demonstration · sent by {e(brand["name"])}, a portfolio demo</p>
</td></tr>
</table></td></tr></table></body></html>"""
    return Email(template=content.template, subject=content.subject, text=text, html=page)


# ---------------------------------------------------------------- the emails
def _base_rows(application) -> list[tuple[str, str]]:
    job = application.job
    return [("Position", job.title), ("Location", job.location.name), ("Reference", application.reference)]


def application_received(application) -> Email:
    job, ref = application.job, application.reference
    company = company_for(job)
    rows = _base_rows(application) + [("Received on", day(application.created_at))]
    return render(
        Content(
            template="application_received",
            subject=f"Application received: {job.title} (Ref {ref})",
            preheader=f"Thank you for applying to {company.name}. Here is what happens next.",
            first_name=first_name(application.candidate),
            intro=[
                f"Thank you for applying for the {job.title} position at {company.name}. We have received "
                "your application and it is now with our recruitment team.",
            ],
            summary=rows,
            steps=[
                "Review: our team usually reviews applications within 5 to 7 working days.",
                "Assignment round: shortlisted candidates receive a short online assignment by email, with "
                "a clear deadline.",
                "Interviews: candidates who do well in the assignment are invited to interviews. We keep you "
                "updated by email at every stage.",
            ],
            button="Track your application",
            link=site_link("/candidate"),
            notes=[
                "Only shortlisted candidates move to the assignment round, but everyone who applies hears "
                "back from us either way.",
                f"Please quote your reference {ref} if you contact us about this application.",
            ],
        ),
        company,
    )


def assignment_invitation(
    application, *, opens: datetime, closes: datetime, minutes: int, link: str
) -> Email:
    """Shortlisted: the online assignment, its window and deadline (times in IST)."""
    from interviews.timeutil import ist

    job, ref = application.job, application.reference
    company = company_for(job)
    start, end = ist(opens), ist(closes)
    window = f"Your assignment will be available on {day(start)} from {start:%H:%M} to {end:%H:%M} IST."
    return render(
        Content(
            template="assignment",
            subject=f"You are shortlisted: online assignment for {job.title} (Ref {ref})",
            preheader=f"Good news from {company.name}: the next step is a short online assignment.",
            first_name=first_name(application.candidate),
            intro=[
                f"Good news: you have been shortlisted for the {job.title} position at {company.name}. The "
                "next step is a short online assignment.",
                window,
            ],
            summary=_base_rows(application)
            + [
                ("Opens", f"{day(start)}, {start:%H:%M}"),
                ("Deadline", f"{day(end)}, {end:%H:%M}"),
                ("Time zone", TIME_ZONE),
                ("Time allowed", f"{minutes} minutes once you start"),
                ("Attempts", "One"),
            ],
            steps=[
                "Open the link below any time inside the window, in a quiet place with a stable connection.",
                "Your answers save as you go, and the assignment is submitted automatically when the time is up.",
                "Our team reviews submissions within 5 working days and tells you the outcome either way.",
            ],
            button="Start the assignment",
            link=link,
            notes=["This link is personal to you. Please do not share it or forward this email."],
            closing="Good luck. We look forward to seeing your work.",
        ),
        company,
    )


MODES = {"video": "Video call", "in_person": "In person", "phone": "Phone call"}


def interview_invitation(
    interview, *, location: str, note: str, verb: str = "confirmed", hr_round: bool = False
) -> Email:
    """Interview (technical stage) or HR round, with date, time, time zone and mode. The .ics
    calendar invite is attached by the caller."""
    from interviews.timeutil import ist

    application = interview.application
    job, ref = application.job, application.reference
    company = company_for(job)
    start, end = ist(interview.starts_at), ist(interview.ends_at)
    when = f"{day(start)}, {start:%H:%M}"
    what = "HR round" if hr_round else "Interview"
    if verb == "link added":
        subject = f"{what} link added: {job.title}, {when} (Ref {ref})"
        lead = f"The joining link for your {interview.round.name} is now ready. The details are below."
    elif verb == "rescheduled":
        subject = f"{what} rescheduled: {job.title}, {when} (Ref {ref})"
        lead = f"Your {interview.round.name} has a new time. The updated details are below."
    elif hr_round:
        subject = f"HR round invitation: {job.title}, {when} (Ref {ref})"
        lead = (
            "Thank you for your time in the interviews so far. We are pleased to invite you to the HR "
            f"round for the {job.title} position at {company.name}."
        )
    else:
        subject = f"Interview invitation: {job.title}, {when} (Ref {ref})"
        lead = (
            f"Thank you for your interest in {company.name}. We are pleased to invite you to an interview "
            f"for the {job.title} position."
        )
    where = location if location and location != "Phone call" else ""
    rows = _base_rows(application) + [
        ("Round", interview.round.name),
        ("Date", day(start)),
        ("Time", f"{start:%H:%M} to {end:%H:%M}"),
        ("Time zone", TIME_ZONE),
        ("Mode", MODES.get(interview.mode, interview.get_mode_display())),
    ]
    if where:
        rows.append(("Where", where))
    steps = (
        [
            "Add it to your calendar: the invite (.ics) is attached to this email.",
            "We will talk about your expectations, notice period and preferred joining date. Please keep a "
            "government photo ID ready.",
            "We share the outcome within 3 working days of the conversation.",
        ]
        if hr_round
        else [
            "Add it to your calendar: the invite (.ics) is attached to this email.",
            "Join 5 minutes early and check your camera, microphone and connection if it is a video call.",
            "Our interviewers share feedback within 2 working days, and we tell you the next step either way.",
        ]
    )
    return render(
        Content(
            template="hr_round" if hr_round else "interview",
            essential=True,
            subject=subject,
            preheader=f"{what} on {when} IST. A calendar invite is attached.",
            first_name=first_name(application.candidate),
            intro=[lead, note.replace("meeting link above", "meeting link in the details below")]
            if note
            else [lead],
            summary=rows,
            steps=steps,
            button="View interview details",
            link=site_link("/candidate"),
            notes=["Need a different time? Let us know from your dashboard at least 24 hours before."],
        ),
        company,
    )


def offer_letter(offer) -> Email:
    application = offer.application
    job, ref = application.job, application.reference
    company = company_for(job)
    expires = day(offer.expires_on)
    return render(
        Content(
            template="offer",
            essential=True,
            subject=f"Offer of employment: {job.title} (Ref {ref})",
            preheader=f"Congratulations from {company.name}. Your offer is ready to review.",
            first_name=first_name(application.candidate),
            intro=[
                f"On behalf of {company.name}, we are delighted to offer you the position of {job.title}. "
                "Congratulations, and thank you for the time and care you gave to every stage.",
            ],
            summary=_base_rows(application) + [("Offer valid until", expires)],
            steps=[
                "Read your offer letter on your dashboard. The salary and terms are only in the letter, not in "
                "this email.",
                f"Accept or decline the offer on your dashboard before {expires}.",
                "After you accept, we send your onboarding checklist so you can upload your joining documents.",
            ],
            button="Review your offer",
            link=site_link(f"/candidate/offers/{offer.id}"),
            notes=["If you have questions about the offer, ask HR from your dashboard before you decide."],
            closing="We are excited about the possibility of you joining us.",
        ),
        company,
    )


def onboarding_welcome(employee) -> Email:
    company = company_for(company=employee.company) if employee.company_id else company_for()
    application = employee.hired_from.application if employee.hired_from_id else None
    rows = [
        ("Role", employee.designation),
        ("Department", employee.department.name),
        ("First day", day(employee.joined_on)),
        ("Employee ID", employee.code),
    ]
    if application is not None:
        rows.append(("Reference", application.reference))
    return render(
        Content(
            template="onboarding_welcome",
            subject=f"Welcome to {company.name}: your first day is {day(employee.joined_on)}",
            preheader="Your checklist, your buddy and your first-week plan are ready.",
            first_name=first_name(employee.user),
            intro=[
                f"Welcome to {company.name}! We are delighted that you are joining us as {employee.designation}.",
            ],
            summary=rows,
            steps_title="Before your first day",
            steps=[
                "Sign in and open your welcome page to see your onboarding checklist.",
                "Meet your buddy, who will help you settle in during your first weeks.",
                "Check your first-week plan, so you know where to be and who you will meet.",
            ],
            button="Open your welcome page",
            link=site_link("/welcome"),
            closing="We look forward to working with you.",
        ),
        company,
    )


def rejection(application, similar: list | None = None) -> Email:
    """Kind and short: never the reason, the score or anything another person wrote."""
    job, ref = application.job, application.reference
    company = company_for(job)
    internal = application.source == "internal"
    similar = similar or []
    intro = [
        f"Thank you for your interest in {company.name} and for the time you put into your application for "
        f"the {job.title} position.",
        "After careful consideration, we have decided not to move forward with your application for this "
        "role. We know this is not the news you hoped for.",
    ]
    steps = [
        "Your profile stays with us, so you can apply for another role with a few clicks.",
        "Look at open roles that match the skills on your resume, using the button below.",
        "You are welcome to apply for this kind of role again in future; every application gets a fresh review.",
    ]
    if similar:
        steps[1] = (
            "Look at open roles that match the skills on your resume: "
            + "; ".join(j.title for j in similar)
            + "."
        )
    return render(
        Content(
            template="rejection",
            subject=f"Your application for {job.title} (Ref {ref})",
            preheader=f"An update on your application to {company.name}.",
            first_name=first_name(application.candidate),
            intro=intro,
            summary=_base_rows(application),
            steps_title="Your next steps",
            steps=steps,
            button="See similar jobs",
            link=site_link("/internal-jobs" if internal else "/jobs"),
            closing="We encourage you to keep in touch, and we wish you every success in your search.",
        ),
        company,
    )


def status_update(application, label: str) -> Email:
    job, ref = application.job, application.reference
    company = company_for(job)
    return render(
        Content(
            template="status_update",
            subject=f"Update on your application: {job.title} (Ref {ref})",
            preheader=f"Your application has moved to: {label}.",
            first_name=first_name(application.candidate),
            intro=[f"Your application for {job.title} has moved to: {label}."],
            summary=_base_rows(application) + [("Current stage", label)],
            steps=[
                "We will email you as soon as there is a next step, and you can follow every stage on your dashboard."
            ],
            button="Track your application",
            link=site_link("/internal-jobs" if application.source == "internal" else "/candidate"),
        ),
        company,
    )


def sample_message(application, company: Company) -> Email:
    """A message-thread email (D-175) with sample text, for the admin preview."""
    return render(
        Content(
            template="message",
            subject=f"New message about your application for {application.job.title.lower()}",
            preheader="Thank you for your time on the call today.",
            first_name=first_name(application.candidate),
            intro=[
                "Thank you for your time on the call today. Could you share two times that suit you next "
                "week for a short follow-up?",
            ],
            summary=[
                ("From", "Meera Iyer, Talent Acquisition Team"),
                ("Position", application.job.title),
                ("Reference", application.reference),
            ],
            button="Reply in TalentPath",
            link=site_link("/messages/sample"),
            notes=["Reply to this email, or use the button to answer in TalentPath."],
            closing="Thank you.",
        ),
        company,
    )


# ---------------------------------------------------------------- admin previews
LABELS = {
    "application_received": "Application received",
    "assignment": "Shortlisted: online assignment",
    "interview": "Interview invitation (with .ics)",
    "hr_round": "HR round invitation (with .ics)",
    "offer": "Offer",
    "onboarding_welcome": "Onboarding welcome",
    "rejection": "Not selected (kind rejection)",
    "status_update": "Stage update",
    "message": "Message from the hiring team",
}


def previews() -> list[dict]:
    """Every candidate template rendered with sample, fictional data for the admin email log.
    No real person, application or company is read: the sample company is the first fictional
    company in the catalogue (or the platform's fictional employer)."""
    import uuid
    from datetime import datetime as dt
    from datetime import time, timedelta
    from types import SimpleNamespace as NS

    from django.utils import timezone

    from interviews.ics import build_ics
    from interviews.timeutil import IST
    from org.models import Company as CompanyModel

    now = timezone.now().replace(minute=0, second=0, microsecond=0)
    today = now.astimezone(IST).date()

    def at(days: int, hour: int, minute: int = 0):
        return dt.combine(today + timedelta(days=days), time(hour, minute), tzinfo=IST)

    sample_company = CompanyModel.objects.order_by("name").first()
    job = NS(
        title="Backend Engineer (Python)",
        slug="backend-engineer-python",
        location=NS(name="Hyderabad"),
        company=sample_company,
    )
    candidate = NS(full_name="Priya Sharma", email="priya@candidate.example")
    application = NS(
        id=uuid.UUID(int=1),
        reference=f"APP-{timezone.localtime(now).year}-48213",
        job=job,
        candidate=candidate,
        created_at=now,
        source="career_site",
    )
    start = at(4, 10, 30)

    def interview(name: str, minutes: int):
        return NS(
            id=uuid.UUID(int=2),
            application=application,
            round=NS(name=name, duration_minutes=minutes),
            mode="video",
            get_mode_display=lambda: "Video",
            starts_at=start,
            ends_at=start + timedelta(minutes=minutes),
        )

    link = "https://meet.example/abc-defg-hij"
    tech, hr = interview("Technical interview", 60), interview("HR round", 30)
    company = company_for(job)
    offer = NS(id=uuid.UUID(int=3), application=application, expires_on=(now + timedelta(days=7)).date())
    employee = NS(
        company=sample_company,
        company_id=getattr(sample_company, "id", None),
        hired_from_id=offer.id,
        hired_from=offer,
        designation="Backend Engineer",
        department=NS(name="Engineering"),
        joined_on=(now + timedelta(days=21)).date(),
        code="EMP-0142",
        user=candidate,
    )
    similar = [NS(title="Python Developer"), NS(title="Platform Engineer")]

    def ics(iv) -> dict:
        text = build_ics(
            iv,
            summary=f"{iv.round.name} with {company.name}: {job.title}",
            description="Video call. Join with the meeting link.",
            location=link,
        )
        return {"name": "interview.ics", "content": text}

    emails = [
        (application_received(application), None),
        (
            assignment_invitation(
                application,
                opens=at(2, 10),
                closes=at(2, 18),
                minutes=90,
                link=site_link("/assignment/sample-link"),
            ),
            None,
        ),
        (
            interview_invitation(tech, location=link, note="Video call. Join with the meeting link above."),
            ics(tech),
        ),
        (
            interview_invitation(
                hr, location=link, note="Video call. Join with the meeting link above.", hr_round=True
            ),
            ics(hr),
        ),
        (offer_letter(offer), None),
        (onboarding_welcome(employee), None),
        (rejection(application, similar), None),
        (status_update(application, "Technical interview"), None),
        (sample_message(application, company), None),
    ]
    return [
        {
            "template": e.template,
            "label": LABELS[e.template],
            "subject": e.subject,
            "text": e.text,
            "html": e.html,
            "attachment": attachment,
        }
        for e, attachment in emails
    ]
