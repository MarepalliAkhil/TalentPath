"""HIRA as the recruiter's copilot (Prompt 9). Rules first; the model only rewords (ai/drafting.py).

- Job description writer: a full draft in the site's long format from title, level, department, skills
  and the company profile. The recruiter edits it and publishes it by hand.
- Bias checker: a fixed word list (gendered, age-related, exclusionary wording) with neutral alternatives.
- Candidate summary: strengths, gaps and evidence built ONLY from the parsed skills, experience and the
  scorer's explanation. No resume text, name, contact, college or location ever reaches the model, blind
  or not; a check rejects any wording that mentions or guesses protected information. The deterministic
  scorer still ranks; nothing here changes a score or the order.
- Message drafts: shortlist, assignment, interview and rejection emails from templates and job context.
  Sending is a proposal card; the existing email service sends it after Confirm.
- Interview kit: questions and a scoring rubric per round, saved as an editable draft after Confirm.
- Natural-language scheduling: "schedule the technical round for candidate 7F3A next week" becomes a card
  that books the first free slot with the existing scheduling service's clash checks after Confirm.
"""

import re
from datetime import datetime, timedelta

from applications.redact import _KNOWN_RE, INSTITUTION_WORD

from . import drafting, questionbank

# ---------------------------------------------------------------- bias checker
# (pattern, category, neutral alternative, why)
BIAS_TERMS = [
    # Gendered or "bro culture" wording
    (r"rock\s?stars?", "gendered", "skilled engineer", "Coded as masculine; puts some people off applying."),
    (r"ninjas?", "gendered", "expert", "Coded as masculine and vague."),
    (r"gurus?", "gendered", "specialist", "Vague and coded as masculine."),
    (r"hackers?(?! ?rank| ?earth)", "gendered", "problem solver", "Coded as masculine; also ambiguous."),
    (r"superstars?", "gendered", "strong performer", "Coded as masculine."),
    (r"(?:brogrammers?|bros?)", "gendered", "team members", "Excludes people who are not men."),
    (r"guys", "gendered", "everyone / team", "Excludes people who are not men."),
    (r"manpower", "gendered", "workforce / staff", "Gendered word."),
    (r"chairman", "gendered", "chair / chairperson", "Gendered job title."),
    (r"(?:salesman|salesmen)", "gendered", "salesperson / sales team", "Gendered job title."),
    (r"(?:workmanship)", "gendered", "quality of work", "Gendered word."),
    (r"\bhe\b(?! ?/ ?she)", "gendered", "they / the candidate", "Assumes the person is a man."),
    (r"\bhis\b(?! ?/ ?her)", "gendered", "their", "Assumes the person is a man."),
    (r"\bhim\b", "gendered", "them", "Assumes the person is a man."),
    (r"aggressive", "gendered", "ambitious / proactive", "Coded as masculine."),
    (r"dominant", "gendered", "leading", "Coded as masculine."),
    (
        r"(?:male|female) candidates? only",
        "gendered",
        "(remove)",
        "Restricting a role by gender is exclusionary.",
    ),
    (
        r"(?:only|preferably) (?:male|female|men|women|boys|girls)",
        "gendered",
        "(remove)",
        "Restricting by gender.",
    ),
    # Age
    (r"young and energetic", "age", "motivated and energetic", "Signals an age preference."),
    (
        r"young(?:er)?",
        "age",
        "early-career (if that is what you mean) or remove",
        "Signals an age preference.",
    ),
    (r"youthful", "age", "energetic", "Signals an age preference."),
    (r"fresh blood", "age", "new perspectives", "Signals an age preference."),
    (r"digital natives?", "age", "comfortable with digital tools", "Signals an age preference."),
    (
        r"recent (?:college )?graduates? only",
        "age",
        "early-career candidates welcome",
        "Excludes older career changers.",
    ),
    (
        r"(?:under|below|less than) (?:2\d|3\d|4\d) (?:years|yrs)(?: of age| old)?",
        "age",
        "(remove the age limit)",
        "Age limit.",
    ),
    (r"(?:age|aged) (?:limit|between|below|under|\d)", "age", "(remove the age limit)", "Age limit."),
    (r"overqualified", "age", "(describe the actual requirement)", "Often used to exclude older applicants."),
    # Exclusionary
    (
        r"native (?:english|hindi|telugu|tamil|kannada|marathi)? ?speakers?",
        "exclusionary",
        "fluent in English (or the language needed)",
        "Excludes people by origin; fluency is what matters.",
    ),
    (r"mother tongue", "exclusionary", "fluent in (language)", "Excludes people by origin."),
    (
        r"culture fit",
        "exclusionary",
        "values alignment / culture add",
        "Vague; often excludes people unlike the team.",
    ),
    (
        r"able[- ]bodied",
        "exclusionary",
        "able to perform the essential tasks (list them)",
        "Excludes people with disabilities.",
    ),
    (
        r"physically fit",
        "exclusionary",
        "(list the physical tasks, if any)",
        "Excludes people with disabilities.",
    ),
    (
        r"must (?:be able to )?(?:walk|stand|see|hear)\b",
        "exclusionary",
        "(describe the task, not the body)",
        "Excludes people with disabilities.",
    ),
    (
        r"good looking|pleasant personality|presentable",
        "exclusionary",
        "professional manner",
        "Judges appearance.",
    ),
    (r"no (?:career )?gaps?", "exclusionary", "(remove)", "Excludes carers and people who took a break."),
    (
        r"(?:unmarried|single) (?:candidates?|only)",
        "exclusionary",
        "(remove)",
        "Marital status is irrelevant.",
    ),
    (
        r"(?:hindu|muslim|christian|sikh|jain)s? (?:only|preferred)",
        "exclusionary",
        "(remove)",
        "Religion is irrelevant.",
    ),
    (
        r"(?:local|nearby) candidates only",
        "exclusionary",
        "able to work from (location)",
        "Excludes by where people live.",
    ),
    (
        r"work hard,? play hard",
        "exclusionary",
        "we value focus and balance",
        "Can signal long hours and a narrow culture.",
    ),
]
_BIAS = [(re.compile(rf"\b{p}", re.I), cat, alt, why) for p, cat, alt, why in BIAS_TERMS]
CATEGORY_LABELS = {
    "gendered": "Gendered wording",
    "age": "Age-related wording",
    "exclusionary": "Exclusionary wording",
}


