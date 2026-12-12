"""Reporting lines, HR contacts and the people picker (D-165).

One rule decides who an employee goes to, everywhere (leave, attendance corrections, escalation,
onboarding tasks for "the manager", payroll preparation):

    the reporting manager when there is one (an active account),
    otherwise the employee's HR contact (the HR person who completed their onboarding, or one an admin set),
    otherwise the default HR contact (People settings, set by admin),
    otherwise any HR person.

Managers never have a reporting manager; recruiters, HR and admins may have one but need none.
Only an admin assigns, changes or removes a reporting manager (and HR may pick one at Complete
onboarding). Every change is audited and the people concerned get an email and a notification.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q, QuerySet
from rest_framework.exceptions import ValidationError

from accounts.models import Role, User
from core.audit import audit

from .models import Employee, PeopleSettings

# People pickers (job form, onboarding, People page) list users of these kinds.
PICKER_KINDS = {
    "recruiter": "Recruiters",
    "hr": "HR",
    "manager": "Managers",
    "interviewer": "Managers and tagged interviewers",
}
BULK_LIMIT = 200


# ---------------------------------------------------------------- who is selectable
def accepted(qs: QuerySet) -> QuerySet:
    """Active accounts whose owner has set a password (invite accepted). Unusable passwords start with "!"."""
    return qs.filter(is_active=True).exclude(password="").exclude(password__startswith="!")


def is_pending(user: User) -> bool:
    """Invited, not accepted yet: shown greyed out in pickers, never selectable."""
    return user.is_active and not user.has_usable_password()


def is_selectable(user: User | None) -> bool:
    return user is not None and user.is_active and user.has_usable_password()


def account_status(user: User) -> str:
    if not user.is_active:
        return "deactivated"
    return "invite_pending" if not user.has_usable_password() else "active"


STATUS_LABELS = {"active": "Active", "invite_pending": "Invite pending", "deactivated": "Deactivated"}


# ---------------------------------------------------------------- the approver rule
def settings_row() -> PeopleSettings:
    row = PeopleSettings.objects.select_related("default_hr_contact").first()
    return row or PeopleSettings.objects.create()


def default_hr_contact() -> User | None:
    row = PeopleSettings.objects.select_related("default_hr_contact").first()
    person = row.default_hr_contact if row else None
    return person if is_selectable(person) and person.role == Role.HR else None


def hr_contact(employee: Employee, *, exclude: tuple = ()) -> User | None:
    """The employee's own HR contact, else the default; never the employee themself."""
    skip = {employee.user_id, *exclude}
    for person in (employee.hr_contact, default_hr_contact()):
        if is_selectable(person) and person.role == Role.HR and person.pk not in skip:
            return person
    return None


def effective_approver(employee: Employee) -> tuple[User | None, str]:
    """(person, how): ("manager"), ("hr_contact") or (None, "hr") meaning any HR person."""
    manager = employee.manager
    if manager is not None and manager.user.is_active and manager.user_id != employee.user_id:
        return manager.user, "manager"
    contact = hr_contact(employee)
    if contact is not None:
        return contact, "hr_contact"
    return None, "hr"


def reporting_line(employee: Employee | None) -> dict | None:
    """What the People page and the profile show: the manager, or "Unassigned, reports to HR: name"."""
    if employee is None:
        return None
    person, how = effective_approver(employee)
    if how == "manager":
        label = person.full_name
    elif how == "hr_contact":
        label = f"Unassigned, reports to HR: {person.full_name}"
    else:
        label = "Unassigned, reports to HR"
    return {
        "manager": {
            "id": str(employee.manager_id),
            "user_id": str(employee.manager.user_id),
            "name": employee.manager.name,
        }
        if employee.manager_id
        else None,
        "hr_contact": {"id": str(person.id), "name": person.full_name} if how == "hr_contact" else None,
        "via": how,
        "label": label,
    }


def unassigned_employees() -> QuerySet:
    """Active people in the employee role with no reporting manager (managers, HR, recruiters and admins
    need none, so they are never counted)."""
    return Employee.objects.filter(
        manager__isnull=True, user__is_active=True, user__role=Role.EMPLOYEE
    ).select_related("user", "department")


# ---------------------------------------------------------------- assigning (admin)
def _check_target(emp: Employee) -> None:
    if emp.user.role == Role.MANAGER:
        raise ValidationError(
            {"employees": f"{emp.name} is a manager. Managers never have a reporting manager."}
        )
    if emp.user.role == Role.CANDIDATE:
        raise ValidationError({"employees": f"{emp.name} is not on the staff."})


def check_manager_choice(manager_user: User, employees: list[Employee]) -> None:
    if manager_user.role != Role.MANAGER:
        raise ValidationError({"manager": "Choose someone in the manager role."})
    if not is_selectable(manager_user):
        raise ValidationError({"manager": "That manager has not accepted their invite, or is deactivated."})
    ids = {e.user_id for e in employees}
    if manager_user.pk in ids:
        raise ValidationError({"manager": "A person cannot report to themselves."})
    # No cycles: walk up from the manager; meeting any of the employees would make a loop.
    walker = Employee.objects.filter(user=manager_user).select_related("manager").first()
    seen = set()
    while walker is not None and walker.pk not in seen:
        if walker.user_id in ids:
            raise ValidationError({"manager": "That would make a reporting loop."})
        seen.add(walker.pk)
        walker = walker.manager


