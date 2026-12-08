"""HIRA as the candidate's career coach (Prompt 9). Rules first; the model only explains and rewords.

- Which jobs fit me: the same deterministic scorer and skill-gap map recruiters see (growth.services).
- Resume feedback: matched and missing skills from the scorer, weak or vague bullet points with a
  suggested rewrite, and formatting tips. Suggestions are drafts to copy; nothing is ever edited.
- Practice interview: 5 to 8 questions from the job's required skills and level, one at a time, with
  rubric-based feedback per answer and a summary. Practice only: stored for the candidate alone, never
  linked to an application, never shown to staff, never part of any score.
- Interview preparation for the candidate's own scheduled rounds: what to expect and how to prepare, from
  the round, the job's public skills and the company's published hiring process. Never the assignment's
  questions, scorecards, interviewer notes or any score.
"""

import json
import re

from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from . import drafting, questionbank


# ---------------------------------------------------------------- the person's resume
def resume_text(user) -> tuple[str, str]:
    """(text, source): the resume on the person's profile, else their latest application's resume."""
    from applications.models import Application
    from growth.models import CareerProfile

    profile = CareerProfile.objects.filter(user=user).first()
    if profile and profile.resume_text:
        return profile.resume_text, "profile"
    app = Application.objects.filter(candidate=user).exclude(resume_text="").order_by("-created_at").first()
    if app:
        return app.resume_text, "application"
    return "", "none"


def visible_job(user, job_id):
    from growth.services import map_job_or_404

    try:
        return map_job_or_404(user, job_id)
    except NotFound:
        from applications.models import Application

        app = Application.objects.filter(candidate=user, job_id=job_id).select_related("job").first()
        if app is None:
            raise
        return app.job


TITLE_STOP = {
    "the",
    "for",
    "and",
    "job",
    "role",
    "position",
    "my",
    "a",
    "an",
    "of",
    "in",
    "at",
    "to",
    "on",
    "with",
    "me",
    "i",
}


def words(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z0-9+#.]+", (text or "").lower()) if len(w) > 1 and w not in TITLE_STOP
    }


def find_visible_job(user, text: str):
    """A job the person can see, by id or by words in its title."""
    import uuid

    from growth.services import visible_jobs_for

    text = (text or "").strip()
    try:
        return visible_job(user, uuid.UUID(text))
    except (ValueError, NotFound):
        pass
    wanted = words(text)
    best, best_hits = None, 0
    for job in visible_jobs_for(user):
        hits = len(wanted & words(job.title))
        if hits > best_hits:
            best, best_hits = job, hits
    return best


# ---------------------------------------------------------------- jobs that fit
def jobs_for_me(user, limit: int = 5) -> dict:
    from growth.services import closest_jobs

    result = closest_jobs(user, limit=limit)
    return {"source": result["source"], "jobs": result["jobs"]}


def job_fit(user, job) -> dict:
    from growth.services import job_map

    return job_map(user, job)


# ---------------------------------------------------------------- resume feedback
WEAK_OPENERS = re.compile(
    r"^(responsible for|worked on|working on|helped|helping|involved in|assisted|tasked with|"
    r"participated in|part of|duties included|handled|did)\b",
    re.I,
)
VAGUE = re.compile(
    r"\b(various|etc\.?|many|some|several|stuff|things|a lot|good|nice|hard[- ]?working)\b", re.I
)
METRIC = re.compile(r"\d|%|percent|\bx\b|times|users|customers|ms\b|seconds|minutes|hours|lakh|crore")
BULLET = re.compile(r"^\s*(?:[-•*▪●◦‣–]|\d+[.)])\s+(.*\S)\s*$")
STRONG_VERBS = {
    "build": "Built",
    "develop": "Developed",
    "design": "Designed",
    "create": "Created",
    "implement": "Implemented",
    "improve": "Improved",
    "test": "Tested",
    "automate": "Automated",
    "analyse": "Analysed",
    "analyze": "Analysed",
    "lead": "Led",
    "manage": "Managed",
    "deploy": "Deployed",
    "migrate": "Migrated",
    "optimise": "Optimised",
    "optimize": "Optimised",
    "write": "Wrote",
    "fix": "Fixed",
    "integrate": "Integrated",
}


def _bullets(text: str) -> list[str]:
    out = []
    for line in (text or "").splitlines():
        m = BULLET.match(line)
        if m:
            out.append(m.group(1))
    return out