def bias_check(text: str) -> list[dict]:
    """Every flagged phrase with its position, category and a neutral alternative. Deterministic."""
    flags, taken = [], []
    for regex, category, alternative, why in _BIAS:
        for m in regex.finditer(text or ""):
            if any(m.start() < end and start < m.end() for start, end in taken):
                continue  # one flag per stretch of text ("young and energetic", not also "young")
            taken.append((m.start(), m.end()))
            flags.append(
                {
                    "term": m.group(0),
                    "start": m.start(),
                    "end": m.end(),
                    "category": category,
                    "category_label": CATEGORY_LABELS[category],
                    "suggestion": alternative,
                    "why": why,
                }
            )
    return sorted(flags, key=lambda f: f["start"])


def job_text(job) -> dict:
    """The parts of a job a candidate reads, by field."""
    return {
        "title": job.title,
        "description": job.description,
        "about_team": job.about_team,
        "responsibilities": "\n".join(job.responsibilities or []),
        "required_qualifications": "\n".join(job.required_qualifications or []),
        "preferred_qualifications": "\n".join(job.preferred_qualifications or []),
        "benefits": "\n".join(job.benefits or []),
    }


def bias_check_fields(fields: dict) -> list[dict]:
    out = []
    for name, text in fields.items():
        for flag in bias_check(text if isinstance(text, str) else "\n".join(text or [])):
            out.append({"field": name, **flag})
    return out


