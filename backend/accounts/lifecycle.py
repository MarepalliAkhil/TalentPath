"""The person lifecycle (Prompt 8, D-119).

One record per human (the User). The role is what someone may do; `lifecycle_status` is where they are:

    Applied -> Screened -> Interview -> Offer -> Hired -> Onboarding -> Active employee -> Exited

Before an offer is accepted the status follows the person's open applications (it can go back, for
example when an application is rejected). From "Hired" on it only moves forward:

- an accepted offer (the application reaches the joining-documents stage) makes the person Hired;
- the first joining document they submit makes them Onboarding;
- HR's Complete onboarding (an employee record exists) makes them an Active employee;
- HR records an exit (date and reason) to make them Exited. Nothing is deleted.

Transitions are audited as `people.lifecycle` (from, to, why), without personal data.
"""

import contextvars

from django.db import transaction
from django.utils import timezone

from core.audit import audit

from .models import LifecycleStatus as L
from .models import PersonExit, Role, User

_SUSPENDED = contextvars.ContextVar("lifecycle_suspended", default=False)


def suspend():
    """Stop the automatic updates (the seed writes stages in bulk); returns a token for resume()."""
    return _SUSPENDED.set(True)


def resume(token) -> None:
    _SUSPENDED.reset(token)


def is_suspended() -> bool:
    return _SUSPENDED.get()


ORDER = [L.APPLIED, L.SCREENED, L.INTERVIEW, L.OFFER, L.HIRED, L.ONBOARDING, L.ACTIVE, L.EXITED]
PRE_HIRE = (L.APPLIED, L.SCREENED, L.INTERVIEW, L.OFFER)

# Application stage -> lifecycle status (rejected and withdrawn applications do not count).
STAGE = {
    "applied": L.APPLIED,
    "shortlisted": L.SCREENED,
    "assignment": L.SCREENED,
    "technical": L.INTERVIEW,
    "selected": L.INTERVIEW,
    "hr_round": L.INTERVIEW,
    "offer": L.OFFER,
    "onboarding": L.HIRED,
    "hired": L.ACTIVE,
}


def rank(status: str) -> int:
    return ORDER.index(status) if status in ORDER else 0


def from_applications(user) -> str:
    """The furthest stage among the person's open applications (Applied when there are none)."""
    from applications.models import Application

    best = L.APPLIED
    for status in Application.objects.filter(candidate=user).values_list("status", flat=True):
        mapped = STAGE.get(status)
        if mapped and rank(mapped) > rank(best):
            best = mapped
    return best


def set_status(user, status: str, *, why: str, actor=None, request=None) -> bool:
    """Write a new status (and audit it). Returns False when nothing changed."""
    if user.lifecycle_status == status:
        return False
    previous = user.lifecycle_status
    now = timezone.now()
    User.objects.filter(pk=user.pk).update(lifecycle_status=status, lifecycle_changed_at=now)
    user.lifecycle_status, user.lifecycle_changed_at = status, now
    audit(
        request, "people.lifecycle", actor=actor, target=user, **{"from": previous, "to": status, "why": why}
    )
    return True


def sync(user, *, why: str = "application", actor=None, request=None) -> str:
    """Recompute after an application change. Pre-hire statuses follow the applications; from Hired on
    the status never goes back, and an exit is never undone by a later event."""
    if user is None or user.lifecycle_status in (L.ACTIVE, L.EXITED) or user.role != Role.CANDIDATE:
        return user.lifecycle_status if user else ""
    target = from_applications(user)
    current = user.lifecycle_status
    if current in PRE_HIRE or rank(target) > rank(current):
        set_status(user, target, why=why, actor=actor, request=request)
    return user.lifecycle_status


def mark_onboarding(user, *, actor=None, request=None) -> None:
    """The first joining document was submitted."""
    if user.lifecycle_status in (L.HIRED,) or (
        user.lifecycle_status in PRE_HIRE and from_applications(user) == L.HIRED
    ):
        set_status(user, L.ONBOARDING, why="joining_document", actor=actor, request=request)


def mark_active(user, *, actor=None, request=None) -> None:
    """HR completed onboarding: the person now has an employee record."""
    if user.lifecycle_status != L.EXITED:
        set_status(user, L.ACTIVE, why="onboarding_complete", actor=actor, request=request)


def record_exit(user, *, exit_date, reason: str, actor, request=None) -> PersonExit:
    """HR records an exit. The account and every record stay; admin deactivates the login separately."""
    from rest_framework.exceptions import ValidationError

    if user.lifecycle_status == L.EXITED:
        raise ValidationError({"detail": "This person's exit is already recorded."})
    if user.lifecycle_status != L.ACTIVE:
        raise ValidationError({"detail": "Only an active employee can exit."})
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ValidationError({"reason": "Give a reason of at least 5 characters."})
    with transaction.atomic():
        record = PersonExit.objects.create(
            user=user,
            exit_date=exit_date,
            reason=reason,
            previous_status=user.lifecycle_status,
            recorded_by=actor,
        )
        set_status(user, L.EXITED, why="exit", actor=actor, request=request)
    audit(request, "people.exit", actor=actor, target=user, exit_date=exit_date.isoformat())
    return record


def initial_status(user) -> str:
    """For a new account: staff are active employees, candidates start at Applied."""
    return L.APPLIED if user.role == Role.CANDIDATE else L.ACTIVE


def backfill(users=None) -> int:
    """Recompute everyone, or only `users` (used after `seed`, which writes stages in bulk). Never touches
    an exit."""
    from hr.models import Employee, OnboardingDocument

    changed = 0
    employees = set(Employee.objects.values_list("user_id", flat=True))
    started = set(
        OnboardingDocument.objects.exclude(status="pending").values_list(
            "application__candidate_id", flat=True
        )
    )
    for user in (User.objects.all() if users is None else users).exclude(lifecycle_status=L.EXITED):
        if user.id in employees or user.role != Role.CANDIDATE:
            target = L.ACTIVE
        else:
            target = from_applications(user)
            if target == L.HIRED and user.id in started:
                target = L.ONBOARDING
        if target != user.lifecycle_status:
            User.objects.filter(pk=user.pk).update(
                lifecycle_status=target, lifecycle_changed_at=timezone.now()
            )
            changed += 1
    return changed
