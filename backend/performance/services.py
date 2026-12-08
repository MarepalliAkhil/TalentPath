"""Goals, quarterly reviews and calibration (Prompt 11, D-136, D-137).

Who sees what:
- the employee: their goals, their own self-review, and the manager's ratings and comments only after
  HR approved the review (never a draft);
- the direct manager: their reports' goals and reviews, including private notes;
- HR: everything, to calibrate and approve.
HIRA may draft SMART goal suggestions and the manager's comment. It never sets or changes a rating.
"""

from datetime import date, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Role
from core.audit import audit
from hr.models import Employee, EmployeeStatus
from notifications.services import notify

from .models import CycleStatus, Goal, GoalRating, Review, ReviewCycle, ReviewStatus

MIN_COMMENT = 10


class NotYours(PermissionDenied):
    default_code = "not_your_review"
    default_detail = "This is not one of your reviews."


# ---------------------------------------------------------------- who may see whom
def employee_of(user) -> Employee | None:
    return Employee.objects.filter(user=user).select_related("manager__user").first()


def is_hr(user) -> bool:
    return user.role == Role.HR


def manages(user, employee: Employee) -> bool:
    return bool(employee.manager_id) and employee.manager.user_id == user.id


def can_see(user, employee: Employee) -> bool:
    return employee.user_id == user.id or manages(user, employee) or is_hr(user)


def team(user):
    """The person's direct reports (active)."""
    return Employee.objects.filter(manager__user=user, user__is_active=True).select_related("user")