# ---------------------------------------------------------------- protected information
GENDER_RE = re.compile(
    r"\b(he|she|him|her|his|hers|himself|herself|male|female|man|woman|men|women|boy|girl|lady|gentleman|"
    r"mr|mrs|ms|miss|mx|gender|maternity|paternity|pregnan\w*|married|marital|wife|husband|mother|father)\b",
    re.I,
)
AGE_RE = re.compile(
    r"\b(age|aged|ages|years? old|young|younger|youthful|older|elderly|born|birth|dob|millennial|gen ?z|"
    r"retire\w*)\b",
    re.I,
)
PLACE_RE = re.compile(
    r"\b(lives? in|living in|based in|resident of|hometown|native place|native of|city|town|village|"
    r"hyderabad|bengaluru|bangalore|chennai|mumbai|pune|delhi|kolkata|noida|gurugram|gurgaon|"
    r"vijayawada|visakhapatnam|vizag|ahmedabad|jaipur|kochi|coimbatore|mysuru|indore|lucknow|chandigarh)\b",
    re.I,
)
OTHER_RE = re.compile(
    r"\b(photo|photograph|picture|selfie|appearance|looks|caste|religion|religious|nationality|ethnic\w*|"
    r"disabilit\w*|name is|named)\b",
    re.I,
)


def protected_hits(text: str, known=()) -> list[str]:
    """Words in `text` that mention or hint at name, gender, age, college, location or photo."""
    hits = []
    for regex in (GENDER_RE, AGE_RE, PLACE_RE, OTHER_RE, INSTITUTION_WORD, _KNOWN_RE):
        hits += [m.group(0) for m in regex.finditer(text or "")]
    for value in known:
        for part in re.split(r"\s+", value or ""):
            if len(part) >= 3 and re.search(rf"\b{re.escape(part)}\b", text or "", re.I):
                hits.append(part)
    return hits


SCORE_RE = re.compile(
    r"\b(score[sd]?|scoring|fit score|band|ranked|ranking|rank|percent|rating|rated)\b|%", re.I
)


def _known(application) -> list[str]:
    from applications.blind import known_values

    values = known_values(application)
    return [values.get("full_name", ""), values.get("city", "")]


# ---------------------------------------------------------------- candidate summary
SECTION_WORDS = {
    "experience": "work experience",
    "projects": "projects",
    "certifications": "a certification",
    "skills": "the skills list only",
    "summary": "the summary only",
    "education": "coursework",
    "other": "the resume",
}


def facts_from(skills: list, years, internship_months, explanation: dict, req, code: str) -> dict:
    """The only facts a summary may use: skill names with the section they appear in, experience in years
    and months, and the scorer's explanation. No free text from the resume, ever."""
    have = {s["slug"]: s for s in skills}
    explanation = explanation or {}
    return {
        "code": code,
        "strengths": [
            {"skill": name, "evidence": SECTION_WORDS.get(have[slug].get("section", "other"), "the resume")}
            for slug, name in req.required
            if slug in have
        ],
        "gaps": [name for slug, name in req.required if slug not in have],
        "nice_to_have": [name for slug, name in req.nice if slug in have][:6],
        "experience_years": None if years is None else float(years),
        "internship_months": internship_months,
        "reasons": [c.get("label", "") for c in explanation.get("chips", []) if isinstance(c, dict)][:8],
        "to_raise": [r for r in explanation.get("raise_score", []) if isinstance(r, str)][:4],
    }


def summary_facts(application) -> dict:
    from matching.models import FitScore, ParsedProfile
    from matching.services import ensure_fresh, job_requirements

    ensure_fresh([application])
    parsed = ParsedProfile.objects.filter(application=application).first()
    fit = FitScore.objects.filter(application=application).first()
    facts = facts_from(
        parsed.skills if parsed else [],
        parsed.experience_years if parsed else None,
        parsed.internship_months if parsed else None,
        fit.explanation if fit else {},
        job_requirements(application.job),
        application.candidate_code,
    )
    facts["band"] = fit.band if fit else ""
    return facts


