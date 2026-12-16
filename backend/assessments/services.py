"""Assignment round services (Prompt 2, D-89 to D-91).

Send → the candidate opens a signed, single-use link inside the window → Start (the browser gets a
key; the link cannot start a second attempt) → answers autosave → Submit, or automatic submission
at the deadline (the timer runs on the server too, and the tick and every read catch up) → automatic
scoring → the recruiter reviews short and code answers and may override their marks.

Scoring is deterministic. Multiple choice and multiple select: full marks for exactly the right
choices, otherwise 0. Short and code answers: marks in proportion to the expected keywords found
(rounded down to half marks), always flagged for the recruiter's review.
"""

import hashlib
import json
import secrets
import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from applications.blind import is_blind, redacted_text
from applications.models import ApplicationStatus as S
from core.audit import audit
from interviews.timeutil import IST, fmt, parse_hhmm
from notifications.services import notify

from .models import FINISHED_ATTEMPT, AssignmentAttempt, AssignmentTemplate, AttemptStatus, JobAssignment

SALT = "talentpath.assessments.attempt-link"
GRACE = timedelta(seconds=15)  # answers saved this soon after the deadline still count (network delay)
MAX_TEXT = 4000
MAX_WINDOW_DAYS = 7
SEND_AHEAD_DAYS = 30
SIGNALS_NOTE = (
    "Signals, not proof: the page counts tab switches and paste events and times each question. "
    "People switch tabs for many innocent reasons; use these only as a prompt for a conversation."
)
CHOICE_KINDS = ("mcq", "msq")
TEXT_KINDS = ("short", "code")


class InvalidLink(APIException):
    status_code = 400
    default_detail = "This assignment link is not valid."
    default_code = "invalid_link"


class LinkUsed(APIException):
    status_code = 409
    default_detail = "This assignment was already started from another browser. One attempt only."
    default_code = "link_used"


# ------------------------------------------------------------------ helpers
def half(value: Decimal) -> Decimal:
    """Round down to half marks."""
    return (Decimal(value) * 2).to_integral_value(rounding="ROUND_FLOOR") / 2