# ---------------------------------------------------------------- cycles
def quarter_of(day: date) -> tuple[date, date]:
    first_month = (day.month - 1) // 3 * 3 + 1
    start = date(day.year, first_month, 1)
    end_month = first_month + 2
    nxt = date(day.year + (end_month == 12), end_month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def current_cycle(today: date) -> ReviewCycle | None:
    return (
        ReviewCycle.objects.filter(starts_on__lte=today, ends_on__gte=today - timedelta(days=45))
        .order_by("-starts_on")
        .first()
    )


def create_cycle(actor, data: dict, request=None) -> ReviewCycle:
    """HR opens a review cycle. Defaults: the quarter of `starts_on`, self-review due 7 days after it
    ends and the manager's review 14 days after."""
    try:
        start = date.fromisoformat(str(data.get("starts_on")))
    except ValueError as exc:
        raise ValidationError({"starts_on": "Give the start date as YYYY-MM-DD."}) from exc
    q_start, q_end = quarter_of(start)

    def day(key, default):
        value = data.get(key)
        if not value:
            return default
        try:
            return date.fromisoformat(str(value))
        except ValueError as exc:
            raise ValidationError({key: "Give the date as YYYY-MM-DD."}) from exc

    end = day("ends_on", q_end)
    self_due = day("self_review_due", end + timedelta(days=7))
    manager_due = day("manager_review_due", end + timedelta(days=14))
    if end <= start:
        raise ValidationError({"ends_on": "The cycle must end after it starts."})
    if not (end <= self_due <= manager_due):
        raise ValidationError(
            {"manager_review_due": "Self-review is due after the cycle ends, the manager's after that."}
        )
    name = (data.get("name") or f"Q{(q_start.month - 1) // 3 + 1} {q_start.year}").strip()[:60]
    if ReviewCycle.objects.filter(starts_on=start, ends_on=end).exists():
        raise ValidationError({"starts_on": "A cycle with these dates already exists."})
    cycle = ReviewCycle.objects.create(
        name=name,
        starts_on=start,
        ends_on=end,
        self_review_due=self_due,
        manager_review_due=manager_due,
        created_by=actor,
    )
    ensure_reviews(cycle)
    audit(request, "performance.cycle_created", actor=actor, target=cycle)
    return cycle


def ensure_reviews(cycle: ReviewCycle) -> int:
    """One review per active employee who reports to someone and joined before the cycle ended."""
    people = Employee.objects.filter(
        user__is_active=True,
        manager__isnull=False,
        joined_on__lte=cycle.ends_on,
        status__in=[EmployeeStatus.ACTIVE, EmployeeStatus.ONBOARDING],
    )
    have = set(Review.objects.filter(cycle=cycle).values_list("employee_id", flat=True))
    new = [Review(cycle=cycle, employee=emp) for emp in people if emp.id not in have]
    Review.objects.bulk_create(new)
    return len(new)


def cycle_dict(c: ReviewCycle) -> dict:
    return {
        "id": str(c.id),
        "name": c.name,
        "starts_on": c.starts_on.isoformat(),
        "ends_on": c.ends_on.isoformat(),
        "self_review_due": c.self_review_due.isoformat(),
        "manager_review_due": c.manager_review_due.isoformat(),
        "status": c.status,
    }


# ---------------------------------------------------------------- goals
def goal_dict(g: Goal) -> dict:
    return {
        "id": str(g.id),
        "employee": str(g.employee_id),
        "cycle": str(g.cycle_id),
        "title": g.title,
        "measure": g.measure,
        "target": g.target,
        "weight": g.weight,
        "due_on": g.due_on.isoformat(),
        "progress": g.progress,
        "progress_note": g.progress_note,
    }


def _clean_goal(data: dict, cycle: ReviewCycle) -> dict:
    errors, out = {}, {}
    for key, size in (("title", 160), ("measure", 300), ("target", 160)):
        value = " ".join(str(data.get(key) or "").split())
        if len(value) < 3:
            errors[key] = "Required (at least 3 characters)."
        out[key] = value[:size]
    try:
        out["weight"] = int(data.get("weight"))
        if not 1 <= out["weight"] <= 100:
            raise ValueError
    except (TypeError, ValueError):
        errors["weight"] = "A weight from 1 to 100."
    try:
        out["due_on"] = date.fromisoformat(str(data.get("due_on") or cycle.ends_on.isoformat()))
    except ValueError:
        errors["due_on"] = "Give the due date as YYYY-MM-DD."
    if errors:
        raise ValidationError(errors)
    return out


def _weights_ok(employee, cycle, weight: int, exclude=None) -> None:
    qs = Goal.objects.filter(employee=employee, cycle=cycle)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    total = sum(qs.values_list("weight", flat=True)) + weight
    if total > 100:
        raise ValidationError(
            {"weight": f"Goal weights for this cycle would add up to {total} %; keep them at 100 % or less."}
        )


def create_goal(actor, employee: Employee, cycle: ReviewCycle, data: dict, request=None) -> Goal:
    if not (manages(actor, employee) or is_hr(actor)):
        raise NotYours("Only the person's manager or HR sets goals.")
    clean = _clean_goal(data, cycle)
    _weights_ok(employee, cycle, clean["weight"])
    goal = Goal.objects.create(employee=employee, cycle=cycle, created_by=actor, **clean)
    audit(request, "performance.goal_created", actor=actor, target=goal)
    return goal


def update_goal(actor, goal: Goal, data: dict, request=None) -> Goal:
    """The manager or HR edits the goal; the employee updates only progress and a progress note."""
    review = Review.objects.filter(cycle=goal.cycle, employee=goal.employee).first()
    if review and review.status in (ReviewStatus.MANAGER_DONE, ReviewStatus.APPROVED):
        raise ValidationError({"detail": "The review is submitted; goals can no longer change."})
    if goal.employee.user_id == actor.id and not manages(actor, goal.employee):
        fields = []
        if "progress" in data:
            try:
                goal.progress = max(0, min(100, int(data["progress"])))
            except (TypeError, ValueError) as exc:
                raise ValidationError({"progress": "A number from 0 to 100."}) from exc
            fields.append("progress")
        if "progress_note" in data:
            goal.progress_note = str(data["progress_note"])[:300]
            fields.append("progress_note")
        goal.save()
        audit(request, "performance.goal_progress", actor=actor, target=goal, fields=fields)
        return goal
    if not (manages(actor, goal.employee) or is_hr(actor)):
        raise NotYours()
    merged = {
        **goal_dict(goal),
        **{k: v for k, v in data.items() if k in ("title", "measure", "target", "weight", "due_on")},
    }
    clean = _clean_goal(merged, goal.cycle)
    _weights_ok(goal.employee, goal.cycle, clean["weight"], exclude=goal)
    for key, value in clean.items():
        setattr(goal, key, value)
    if "progress" in data:
        goal.progress = max(0, min(100, int(data["progress"])))
    goal.save()
    audit(request, "performance.goal_updated", actor=actor, target=goal)
    return goal


def suggest_goals(actor, employee: Employee, focus: str = "") -> dict:
    """SMART goal drafts from the person's role, their next level's missing skills and an optional
    focus. Nothing is saved; the manager edits and saves the ones they want."""
    from ai import drafting

    if not (manages(actor, employee) or is_hr(actor) or employee.user_id == actor.id):
        raise NotYours()
    today = timezone.localdate()
    cycle = current_cycle(today)
    due = cycle.ends_on if cycle else quarter_of(today)[1]
    skills = []
    try:
        from growth.services import next_role

        levels = next_role(employee.user).get("levels") or []
        skills = [m["name"] for m in (levels[0]["missing"] if levels else [])][:2]
    except Exception:  # noqa: BLE001 - growth data is optional for goal drafts
        skills = []
    focus = " ".join((focus or "").split())[:120]
    drafts = [
        {
            "title": f"Deliver {focus}" if focus else f"Deliver the agreed {employee.designation} priorities",
            "measure": "Agreed milestones completed on time and accepted by the manager",
            "target": "All milestones by the due date",
            "weight": 40,
            "due_on": due.isoformat(),
        },
        {
            "title": "Improve quality of delivered work",
            "measure": "Issues found after hand-over (reopened tickets or review findings)",
            "target": "No more than 2 reopened items in the quarter",
            "weight": 30,
            "due_on": due.isoformat(),
        },
    ]
    for skill in skills:
        drafts.append(
            {
                "title": f"Build working skill in {skill}",
                "measure": f"A completed course or a shipped piece of work using {skill}, reviewed by the manager",  # noqa: E501
                "target": "1 reviewed piece of work",
                "weight": 15 if len(skills) == 2 else 30,
                "due_on": due.isoformat(),
            }
        )
    if not skills:
        drafts.append(
            {
                "title": "Share knowledge with the team",
                "measure": "Sessions or written guides shared with the team",
                "target": "2 sessions or guides",
                "weight": 30,
                "due_on": due.isoformat(),
            }
        )
    ai_used = False
    for d in drafts:
        title, used = drafting.polish(
            actor,
            agent="performance",
            purpose="Reword this goal title to be specific and clear. Keep it short; no numbers that are not given.",  # noqa: E501
            draft=d["title"],
            facts={"designation": employee.designation, "focus": focus, "skills": skills},
            check=lambda text: 3 <= len(text) <= 160,
            limit=160,
        )
        d["title"] = title
        ai_used = ai_used or used
    return {
        "employee": str(employee.id),
        "drafts": drafts,
        "ai_generated": ai_used,
        "note": "Drafts only: edit, keep the weights at 100 % in total and save the ones you want.",
    }


# ---------------------------------------------------------------- reviews
def get_review(user, pk) -> Review:
    review = (
        Review.objects.select_related("cycle", "employee__user", "employee__manager__user")
        .filter(pk=pk)
        .first()
    )
    if review is None or not can_see(user, review.employee):
        raise NotYours()
    return review


def review_for(employee: Employee, cycle: ReviewCycle) -> Review:
    review, _ = Review.objects.get_or_create(cycle=cycle, employee=employee)
    return review


def review_dict(review: Review, viewer) -> dict:
    """What `viewer` may see. The employee sees ratings and comments only after HR's approval."""
    emp = review.employee
    own = emp.user_id == viewer.id and not manages(viewer, emp) and not is_hr(viewer)
    final = review.status == ReviewStatus.APPROVED
    goals = list(Goal.objects.filter(employee=emp, cycle=review.cycle))
    ratings = {r.goal_id: r for r in review.ratings.all()}
    out = {
        "id": str(review.id),
        "cycle": cycle_dict(review.cycle),
        "employee": {"id": str(emp.id), "name": emp.name, "code": emp.code, "designation": emp.designation},
        "status": review.status,
        "status_label": review.get_status_display(),
        "self_review": review.self_review,
        "self_submitted_at": review.self_submitted_at.isoformat() if review.self_submitted_at else None,
        "goals": [goal_dict(g) for g in goals],
        "weights_total": sum(g.weight for g in goals),
        "can_self_review": own and review.status in (ReviewStatus.NOT_STARTED, ReviewStatus.SELF_DONE),
        "can_manager_review": manages(viewer, emp)
        and review.status in (ReviewStatus.NOT_STARTED, ReviewStatus.SELF_DONE, ReviewStatus.RETURNED),
        "can_approve": is_hr(viewer)
        and review.status == ReviewStatus.MANAGER_DONE
        and emp.user_id != viewer.id,
    }
    if own and not final:
        out["manager_part"] = None  # drafts are never shown to the employee
        return out
    out["manager_part"] = {
        "ratings": {str(gid): {"rating": r.rating, "comment": r.comment} for gid, r in ratings.items()},
        "overall_rating": review.overall_rating,
        "final_rating": review.final_rating,
        "rating": review.rating,
        "comment": review.manager_comment,
        "comment_ai_drafted": review.comment_ai_drafted,
        "manager": review.manager_by.full_name if review.manager_by_id else None,
        "submitted_at": review.manager_submitted_at.isoformat() if review.manager_submitted_at else None,
        "approved_by": review.approved_by.full_name if review.approved_by_id else None,
        "approved_at": review.approved_at.isoformat() if review.approved_at else None,
    }
    if not own:  # the manager and HR
        out["manager_part"]["notes"] = review.manager_notes
        out["manager_part"]["hr_note"] = review.hr_note
        out["manager_part"]["returned_reason"] = review.returned_reason
    return out


def submit_self_review(user, review: Review, text: str, request=None) -> Review:
    if review.employee.user_id != user.id:
        raise NotYours("Only the employee writes their self-review.")
    if review.status not in (ReviewStatus.NOT_STARTED, ReviewStatus.SELF_DONE):
        raise ValidationError({"detail": "The manager has already reviewed this cycle."})
    text = (text or "").strip()
    if len(text) < 20:
        raise ValidationError({"self_review": "Write at least 20 characters."})
    review.self_review = text[:4000]
    review.self_submitted_at = timezone.now()
    review.status = ReviewStatus.SELF_DONE
    review.save()
    audit(request, "performance.self_review", actor=user, target=review)
    if review.employee.manager_id:
        notify(
            review.employee.manager.user,
            kind="review_self_done",
            title=f"{review.employee.name} finished their self-review",
            body=review.cycle.name,
            link=f"/performance/reviews/{review.id}",
        )
    return review


def save_manager_notes(user, review: Review, notes: str, request=None) -> Review:
    if not manages(user, review.employee):
        raise NotYours()
    review.manager_notes = (notes or "")[:4000]
    review.save(update_fields=["manager_notes", "updated_at"])
    return review


def submit_manager_review(user, review: Review, data: dict, request=None) -> Review:
    """The manager's ratings (each goal and overall, 1 to 5) and comment. Ratings are the manager's
    alone: no HIRA tool can call this."""
    if not manages(user, review.employee):
        raise NotYours("Only the direct manager reviews.")
    if review.status not in (ReviewStatus.NOT_STARTED, ReviewStatus.SELF_DONE, ReviewStatus.RETURNED):
        raise ValidationError({"detail": "This review is already with HR."})
    goals = list(Goal.objects.filter(employee=review.employee, cycle=review.cycle))
    if not goals:
        raise ValidationError({"goals": "Set goals for this cycle first."})
    if sum(g.weight for g in goals) != 100:
        raise ValidationError({"goals": "Goal weights must add up to 100 %."})
    given = data.get("ratings") or {}
    errors = {}

    def rating(value, key):
        try:
            value = int(value)
        except (TypeError, ValueError):
            errors[key] = "A rating from 1 to 5."
            return None
        if not 1 <= value <= 5:
            errors[key] = "A rating from 1 to 5."
            return None
        return value

    rows = []
    for g in goals:
        item = given.get(str(g.id)) or {}
        r = rating(item.get("rating"), f"rating_{g.id}")
        rows.append((g, r, str(item.get("comment") or "")[:1000]))
    overall = rating(data.get("overall_rating"), "overall_rating")
    comment = (data.get("comment") or "").strip()
    if len(comment) < MIN_COMMENT:
        errors["comment"] = f"Write a comment of at least {MIN_COMMENT} characters."
    if errors:
        raise ValidationError(errors)
    with transaction.atomic():
        for g, r, c in rows:
            GoalRating.objects.update_or_create(review=review, goal=g, defaults={"rating": r, "comment": c})
        review.overall_rating = overall
        review.manager_comment = comment[:4000]
        review.comment_ai_drafted = bool(data.get("comment_ai_drafted")) and review.comment_ai_drafted
        review.manager_by, review.manager_submitted_at = user, timezone.now()
        review.status = ReviewStatus.MANAGER_DONE
        review.returned_reason = ""
        review.save()
    audit(request, "performance.manager_review", actor=user, target=review)
    return review


def draft_manager_comment(user, review: Review) -> dict:
    """HIRA drafts the manager's comment from goal progress, the attendance summary and the manager's
    private notes. A draft only: never a rating, never saved here."""
    from ai import drafting
    from hr import worktime

    if not manages(user, review.employee):
        raise NotYours()
    goals = list(Goal.objects.filter(employee=review.employee, cycle=review.cycle))
    today = timezone.localdate()
    end = min(review.cycle.ends_on, today)
    days = (
        worktime.employee_days(review.employee, review.cycle.starts_on, end, today=today)
        if end >= review.cycle.starts_on
        else []
    )
    present = sum(1 for d in days if d.worked)
    leave = float(sum(d.leave for d in days))
    first = review.employee.name.split()[0]
    parts = []
    if goals:
        done = [g for g in goals if g.progress >= 100]
        parts.append(f"{first} worked on {len(goals)} goals this cycle and completed {len(done)} of them.")
        for g in goals:
            parts.append(f"{g.title}: {g.progress} % of the target ({g.target}).")
    parts.append(f"Attendance in the cycle so far: {present} days worked and {leave:g} days of leave.")
    notes = (review.manager_notes or "").strip()
    if notes:
        parts.append(f"From my notes: {notes[:600]}")
    draft = " ".join(parts)
    facts = {
        "goals": [{"title": g.title, "progress": g.progress, "target": g.target} for g in goals],
        "days_worked": present,
        "leave_days": leave,
        "notes": notes[:600],
    }
    text, ai = drafting.polish(
        user,
        agent="performance",
        purpose=(
            "Reword this performance review comment so it reads naturally and kindly. Keep every fact and "
            "number as given. Do not add a rating, a score or a judgement that is not in the notes."
        ),
        draft=draft,
        facts=facts,
        check=lambda t: not _mentions_rating(t),
        limit=2000,
    )
    if ai:
        Review.objects.filter(pk=review.pk).update(comment_ai_drafted=True)
    return {
        "comment": text,
        "ai_generated": ai,
        "note": "A draft for you to edit. HIRA does not rate: the ratings are yours.",
    }


def _mentions_rating(text: str) -> bool:
    import re

    return bool(
        re.search(r"\b(rating|rated|rate[sd]?|score[sd]?|[1-5]\s*(?:/|out of)\s*5|stars?)\b", text, re.I)
    )


def hr_decide(
    user, review: Review, *, approve: bool, final_rating=None, note: str = "", request=None
) -> Review:
    """HR calibrates (an optional different final rating, with a note) and approves, or returns the
    review to the manager with a reason."""
    if not is_hr(user):
        raise NotYours("Only HR approves reviews.")
    if review.employee.user_id == user.id:
        raise ValidationError({"detail": "Another HR person approves your own review."})
    if review.status != ReviewStatus.MANAGER_DONE:
        raise ValidationError({"detail": "The manager has not submitted this review."})
    note = (note or "").strip()
    if not approve:
        if len(note) < MIN_COMMENT:
            raise ValidationError(
                {"note": f"Give the manager a reason of at least {MIN_COMMENT} characters."}
            )
        review.status, review.returned_reason = ReviewStatus.RETURNED, note[:1000]
        review.save()
        audit(request, "performance.review_returned", actor=user, target=review)
        notify(
            review.manager_by or review.employee.manager.user,
            kind="review_returned",
            title=f"HR returned {review.employee.name}'s review",
            body=note[:200],
            link=f"/performance/reviews/{review.id}",
        )
        return review
    if final_rating not in (None, ""):
        try:
            final_rating = int(final_rating)
        except (TypeError, ValueError) as exc:
            raise ValidationError({"final_rating": "A rating from 1 to 5."}) from exc
        if not 1 <= final_rating <= 5:
            raise ValidationError({"final_rating": "A rating from 1 to 5."})
        if final_rating != review.overall_rating and len(note) < MIN_COMMENT:
            raise ValidationError({"note": "Explain the calibration in at least 10 characters."})
        review.final_rating = final_rating
    review.hr_note = note[:1000]
    review.status = ReviewStatus.APPROVED
    review.approved_by, review.approved_at = user, timezone.now()
    review.save()
    audit(
        request,
        "performance.review_approved",
        actor=user,
        target=review,
        calibrated=review.final_rating is not None,
    )
    notify(
        review.employee.user,
        kind="review_approved",
        title=f"Your {review.cycle.name} review is ready",
        body="Open Performance to read your manager's review.",
        link=f"/performance/reviews/{review.id}",
    )
    return review


def reviews_visible(user, cycle: ReviewCycle | None):
    qs = Review.objects.select_related("cycle", "employee__user", "employee__manager__user")
    if cycle is not None:
        qs = qs.filter(cycle=cycle)
    if is_hr(user):
        return qs
    return qs.filter(Q(employee__user=user) | Q(employee__manager__user=user))


def close_cycle(actor, cycle: ReviewCycle, request=None) -> ReviewCycle:
    if not is_hr(actor):
        raise NotYours()
    cycle.status = CycleStatus.CLOSED
    cycle.save(update_fields=["status"])
    audit(request, "performance.cycle_closed", actor=actor, target=cycle)
    return cycle
