# ruff: noqa: E501  (inline e-mail HTML: table rows stay on one line each)
"""Branded HTML and plain-text email templates (D-86).

Every operation email goes through `render()`: one branded layout, with the heading, the
button label and the preference category chosen by the email's kind. Callers still write
the subject and the body text; the body is escaped before it goes into the HTML.
"""

import html
from dataclasses import dataclass

from django.conf import settings

from core.brand import email_logo_url, get_brand


@dataclass(frozen=True)
class Template:
    category: str  # notification preference key; "account" emails cannot be switched off
    button: str  # call-to-action label


# Preference categories a person can switch off on their profile (account emails always go).
CATEGORIES = {
    "applications": "Applications and stage changes",
    "interviews": "Assignments, interviews and HR rounds",
    "offers": "Offers",
    "onboarding": "Onboarding",
    "leave": "Leave and attendance",
    "payroll": "Payslips",
    "team": "Team and hiring updates (staff)",
    "messages": "Messages from recruiters, HR and your manager",  # D-175
}

# D-175: shown next to the switches on the profile. Interview invitations and offers always go
# (notifications.services.ESSENTIAL_KINDS), whatever these say.
ALWAYS_SENT_NOTE = "Interview invitations and offers are always sent, even if their category is off."

TEMPLATES: dict[str, Template] = {
    # Account
    "registration": Template("account", "Review your profile"),
    "staff_invite": Template("account", "Set your password"),
    "password_reset": Template("account", "Choose a new password"),
    "extension_connected": Template("account", "Review connected devices"),  # D-178
    "password_changed": Template("account", "Open your profile"),
    "account_updated": Template("account", "Open your profile"),
    "reporting_manager": Template("account", "Open your profile"),  # D-165
    "test_email": Template("account", "Open TalentPath"),
    "apply_code": Template("account", "Browse jobs"),  # Apply with HIRA: the one-time code (D-147)
    "apply_sign_in": Template("account", "Sign in"),
    # Applications and stages
    "application_received": Template("applications", "Track your application"),
    "application_status": Template("applications", "See your application"),
    "apply_later": Template("applications", "Continue your application"),
    "new_application": Template("team", "Review the application"),
    "candidate_message": Template("team", "Read the message"),
    "thread_message": Template("messages", "Reply in TalentPath"),  # D-175 message threads
    "recruiter_message": Template("applications", "See your application"),
    "sent_to_hr": Template("team", "Open the HR queue"),
    # Assignment, interviews and the HR round (Prompt 2)
    "assignment_link": Template("interviews", "Start the assignment"),
    "assignment_received": Template("interviews", "See your application"),
    "assignment_submitted": Template("team", "Review the assignment"),
    "interview_slots": Template("interviews", "Pick your interview time"),
    "interview_scheduled": Template("interviews", "See the interview"),
    "interview_link": Template("interviews", "Join the interview"),
    "interview_moved": Template("interviews", "See the new time"),
    "interview_reminder": Template("interviews", "See the interview"),
    "interview_no_show": Template("interviews", "See the interview"),
    "hr_round_link": Template("interviews", "Join the HR round"),
    "scorecard_due": Template("team", "Fill in the scorecard"),
    "hira_needs_you": Template("team", "See what needs you"),
    # Offers
    "offer_sent": Template("offers", "Read your offer"),
    "offer_accepted": Template("team", "See the offer"),
    "offer_declined": Template("team", "See the offer"),
    "offer_expired": Template("offers", "See the offer"),
    "offer_revoked": Template("offers", "See the offer"),
    "offer_approval": Template("team", "Review the offer"),
    "offer_approved": Template("team", "See the offer"),
    "offer_rejected": Template("team", "See the offer"),
    "ready_to_hire": Template("team", "Review the documents"),
    # Onboarding
    "welcome": Template("onboarding", "Open your welcome page"),
    "onboarding_request": Template("onboarding", "Upload the documents"),
    "document_review": Template("onboarding", "See your documents"),
    "documents_waiting": Template("team", "Review the documents"),
    "onboarding_complete": Template("onboarding", "Open your workspace"),
    "new_joiner": Template("team", "See the joiner"),
    "team_change": Template("team", "See your team"),  # D-165
    "buddy_assigned": Template("onboarding", "Meet your joiner"),
    "internal_move": Template("onboarding", "See the change"),
    "internal_mobility": Template("team", "See the application"),
    "onboarding_reminder": Template("onboarding", "See what is left"),
    # HR questions (Prompt 10)
    "hr_ticket": Template("team", "Answer the question"),
    "hr_ticket_answered": Template("account", "Read HR's answer"),
    # Leave, attendance and pay
    "leave_approval": Template("leave", "Review the request"),
    "leave_decided": Template("leave", "See the decision"),
    "leave_cancelled": Template("leave", "See your leave"),
    "regularisation": Template("leave", "Review the correction"),
    "attendance_missing": Template("leave", "Fix your attendance"),
    "payslip_ready": Template("payroll", "Download your payslip"),
    "pay_needed": Template("team", "Enter the monthly pay"),
    "contact_message": Template("account", "Open TalentPath"),
    "payroll_correction": Template("team", "Review the correction"),
}
DEFAULT = Template("team", "Open TalentPath")