def one_decimal(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def public_question(q: dict) -> dict:
    """What the candidate sees: never the answer or the keywords."""
    row = {k: q[k] for k in ("id", "kind", "section", "prompt", "marks") if k in q}
    if q["kind"] in CHOICE_KINDS:
        row["options"] = q["options"]
    if q.get("language"):
        row["language"] = q["language"]
    return row


def template_dict(t: AssignmentTemplate, *, with_answers: bool = True) -> dict:
    questions = t.questions if with_answers else [public_question(q) for q in t.questions]
    return {
        "id": str(t.id),
        "slug": t.slug,
        "name": t.name,
        "kind": t.kind,
        "kind_label": t.get_kind_display(),
        "description": t.description,
        "instructions": t.instructions,
        "duration_minutes": t.duration_minutes,
        "question_count": len(t.questions),
        "total_marks": sum(q["marks"] for q in t.questions),
        "sections": sorted({q["section"] for q in t.questions}),
        "questions": questions,
    }


def config_dict(config: JobAssignment | None) -> dict | None:
    if config is None:
        return None
    return {
        "template": template_dict(config.template),
        "duration_minutes": config.duration_minutes,
        "pass_percent": config.pass_percent,
        "updated_at": config.updated_at.isoformat(),
    }


def save_config(job, actor, payload: dict, request=None) -> JobAssignment:
    errors = {}
    template = (
        AssignmentTemplate.objects.filter(pk=payload.get("template_id") or None, active=True).first()
        or AssignmentTemplate.objects.filter(slug=payload.get("template") or "", active=True).first()
    )
    if template is None:
        errors["template_id"] = "Choose one of the assignment templates."
    try:
        pass_percent = int(payload.get("pass_percent", 60))
    except (TypeError, ValueError):
        pass_percent = -1
    if not 1 <= pass_percent <= 100:
        errors["pass_percent"] = "Use a pass mark from 1 to 100 per cent."
    try:
        minutes = int(payload.get("duration_minutes") or (template.duration_minutes if template else 30))
    except (TypeError, ValueError):
        minutes = 0
    if not 10 <= minutes <= 120:
        errors["duration_minutes"] = "Use 10 to 120 minutes."
    if errors:
        raise ValidationError(errors)
    config, _ = JobAssignment.objects.update_or_create(
        job=job,
        defaults={
            "template": template,
            "pass_percent": pass_percent,
            "duration_minutes": minutes,
            "updated_by": actor,
        },
    )
    audit(
        request,
        "assignments.configured",
        actor=actor,
        target=job,
        template=template.slug,
        pass_percent=pass_percent,
    )
    return config


# ------------------------------------------------------------------ links
def issue_link(attempt: AssignmentAttempt) -> str:
    """The signed value names the attempt; single use is enforced on the row (token_used_at)."""
    return signing.dumps(str(attempt.id), salt=SALT)


def link_url(attempt: AssignmentAttempt) -> str:
    return f"{settings.SITE_URL}/assignment/{issue_link(attempt)}"


def resolve(token: str) -> AssignmentAttempt:
    try:
        attempt_id = signing.loads(token, salt=SALT)
    except signing.BadSignature as exc:
        raise InvalidLink() from exc
    attempt = (
        AssignmentAttempt.objects.select_related(
            "application", "application__job", "application__job__company"
        )
        .filter(pk=attempt_id)
        .first()
    )
    if attempt is None:
        raise InvalidLink()
    return attempt


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def check_key(attempt: AssignmentAttempt, key: str) -> None:
    if not attempt.session_hash or not key or not secrets.compare_digest(attempt.session_hash, _hash(key)):
        raise LinkUsed()


# ------------------------------------------------------------------ send
def _window(payload: dict, now: datetime, minutes: int) -> tuple[datetime, datetime]:
    errors = {}
    try:
        day = date.fromisoformat(str(payload.get("date") or ""))
        start = datetime.combine(day, parse_hhmm(payload.get("start") or ""), tzinfo=IST)
        end = datetime.combine(day, parse_hhmm(payload.get("end") or ""), tzinfo=IST)
    except (TypeError, ValueError):
        raise ValidationError({"date": "Choose the date and the start and end times (IST)."}) from None
    if payload.get("end_date"):
        try:
            end = datetime.combine(
                date.fromisoformat(str(payload["end_date"])), parse_hhmm(payload["end"]), tzinfo=IST
            )
        except (TypeError, ValueError):
            errors["end_date"] = "Choose a valid end date."
    if end <= now:
        errors["end"] = "The window must end in the future."
    if end - start < timedelta(minutes=minutes):
        errors["end"] = f"The window must be at least as long as the assignment ({minutes} minutes)."
    if end - start > timedelta(days=MAX_WINDOW_DAYS):
        errors["end"] = f"Keep the window under {MAX_WINDOW_DAYS} days."
    if start > now + timedelta(days=SEND_AHEAD_DAYS):
        errors["date"] = f"Choose a date within the next {SEND_AHEAD_DAYS} days."
    if errors:
        raise ValidationError(errors)
    return start, end


def _chosen_template(payload: dict, config, job, actor):
    """A template picked in the Send assignment window, when it differs from the job's. Only HR or the job's
    recruiter may change a job's template (the same rule as the job's Assignment page)."""
    raw = payload.get("template_id")
    if not raw:
        return None
    try:
        template_id = uuid.UUID(str(raw))
    except ValueError:
        raise ValidationError({"template_id": "Choose one of the assignment templates."}) from None
    if config is not None and config.template_id == template_id:
        return None
    template = AssignmentTemplate.objects.filter(pk=template_id, active=True).first()
    if template is None:
        raise ValidationError({"template_id": "Choose one of the assignment templates."})
    if actor.role != "hr" and job.created_by_id != actor.id:
        raise ValidationError(
            {"template_id": "Only HR or the job's recruiter can change this job's assignment template."}
        )
    return template


def send(application, actor, payload: dict, *, request=None, now=None, silent=False) -> AssignmentAttempt:
    """One button: Shortlisted → Assignment, and the email with the window and the link."""
    from applications.services import move_application
    from hira import activity
    from hira.models import HiraAction

    now = now or timezone.now()
    if application.status != S.SHORTLISTED:
        raise ValidationError({"status": "Send the assignment to a shortlisted candidate."})
    config = JobAssignment.objects.select_related("template").filter(job=application.job).first()
    chosen = _chosen_template(payload, config, application.job, actor)
    if config is None and chosen is None:
        raise ValidationError({"template_id": "Choose an assignment template for this job first."})
    if AssignmentAttempt.objects.filter(application=application).exists():
        raise ValidationError({"assignment": "This candidate already has an assignment. One attempt only."})
    minutes = chosen.duration_minutes if chosen is not None else config.duration_minutes
    start, end = _window(payload, now, minutes)
    with transaction.atomic():
        if chosen is not None:
            # Picked in the Send assignment window: it becomes the job's template (audited), pass mark kept.
            config = save_config(
                application.job,
                actor,
                {"template_id": str(chosen.id), "pass_percent": config.pass_percent if config else 60},
                request=request,
            )
        attempt = AssignmentAttempt.objects.create(
            application=application,
            template=config.template,
            template_name=config.template.name,
            questions=config.template.questions,
            duration_minutes=config.duration_minutes,
            pass_percent=config.pass_percent,
            window_start=start,
            window_end=end,
            max_score=sum(Decimal(str(q["marks"])) for q in config.template.questions),
            sent_by=actor,
        )
        move_application(application, S.ASSIGNMENT, actor, silent=True, request=request)
    audit(request, "assignments.sent", actor=actor, target=application, window_start=start.isoformat())
    activity.log(
        HiraAction.ASSIGNMENT_SENT,
        application=application,
        reason_code=config.template.slug,
        after={"window_start": start.isoformat(), "window_end": end.isoformat()},
    )
    if not silent:
        from notifications import candidate_emails

        local_start, local_end = start.astimezone(IST), end.astimezone(IST)
        token_link = f"/assignment/{issue_link(attempt)}"
        notify(
            application.candidate,
            kind="assignment_link",
            title=f"Your assignment for {application.job.title}",
            body=(
                f"Your assignment will be available on {local_start:%a %d %b %Y} from {local_start:%H:%M} to "
                f"{local_end:%H:%M} IST. It takes {config.duration_minutes} minutes once you start, saves as "
                "you "
                "go and is submitted automatically when the time is up. One attempt only. Link:"
            ),
            link="/candidate",
            email_link=token_link,
            # D-172: the official "you are shortlisted" layout with the window and the deadline.
            email_content=candidate_emails.assignment_invitation(
                application,
                opens=start,
                closes=end,
                minutes=config.duration_minutes,
                link=candidate_emails.site_link(token_link),
            ),
        )
    return attempt


# ------------------------------------------------------------------ taking the assignment
def state(attempt: AssignmentAttempt, now=None) -> str:
    now = now or timezone.now()
    if attempt.status in FINISHED_ATTEMPT:
        return attempt.status
    if attempt.status == AttemptStatus.IN_PROGRESS:
        return "in_progress"
    if now < attempt.window_start:
        return "before"
    if now >= attempt.window_end:
        return "missed"
    return "open"


def catch_up(attempt: AssignmentAttempt, now=None) -> AssignmentAttempt:
    """The deadline is enforced on the server: late reads finish the attempt (D-73 style)."""
    now = now or timezone.now()
    if attempt.status == AttemptStatus.IN_PROGRESS and now > attempt.deadline_at + GRACE:
        finalize(attempt, now=now, auto=True)
    elif attempt.status == AttemptStatus.SCHEDULED and now >= attempt.window_end:
        updated = AssignmentAttempt.objects.filter(pk=attempt.pk, status=AttemptStatus.SCHEDULED).update(
            status=AttemptStatus.MISSED, updated_at=now
        )
        if updated:
            attempt.status = AttemptStatus.MISSED
            _tell_recruiter_missed(attempt)
    return attempt


def _tell_recruiter_missed(attempt) -> None:
    application = attempt.application
    who = application.candidate_code if is_blind(application) else application.candidate.full_name
    notify(
        application.job.created_by,
        kind="assignment_submitted",
        title=f"Assignment not taken: {who} for {application.job.title}",
        body="The window closed without an attempt. Reject, or talk to the candidate before moving on.",
        link=f"/recruiter/applications/{application.id}/assignment",
    )


def _guard_open(attempt: AssignmentAttempt) -> None:
    if attempt.application.status != S.ASSIGNMENT:
        raise ValidationError({"status": "This assignment is closed."})


def start(attempt: AssignmentAttempt, *, now=None, request=None) -> str:
    """Start the one attempt; returns the key the browser keeps. A second start is refused."""
    now = now or timezone.now()
    catch_up(attempt, now)
    _guard_open(attempt)
    current = state(attempt, now)
    if current == "before":
        raise ValidationError({"status": f"The assignment opens at {fmt(attempt.window_start)}."})
    if current != "open":
        raise LinkUsed() if attempt.token_used_at else ValidationError({"status": "The window has closed."})
    key = secrets.token_urlsafe(24)
    deadline = min(now + timedelta(minutes=attempt.duration_minutes), attempt.window_end)
    updated = AssignmentAttempt.objects.filter(pk=attempt.pk, token_used_at__isnull=True).update(
        token_used_at=now,
        session_hash=_hash(key),
        started_at=now,
        deadline_at=deadline,
        status=AttemptStatus.IN_PROGRESS,
        updated_at=now,
    )
    if not updated:
        raise LinkUsed()
    attempt.refresh_from_db()
    audit(request, "assignments.started", target=attempt.application)
    return key


def load_answers(attempt) -> dict:
    try:
        return json.loads(attempt.answers or "{}")
    except ValueError:
        return {}


def _clean_answer(q: dict, value):
    if value is None:
        return None
    if q["kind"] == "mcq":
        try:
            index = int(value)
        except (TypeError, ValueError):
            raise ValidationError({q["id"]: "Choose one option."}) from None
        if not 0 <= index < len(q["options"]):
            raise ValidationError({q["id"]: "Choose one option."})
        return index
    if q["kind"] == "msq":
        if not isinstance(value, list):
            raise ValidationError({q["id"]: "Choose the options that apply."})
        picks = sorted({int(v) for v in value if str(v).lstrip("-").isdigit()})
        if any(not 0 <= v < len(q["options"]) for v in picks):
            raise ValidationError({q["id"]: "Choose the options that apply."})
        return picks
    return str(value)[:MAX_TEXT]


def save_answers(attempt: AssignmentAttempt, key: str, payload: dict, *, now=None) -> AssignmentAttempt:
    """Autosave. After the deadline (plus a short grace) the attempt is submitted as it stands."""
    now = now or timezone.now()
    check_key(attempt, key)
    catch_up(attempt, now)
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return attempt
    if now > attempt.deadline_at + GRACE:
        return finalize(attempt, now=now, auto=True)
    questions = {q["id"]: q for q in attempt.questions}
    answers = load_answers(attempt)
    for qid, value in (payload.get("answers") or {}).items():
        if qid in questions:
            answers[qid] = _clean_answer(questions[qid], value)
    elapsed = int((min(now, attempt.deadline_at) - attempt.started_at).total_seconds())
    times = dict(attempt.time_spent)
    for qid, seconds in (payload.get("time_spent") or {}).items():
        if qid in questions:
            try:
                value = max(0, min(int(seconds), elapsed))
            except (TypeError, ValueError):
                continue
            times[qid] = max(int(times.get(qid, 0)), value)
    pastes = dict(attempt.pastes_by_question)
    for qid, count in (payload.get("pastes") or {}).items():
        if qid in questions and str(count).isdigit():
            pastes[qid] = max(int(pastes.get(qid, 0)), min(int(count), 1000))
    attempt.answers = json.dumps(answers)
    attempt.time_spent = times
    attempt.pastes_by_question = pastes
    attempt.paste_events = max(attempt.paste_events, sum(pastes.values()))
    try:
        attempt.tab_switches = max(attempt.tab_switches, min(int(payload.get("tab_switches") or 0), 10000))
    except (TypeError, ValueError):
        pass
    attempt.save(
        update_fields=[
            "answers",
            "time_spent",
            "pastes_by_question",
            "paste_events",
            "tab_switches",
            "updated_at",
        ]
    )
    return attempt


def submit(
    attempt: AssignmentAttempt, key: str, payload: dict | None = None, *, now=None
) -> AssignmentAttempt:
    now = now or timezone.now()
    if payload:
        save_answers(attempt, key, payload, now=now)
        attempt.refresh_from_db()
    else:
        check_key(attempt, key)
    if attempt.status != AttemptStatus.IN_PROGRESS:
        return attempt
    return finalize(attempt, now=now, auto=now > attempt.deadline_at)


# ------------------------------------------------------------------ scoring
def _normal(text: str, code: bool) -> str:
    text = (text or "").lower()
    return "".join(text.split()) if code else " ".join(text.split())


def score_question(q: dict, answer) -> tuple[Decimal, list[str]]:
    """(marks, keywords found). Deterministic."""
    marks = Decimal(str(q["marks"]))
    if q["kind"] == "mcq":
        return (marks if answer is not None and [answer] == q["answer"] else Decimal(0)), []
    if q["kind"] == "msq":
        return (
            marks if isinstance(answer, list) and sorted(answer) == sorted(q["answer"]) else Decimal(0)
        ), []
    keywords = q.get("keywords") or []
    code = q["kind"] == "code"
    text = _normal(answer or "", code)
    found = [k for k in keywords if text and _normal(k, code) in text]
    if not keywords:
        return Decimal(0), []
    return half(marks * len(found) / len(keywords)), found


def final_marks(attempt: AssignmentAttempt) -> dict:
    out = {}
    for q in attempt.questions:
        qid = q["id"]
        if qid in attempt.review_marks:
            out[qid] = Decimal(str(attempt.review_marks[qid]["marks"]))
        else:
            out[qid] = Decimal(str(attempt.auto_marks.get(qid, 0)))
    return out


def pending_review(attempt: AssignmentAttempt) -> list[str]:
    """Short and code answers (not left empty) the recruiter has not reviewed yet."""
    if attempt.status != AttemptStatus.SUBMITTED:
        return []
    answers = load_answers(attempt)
    return [
        q["id"]
        for q in attempt.questions
        if q["kind"] in TEXT_KINDS
        and (answers.get(q["id"]) or "").strip()
        and q["id"] not in attempt.review_marks
    ]


def _totals(attempt: AssignmentAttempt) -> None:
    score = sum(final_marks(attempt).values(), Decimal(0))
    attempt.score = one_decimal(score)
    attempt.percent = one_decimal(score * 100 / attempt.max_score) if attempt.max_score else Decimal(0)


def finalize(attempt: AssignmentAttempt, *, now=None, auto: bool) -> AssignmentAttempt:
    """Submit (once), score the automatic parts and tell the recruiter."""
    from hira import activity
    from hira.models import HiraAction

    now = now or timezone.now()
    with transaction.atomic():
        locked = AssignmentAttempt.objects.select_for_update().get(pk=attempt.pk)
        if locked.status != AttemptStatus.IN_PROGRESS:
            attempt.refresh_from_db()
            return attempt
        answers = load_answers(locked)
        locked.auto_marks = {
            q["id"]: str(score_question(q, answers.get(q["id"]))[0]) for q in locked.questions
        }
        _totals(locked)
        locked.status = AttemptStatus.SUBMITTED
        locked.auto_submitted = auto
        locked.submitted_at = min(now, locked.deadline_at) if auto else now
        locked.save()
    attempt.refresh_from_db()
    application = attempt.application
    activity.log(
        HiraAction.ASSIGNMENT_SUBMITTED, application=application, reason_code="auto" if auto else "candidate"
    )
    activity.log(
        HiraAction.ASSIGNMENT_AUTO_SCORED,
        application=application,
        after={"percent": str(attempt.percent), "pending_review": len(pending_review(attempt))},
    )
    if pending_review(attempt):
        activity.log(HiraAction.ASSIGNMENT_REVIEW, application=application, reason_code="short_answers")
    audit(None, "assignments.submitted", target=application, auto=auto, percent=str(attempt.percent))
    who = application.candidate_code if is_blind(application) else application.candidate.full_name
    waiting = len(pending_review(attempt))
    notify(
        application.job.created_by,
        kind="assignment_submitted",
        title=f"Assignment submitted: {who} for {application.job.title}",
        body=f"Automatic score so far: {attempt.percent}%."
        + (f" {waiting} short answer{'s' if waiting != 1 else ''} need your review." if waiting else ""),
        link=f"/recruiter/applications/{application.id}/assignment",
    )
    notify(
        application.candidate,
        kind="assignment_received",
        title=f"We received your assignment for {application.job.title}",
        body="Thank you. The recruiter reviews it next and we will update you here.",
        link="/candidate",
    )
    return attempt


def review(attempt: AssignmentAttempt, actor, marks: dict, *, request=None) -> AssignmentAttempt:
    """The recruiter's marks for short and code answers (an override of the keyword marks)."""
    if attempt.status != AttemptStatus.SUBMITTED:
        raise ValidationError({"marks": "Review marks after the assignment is submitted."})
    if not isinstance(marks, dict) or not marks:
        raise ValidationError({"marks": "Give a mark for at least one answer."})
    questions = {q["id"]: q for q in attempt.questions}
    updated = dict(attempt.review_marks)
    for qid, value in marks.items():
        q = questions.get(qid)
        if q is None or q["kind"] not in TEXT_KINDS:
            raise ValidationError({"marks": f"{qid} is not a short or code answer."})
        try:
            mark = Decimal(str(value))
        except Exception:  # noqa: BLE001
            raise ValidationError({qid: "Use a number."}) from None
        if mark < 0 or mark > Decimal(str(q["marks"])) or mark * 2 != int(mark * 2):
            raise ValidationError({qid: f"Use 0 to {q['marks']} in steps of 0.5."})
        updated[qid] = {"marks": str(mark), "by": str(actor.id), "at": timezone.now().isoformat()}
    attempt.review_marks = updated
    attempt.reviewed_by, attempt.reviewed_at = actor, timezone.now()
    _totals(attempt)
    attempt.save(
        update_fields=["review_marks", "reviewed_by", "reviewed_at", "score", "percent", "updated_at"]
    )
    audit(request, "assignments.reviewed", actor=actor, target=attempt.application, questions=sorted(marks))
    return attempt


# ------------------------------------------------------------------ reading
def attempt_finished(application) -> bool:
    attempt = AssignmentAttempt.objects.filter(application=application).first()
    if attempt is None:
        return False
    catch_up(attempt)
    return attempt.status in FINISHED_ATTEMPT


def passed(attempt) -> bool:
    return attempt.percent is not None and attempt.percent >= attempt.pass_percent


def candidate_block(application) -> dict | None:
    """What the candidate sees: the window and the link, never a score."""
    attempt = AssignmentAttempt.objects.filter(application=application).first()
    if attempt is None:
        return None
    catch_up(attempt)
    current = state(attempt)
    return {
        "state": current,
        "window_start": attempt.window_start.isoformat(),
        "window_end": attempt.window_end.isoformat(),
        "window_label": f"{fmt(attempt.window_start)} to {fmt(attempt.window_end)}",
        "duration_minutes": attempt.duration_minutes,
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "link": f"/assignment/{issue_link(attempt)}"
        if current in ("before", "open", "in_progress") and application.status == S.ASSIGNMENT
        else None,
    }


def take_payload(attempt: AssignmentAttempt, key: str = "", now=None) -> dict:
    """The candidate page. Questions only to the browser holding the key, while in progress."""
    now = now or timezone.now()
    catch_up(attempt, now)
    job = attempt.application.job
    current = state(attempt, now)
    if attempt.application.status not in (S.ASSIGNMENT, S.TECHNICAL) and current not in (
        "submitted",
        "missed",
    ):
        current = "closed"
    data = {
        "state": current,
        "job": {"title": job.title, "company": job.company.name if job.company_id else ""},
        "template_name": attempt.template_name,
        "instructions": attempt.template.instructions,
        "window_start": attempt.window_start.isoformat(),
        "window_end": attempt.window_end.isoformat(),
        "window_label": f"{fmt(attempt.window_start)} to {fmt(attempt.window_end)}",
        "duration_minutes": attempt.duration_minutes,
        "question_count": len(attempt.questions),
        "total_marks": float(attempt.max_score),
        "server_now": now.isoformat(),
        "started_elsewhere": bool(attempt.token_used_at) and current == "in_progress",
    }
    if current == "in_progress" and key:
        check_key(attempt, key)
        data["started_elsewhere"] = False
        data["deadline_at"] = attempt.deadline_at.isoformat()
        data["questions"] = [public_question(q) for q in attempt.questions]
        data["answers"] = load_answers(attempt)
        data["time_spent"] = attempt.time_spent
    if current == "submitted":
        data["submitted_at"] = attempt.submitted_at.isoformat()
        data["auto_submitted"] = attempt.auto_submitted
    return data


def _comparison(attempt: AssignmentAttempt) -> dict:
    peers = list(
        AssignmentAttempt.objects.filter(
            application__job_id=attempt.application.job_id, status=AttemptStatus.SUBMITTED
        ).values_list("percent", flat=True)
    )
    n = len(peers)
    mine = attempt.percent
    if mine is None or n == 0:
        return {"submitted": n, "rank": None, "percentile": None}
    higher = sum(1 for p in peers if p > mine)
    lower = sum(1 for p in peers if p < mine)
    return {
        "submitted": n,
        "rank": higher + 1,
        # Share of the other submissions that scored strictly lower (n/a with nobody to compare).
        "percentile": float(one_decimal(Decimal(lower) * 100 / (n - 1))) if n > 1 else None,
    }


def analysis(application, viewer) -> dict:
    """The recruiter's page for one candidate (blind-aware: text answers are redacted while blind)."""
    from applications.pipeline import controls
    from matching.services import ensure_fresh, fit_dict

    attempt = AssignmentAttempt.objects.filter(application=application).select_related("template").first()
    if attempt is None:
        raise ValidationError({"assignment": "No assignment was sent to this candidate."})
    catch_up(attempt)
    blind = is_blind(application)
    answers = load_answers(attempt)
    finals = final_marks(attempt)
    waiting = set(pending_review(attempt))
    questions, sections = [], {}
    for q in attempt.questions:
        qid = q["id"]
        auto, found = score_question(q, answers.get(qid))
        answer = answers.get(qid)
        if isinstance(answer, str) and blind:
            answer = redacted_text(application, answer)
        row = {
            **q,
            "answer_given": answer,
            "auto_marks": float(Decimal(str(attempt.auto_marks.get(qid, auto)))),
            "final_marks": float(finals[qid]),
            "reviewed": qid in attempt.review_marks,
            "needs_review": qid in waiting,
            "keywords_found": found,
            "keywords_missing": [k for k in q.get("keywords") or [] if k not in found],
            "seconds": int(attempt.time_spent.get(qid, 0)),
            "pastes": int(attempt.pastes_by_question.get(qid, 0)),
        }
        questions.append(row)
        sec = sections.setdefault(
            q["section"], {"section": q["section"], "score": Decimal(0), "max": Decimal(0)}
        )
        sec["score"] += finals[qid]
        sec["max"] += Decimal(str(q["marks"]))
    section_rows = [
        {
            "section": s["section"],
            "score": float(s["score"]),
            "max": float(s["max"]),
            "percent": float(one_decimal(s["score"] * 100 / s["max"])) if s["max"] else 0.0,
        }
        for s in sections.values()
    ]
    taken = (
        int((attempt.submitted_at - attempt.started_at).total_seconds())
        if attempt.submitted_at and attempt.started_at
        else None
    )
    ensure_fresh([application])
    return {
        "application": str(application.id),
        "job": {"id": str(application.job_id), "title": application.job.title},
        "candidate": application.candidate_code if blind else application.candidate.full_name,
        "blind": blind,
        "status": application.status,
        "attempt": {
            "status": attempt.status,
            "status_label": attempt.get_status_display(),
            "template": attempt.template_name,
            "window_label": f"{fmt(attempt.window_start)} to {fmt(attempt.window_end)}",
            "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
            "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
            "auto_submitted": attempt.auto_submitted,
            "duration_minutes": attempt.duration_minutes,
            "time_taken_seconds": taken,
        },
        "score": float(attempt.score) if attempt.score is not None else None,
        "max_score": float(attempt.max_score),
        "percent": float(attempt.percent) if attempt.percent is not None else None,
        "pass_percent": attempt.pass_percent,
        "passed": passed(attempt),
        "pending_review": len(waiting),
        "sections": section_rows,
        "questions": questions,
        "signals": {
            "tab_switches": attempt.tab_switches,
            "paste_events": attempt.paste_events,
            "time_taken_seconds": taken,
            "note": SIGNALS_NOTE,
        },
        "comparison": _comparison(attempt),
        "fit": fit_dict(application),
        "can_review": controls(viewer, application) and attempt.status == AttemptStatus.SUBMITTED,
        "can_move": controls(viewer, application)
        and application.status == S.ASSIGNMENT
        and attempt.status in FINISHED_ATTEMPT,
    }


def results(job, viewer) -> list[dict]:
    """Every attempt for the job, best first, with who passed the job's pass mark."""
    from applications.pipeline import controls

    rows = []
    for attempt in AssignmentAttempt.objects.filter(application__job=job).select_related(
        "application", "application__job", "application__candidate"
    ):
        catch_up(attempt)
        application = attempt.application
        blind = is_blind(application)
        rows.append(
            {
                "application": str(application.id),
                "candidate": application.candidate_code if blind else application.candidate.full_name,
                "stage": application.status,
                "attempt_status": attempt.status,
                "attempt_status_label": attempt.get_status_display(),
                "percent": float(attempt.percent) if attempt.percent is not None else None,
                "passed": passed(attempt),
                "pending_review": len(pending_review(attempt)),
                "tab_switches": attempt.tab_switches,
                "paste_events": attempt.paste_events,
                "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
                "can_move": controls(viewer, application)
                and application.status == S.ASSIGNMENT
                and attempt.status in FINISHED_ATTEMPT,
            }
        )
    rows.sort(key=lambda r: (r["percent"] is None, -(r["percent"] or 0), r["candidate"]))
    return rows


def tick(now=None) -> int:
    """Cron: submit attempts whose time ran out and close windows nobody used."""
    now = now or timezone.now()
    count = 0
    due = AssignmentAttempt.objects.filter(
        status=AttemptStatus.IN_PROGRESS, deadline_at__lt=now - GRACE
    ) | AssignmentAttempt.objects.filter(status=AttemptStatus.SCHEDULED, window_end__lte=now)
    for attempt in due.select_related("application", "application__job"):
        catch_up(attempt, now)
        count += 1
    return count


def ensure_controls(user, application) -> None:
    from applications.pipeline import NotYourStage, controls

    if not controls(user, application):
        raise NotYourStage("Only the job's recruiter manages its assignment round.")
