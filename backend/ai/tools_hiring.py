# ruff: noqa: E501  (tool descriptions are the model-facing text; kept on one line each)
"""Prompt 9 tools for the Hiring agent: the candidate's career coach and the recruiter's copilot.

Candidate tools need candidate-only policy actions, recruiter tools recruiter/HR actions, so each role is
offered only its own. Every write is a proposal card; the person confirms, then the normal service runs.
"""

import uuid

from . import coach, copilot
from .tools import UUID, Ctx, Tool, ToolDenied, ToolInvalid, obj, register

JOB = {"type": "string", "maxLength": 200}
CANDIDATE = {"type": "string", "maxLength": 300}


def _job_or_invalid(ctx: Ctx, text: str):
    job = coach.find_visible_job(ctx.user, text)
    if job is None:
        raise ToolInvalid("I could not find that job among the jobs you can see. Name the job title.")
    return job


# ---------------------------------------------------------------- candidate: career coach
def jobs_for_me(ctx: Ctx, args: dict) -> dict:
    result = coach.jobs_for_me(ctx.user)
    if result["source"] == "none":
        return {
            "summary": "Upload your resume on Career map (or apply to a job) so I can match it to jobs.",
            "data": [],
        }
    if not result["jobs"]:
        return {"summary": "No open jobs to compare with right now.", "data": []}
    rows = [
        {
            "title": j["title"],
            "fit": j["band_label"],
            "location": j["location"],
            "link": f"/career/jobs/{j['id']}",
        }
        for j in result["jobs"]
    ]
    listing = "; ".join(f"{r['title']} ({r['fit']})" for r in rows)
    return {
        "summary": f"Jobs closest to your resume, from the same fit score recruiters see: {listing}. "
        "Open a job on Career map to see the skills to add.",
        "data": rows,
    }


def job_fit(ctx: Ctx, args: dict) -> dict:
    job = _job_or_invalid(ctx, args["job"])
    fit = coach.job_fit(ctx.user, job)
    have = ", ".join(s["name"] for s in fit["have"][:6]) or "none yet"
    missing = ", ".join(s["name"] for s in fit["missing_required"][:6]) or "none"
    first = fit["path"][0]["name"] if fit["path"] else ""
    return {
        "summary": f"{job.title}: {fit['job']['band_label']} fit. You have {have}. Missing required: {missing}."
        + (f" Start with {first}." if first else ""),
        "data": {
            "job": fit["job"]["title"],
            "fit": fit["job"]["band_label"],
            "have": [s["name"] for s in fit["have"]],
            "missing_required": [s["name"] for s in fit["missing_required"]],
            "path": [p["name"] for p in fit["path"][:5]],
            "link": f"/career/jobs/{job.id}",
        },
    }


def resume_feedback(ctx: Ctx, args: dict) -> dict:
    job = _job_or_invalid(ctx, args["job"])
    fb = coach.resume_feedback(ctx.user, job)
    if fb["source"] == "none":
        return {"summary": fb["tips"][0], "data": fb}
    parts = [
        f"Resume feedback for {job.title}: matched {', '.join(fb['matched'][:5]) or 'no required skills yet'}",
        f"missing {', '.join(fb['missing_required'][:5]) or 'nothing required'}",
    ]
    if fb["weak_bullets"]:
        parts.append(
            f'{len(fb["weak_bullets"])} bullet points could be stronger, for example: "{fb["weak_bullets"][0]["line"][:80]}" '
            f'could read "{fb["weak_bullets"][0]["suggestion"][:140]}"'
        )
    if fb["tips"]:
        parts.append("Tip: " + fb["tips"][0])
    return {"summary": ". ".join(parts) + ". These are drafts to copy; I never edit your resume.", "data": fb}


def interview_prep(ctx: Ctx, args: dict) -> dict:
    prep = coach.interview_prep(ctx.user)
    if not prep["rounds"] and not prep["general"]:
        return {
            "summary": "You have no interviews coming up. When one is offered, I can help you prepare.",
            "data": prep,
        }
    lines = [
        f"{r['round']} for {r['job']} ({r['duration_minutes']} minutes, {r['mode']}, {r['when']}): {r['how_to_prepare'][0]}"
        for r in prep["rounds"][:3]
    ] + prep["general"][:1]
    return {"summary": " ".join(lines) + " Try a practice interview on the Practice page.", "data": prep}


