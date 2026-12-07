# ruff: noqa: E501  (plain seed text: sample answers read better unwrapped)
"""Prompt 2 seed: candidates at every new stage, assignment attempts with realistic scores and
signals, HR rounds, and joining documents in every review state (all synthetic).

`advance` walks an application along the pipeline for the seed. It always follows the stage order;
it skips the "is the assignment finished / is the feedback complete" checks (checks=False) because
the functions below then write exactly those records.
"""

import json
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from accounts.models import Role, User
from applications.models import Application
from applications.models import ApplicationStatus as S
from applications.pipeline import ORDER, STAGE_INDEX
from applications.services import move_application, withdraw_application
from assessments import services as assessments
from assessments.models import AssignmentAttempt, AssignmentTemplate, AttemptStatus, JobAssignment
from files.storage import save_file
from hira import activity
from hira.models import HiraAction
from hr import documents
from hr.models import DocKind, DocStatus
from interviews import coordinator
from interviews.models import InterviewStatus, RoundStage
from interviews.timeutil import IST, today_ist
from seeding import demo_data as D
from seeding.docgen import make_pdf, make_png


# --------------------------------------------------------------- moving along the pipeline
def template_for_job(job) -> AssignmentTemplate:
    title = job.title.lower()
    dept = job.department.name.lower()
    if any(w in title for w in ("frontend", "react", "ui ")):
        slug = "frontend-web"
    elif any(w in title for w in ("data", "analyst", "analytics", "sql")):
        slug = "sql-data"
    elif "engineer" in title or dept in ("engineering", "data", "it", "security"):
        slug = "coding-concepts"
    elif any(w in title + dept for w in ("sales", "customer", "account", "success", "business development")):
        slug = "sales-customer"
    else:
        slug = "aptitude-basics"
    return AssignmentTemplate.objects.get(slug=slug)


def ensure_config(job) -> JobAssignment:
    config = JobAssignment.objects.filter(job=job).select_related("template").first()
    if config is None:
        template = template_for_job(job)
        config = JobAssignment.objects.create(
            job=job,
            template=template,
            duration_minutes=template.duration_minutes,
            pass_percent=60,
            updated_by=job.created_by,
        )
    return config


def _attempt(application, *, start, end) -> AssignmentAttempt:
    config = ensure_config(application.job)
    return AssignmentAttempt.objects.create(
        application=application,
        template=config.template,
        template_name=config.template.name,
        questions=config.template.questions,
        duration_minutes=config.duration_minutes,
        pass_percent=config.pass_percent,
        window_start=start,
        window_end=end,
        max_score=sum(Decimal(str(q["marks"])) for q in config.template.questions),
        sent_by=application.job.created_by,
    )


def _hr_user():
    return (
        User.objects.filter(role=Role.HR, is_active=True, email__endswith=D.DEMO_DOMAIN)
        .order_by("email")
        .first()
    )


def advance(application, target: str, actor, *, reason: str = "skills_gap") -> Application:
    """Seed helper: walk the stages in order up to `target` (Rejected and Withdrawn from Shortlisted)."""
    if target == S.WITHDRAWN:
        withdraw_application(application, application.candidate)
        return application
    if target == S.REJECTED:
        if application.status == S.APPLIED:
            move_application(application, S.SHORTLISTED, actor, silent=True, checks=False)
        move_application(application, S.REJECTED, actor, silent=True, reason=reason, checks=False)
        return application
    hr = _hr_user() or actor
    for step in ORDER[STAGE_INDEX[application.status] + 1 : STAGE_INDEX[target] + 1]:
        if step == S.ASSIGNMENT and not AssignmentAttempt.objects.filter(application=application).exists():
            now = timezone.now()
            _attempt(application, start=now - timedelta(days=6), end=now - timedelta(days=5))
        if step == S.OFFER:
            application.hr_outcome, application.hr_outcome_by = "passed", hr
            application.hr_outcome_at = timezone.now() - timedelta(days=2)
            application.save(update_fields=["hr_outcome", "hr_outcome_by", "hr_outcome_at"])
        mover = actor if STAGE_INDEX[step] <= STAGE_INDEX[S.SELECTED] else hr
        if step == S.ONBOARDING:
            mover = application.candidate
        move_application(application, step, mover, silent=True, checks=False)
    return application