def template_for(kind: str) -> Template:
    return TEMPLATES.get(kind, DEFAULT)


def category_for(kind: str) -> str:
    return template_for(kind).category


def _paragraphs(text: str) -> str:
    blocks = [b.strip() for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    return "".join(
        f'<p style="margin:0 0 14px;line-height:1.55">{html.escape(b).replace(chr(10), "<br>")}</p>'
        for b in blocks
    )


def _split_link(body: str) -> tuple[str, str]:
    """The last line of an operation email is its link (see notify); pull it out for the button."""
    lines = body.rstrip().split("\n")
    last = lines[-1].strip() if lines else ""
    if last.startswith(("http://", "https://")) and " " not in last:
        return "\n".join(lines[:-1]).rstrip(), last
    return body.rstrip(), ""


def render(*, kind: str, subject: str, body: str) -> tuple[str, str]:
    """Return (plain text, html) for one email."""
    brand = get_brand()
    colors = brand["colors"]
    tpl = template_for(kind)
    text_body, link = _split_link(body)
    footer = (
        f"You are getting this email from {brand['name']}, a portfolio demo with fictional "
        f"companies and jobs. Change which emails you get on your profile: {settings.SITE_URL}/profile"
    )
    if tpl.category == "account":
        footer = (
            f"You are getting this account email from {brand['name']}, a portfolio demo with "
            "fictional companies and jobs. If you did not expect it, you can ignore it."
        )
    plain = text_body + (f"\n\n{tpl.button}: {link}" if link else "") + f"\n\n--\n{footer}\n"
    button = (
        f'<p style="margin:22px 0"><a href="{html.escape(link, quote=True)}" '
        f'style="background:{colors["primary"]};color:#ffffff;text-decoration:none;'
        f'padding:12px 20px;border-radius:10px;font-weight:600;display:inline-block">'
        f"{html.escape(tpl.button)}</a></p>"
        f'<p style="margin:0 0 14px;font-size:13px;color:{colors["muted"]}">Or paste this link: '
        f"{html.escape(link)}</p>"
        if link
        else ""
    )
    logo_url = email_logo_url()
    logo = (
        f'<img src="{html.escape(logo_url, quote=True)}" alt="{html.escape(brand["name"])}" height="32" '
        'style="height:32px;vertical-align:middle">'
        if logo_url
        else f'<strong style="font-size:18px;color:{colors["primaryStrong"]}">{html.escape(brand["name"])}</strong>'
    )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{html.escape(subject)}</title></head>
<body style="margin:0;background:{colors["canvas"]};font-family:Segoe UI,Arial,sans-serif;color:{colors["ink"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:16px">
<tr><td style="padding:20px 28px;border-bottom:1px solid {colors["canvasDeep"]}">
{logo}
<span style="font-size:13px;color:{colors["muted"]}"> · {html.escape(brand["tagline"])}</span></td></tr>
<tr><td style="padding:24px 28px">
<h1 style="font-size:20px;margin:0 0 16px">{html.escape(subject)}</h1>
{_paragraphs(text_body)}{button}
</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid {colors["canvasDeep"]};font-size:12px;color:{colors["muted"]}">
{html.escape(footer)}</td></tr>
</table></td></tr></table></body></html>"""
    return plain, page