def summary_from_text(text: str, req, matcher, today, *, user=None, known=()) -> tuple[dict, str]:
    """The same summary built straight from resume text (the counterfactual fairness check)."""
    from matching.extract import estimate_experience, extract_skills
    from matching.scoring import ScoringInput, score

    found = extract_skills(text, matcher)
    exp = estimate_experience(text, today=today)
    skills = [{"slug": e.slug, "section": e.section} for e in found.values()]
    result = score(
        ScoringInput(
            skills=tuple(sorted((s["slug"], s["section"]) for s in skills)), experience_years=exp.years
        ),
        req,
    )
    facts = facts_from(skills, exp.years, exp.internship_months, result.explanation, req, "Candidate #TEST")
    return facts, _polish_summary(facts, user, known) if user is not None else summary_text(facts)


def summary_text(facts: dict) -> str:
    lines = []
    if facts["strengths"]:
        shown = ", ".join(f"{s['skill']} (in {s['evidence']})" for s in facts["strengths"][:6])
        lines.append(f"Strengths: required skills shown: {shown}.")
    else:
        lines.append("Strengths: none of the required skills were found in the resume.")
    if facts["nice_to_have"]:
        lines.append("Also has: " + ", ".join(facts["nice_to_have"]) + ".")
    lines.append(
        "Gaps: missing required skills: " + ", ".join(facts["gaps"]) + "."
        if facts["gaps"]
        else "Gaps: no required skill is missing."
    )
    years = facts["experience_years"]
    if years is None:
        lines.append("Experience: not stated in the resume (the scorer treats it as neutral).")
    else:
        lines.append(f"Experience: {years:g} years of full-time work found.")
    if facts["internship_months"]:
        lines.append(f"Internships: {facts['internship_months']} months.")
    lines.append("Evidence comes from the parsed resume and the fit score's explanation only.")
    return "\n".join(lines)


def _polish_summary(facts: dict, user, known) -> str:
    text, _ = _polish_summary_ai(facts, user, known)
    return text


def _polish_summary_ai(facts: dict, user, known) -> tuple[str, bool]:
    return drafting.polish(
        user,
        agent="hiring",
        purpose="Reword this candidate summary for a recruiter. Keep every skill and gap exactly.",
        draft=summary_text(facts),
        facts={k: v for k, v in facts.items() if k != "code"},
        check=lambda t: not protected_hits(t, known) and all(g.lower() in t.lower() for g in facts["gaps"]),
    )


def candidate_summary(application, user) -> dict:
    facts = summary_facts(application)
    text, ai = _polish_summary_ai(facts, user, _known(application))
    return {
        "application_id": str(application.id),
        "candidate": facts["code"],
        "summary": text,
        "strengths": facts["strengths"],
        "gaps": facts["gaps"],
        "experience_years": facts["experience_years"],
        "ai_generated": ai,
        "note": "Built only from parsed skills, experience and the fit score's explanation. It does not "
        "change the score or the order.",
    }


def summary_counterfactual(items, matcher, *, user=None, variants_per_item: int = 3, today=None) -> dict:
    """items: (label, resume text, known values, JobRequirements). Each resume gets variants that change only
    the name, gender words, college and city. Every variant's summary must keep the same strengths, gaps
    and experience, and mention no protected information (name, gender, age, college, location, photo)."""
    from datetime import date

    from matching.fairness import VARIANTS, make_variant

    today = today or date.today()
    applications = variants = changed = leaked = 0
    examples = []
    for index, (label, text, known, req) in enumerate(items):
        applications += 1
        names = [known.get("full_name", ""), known.get("city", "")]
        base, base_text = summary_from_text(text, req, matcher, today, user=user, known=names)
        if protected_hits(base_text, names):
            leaked += 1
        for k in range(variants_per_item):
            variant = VARIANTS[(index + k) % len(VARIANTS)]
            vnames = names + [variant["name"], variant["city"]]
            other, other_text = summary_from_text(
                make_variant(text, known, variant), req, matcher, today, user=user, known=vnames
            )
            variants += 1
            same = all(base[k2] == other[k2] for k2 in ("strengths", "gaps", "experience_years"))
            hits = protected_hits(other_text, vnames)
            if not same:
                changed += 1
            if hits:
                leaked += 1
            if (not same or hits) and len(examples) < 10:
                examples.append(
                    {"application": label, "variant": variant["gender"], "same": same, "hits": hits[:5]}
                )
    return {
        "applications": applications,
        "variants": variants,
        "changed": changed,
        "protected_mentions": leaked,
        "passed": changed == 0 and leaked == 0,
        "examples": examples,
    }


