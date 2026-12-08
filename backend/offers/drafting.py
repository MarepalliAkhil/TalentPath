"""Offer letter text (Prompt 10): the only two paragraphs HIRA may draft.

The letter itself is a fixed template (offers/letter.py): designation, pay, joining date, validity and the
closing come from the offer record only. HIRA drafts a welcome paragraph and a role summary from facts with
no pay in them; the rules write a complete version first, and the model may only reword it (ai.drafting).
Nothing is saved here: HR reads it, edits it and saves it, and the offer then goes through submit, the
hiring manager's and HR's approval and send, as before.
"""

import re

from ai import drafting

from .services import LETTER_TEXT_MAX

PAY_RE = re.compile(r"(?:rs\.?|inr|₹|lakh|lpa|ctc|salary|bonus|stipend|pay)\b", re.I)


def letter_facts(offer) -> dict:
    """What the drafts may use: no pay, no ID numbers, nothing about the person beyond their first name."""
    data = offer.data
    job = offer.application.job
    first = (
        (offer.application.candidate.full_name or "").split()[0]
        if offer.application.candidate.full_name
        else ""
    )
    company = job.company.name.rstrip(".") if job.company_id else "the company"
    return {
        "first_name": first,
        "company": company,
        "designation": data.get("designation") or job.title,
        "department": data.get("department") or job.department.name,
        "location": data.get("location") or job.location.name,
        "reporting_manager": data.get("reporting_manager_name") or "",
        "joining_date": data.get("joining_date") or "",
        "responsibilities": [str(r)[:160] for r in (job.responsibilities or [])[:4]],
    }


def rule_drafts(facts: dict) -> tuple[str, str]:
    hello = f"Dear {facts['first_name']}," if facts["first_name"] else "Hello,"
    welcome = (
        f"{hello} we are delighted to welcome you to {facts['company']}. Everyone who met you during the "
        f"interviews is looking forward to working with you, and we will make your first weeks as smooth as "
        "we can."
    )
    duties = [d.strip().rstrip(".") for d in facts["responsibilities"][:3] if d.strip()]
    duties = [d[0].lower() + d[1:] for d in duties]
    role = f"As {facts['designation']} in {facts['department']} ({facts['location']})"
    role += f", reporting to {facts['reporting_manager']}" if facts["reporting_manager"] else ""
    role += (
        ", you will " + "; ".join(duties) + "." if duties else ", you will work with the team on its plans."
    )
    return welcome[:LETTER_TEXT_MAX], role[:LETTER_TEXT_MAX]


def _clean(text: str) -> bool:
    return not PAY_RE.search(text) and len(text) <= LETTER_TEXT_MAX


def draft_letter_text(offer, user) -> dict:
    facts = letter_facts(offer)
    welcome, role = rule_drafts(facts)
    welcome_out, ai1 = drafting.polish(
        user,
        agent="hr",
        purpose="Reword this welcome paragraph for an offer letter. No pay, no promises, no new facts.",
        draft=welcome,
        facts=facts,
        check=_clean,
        limit=LETTER_TEXT_MAX,
    )
    role_out, ai2 = drafting.polish(
        user,
        agent="hr",
        purpose="Reword this role summary for an offer letter. No pay, no promises, no new facts.",
        draft=role,
        facts=facts,
        check=_clean,
        limit=LETTER_TEXT_MAX,
    )
    return {
        "welcome_paragraph": welcome_out,
        "role_summary": role_out,
        "ai_generated": ai1 or ai2,
        "note": "A draft only. Edit it, save it on the offer, then submit the offer for approval as usual. "
        "Pay, terms and the legal text come from the offer record and the fixed template.",
    }