def _manager_record(manager_user: User, like: Employee) -> Employee:
    from .onboarding import ensure_employee

    return ensure_employee(manager_user, department=like.department, location=like.location)


@transaction.atomic
def assign_reporting_manager(request, employees: list[Employee], manager_user: User | None) -> list[Employee]:
    """Set (or with None, remove) the reporting manager of each employee. Returns the ones that changed."""
    if not employees:
        raise ValidationError({"employees": "Choose at least one person."})
    if len(employees) > BULK_LIMIT:
        raise ValidationError({"employees": f"Assign at most {BULK_LIMIT} people at once."})
    for emp in employees:
        _check_target(emp)
    manager = None
    if manager_user is not None:
        check_manager_choice(manager_user, employees)
        manager = _manager_record(manager_user, employees[0])
    changed = []
    for emp in (
        Employee.objects.select_for_update(of=("self",))
        .filter(pk__in=[e.pk for e in employees])
        .select_related("user", "manager__user")
    ):
        previous = emp.manager
        if (previous.pk if previous else None) == (manager.pk if manager else None):
            continue
        emp.manager = manager
        emp.save(update_fields=["manager"])
        audit(
            request,
            "people.manager_assigned" if manager else "people.manager_removed",
            target=emp,
            previous_manager=str(previous.user_id) if previous else "",
            new_manager=str(manager.user_id) if manager else "",
        )
        _tell(emp, previous, manager)
        changed.append(emp)
    return changed


def _tell(emp: Employee, previous: Employee | None, manager: Employee | None) -> None:
    from notifications.services import notify

    if manager is not None:
        body = (
            f"{manager.name} is now your reporting manager. Your leave requests and attendance "
            "corrections go to them from now on."
        )
    else:
        contact, how = effective_approver(emp)
        who = contact.full_name if contact else "the HR team"
        body = f"You no longer have a reporting manager. Your leave and attendance requests go to {who}."
    if emp.user.is_active:
        notify(
            emp.user,
            kind="reporting_manager",
            title="Your reporting manager changed",
            body=body,
            link="/profile",
        )
    if manager is not None and manager.user.is_active:
        notify(
            manager.user,
            kind="team_change",
            title=f"{emp.name} now reports to you",
            body=(
                f"{emp.name} ({emp.designation}) now reports to you. "
                "Their leave and attendance requests come to you."
            ),
            link="/team/insights",
        )
    if previous is not None and previous.user.is_active and (manager is None or previous.pk != manager.pk):
        notify(
            previous.user,
            kind="team_change",
            title=f"{emp.name} no longer reports to you",
            body=(
                f"{emp.name} ({emp.designation}) no longer reports to you. "
                "Requests they already sent stay with you."
            ),
            link="/team/insights",
        )


@transaction.atomic
def set_default_hr_contact(request, person: User | None) -> PeopleSettings:
    if person is not None and (person.role != Role.HR or not is_selectable(person)):
        raise ValidationError({"default_hr_contact": "Choose an active HR person."})
    row = settings_row()
    previous = row.default_hr_contact_id
    row.default_hr_contact = person
    row.updated_by = request.user
    row.save()
    audit(
        request,
        "people.default_hr_contact",
        target=row,
        previous=str(previous or ""),
        new=str(person.pk) if person else "",
    )
    return row


# ---------------------------------------------------------------- the people picker
def picker(kind: str, *, department=None, q: str = "", limit: int = 100) -> list[dict]:
    """Users of one kind for a dropdown: active ones (selectable) first, then invites not accepted yet
    (shown greyed out). Deactivated people never appear. Same department first when one is given."""
    if kind not in PICKER_KINDS:
        raise ValidationError({"role": f"Choose one of: {', '.join(PICKER_KINDS)}."})
    if kind == "interviewer":
        qs = User.objects.filter(
            Q(role=Role.MANAGER) | Q(interviewer_profile__active=True), is_active=True
        ).exclude(role__in=[Role.CANDIDATE, Role.ADMIN])
    else:
        qs = User.objects.filter(role=kind, is_active=True)
    q = (q or "").strip()[:60]
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q))
    people = list(qs.select_related("employee__department").distinct().order_by("full_name")[: limit * 2])

    def dept(u):
        emp = getattr(u, "employee", None) if hasattr(u, "employee") else None
        return emp.department if emp else None

    def key(u):
        same = department is not None and dept(u) is not None and str(dept(u).pk) == str(department)
        return (not u.has_usable_password(), not same, u.full_name.lower())

    people.sort(key=key)
    out = []
    for u in people[:limit]:
        d = dept(u)
        out.append(
            {
                "id": str(u.id),
                "name": u.full_name,
                "email": u.email,
                "role": u.role,
                "role_label": u.get_role_display(),
                "department": {"id": str(d.id), "name": d.name} if d else None,
                "status": account_status(u),
                "selectable": u.has_usable_password(),
            }
        )
    return out