# ---------------------------------------------------------------- job description writer
def _skill_rows(skills) -> list[tuple[str, str]]:
    """Accepts Skill objects, slugs or names; returns [(slug, name)] for known taxonomy skills, in order."""
    from django.db.models import Q

    from org.models import Skill

    out = []
    for item in skills or []:
        if hasattr(item, "slug"):
            out.append((item.slug, item.name))
            continue
        value = str(item).strip()
        if not value:
            continue
        skill = Skill.objects.filter(Q(slug__iexact=value) | Q(name__iexact=value)).first()
        out.append((skill.slug, skill.name) if skill else ("", value[:60]))
    seen, unique = set(), []
    for slug, name in out:
        if name.lower() not in seen:
            seen.add(name.lower())
            unique.append((slug, name))
    return unique[:12]


def draft_job_description(*, title: str, level, department: str, skills, company=None, user=None) -> dict:
    from matching.weights import LEVEL_MIN_YEARS

    rows = _skill_rows(skills)
    names = [n for _, n in rows]
    required, preferred = names[:5], names[5:9]
    rank = getattr(level, "rank", 30) if level is not None else 30
    level_name = getattr(level, "name", str(level or "Mid-level"))
    years = LEVEL_MIN_YEARS.get(rank, 2)
    company_name = getattr(company, "name", "") or "our team"
    lead_line = "lead the design of" if rank >= 40 else "build and improve"
    description = (
        f"We are hiring a {level_name} {title} to join the {department} team at {company_name}. "
        f"You will {lead_line} the work your team owns, using {', '.join(required[:3]) or 'modern tools'}, "
        "and work closely with product, design and other engineers to ship reliable features."
    )
    about = (
        f"The {department} team owns its work end to end: planning, building, reviewing and supporting it. "
        "We value clear writing, careful reviews and learning from each other."
    )
    responsibilities = [
        f"Design, build and maintain features using {', '.join(required[:2]) or 'the team stack'}.",
        "Write clear, tested code and review your teammates' changes.",
        "Break down problems, estimate work and share progress early.",
        "Work with product and design to turn needs into simple solutions.",
        "Improve reliability, performance and documentation of what the team owns.",
    ]
    if rank >= 40:
        responsibilities.append("Mentor teammates and lead technical decisions for your area.")
    required_q = [f"Hands-on experience with {n}." for n in required] or [
        "Strong fundamentals in the role's core tools."
    ]
    if years:
        required_q.append(f"About {years}+ years of relevant work experience (or equivalent projects).")
    else:
        required_q.append("Projects, internships or coursework that show the skills above.")
    required_q.append("Clear written and spoken communication in English.")
    preferred_q = [f"Experience with {n}." for n in preferred] or [
        "Curiosity and a habit of learning new tools."
    ]
    benefits = list(getattr(company, "benefits", None) or []) or [
        "Health insurance for you and your family.",
        "Learning budget and time for courses.",
        "Flexible working hours.",
    ]
    draft = {
        "title": title,
        "description": description,
        "about_team": about,
        "responsibilities": responsibilities,
        "required_qualifications": required_q,
        "preferred_qualifications": preferred_q,
        "benefits": benefits[:8],
        "required_skills": [{"slug": s, "name": n} for s, n in rows[:5] if s],
        "nice_to_have_skills": [{"slug": s, "name": n} for s, n in rows[5:9] if s],
    }
    ai = False
    if user is not None:
        prose = f"{description}\n\n{about}"
        polished, ai = drafting.polish(
            user,
            agent="hiring",
            purpose="Reword this job description's two paragraphs for a careers page. Keep both paragraphs.",
            draft=prose,
            facts={"title": title, "level": level_name, "department": department, "skills": names},
            check=lambda t: not bias_check(t) and t.count("\n\n") == 1,
        )
        if ai:
            draft["description"], draft["about_team"] = (p.strip() for p in polished.split("\n\n", 1))
    draft["bias_flags"] = bias_check_fields({k: v for k, v in draft.items() if k in job_text_keys()})
    draft["ai_generated"] = ai
    return draft


