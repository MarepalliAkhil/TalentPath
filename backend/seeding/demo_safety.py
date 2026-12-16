"""What counts as demo data, and a reset that can never delete or change a real account (demo prompt).

Demo tag
    A demo row is a row that belongs to a demo account. Demo accounts use the reserved `.example`
    domains (RFC 2606: no real mailbox can exist there): staff at demo.example, synthetic candidates at
    candidates.example. Every other row the seed creates hangs off one of those accounts (jobs they
    created, applications they made, their employee record, attendance, payroll lines and so on), so the
    account is the tag. Shared reference data the seed adds (skills, departments, locations, levels,
    the five fictional companies, the handbook) is created with get_or_create and is never deleted.

Safety net
    `safe_reset()` runs the deletion inside one transaction. Before deleting it takes a fingerprint of
    every real account and every row tied to one (directly, or through a row tied to one, for example a
    real employee's attendance). After deleting, still inside the transaction, it takes the fingerprint
    again. If any of those rows disappeared or changed, the transaction is rolled back and
    `DemoResetRefused` explains what would have been touched. Nothing is changed in that case.
"""

from __future__ import annotations

import hashlib

from django.apps import apps
from django.db import models, transaction
from django.db.models import ProtectedError, Q

DEMO_DOMAINS = ("demo.example", "candidates.example")
DEMO_SUFFIX = ".example"  # the reserved top-level domain every demo address uses


class DemoResetRefused(Exception):
    """The reset would have deleted or changed a real account or its data; nothing was changed."""


def demo_users():
    from accounts.models import User

    return User.objects.filter(email__iendswith=DEMO_SUFFIX)


def real_users():
    from accounts.models import User

    return User.objects.exclude(email__iendswith=DEMO_SUFFIX)


def _owning(f) -> bool:
    """A link that means "belongs to" (CASCADE or PROTECT), as opposed to an actor reference such as
    finalised_by or approved_by (SET_NULL): a demo payroll run a real admin finalised is still demo data."""
    return isinstance(f, models.ForeignKey) and f.remote_field.on_delete in (models.CASCADE, models.PROTECT)


def _user_fks(model):
    from accounts.models import User

    return [f for f in model._meta.concrete_fields if _owning(f) and f.related_model is User]


def _digest(row: dict) -> str:
    return hashlib.sha256(repr(sorted(row.items())).encode()).hexdigest()


def _real_rows() -> dict[type, dict]:
    """{model: {pk: row values}} for real accounts and every row they own (one or two owning links away:
    a real candidate's applications, a real employee's attendance). Every column is compared, so a demo
    reset that nulled even an actor field on one of these rows is caught too."""
    from accounts.models import User

    real_ids = list(real_users().values_list("pk", flat=True))
    out: dict[type, dict] = {}
    if not real_ids:
        return out
    out[User] = {r["id"]: r for r in User.objects.filter(pk__in=real_ids).values()}
    concrete = [m for m in apps.get_models() if not m._meta.proxy and m._meta.managed and m is not User]
    level1: dict[type, list] = {}
    for model in concrete:
        cond = Q()
        for f in _user_fks(model):
            cond |= Q(**{f"{f.attname}__in": real_ids})
        if not cond:
            continue
        rows = {r[model._meta.pk.attname]: r for r in model.objects.filter(cond).values()}
        if rows:
            level1[model] = list(rows)
            out[model] = rows
    # Level 2: rows pointing at a level-1 row (a real employee's attendance, leave, payslips...).
    for model in concrete:
        cond = Q()
        for f in model._meta.concrete_fields:
            if _owning(f) and f.related_model in level1:
                cond |= Q(**{f"{f.attname}__in": level1[f.related_model]})
        if not cond:
            continue
        rows = {r[model._meta.pk.attname]: r for r in model.objects.filter(cond).values()}
        if rows:
            out.setdefault(model, {}).update(rows)
    return out


def real_fingerprint() -> dict[str, dict]:
    """{model label: {pk: hash of the row}} for real accounts and every row tied to them."""
    return {m._meta.label: {pk: _digest(r) for pk, r in rows.items()} for m, rows in _real_rows().items()}


