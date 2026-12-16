"""D-175, D-178: who may message whom, and who may see which thread.

Starting a conversation (the recipient search shows only these people):
- Recruiter: candidates on their own jobs' applications.
- HR: candidates in the HR stages (selected, HR round, offer, onboarding) and active employees.
- Manager: their team (direct reports), and their own manager and HR contact.
- Employee (and every staff member as an employee): their own manager and their HR contact.
- Admin: any active user (a direct conversation).
- Candidates do not start conversations; they reply in their own threads.

Seeing a thread: a candidate sees only threads about themself; staff see a candidate thread when
they can see its application on the website (the same scope as the candidate card), and other
threads only when they are one of its people. Admin may read every thread (the audit view) but
writes only in their own conversations.
"""

from __future__ import annotations

from django.db.models import Q

from accounts.models import Role

from .models import Thread, ThreadKind

STAFF = (Role.RECRUITER, Role.MANAGER, Role.EMPLOYEE, Role.HR)
STARTERS = (*STAFF, Role.ADMIN)
HR_STAGES = ("selected", "hr_round", "offer", "onboarding")
MAX_RESULTS = 20


def _employee(user):
    from hr.models import Employee

    return Employee.objects.select_related("manager__user").filter(user=user).first()


def visible_threads(user):
    """Threads this person may read."""
    qs = Thread.objects.select_related("person", "job", "job__company", "application", "last_author")
    if user.role == Role.CANDIDATE:
        return qs.filter(person=user)
    if user.role == Role.ADMIN:
        return qs  # the audit view; admin writes only where they take part (can_post)
    if user.role not in STAFF:
        return qs.none()
    from applications.services import visible_applications

    mine = Q(participants__user=user) & ~Q(kind=ThreadKind.CANDIDATE)
    if user.role in (Role.RECRUITER, Role.MANAGER, Role.HR):
        mine |= Q(kind=ThreadKind.CANDIDATE, application__in=visible_applications(user).values("pk"))
    return qs.filter(mine).distinct()


def can_see(user, thread: Thread) -> bool:
    return visible_threads(user).filter(pk=thread.pk).exists()


def can_post(user, thread: Thread) -> bool:
    """Anyone who may see a thread may write in it (a candidate only in their own); admin only in a
    conversation they are part of."""
    if user.role == Role.ADMIN:
        return thread.participants.filter(user=user).exists()
    if thread.kind == ThreadKind.CANDIDATE and user.role != Role.CANDIDATE:
        if user.role == Role.MANAGER:
            return False  # hiring managers read the candidate's thread; recruiters and HR write
        if user.role == Role.HR and thread.application_id:
            if thread.application.status not in (*HR_STAGES, "hired"):
                return False
    return can_see(user, thread)


def is_audit_view(user, thread: Thread) -> bool:
    return user.role == Role.ADMIN and not thread.participants.filter(user=user).exists()


# ---------------------------------------------------------------- recipients
def _candidate_label(app) -> str:
    from applications.blind import is_blind

    return app.candidate_code if is_blind(app) else app.candidate.full_name


def recipients(user, q: str = "") -> list[dict]:
    """People this person may start a conversation with, matching `q` (name, or the candidate code
    while an application is blind, so a hidden name can never be searched for)."""
    q = (q or "").strip().lower()
    out: list[dict] = []
    if user.role in (Role.RECRUITER, Role.HR):
        from applications.blind import is_blind

        apps = contactable_applications(user)
        for app in apps.order_by("-updated_at")[:300]:
            label = _candidate_label(app)
            haystack = label.lower() if is_blind(app) else f"{label} {app.reference}".lower()
            if q and q not in haystack:
                continue
            out.append(
                {
                    "key": f"application:{app.id}",
                    "type": "candidate",
                    "label": label,
                    "detail": f"Candidate · {app.job.title} · {app.reference}",
                }
            )
            if len(out) >= MAX_RESULTS:
                return out
    if user.role == Role.ADMIN:
        return _any_user(user, q)
    for emp in contactable_employees(user):
        if q and q not in emp.user.full_name.lower():
            continue
        out.append(
            {
                "key": f"employee:{emp.id}",
                "type": "employee",
                "label": emp.user.full_name,
                "detail": f"{emp.designation} · {emp.department.name}",
            }
        )
        if len(out) >= MAX_RESULTS:
            break
    return out


def contactable_applications(user):
    """Applications whose candidate this person may write to: a recruiter's own jobs; HR only once
    a candidate reaches the HR stages."""
    from applications.services import visible_applications

    if user.role not in (Role.RECRUITER, Role.HR):
        return visible_applications(user).none()
    qs = (
        visible_applications(user)
        .exclude(status__in=("withdrawn", "rejected"))
        .select_related("candidate", "job")
    )
    if user.role == Role.HR:
        qs = qs.filter(status__in=HR_STAGES)
    return qs


def _any_user(user, q: str) -> list[dict]:
    from accounts.models import User

    qs = User.objects.filter(is_active=True).exclude(pk=user.pk).order_by("full_name")
    if q:
        qs = qs.filter(full_name__icontains=q)
    return [
        {
            "key": f"user:{u.pk}",
            "type": "candidate" if u.role == Role.CANDIDATE else "employee",
            "label": u.full_name,
            "detail": u.get_role_display(),
        }
        for u in qs[:MAX_RESULTS]
    ]


def contactable_employees(user):
    from hr.models import Employee, EmployeeStatus

    base = (
        Employee.objects.select_related("user", "department")
        .filter(status=EmployeeStatus.ACTIVE, user__is_active=True)
        .exclude(user=user)
    )
    if user.role == Role.HR:
        return base.order_by("user__full_name")
    if user.role not in STAFF:
        return base.none()
    me = _employee(user)
    if me is None:
        return base.none()
    cond = Q(pk=me.manager_id) if me.manager_id else Q(pk__in=[])
    if me.hr_contact_id:
        cond |= Q(user_id=me.hr_contact_id)
    if user.role == Role.MANAGER:
        cond |= Q(manager=me)
    return base.filter(cond).order_by("user__full_name")


def resolve(user, key: str) -> dict:
    """The recipient behind a key from `recipients`, if this person may contact them.
    Returns {kind, person, application, job, employee}; raises PermissionError otherwise."""
    import uuid

    kind, _, raw = (key or "").partition(":")
    try:
        pk = uuid.UUID(raw)
    except ValueError:
        raise PermissionError("Unknown recipient.") from None
    if kind == "application" and user.role in (Role.RECRUITER, Role.HR):
        app = contactable_applications(user).filter(pk=pk).first()
        if app is not None:
            return {
                "kind": ThreadKind.CANDIDATE,
                "person": app.candidate,
                "application": app,
                "job": app.job,
                "employee": None,
            }
    if kind == "employee":
        emp = contactable_employees(user).filter(pk=pk).first()
        if emp is not None:
            return {
                "kind": ThreadKind.EMPLOYEE,
                "person": emp.user,
                "application": None,
                "job": None,
                "employee": emp,
            }
    if kind == "user" and user.role == Role.ADMIN:
        from accounts.models import User

        person = User.objects.filter(pk=pk, is_active=True).exclude(pk=user.pk).first()
        if person is not None:
            return {
                "kind": ThreadKind.DIRECT,
                "person": person,
                "application": None,
                "job": None,
                "employee": None,
            }
    raise PermissionError("You are not allowed to message this person.")