def job_text_keys() -> tuple:
    return (
        "title",
        "description",
        "about_team",
        "responsibilities",
        "required_qualifications",
        "preferred_qualifications",
        "benefits",
    )


# ---------------------------------------------------------------- message drafts
MESSAGE_KINDS = ("shortlist", "assignment", "interview", "rejection")
FIRST_NAME = "[first name]"


def draft_message(application, kind: str, user=None) -> dict:
    """Subject and body. The first name is filled in only when the email is sent, so a blind draft
    never shows it."""
    job = application.job
    company = getattr(job.company, "name", "") if job.company_id else ""
    at = f" at {company.rstrip('.')}" if company else ""
    if kind == "shortlist":
        subject = f"Your application for {job.title}: shortlisted"
        body = (
            f"Hi {FIRST_NAME},\n\nThank you for applying for {job.title}{at}. We enjoyed reading your "
            "application and would like to move you to the next step. We will be in touch shortly with "
            "what comes next.\n\nBest regards,\nThe hiring team"
        )
    elif kind == "assignment":
        subject = f"Next step for {job.title}: a short assignment"
        body = (
            f"Hi {FIRST_NAME},\n\nThank you for your interest in {job.title}{at}. The next step is a short "
            "assignment. You will receive a separate email with a personal link, the time allowed and the "
            "instructions. Take it when you are ready within the window shown.\n\nBest regards,\n"
            "The hiring team"
        )
    elif kind == "interview":
        subject = f"Interview for {job.title}"
        body = (
            f"Hi {FIRST_NAME},\n\nWe would like to invite you to an interview for {job.title}{at}. You will "
            "receive the available times in a separate message, where you can pick the one that suits "
            "you. Feel free to reply if you need any adjustments for the interview.\n\nBest regards,\n"
            "The hiring team"
        )
    elif kind == "rejection":
        subject = f"Your application for {job.title}"
        body = (
            f"Hi {FIRST_NAME},\n\nThank you for applying for {job.title}{at} and for the time you put "
            "into your application. After careful thought, we have decided not to move forward with it "
            "for this role. This is not a judgement of your potential, and we would be glad to see you "
            "apply again for roles that match your skills.\n\nWe wish you all the best,\nThe hiring team"
        )
    else:
        raise ValueError("kind")
    ai = False
    if user is not None:
        known = _known(application)
        body, ai = drafting.polish(
            user,
            agent="hiring",
            purpose=f"Reword this {kind} email to a candidate. Kind, short and plain. Keep '{FIRST_NAME}'.",
            draft=body,
            facts={"job": job.title, "company": company, "kind": kind},
            check=lambda t: FIRST_NAME in t and not message_problem(t, known),
        )
    return {"kind": kind, "subject": subject, "body": body, "ai_generated": ai}


def message_problem(text: str, known=()) -> str:
    """Why a message may not be sent as written ("" when fine)."""
    if SCORE_RE.search(text or ""):
        return "Messages to candidates never mention scores, ratings or rankings."
    hits = protected_hits((text or "").replace(FIRST_NAME, ""), known)
    if hits:
        return "Remove personal details (such as gender, age, college or location) from the message."
    return ""