def _rewrite(line: str, skills_in_line: list[str]) -> str:
    """A suggested rewrite that keeps the person's own facts and adds placeholders, never invented numbers."""
    core = WEAK_OPENERS.sub("", line).strip(" .,:;-")
    core = re.sub(r"^(the|a|an)\s+", "", core, flags=re.I)
    verb = "Delivered"
    for stem, strong in STRONG_VERBS.items():
        if re.search(rf"\b{stem}\w*", line, re.I):
            verb = strong
            core = re.sub(rf"\b{stem}\w*\s*", "", core, count=1, flags=re.I).strip()
            break
    tools = f" using {', '.join(skills_in_line)}" if skills_in_line else ""
    core = core[:1].lower() + core[1:] if core else "a feature"
    return f"{verb} {core}{tools}, which [result: what improved, by how much, or for whom]."


def bullet_feedback(text: str, skill_names: list[str], limit: int = 6) -> list[dict]:
    rows = []
    for line in _bullets(text):
        issues = []
        if WEAK_OPENERS.match(line):
            issues.append("Starts with a weak phrase; lead with what you did.")
        if VAGUE.search(line):
            issues.append(f'Vague word: "{VAGUE.search(line).group(0)}". Be specific.')
        if not METRIC.search(line):
            issues.append("No result or measure. Add what changed (time, users, quality).")
        if len(line.split()) < 6:
            issues.append("Too short to show your contribution.")
        if len(issues) >= 2:
            used = [n for n in skill_names if re.search(rf"\b{re.escape(n)}\b", line, re.I)]
            rows.append({"line": line[:200], "issues": issues, "suggestion": _rewrite(line[:200], used)})
        if len(rows) >= limit:
            break
    return rows


def formatting_tips(text: str, sections: list[str], bullets: list[str]) -> list[str]:
    tips = []
    words = len((text or "").split())
    if words > 900:
        tips.append("Your resume is long. Aim for one page early in your career, two pages at most.")
    if words and words < 150:
        tips.append("Your resume is very short. Add projects or work with what you built and the result.")
    for needed, label in (
        ("skills", "a Skills section"),
        ("experience", "an Experience or Internships section"),
        ("projects", "a Projects section"),
    ):
        if needed not in sections:
            tips.append(f"Add {label} with a clear heading, so readers and parsers find it.")
    if len(bullets) < 3:
        tips.append("Use bullet points under each role or project, one achievement per bullet.")
    if re.search(r"\b(photo|date of birth|dob|marital status|religion|father'?s name)\b", text or "", re.I):
        tips.append("Leave out personal details such as photo, date of birth, marital status or religion.")
    if not re.search(r"\b(19|20)\d{2}\b", text or ""):
        tips.append("Add dates (month and year) to each role and project.")
    tips.append("Keep one simple font and consistent date formats; avoid tables and text in images.")
    return tips[:6]


def resume_feedback(user, job) -> dict:
    from growth.services import job_map
    from matching.services import get_matcher, parse_text

    text, source = resume_text(user)
    if not text:
        return {
            "job": {"id": str(job.id), "title": job.title, "slug": job.slug},
            "source": "none",
            "matched": [],
            "missing_required": [],
            "missing_nice": [],
            "weak_bullets": [],
            "tips": ["Upload your resume on Career map (or apply to a job) to get feedback."],
            "note": "Suggestions are drafts for you to copy. HIRA never edits your resume or applications.",
        }
    fit = job_map(user, job)
    parsed = parse_text(text, get_matcher())
    names = sorted({s["name"] for s in parsed["skills"]}, key=len, reverse=True)
    bullets = _bullets(text)
    return {
        "job": {"id": str(job.id), "title": job.title, "slug": job.slug, "band": fit["job"]["band_label"]},
        "source": source,
        "matched": [s["name"] for s in fit["have"]],
        "missing_required": [s["name"] for s in fit["missing_required"]],
        "missing_nice": [s["name"] for s in fit["missing_nice"]],
        "weak_bullets": bullet_feedback(text, names),
        "tips": formatting_tips(text, parsed.get("sections_found", []), bullets),
        "note": "Suggestions are drafts for you to copy. HIRA never edits your resume or applications.",
    }


# ---------------------------------------------------------------- interview preparation
STAGE_GUIDE = {
    "technical": [
        "Expect questions on the job's skills: {skills}.",
        "Think aloud: say how you break the problem down before you answer.",
        "Prepare two short stories about projects you built: the problem, what you did, the result.",
        "Have questions ready about the team's work and how it ships.",
    ],
    "hr": [
        "Expect questions about your motivation, how you work with others and what you want to learn.",
        "Be ready to talk about your joining date and any notice period.",
        "Prepare questions about the team, onboarding and growth.",
    ],
}
MODE_TIPS = {
    "video": "It is a video call: test your camera, microphone and link 10 minutes early.",
    "phone": "It is a phone call: find a quiet place with good signal.",
    "onsite": "It is in person: plan your route and arrive 10 minutes early.",
}