def practice_interview(ctx: Ctx, args: dict) -> dict:
    job = coach.find_visible_job(ctx.user, args.get("job") or "") if args.get("job") else None
    link = f"/practice?job={job.id}" if job else "/practice"
    return {
        "summary": "Practice interviews are on the Practice page: pick a job and a round (technical, HR or "
        "behavioural), answer 5 to 8 questions and get feedback on each. Practice only: recruiters never "
        "see it.",
        "data": {"link": link},
    }


def _own_application(ctx: Ctx, text: str):
    from applications.models import Application

    apps = list(Application.objects.filter(candidate=ctx.user).select_related("job"))
    try:
        target = uuid.UUID((text or "").strip())
        found = [a for a in apps if a.id == target]
    except ValueError:
        words = coach.words(text)
        scored = [(len(words & coach.words(a.job.title)), a) for a in apps]
        best = max((s for s, _ in scored), default=0)
        found = [a for s, a in scored if s == best and best > 0]
        if not found and len(apps) == 1:
            found = apps
    if len(found) != 1:
        raise ToolInvalid("Which application? Name the job title.")
    return found[0]


def prepare_withdraw(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from applications.pipeline import WITHDRAWABLE

    app = _own_application(ctx, args["application"])
    if app.status not in WITHDRAWABLE:
        raise ToolInvalid("That application can no longer be withdrawn.")
    return f"Withdraw your application for {app.job.title}? This cannot be undone.", {
        "application_id": str(app.id)
    }


def execute_withdraw(user, args: dict, request=None) -> dict:
    from applications.models import Application
    from applications.services import withdraw_application

    app = Application.objects.select_related("job").filter(pk=args["application_id"], candidate=user).first()
    if app is None:
        raise ToolDenied("That application is not yours.")
    withdraw_application(app, user)
    return {"summary": f"Your application for {app.job.title} was withdrawn."}


# ---------------------------------------------------------------- recruiter: copilot
def _application(ctx: Ctx, text: str):
    from applications.services import staff_visible_applications

    text = (text or "").strip()
    try:
        target = uuid.UUID(text)
    except ValueError:
        target = None
    if target is not None:
        app = staff_visible_applications(ctx.user).filter(pk=target).first()
        if app is None:
            raise ToolDenied("That application is not in your jobs.")
        return app
    tokens = [t for t in copilot.CODE_RE.findall(text)]
    tokens.sort(key=lambda t: not any(c.isdigit() for c in t))
    for token in tokens:
        app, error = copilot.find_application(ctx.user, token)
        if app is not None:
            return app
        last_error = error
    raise ToolInvalid(last_error if tokens else "Give the candidate's 4-character code, for example 7F3A.")


def _staff_job(ctx: Ctx, text: str):
    from jobs.services import visible_jobs

    jobs = visible_jobs(ctx.user, with_counts=False)
    try:
        job = jobs.filter(pk=uuid.UUID((text or "").strip())).first()
        if job is None:
            raise ToolDenied("That job is not one of yours.")
        return job
    except ValueError:
        pass
    words = coach.words(text)
    best, hits = None, 0
    for job in jobs:
        score = len(words & coach.words(job.title))
        if score > hits:
            best, hits = job, score
    if best is None:
        raise ToolInvalid("Which job? Name one of your jobs.")
    return best


def draft_job_description(ctx: Ctx, args: dict) -> dict:
    from django.db.models import Q

    from org.models import Company, JobLevel

    level = (
        JobLevel.objects.filter(name__iexact=args.get("level") or "Mid-level").first()
        or JobLevel.objects.filter(name="Mid-level").first()
    )
    company = None
    if args.get("company"):
        company = Company.objects.filter(
            Q(name__iexact=args["company"]) | Q(slug__iexact=args["company"])
        ).first()
    skills = [s for s in (args.get("skills") or "").split(",") if s.strip()]
    draft = copilot.draft_job_description(
        title=args["title"][:120],
        level=level,
        department=args.get("department") or "Engineering",
        skills=skills,
        company=company,
        user=ctx.user,
    )
    return {
        "summary": f"Draft job description for {draft['title']}: {draft['description']} "
        f"It has {len(draft['responsibilities'])} responsibilities and {len(draft['required_qualifications'])} "
        "required qualifications. Open Jobs, New job, and press Draft with HIRA to put it in the form; "
        "you edit and publish it yourself.",
        "data": draft,
    }


def check_job_bias(ctx: Ctx, args: dict) -> dict:
    if args.get("job_id"):
        from jobs.services import visible_jobs

        job = visible_jobs(ctx.user, with_counts=False).filter(pk=args["job_id"]).first()
        if job is None:
            raise ToolDenied("That job is not one of yours.")
        flags = copilot.bias_check_fields(copilot.job_text(job))
        what = job.title
    else:
        flags = copilot.bias_check(args["text"])
        what = "the text"
    if not flags:
        return {"summary": f"No gendered, age-related or exclusionary wording found in {what}.", "data": []}
    listing = "; ".join(
        f'"{f["term"]}" ({f["category_label"].lower()}): try "{f["suggestion"]}"' for f in flags[:6]
    )
    return {"summary": f"Wording to change in {what}: {listing}.", "data": flags}


def summarise_candidate(ctx: Ctx, args: dict) -> dict:
    app = _application(ctx, args["candidate"])
    result = copilot.candidate_summary(app, ctx.user)
    ctx.protected_known = copilot._known(app)  # type: ignore[attr-defined]
    return {"summary": f"{result['candidate']}: {result['summary']}", "data": result}


def _kind_from(text: str) -> str:
    lower = (text or "").lower()
    for word, kind in (("reject", "rejection"), ("assign", "assignment"), ("interview", "interview")):
        if word in lower:
            return kind
    return "shortlist"


def prepare_message(ctx: Ctx, args: dict) -> tuple[str, dict]:
    app = _application(ctx, args["candidate"])
    kind = args.get("kind") or _kind_from(args["candidate"])
    draft = copilot.draft_message(app, kind, ctx.user)
    problem = copilot.message_problem(draft["body"] + " " + draft["subject"], copilot._known(app))
    if problem:
        raise ToolInvalid(problem)
    stored = {"application_id": str(app.id), "subject": draft["subject"], "body": draft["body"], "kind": kind}
    preview = draft["body"].replace("\n\n", " ").replace("\n", " ")[:220]
    return (
        f'Send this {kind} email to {app.candidate_code}? Subject: {draft["subject"]}. "{preview}..."',
        stored,
    )


def execute_message(user, args: dict, request=None) -> dict:
    from applications.services import staff_visible_applications

    app = staff_visible_applications(user).filter(pk=args["application_id"]).first()
    if app is None:
        raise ToolDenied("That application is not in your jobs.")
    problem = copilot.message_problem(args["body"] + " " + args["subject"], copilot._known(app))
    if problem:
        raise ToolInvalid(problem)
    copilot.send_message(app, args["subject"], args["body"], user)
    return {"summary": f"Sent to {app.candidate_code} through the email service."}


def _round(job, text: str):
    from interviews.coordinator import get_plan

    want = "hr" if any(w in (text or "").lower() for w in (" hr", "hr ", "human resources")) else "technical"
    plan = get_plan(job)
    return plan.rounds.filter(stage=want).order_by("order").first()


def prepare_kit(ctx: Ctx, args: dict) -> tuple[str, dict]:
    job = _staff_job(ctx, args["job"])
    round_ = _round(job, args.get("round") or args["job"])
    if round_ is None:
        raise ToolInvalid("That job has no such interview round.")
    kit = copilot.interview_kit(job, round_)
    summary = (
        f"Save a draft interview kit for {round_.name} ({job.title}): {len(kit['questions'])} questions and "
        f'a {len(kit["rubric"])}-row rubric. First question: "{kit["questions"][0]["text"]}"'
    )
    return summary[:300], {"round_id": str(round_.id), "questions": kit["questions"], "rubric": kit["rubric"]}


def execute_kit(user, args: dict, request=None) -> dict:
    from core.audit import audit
    from interviews.models import InterviewRound
    from jobs.services import visible_jobs

    from .models import InterviewKit

    round_ = InterviewRound.objects.select_related("plan__job").filter(pk=args["round_id"]).first()
    if round_ is None or not visible_jobs(user, with_counts=False).filter(pk=round_.plan.job_id).exists():
        raise ToolDenied("That interview round is not in your jobs.")
    kit, _ = InterviewKit.objects.update_or_create(
        round=round_,
        defaults={
            "questions": args["questions"],
            "rubric": args["rubric"],
            "source": "hira",
            "updated_by": user,
        },
    )
    audit(request, "ai.interview_kit_saved", actor=user, target=kit, questions=len(kit.questions))
    return {"summary": f"Draft kit saved for {round_.name}. Edit it on the job's interview plan."}


def prepare_schedule(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from django.utils import timezone

    from interviews.timeutil import fmt

    app = _application(ctx, args["candidate"])
    text = " ".join(str(args.get(k) or "") for k in ("candidate", "round", "when"))
    round_ = _round(app.job, args.get("round") or text)
    if round_ is None:
        raise ToolInvalid("That job has no such interview round.")
    stage_status = {"technical": "technical", "hr": "hr_round"}[round_.stage]
    if app.status != stage_status:
        raise ToolInvalid(f"{app.candidate_code} is not at the {round_.name} stage.")
    start, end = copilot.parse_when(args.get("when") or text, timezone.now())
    slot = copilot.first_slot(app, round_, start, end)
    if slot is None:
        raise ToolInvalid("No free slot with the round's interviewers in that time. Try another week.")
    summary = (
        f"Book {round_.name} for {app.candidate_code} ({app.job.title}) on {fmt(slot.starts_at)} with "
        f"{len(slot.interviewer_ids)} interviewer(s)?"
    )
    return summary, {
        "application_id": str(app.id),
        "round_id": str(round_.id),
        "starts_at": slot.starts_at.isoformat(),
        "interviewer_ids": list(slot.interviewer_ids),
    }


def execute_schedule(user, args: dict, request=None) -> dict:
    from datetime import datetime

    from applications.services import staff_visible_applications
    from interviews.coordinator import schedule_manually
    from interviews.models import InterviewRound
    from interviews.timeutil import fmt

    app = staff_visible_applications(user).filter(pk=args["application_id"]).first()
    round_ = InterviewRound.objects.filter(pk=args["round_id"]).first()
    if app is None or round_ is None or round_.plan.job_id != app.job_id:
        raise ToolDenied("That interview is not in your jobs.")
    interview = schedule_manually(
        app, round_, datetime.fromisoformat(args["starts_at"]), args["interviewer_ids"], user
    )
    return {"summary": f"Booked {round_.name} for {app.candidate_code} on {fmt(interview.starts_at)}."}


# ---------------------------------------------------------------- registry
HIRING = ("hiring",)

register(
    Tool(
        "jobs_for_me",
        "Jobs that fit the candidate's resume, from the deterministic fit score. Use for: jobs fit me, jobs for me, which jobs suit, roles suit me, match my skills, recommend jobs, best jobs for me, fit my profile.",
        obj({}),
        "career.map",
        HIRING,
        handler=jobs_for_me,
    )
)
register(
    Tool(
        "job_fit",
        "How the candidate fits one job: skills they have, required skills missing and what to learn first. Use for: my fit, skill gap, missing skills, chances, good fit, skills do i need, how do i fit, what to learn, should i learn.",
        obj({"job": JOB}, ["job"]),
        "career.map",
        HIRING,
        handler=job_fit,
    )
)
register(
    Tool(
        "resume_feedback",
        "Feedback on the candidate's own resume for one job: matched and missing skills, weak bullet points with suggested rewrites, formatting tips. Use for: resume feedback, improve my resume, review my resume, cv feedback, resume tips, bullet points, my cv.",
        obj({"job": JOB}, ["job"]),
        "career.map",
        HIRING,
        handler=resume_feedback,
    )
)
register(
    Tool(
        "interview_prep",
        "How to prepare for the candidate's own upcoming interviews. Use for: prepare for my interview, interview prep, what to expect, upcoming interview, prepare interview, my interview.",
        obj({}),
        "interviews.mine",
        HIRING,
        handler=interview_prep,
    )
)
register(
    Tool(
        "practice_interview",
        "Where to take a practice (mock) interview. Use for: mock interview, practice interview, practise interview, practice questions, mock.",
        obj({"job": JOB}),
        "ai.coach",
        HIRING,
        handler=practice_interview,
    )
)
register(
    Tool(
        "propose_withdraw",
        "Prepare withdrawing one of the candidate's own applications, for them to confirm. Use for: withdraw, withdraw my application, pull out.",
        obj({"application": JOB}, ["application"]),
        "applications.withdraw",
        HIRING,
        kind="write",
        prepare=prepare_withdraw,
        execute=execute_withdraw,
        approval="Withdrawing cannot be undone. The recruiter sees that you withdrew.",
        intent=r"\b(withdraw\w*|pull out|cancel my application|no longer interested|not interested anymore)\b",
    )
)
register(
    Tool(
        "draft_job_description",
        "Draft a full job description (long format) from title, level, department and skills. The recruiter edits and publishes it. Use for: job description, write a jd, draft a jd, draft job, job post, write job.",
        obj(
            {
                "title": {"type": "string", "maxLength": 120},
                "level": {"type": "string", "maxLength": 40},
                "department": {"type": "string", "maxLength": 80},
                "skills": {"type": "string", "maxLength": 400},
                "company": {"type": "string", "maxLength": 120},
            },
            ["title"],
        ),
        "ai.copilot",
        HIRING,
        handler=draft_job_description,
    )
)
register(
    Tool(
        "check_job_bias",
        "Check job wording for gendered, age-related or exclusionary terms, with neutral alternatives. Use for: bias, check bias, for bias, biased, inclusive, gendered, exclusionary, check wording, check language.",
        obj({"text": {"type": "string", "maxLength": 6000}, "job_id": UUID}, ["text"]),
        "ai.copilot",
        HIRING,
        handler=check_job_bias,
    )
)
register(
    Tool(
        "summarise_candidate",
        "Strengths, gaps and evidence for one application, from parsed skills, experience and the fit score's explanation only. Use for: summarise candidate, summarize candidate, candidate summary, strengths and gaps, summary of candidate.",
        obj({"candidate": CANDIDATE}, ["candidate"]),
        "ai.copilot",
        HIRING,
        handler=summarise_candidate,
        protected=True,
    )
)
register(
    Tool(
        "propose_candidate_message",
        "Draft a shortlist, assignment, interview or rejection email to a candidate; it is sent only after the recruiter confirms. Use for: email the candidate, email candidate, draft email, write to candidate, rejection email, shortlist email, message candidate, send email.",
        obj(
            {"candidate": CANDIDATE, "kind": {"type": "string", "enum": list(copilot.MESSAGE_KINDS)}},
            ["candidate"],
        ),
        "ai.copilot",
        HIRING,
        kind="write",
        prepare=prepare_message,
        execute=execute_message,
        approval="Read it first: it goes to the candidate's inbox through the email service when you confirm.",
        intent=r"\b(email|e-mail|mail|message|write|send|draft|invite|reject\w*|tell)\b",
    )
)
register(
    Tool(
        "propose_interview_kit",
        "Draft interview questions and a scoring rubric for one round of a job, saved as an editable draft after confirmation. Use for: interview kit, interview questions, rubric, question set, kit for.",
        obj({"job": JOB, "round": {"type": "string", "enum": ["technical", "hr"]}}, ["job"]),
        "interviews.plan_update",
        HIRING,
        kind="write",
        prepare=prepare_kit,
        execute=execute_kit,
        approval="Saved as a draft on the interview plan; you and HR edit it there.",
        intent=r"\b(kit|questions?|rubric)\b",
    )
)
register(
    Tool(
        "propose_interview_schedule",
        "Find the first free slot for a candidate's interview round in a time window and prepare booking it, for the recruiter to confirm. Use for: schedule, book interview, arrange interview, set up interview, schedule the technical round, schedule the hr round.",
        obj(
            {
                "candidate": CANDIDATE,
                "round": {"type": "string", "enum": ["technical", "hr"]},
                "when": {"type": "string", "maxLength": 80},
            },
            ["candidate"],
        ),
        "interviews.schedule_manual",
        HIRING,
        kind="write",
        prepare=prepare_schedule,
        execute=execute_schedule,
        approval="Booked with the same clash checks as HIRA's scheduler; the candidate and interviewers are told.",
        intent=r"\b(schedul\w*|book|arrange|set up|slot)\b",
    )
)