def send_message(application, subject: str, body: str, actor):
    from core.audit import audit
    from notifications.services import notify

    name = (application.candidate.full_name or "").split()
    first = name[0] if name else "there"
    # notify() writes "Hi <name>," itself, so the draft's own greeting line is dropped.
    text = body.replace(f"Hi {FIRST_NAME},\n\n", "", 1).replace(FIRST_NAME, first)
    note = notify(
        application.candidate, kind="recruiter_message", title=subject, body=text, link="/applications"
    )
    audit(None, "ai.message_sent", actor=actor, target=application, subject_length=len(subject))
    return note


# ---------------------------------------------------------------- interview kit
def job_skill_rows(job) -> list[tuple[str, str]]:
    return [(s.slug, s.name) for s in job.required_skills.all()] + [
        (s.slug, s.name) for s in job.nice_to_have_skills.all()
    ][:2]


def interview_kit(job, round_) -> dict:
    round_type = "technical" if round_.stage == "technical" else "hr"
    skills = job_skill_rows(job)
    questions = questionbank.questions_for(round_type, skills, job.level.rank, f"kit:{job.id}:{round_.id}")
    if round_type == "hr":
        questions = (
            questions[:3]
            + questionbank.questions_for("behavioural", skills, job.level.rank, f"kit:{job.id}")[:3]
        )
    return {
        "round": round_.name,
        "questions": [{"text": q["text"], "skill": q["skill"], "look_for": q["look_for"]} for q in questions],
        "rubric": questionbank.rubric_for(round_type, skills),
    }


# ---------------------------------------------------------------- natural-language scheduling
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
CODE_RE = re.compile(r"(?:#|candidate\s*#?\s*)?\b([0-9a-f]{4})\b", re.I)


def parse_when(text: str, now: datetime) -> tuple[datetime, datetime]:
    """A window from plain words: today, tomorrow, this week, next week, (next) weekday or a date."""
    import zoneinfo

    from interviews.timeutil import today_ist

    words = (text or "").lower()
    today = today_ist(now)
    next_week = today + timedelta(days=7 - today.weekday())
    start_day, span = today, 7
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", words):
        start_day, span = datetime.fromisoformat(m.group(1)).date(), 1
    elif "tomorrow" in words:
        start_day, span = today + timedelta(days=1), 1
    elif "today" in words:
        start_day, span = today, 1
    elif "next week" in words:
        start_day, span = next_week, 5
    elif "this week" in words:
        span = max(1, 5 - today.weekday())
    else:
        for i, name in enumerate(WEEKDAYS):
            if re.search(rf"\bnext {name}\b", words):
                start_day, span = next_week + timedelta(days=i), 1
                break
            if re.search(rf"\b{name}\b", words):
                start_day, span = today + timedelta(days=(i - today.weekday()) % 7 or 7), 1
                break
    ist = zoneinfo.ZoneInfo("Asia/Kolkata")
    start = datetime.combine(start_day, datetime.min.time(), tzinfo=ist)
    return max(start, now), start + timedelta(days=span)


def find_application(user, code: str):
    """An application the person may see whose pseudonym matches the 4-character code."""
    from applications.services import staff_visible_applications

    code = (code or "").strip().lower().lstrip("#")
    m = CODE_RE.search(code)
    if not m:
        return None, "Give the candidate's 4-character code, for example 7F3A."
    key = m.group(1).lower()
    visible = staff_visible_applications(user)
    ids = [pk for pk in visible.values_list("id", flat=True) if pk.hex.startswith(key)]
    matches = list(visible.filter(pk__in=ids)) if ids else []
    if not matches:
        return None, "No candidate with that code in your jobs."
    if len(matches) > 1:
        return None, "More than one candidate has that code. Open the application and schedule from there."
    return matches[0], ""


def first_slot(application, round_, start: datetime, end: datetime):
    from interviews.slots import find_slots

    for slot in find_slots(round_, application.candidate, now=start, max_slots=20):
        if start <= slot.starts_at < end:
            return slot
    return None