def interview_prep(user) -> dict:
    from interviews.coordinator import candidate_interviews
    from interviews.models import ACTIVE_INTERVIEW
    from interviews.timeutil import fmt

    rounds = []
    for interview in candidate_interviews(user).filter(status__in=ACTIVE_INTERVIEW):
        job = interview.application.job
        stage = interview.round.stage
        skills = ", ".join(s.name for s in job.required_skills.all()[:6]) or "the job's core skills"
        tips = [t.format(skills=skills) for t in STAGE_GUIDE.get(stage, STAGE_GUIDE["technical"])]
        if MODE_TIPS.get(interview.mode):
            tips.append(MODE_TIPS[interview.mode])
        process = ""
        if job.company_id:
            for step in job.company.hiring_process or []:
                name = str(step.get("step", "")).lower()
                if ("technical" in name and stage == "technical") or (
                    re.search(r"\bhr\b", name) and stage == "hr"
                ):
                    process = str(step.get("detail", ""))
                    break
        rounds.append(
            {
                "job": job.title,
                "round": interview.round.name,
                "stage": stage,
                "duration_minutes": interview.round.duration_minutes,
                "mode": interview.get_mode_display(),
                "when": fmt(interview.starts_at)
                if interview.starts_at
                else "Pick a time from the slots offered",
                "what_to_expect": process,
                "how_to_prepare": tips,
                "practice_link": f"/practice?job={job.id}&round={'technical' if stage == 'technical' else 'hr'}",  # noqa: E501
            }
        )
    from applications.models import Application

    assignment = Application.objects.filter(candidate=user, status="assignment").select_related("job").first()
    general = []
    if assignment:
        general.append(
            f"{assignment.job.title}: your assignment link comes by email with the time allowed. HIRA cannot "
            "share its questions; revise the job's required skills and read the instructions carefully."
        )
    return {"rounds": rounds, "general": general}


# ---------------------------------------------------------------- practice interview
ROUND_TYPES = ("technical", "hr", "behavioural")
STOP = {
    "with",
    "from",
    "that",
    "this",
    "your",
    "what",
    "when",
    "they",
    "them",
    "have",
    "into",
    "about",
    "using",
}
EXAMPLE_RE = re.compile(
    r"\b(for example|for instance|in my|i built|i used|we used|i worked|my project|once|last year|at my)\b",
    re.I,
)
TRADEOFF_RE = re.compile(r"\b(trade-?offs?|however|but|instead|downside|on the other hand|depends)\b", re.I)
SITUATION_RE = re.compile(r"\b(when|during|in my|at my|while|project|team|once|last)\b", re.I)
ACTION_RE = re.compile(
    r"\bi (did|built|wrote|asked|talked|decided|created|fixed|led|took|learned|spoke|made|set|helped|changed|organised|organized|proposed)\b",  # noqa: E501
    re.I,
)
RESULT_RE = re.compile(
    r"\b(result|outcome|so that|as a result|improved|reduced|increased|learned|learnt|delivered|finished|shipped|saved)\b",  # noqa: E501
    re.I,
)


def _keywords(point: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9+#/]+", point.lower()) if len(w) >= 4 and w not in STOP] or [
        point.lower()
    ]


def grade(question: dict, answer: str, round_type: str) -> dict:
    """Rubric-based feedback for one practice answer. Deterministic; a practice score from 1 to 5."""
    text = answer or ""
    words = len(text.split())
    lower = text.lower()
    covered = [p for p in question["look_for"] if any(k in lower for k in _keywords(p))]
    missing = [p for p in question["look_for"] if p not in covered]
    strengths, gaps = [], []
    if covered:
        strengths.append("Covered: " + ", ".join(covered) + ".")
    if missing:
        gaps.append("Not covered yet: " + ", ".join(missing[:4]) + ".")
    has_example = bool(EXAMPLE_RE.search(text))
    if round_type == "technical":
        (strengths if has_example else gaps).append(
            "Gave a real example." if has_example else "Add a short example from your own work or projects."
        )
        if TRADEOFF_RE.search(text):
            strengths.append("Mentioned trade-offs or limits.")
        else:
            gaps.append("Mention a trade-off or when you would not use this.")
    else:
        star = {
            "situation": bool(SITUATION_RE.search(text)),
            "action": bool(ACTION_RE.search(text)),
            "result": bool(RESULT_RE.search(text)),
        }
        present = [k for k, v in star.items() if v]
        absent = [k for k, v in star.items() if not v]
        if present:
            strengths.append("Has a " + ", ".join(present) + ".")
        if absent:
            gaps.append("Add the " + " and ".join(absent) + " (situation, your action, the result).")
    if words < 25:
        gaps.append("Too short: aim for four to six sentences.")
    elif words > 300:
        gaps.append("Long: keep it to about two minutes when spoken.")
    else:
        strengths.append("A good length.")
    share = len(covered) / max(1, len(question["look_for"]))
    score = (
        1
        + round(share * 2)
        + (1 if has_example or round_type != "technical" and RESULT_RE.search(text) else 0)
    )
    score += 1 if words >= 25 and (TRADEOFF_RE.search(text) or ACTION_RE.search(text)) else 0
    score = max(1, min(5, score))
    outline = [f"Cover {p}." for p in question["look_for"][:5]]
    outline.append(
        "Close with a concrete example and its result."
        if round_type == "technical"
        else "End with the result and what you learned."
    )
    return {
        "score": score,
        "covered": len(covered),
        "points": len(question["look_for"]),
        "strengths": strengths,
        "gaps": gaps,
        "model_outline": outline,
    }