# --------------------------------------------------------------- assignment attempts
SAMPLE_TEXT = {
    ("aptitude-basics", "q8"): (
        "I would sort the rows by date and amount, count each key with a COUNTIF-style formula to flag any "
        "duplicate, then filter to the flagged rows and check them by hand.",
        "I would look through the sheet carefully and delete the duplicate ones.",
    ),
    ("coding-concepts", "q7"): (
        "A process is an independent program with its own memory space. Threads live inside a process and "
        "share its memory, so they are lightweight to start but need care with shared data.",
        "A thread is smaller than a process and runs faster.",
    ),
    ("coding-concepts", "q8"): (
        "def is_palindrome(s):\n    t = s.lower()\n    return t == t[::-1]",
        "def is_palindrome(s):\n    for i in range(len(s)):\n        if s[i] != s[-i - 1]:\n            return False\n"
        "    return True",
    ),
    ("sql-data", "q6"): (
        "An index is a sorted lookup structure that makes reads and searches on a column much faster. The cost "
        "is extra storage and slower writes, because every insert or update must also update the index.",
        "An index makes queries faster.",
    ),
    ("sql-data", "q7"): (
        "SELECT d.name, COUNT(e.id) AS employees\nFROM departments d\nLEFT JOIN employees e ON e.department_id "
        "= d.id\nGROUP BY d.name\nORDER BY employees DESC;",
        "SELECT department_id, COUNT(*) FROM employees GROUP BY department_id;",
    ),
    ("frontend-web", "q6"): (
        "Keys give React a stable, unique way to identify each item between renders, so it can re-render only "
        "what changed and keep the right state with the right row.",
        "Keys stop the warning in the console.",
    ),
    ("frontend-web", "q7"): (
        "function Counter() {\n  const [count, setCount] = useState(0);\n  return (\n    <div>\n      <p>{count}</p>"
        "\n      <button onClick={() => setCount(count + 1)}>Add 1</button>\n    </div>\n  );\n}",
        "function Counter() {\n  let count = 0;\n  return <button>{count}</button>;\n}",
    ),
    ("sales-customer", "q6"): (
        "Hi Priya, thank you for your time at today's demo. As promised, I have attached our pricing for 50 users "
        "with the annual discount. As a next step, could we set up a 20-minute call on Thursday?",
        "Hi, please find the price list attached. Let me know.",
    ),
}


def fake_answers(attempt, skill: float, rng: random.Random) -> tuple[dict, dict, dict]:
    """Answers, seconds per question and pastes for a candidate of this skill (0 to 1)."""
    slug = attempt.template.slug
    answers, times, pastes = {}, {}, {}
    for q in attempt.questions:
        good = rng.random() < skill
        if q["kind"] == "mcq":
            wrong = [i for i in range(len(q["options"])) if i != q["answer"][0]]
            answers[q["id"]] = q["answer"][0] if good else rng.choice(wrong)
        elif q["kind"] == "msq":
            answers[q["id"]] = list(q["answer"]) if good else sorted(q["answer"][:-1] or [0])
        else:
            pair = SAMPLE_TEXT.get((slug, q["id"]), ("", ""))
            answers[q["id"]] = pair[0] if good else pair[1]
            if q["kind"] == "code" and rng.random() < 0.3:
                pastes[q["id"]] = 1
        base = {"mcq": 45, "msq": 70, "short": 150, "code": 300}[q["kind"]]
        times[q["id"]] = int(base * rng.uniform(0.5, 1.6))
    return answers, times, pastes