def anchored() -> tuple[set, set]:
    """Demo accounts and demo jobs that real rows point at (kept by a reset, so nothing real changes).

    Example: you applied to a demo job with your own account and a demo recruiter moved the card. Your
    application, its events and notes are real; the job and that recruiter stay, everything else demo is
    rebuilt.
    """
    from jobs.models import Job

    demo_ids = set(demo_users().values_list("pk", flat=True))
    users, jobs = set(), set()
    for model, rows in _real_rows().items():
        for f in model._meta.concrete_fields:
            if not isinstance(f, models.ForeignKey):
                continue
            values = {r[f.attname] for r in rows.values() if r[f.attname] is not None}
            if not values:
                continue
            target = f.related_model
            if target._meta.label == "accounts.User":
                users |= values & demo_ids
                continue
            if target is Job:
                jobs |= values
            # A demo row a real row points at (a demo manager's employee record, a demo job): keep its
            # demo owner, so the row is neither deleted nor the real row's link nulled.
            for owner in _user_fks(target):
                owners = target.objects.filter(pk__in=values).values_list(owner.attname, flat=True)
                users |= set(owners) & demo_ids
    jobs = set(Job.objects.filter(pk__in=jobs, created_by__in=demo_ids).values_list("pk", flat=True))
    for created_by, manager in Job.objects.filter(pk__in=jobs).values_list("created_by", "hiring_manager"):
        users |= {u for u in (created_by, manager) if u in demo_ids}
    return users, jobs


def _differences(before: dict, after: dict) -> list[str]:
    problems = []
    for label, rows in before.items():
        now = after.get(label, {})
        gone = [pk for pk in rows if pk not in now]
        changed = [pk for pk in rows if pk in now and now[pk] != rows[pk]]
        if gone:
            problems.append(f"{len(gone)} {label} row(s) would be deleted")
        if changed:
            problems.append(f"{len(changed)} {label} row(s) would be changed")
    return problems


def _delete_demo_rows(keep_users: set, keep_jobs: set) -> None:
    """The deletion itself (moved from `seed --reset`, now limited to demo accounts' own rows)."""
    from applications.models import Application
    from files.models import StoredFile
    from jobs.models import Job
    from notifications.models import EmailOutbox, Notification
    from payroll.models import PayrollRun
    from seeding import hiring

    users = demo_users().exclude(pk__in=keep_users)
    jobs = Job.objects.filter(created_by__in=users).exclude(pk__in=keep_jobs)
    hiring.reset_hiring(users, jobs)
    # D-178: demo conversations (messages keep their author protected) and sourcing leads.
    from extension.models import SourcingLead
    from messaging.models import Message, Thread

    Thread.objects.filter(person__in=users).delete()
    # Messages the removed demo accounts wrote in a kept demo person's thread (for example the demo admin
    # to a demo recruiter that a real application keeps). Threads about real people are never touched.
    Message.objects.filter(author__in=users, thread__person__in=demo_users()).delete()
    SourcingLead.objects.filter(created_by__in=users).delete()
    # Only applications made by demo candidates: a real person's application is real data.
    Application.objects.filter(candidate__in=users).delete()
    jobs.delete()
    StoredFile.objects.filter(owner__in=users).delete()
    Notification.objects.filter(user__in=users).delete()
    EmailOutbox.objects.filter(to_email__iendswith=DEMO_SUFFIX).exclude(user__in=keep_users).delete()
    users.delete()
    # Runs for "people without a manager" left with no lines once the demo employees are gone. A run
    # touched by a real person (submitted, approved or finalised) is kept.
    PayrollRun.objects.filter(
        manager__isnull=True,
        lines__isnull=True,
        submitted_by__isnull=True,
        hr_approved_by__isnull=True,
        finalised_by__isnull=True,
    ).delete()


def safe_reset() -> dict:
    """Delete demo data only. Raises DemoResetRefused (and changes nothing) if a real row would be hit."""
    try:
        with transaction.atomic():
            keep_users, keep_jobs = anchored()
            removed = demo_users().exclude(pk__in=keep_users).count()
            before = real_fingerprint()
            _delete_demo_rows(keep_users, keep_jobs)
            problems = _differences(before, real_fingerprint())
            if problems:
                raise DemoResetRefused(
                    "Reset stopped, nothing was changed: " + "; ".join(problems) + ". "
                    "Real accounts and their data are never touched by a demo reset."
                )
    except ProtectedError as exc:
        blockers = sorted({type(o)._meta.label for o in exc.protected_objects})
        raise DemoResetRefused(
            "Reset stopped, nothing was changed: real records point at demo records "
            f"({', '.join(blockers)}; for example a real person's application to a demo job). "
            "Real accounts and their data are never touched by a demo reset."
        ) from exc
    return {"demo_users_removed": removed, "kept_users": len(keep_users), "kept_jobs": len(keep_jobs)}