def _skills_for(job) -> list[tuple[str, str]]:
    return [(s.slug, s.name) for s in job.required_skills.all()]


def start_practice(user, job, round_type: str):
    from .models import MockInterview

    if round_type not in ROUND_TYPES:
        raise ValidationError({"round_type": "Choose technical, hr or behavioural."})
    if MockInterview.objects.filter(user=user, status="active").count() >= 3:
        MockInterview.objects.filter(user=user, status="active").update(status="abandoned")
    questions = questionbank.questions_for(
        round_type, _skills_for(job), job.level.rank, f"practice:{user.id}:{job.id}:{timezone.now().date()}"
    )
    return MockInterview.objects.create(
        user=user,
        job=job,
        job_title=job.title,
        round_type=round_type,
        questions=[{"text": q["text"], "skill": q["skill"], "look_for": q["look_for"]} for q in questions],
        answers="[]",
    )


def practice_dict(mock) -> dict:
    answers = json.loads(mock.answers or "[]")
    current = (
        mock.questions[len(answers)]
        if mock.status == "active" and len(answers) < len(mock.questions)
        else None
    )
    return {
        "id": str(mock.id),
        "job": {"id": str(mock.job_id) if mock.job_id else None, "title": mock.job_title},
        "round_type": mock.round_type,
        "status": mock.status,
        "total": len(mock.questions),
        "answered": len(answers),
        "question": {"index": len(answers) + 1, "text": current["text"]} if current else None,
        "feedback": [{"question": mock.questions[i]["text"], **a["feedback"]} for i, a in enumerate(answers)],
        "summary": json.loads(mock.summary) if mock.summary else None,
        "practice_only": "Practice only. Your answers and scores are private to you: recruiters never see "
        "them and they never affect an application.",
        "created_at": mock.created_at.isoformat(),
    }


def answer_practice(user, mock, text: str) -> dict:
    text = (text or "").strip()
    if mock.status != "active":
        raise ValidationError({"detail": "This practice interview has finished."})
    if not text:
        raise ValidationError({"answer": "Type (or say) your answer first."})
    if len(text) > 4000:
        raise ValidationError({"answer": "Keep the answer under 4,000 characters."})
    answers = json.loads(mock.answers or "[]")
    question = mock.questions[len(answers)]
    feedback = grade(question, text, mock.round_type)
    note = f"You covered {feedback['covered']} of {feedback['points']} key points."
    feedback["note"], feedback["ai_generated"] = drafting.polish(
        user,
        agent="hiring",
        purpose="Reword this short practice-interview feedback note for the candidate. "
        "Encouraging and brief.",
        draft=note,
        facts={"strengths": feedback["strengths"], "gaps": feedback["gaps"]},
    )
    answers.append({"answer": text, "feedback": feedback})
    mock.answers = json.dumps(answers)
    if len(answers) >= len(mock.questions):
        mock.status = "done"
        mock.finished_at = timezone.now()
        mock.summary = json.dumps(summarise(mock.questions, answers))
    mock.save(update_fields=["answers", "status", "finished_at", "summary"])
    return practice_dict(mock)


def summarise(questions: list, answers: list) -> dict:
    scores = [a["feedback"]["score"] for a in answers]
    average = round(sum(scores) / len(scores), 1) if scores else 0
    gaps = []
    for a in answers:
        for g in a["feedback"]["gaps"]:
            if g.startswith("Not covered yet: "):
                gaps += [p.strip(" .") for p in g.removeprefix("Not covered yet: ").split(",")]
    common = []
    for g in gaps:
        if g and g not in common:
            common.append(g)
    best = max(range(len(scores)), key=lambda i: scores[i]) if scores else None
    return {
        "practice_average": average,
        "out_of": 5,
        "best_question": questions[best]["text"] if best is not None else "",
        "work_on": common[:5],
        "next_steps": [
            "Practise the points under 'work on' with a friend or out loud.",
            "Prepare two project stories with a clear result.",
            "Try another round type.",
        ],
    }