def submit_fake(attempt, *, skill: float, rng, review: bool, days_ago: int) -> AssignmentAttempt:
    """A finished attempt in the past: answers, signals, automatic marks and (optionally) review marks."""
    answers, times, pastes = fake_answers(attempt, skill, rng)
    day = today_ist(timezone.now()) - timedelta(days=days_ago)
    start = datetime.combine(day, time(11, rng.choice([0, 10, 25, 40])), tzinfo=IST)
    taken = min(sum(times.values()) + rng.randint(60, 240), attempt.duration_minutes * 60)
    attempt.window_start = datetime.combine(day, time(10, 0), tzinfo=IST)
    attempt.window_end = datetime.combine(day, time(18, 0), tzinfo=IST)
    attempt.token_used_at = attempt.started_at = start
    attempt.deadline_at = start + timedelta(minutes=attempt.duration_minutes)
    attempt.status = AttemptStatus.IN_PROGRESS
    attempt.answers = json.dumps(answers)
    attempt.time_spent = times
    attempt.pastes_by_question = pastes
    attempt.paste_events = sum(pastes.values())
    attempt.tab_switches = rng.choice([0, 0, 0, 1, 1, 2, 4])
    attempt.save()
    timed_out = taken >= attempt.duration_minutes * 60
    assessments.finalize(attempt, now=start + timedelta(seconds=taken), auto=timed_out)
    attempt.refresh_from_db()
    if review:
        marks = {}
        for qid in assessments.pending_review(attempt):
            q = next(x for x in attempt.questions if x["id"] == qid)
            auto = Decimal(attempt.auto_marks.get(qid, "0"))
            marks[qid] = str(min(Decimal(str(q["marks"])), auto + Decimal("0.5") * rng.choice([0, 1, 2])))
        if marks:
            assessments.review(attempt, attempt.application.job.created_by, marks)
    return attempt


def seed_assignments() -> dict:
    """Give every attempt the seed created a realistic state (idempotent: only untouched attempts)."""
    counts = {"scheduled": 0, "needs_review": 0, "reviewed": 0, "missed": 0, "open_for_demo": 0}
    now = timezone.now()
    attempts = list(
        AssignmentAttempt.objects.filter(status=AttemptStatus.SCHEDULED, started_at__isnull=True)
        .select_related("application", "application__job", "application__candidate", "template")
        .order_by("created_at", "id")
    )
    for k, attempt in enumerate(attempts):
        application = attempt.application
        rng = random.Random(f"attempt-{application.id}")
        if application.status != S.ASSIGNMENT:
            # Passed through: a good, reviewed submission (they moved on to the technical interview).
            submit_fake(
                attempt, skill=rng.uniform(0.7, 0.95), rng=rng, review=True, days_ago=rng.randint(6, 12)
            )
            counts["reviewed"] += 1
            continue
        if application.candidate.email == f"candidate@{D.DEMO_DOMAIN}":
            # The walkthrough: the demo candidate's window is open now, today.
            attempt.window_start, attempt.window_end = now - timedelta(hours=1), now + timedelta(hours=8)
            attempt.save(update_fields=["window_start", "window_end"])
            counts["open_for_demo"] += 1
            continue
        scenario = k % 4
        if scenario == 0:
            day = today_ist(now) + timedelta(days=1)
            attempt.window_start = datetime.combine(day, time(10, 0), tzinfo=IST)
            attempt.window_end = datetime.combine(day, time(18, 0), tzinfo=IST)
            attempt.save(update_fields=["window_start", "window_end"])
            counts["scheduled"] += 1
        elif scenario == 1:
            submit_fake(attempt, skill=rng.uniform(0.45, 0.9), rng=rng, review=False, days_ago=1)
            counts["needs_review"] += 1
        elif scenario == 2:
            submit_fake(attempt, skill=rng.uniform(0.3, 0.95), rng=rng, review=True, days_ago=2)
            counts["reviewed"] += 1
        else:
            assessments.catch_up(attempt, now)  # the window closed without an attempt
            counts["missed"] += 1
    for attempt in AssignmentAttempt.objects.filter(status=AttemptStatus.SCHEDULED):
        activity.log(
            HiraAction.ASSIGNMENT_SENT, application=attempt.application, reason_code=attempt.template.slug
        )
    return counts


# --------------------------------------------------------------- HR rounds
def _book_first(interview):
    from seeding.hiring import _book_first as book

    return book(interview)


def past_hr_round(application, *, days_ago: int = 1, outcome: str | None = "passed") -> None:
    """A finished HR round (with HR's scorecard) and, optionally, the outcome HR recorded."""
    from seeding.hiring import past_round

    for interview in application.interviews.filter(
        status__in=[InterviewStatus.PENDING, InterviewStatus.SCHEDULED], round__stage=RoundStage.HR
    ):
        coordinator.cancel(interview, reason="seed_history")
    plan = coordinator.get_plan(application.job)
    round_ = plan.rounds.filter(stage=RoundStage.HR).first()
    if (
        round_ is None
        or application.interviews.filter(round=round_, status=InterviewStatus.COMPLETED).exists()
    ):
        return
    hr = _hr_user()
    past_round(application, round_, days_ago=days_ago, hour=16, people=[hr] if hr else None)
    if outcome:
        application.hr_outcome, application.hr_outcome_by = outcome, hr
        application.hr_outcome_at = timezone.now() - timedelta(hours=20)
        application.hr_outcome_note = "Clear communication; comfortable with the joining timeline."
        application.save(update_fields=["hr_outcome", "hr_outcome_by", "hr_outcome_at", "hr_outcome_note"])


def seed_hr_side() -> dict:
    """Selected (waiting in Sent to HR) and HR round candidates in every situation."""
    from seeding.hiring import pass_all_rounds

    counts = {"selected": 0, "hr_pending": 0, "hr_booked": 0, "hr_awaiting_outcome": 0, "hr_passed": 0}
    apps = list(
        Application.objects.filter(status__in=[S.SELECTED, S.HR_ROUND], candidate__email__endswith=".example")
        .select_related("job", "candidate")
        .order_by("created_at", "id")
    )
    for k, application in enumerate(apps):
        if not coordinator.stage_passed(application, RoundStage.TECHNICAL):
            pass_all_rounds(application, start_days_ago=10)
        if application.status == S.SELECTED:
            counts["selected"] += 1
            continue
        if application.hr_outcome:
            continue
        scenario = k % 4
        pending = application.interviews.filter(
            status=InterviewStatus.PENDING, round__stage=RoundStage.HR
        ).first()
        if scenario == 0 and pending:
            counts["hr_pending"] += 1
        elif scenario == 1 and pending and _book_first(pending):
            counts["hr_booked"] += 1
        elif scenario == 2:
            past_hr_round(application, outcome=None)
            counts["hr_awaiting_outcome"] += 1
        else:
            past_hr_round(application, outcome="passed")
            counts["hr_passed"] += 1
    return counts


# --------------------------------------------------------------- joining documents
DOC_PLAN = [  # (status, reason) cycled over the documents of candidates still collecting
    (DocStatus.SUBMITTED, ""),
    (DocStatus.APPROVED, ""),
    (DocStatus.PENDING, ""),
    (DocStatus.REUPLOAD, "The scan is cut off at the bottom; please upload the full page."),
    (DocStatus.APPROVED, ""),
    (DocStatus.SUBMITTED, ""),
]
EXCUSE = "Still serving notice; the relieving letter is issued on the last working day."
DEGREE_LATER = "The university issues the degree certificate next month; the provisional one is on file."


def _file_for(kind: str, name: str) -> tuple[str, str, bytes]:
    if kind == DocKind.PASSPORT_PHOTO:
        return f"{kind}.png", "image/png", make_png()
    lines = [
        DocKind(kind).label,
        f"Synthetic document for {name}",
        "TalentPath demo data. Not a real record.",
    ]
    return f"{kind}.pdf", "application/pdf", make_pdf(lines)


def _fill(doc, candidate, status: str, *, reason: str = "", rng: random.Random, reviewer=None) -> None:
    if status != DocStatus.PENDING:
        if doc.kind == DocKind.BANK_DETAILS:
            doc.form_data = json.dumps(
                {
                    "holder": candidate.full_name,
                    "bank": "Demo Bank of India (fictional)",
                    "ifsc": "DEMO0" + "".join(rng.choice("0123456789") for _ in range(6)),
                    "account": "".join(rng.choice("0123456789") for _ in range(12)),
                }
            )
        else:
            name, content_type, raw = _file_for(doc.kind, candidate.full_name)
            doc.file = save_file(owner=candidate, original_name=name, content_type=content_type, raw=raw)
            doc.filename = name
            if doc.kind == DocKind.PHOTO_ID:
                doc.id_type, doc.id_number = "aadhaar", "".join(rng.choice("0123456789") for _ in range(12))
            elif doc.kind == DocKind.PAN:
                letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5))
                doc.id_type, doc.id_number = (
                    "pan",
                    f"{letters}{rng.randint(1000, 9999)}{rng.choice('ABCDEFGH')}",
                )
        doc.uploads = 2 if status == DocStatus.REUPLOAD else 1
        doc.uploaded_at = timezone.now() - timedelta(days=rng.randint(1, 3))
    doc.status, doc.reason = status, reason
    if status in (DocStatus.APPROVED, DocStatus.REUPLOAD, DocStatus.EXCUSED):
        doc.reviewed_by, doc.reviewed_at = reviewer, timezone.now() - timedelta(hours=rng.randint(2, 30))
    if status == DocStatus.EXCUSED:
        doc.due_on = today_ist(timezone.now()) + timedelta(days=30)
    doc.save()


def seed_documents() -> dict:
    """Joining documents in every review state; the walkthrough joiner is ready to complete."""
    counts = {s: 0 for s in DocStatus.values}
    reviewer = _hr_user()
    joiner = f"joiner@{D.DEMO_DOMAIN}"
    apps = Application.objects.filter(
        status=S.ONBOARDING, candidate__email__endswith=".example"
    ).select_related("candidate", "job")
    for k, application in enumerate(apps.order_by("created_at", "id")):
        documents.start_onboarding(application, silent=True)
        rng = random.Random(f"docs-{application.id}")
        docs = list(application.documents.filter(uploads=0, status=DocStatus.PENDING).order_by("created_at"))
        ready = application.candidate.email == joiner or k % 3 == 1
        kinds = {d.kind for d in docs}
        later = DocKind.RELIEVING_LETTER if DocKind.RELIEVING_LETTER in kinds else DocKind.DEGREE
        for n, doc in enumerate(docs):
            if ready and doc.kind == later:
                status = DocStatus.EXCUSED
                reason = EXCUSE if later == DocKind.RELIEVING_LETTER else DEGREE_LATER
            elif ready:
                status, reason = DocStatus.APPROVED, ""
            else:
                status, reason = DOC_PLAN[(n + k) % len(DOC_PLAN)]
            _fill(doc, application.candidate, status, reason=reason, rng=rng, reviewer=reviewer)
            counts[status] += 1
            if status == DocStatus.SUBMITTED:
                activity.log(HiraAction.DOCUMENT_SUBMITTED, application=application, reason_code=doc.kind)
    return counts


def seed_prompt2() -> dict:
    out = {"assignments": seed_assignments(), "hr_side": seed_hr_side(), "documents": seed_documents()}
    # Every open demo job has an assignment template chosen.
    from jobs.models import Job, JobStatus

    for job in Job.objects.filter(status=JobStatus.OPEN, created_by__email__endswith=D.DEMO_DOMAIN):
        ensure_config(job)
    out["configured_jobs"] = JobAssignment.objects.count()
    return out
