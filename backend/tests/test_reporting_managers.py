"""D-165: optional reporting managers set by admin, the HR contact rule and role-based people pickers."""

from datetime import date, time, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from core.models import AuditLog
from hr import leave as engine
from hr.models import Employee, LeaveRequest, LeaveType, PeopleSettings, Regularisation
from hr.people import effective_approver, hr_contact, picker, reporting_line, unassigned_employees
from notifications.models import EmailOutbox, Notification
from tests.test_attendance import last_working_day

pytestmark = pytest.mark.django_db
URL = "/api/people/reporting-manager"


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def assign(actor, users, manager):
    return as_user(actor).post(
        URL,
        {
            "users": [str(u.id) for u in users],
            "manager": str(manager.id) if manager else None,
            "confirm": True,
        },
        format="json",
    )


# ---------------------------------------------------------------- creating staff
@pytest.mark.parametrize("role", ["recruiter", "manager", "employee", "hr"])
def test_admin_creates_any_role_without_a_reporting_manager(users, org, role):
    response = as_user(users["admin"]).post(
        "/api/users",
        {
            "full_name": f"New {role}",
            "email": f"new.{role}@corp.test",
            "role": role,
            "employee": {
                "department": str(org["department"].id),
                "location": str(org["location"].id),
                "designation": "Someone",
                "joined_on": "2026-12-01",
            },
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    emp = Employee.objects.get(user__email=f"new.{role}@corp.test")
    assert emp.manager is None
    assert response.data["status"] == "invite_pending"


# ---------------------------------------------------------------- assigning
def test_admin_assigns_audits_and_emails_everyone(users, team, make_employee, make_user):
    me, boss = team["me"], team["boss"]
    other_boss = make_employee(make_user(Role.MANAGER), designation="Head of Data")
    response = assign(users["admin"], [me.user], other_boss.user)
    assert response.status_code == 200, response.data
    me.refresh_from_db()
    assert me.manager == other_boss
    row = AuditLog.objects.get(action="people.manager_assigned", target_id=str(me.pk))
    assert row.actor == users["admin"]
    assert row.meta == {"previous_manager": str(boss.user_id), "new_manager": str(other_boss.user_id)}
    # The employee, the new manager and the previous manager each get an email and a notification.
    for person, kind in (
        (me.user, "reporting_manager"),
        (other_boss.user, "team_change"),
        (boss.user, "team_change"),
    ):
        assert Notification.objects.filter(user=person, kind=kind).exists(), person
        assert EmailOutbox.objects.filter(to_email=person.email, kind=kind).exists(), person


def test_change_and_remove(users, team):
    me = team["me"]
    assert assign(users["admin"], [me.user], None).status_code == 200
    me.refresh_from_db()
    assert me.manager is None
    assert AuditLog.objects.filter(action="people.manager_removed", target_id=str(me.pk)).exists()
    # Assigning the same manager twice changes nothing and sends nothing more.
    assert assign(users["admin"], [me.user], team["boss"].user).data["changed"] == 1
    sent = EmailOutbox.objects.count()
    assert assign(users["admin"], [me.user], team["boss"].user).data["changed"] == 0
    assert EmailOutbox.objects.count() == sent


def test_bulk_assign(users, team, make_employee):
    people = [make_employee(name=f"Bulk {n}") for n in range(3)]
    response = assign(users["admin"], [p.user for p in people], team["boss"].user)
    assert response.status_code == 200 and response.data["changed"] == 3
    assert Employee.objects.filter(pk__in=[p.pk for p in people], manager=team["boss"]).count() == 3


def test_managers_never_get_a_manager(users, team, make_employee, make_user):
    other = make_employee(make_user(Role.MANAGER))
    response = assign(users["admin"], [team["boss"].user], other.user)
    assert response.status_code == 400 and "Managers never" in str(response.data)


def test_only_managers_can_be_chosen_and_no_self_or_cycle(users, team):
    me, lead = team["me"], team["lead"]
    assert assign(users["admin"], [me.user], lead.user).status_code == 400  # employee-level lead
    assert assign(users["admin"], [me.user], users["hr"]).status_code == 400
    # A person in the manager role who is also in the list: reporting to themselves.
    boss = team["boss"]
    response = assign(users["admin"], [me.user, boss.user], boss.user)
    assert response.status_code == 400


def test_pending_invite_and_deactivated_managers_cannot_be_chosen(users, team, make_employee, make_user):
    pending = make_employee(make_user(Role.MANAGER, password=None))
    assert assign(users["admin"], [team["me"].user], pending.user).status_code == 400
    gone = make_employee(make_user(Role.MANAGER))
    gone.user.is_active = False
    gone.user.save(update_fields=["is_active"])
    assert assign(users["admin"], [team["me"].user], gone.user).status_code == 400


@pytest.mark.parametrize("role", ["hr", "manager", "recruiter", "employee", "candidate"])
def test_only_admin_assigns(users, team, role):
    assert assign(users[role], [team["me"].user], team["boss"].user).status_code == 403
    team["me"].refresh_from_db()
    assert team["me"].manager == team["boss"]


def test_assign_needs_confirmation(users, team):
    response = as_user(users["admin"]).post(
        URL, {"users": [str(team["me"].user_id)], "manager": None}, format="json"
    )
    assert response.status_code == 400


# ---------------------------------------------------------------- the approver rule
def _no_manager(team):
    me = team["me"]
    me.manager = None
    me.save(update_fields=["manager"])
    return me


def _leave(emp, start=date(2030, 3, 4)):
    lt = LeaveType.objects.get(location=emp.location, code="casual")
    return LeaveRequest.objects.create(employee=emp, leave_type=lt, start=start, end=start, days=1)


def test_leave_goes_to_the_manager_when_assigned(team):
    leave = _leave(team["me"])
    engine.assign(leave, timezone.now(), stage="manager")
    assert leave.approver == team["boss"].user and leave.stage == "manager"


def test_leave_goes_to_the_hr_contact_without_a_manager(users, team):
    me = _no_manager(team)
    me.hr_contact = users["hr"]
    me.save(update_fields=["hr_contact"])
    leave = _leave(me)
    engine.assign(leave, timezone.now(), stage="manager")
    assert leave.approver == users["hr"] and leave.stage == "hr"
    assert engine.can_act(leave, users["hr"])
    assert not engine.can_act(leave, team["boss"].user)
    engine.approve(leave, users["hr"])
    leave.refresh_from_db()
    assert leave.status == "approved"


def test_default_hr_contact_then_any_hr(users, team, make_user):
    me = _no_manager(team)
    other_hr = make_user(Role.HR)
    PeopleSettings.objects.create(default_hr_contact=other_hr)
    assert effective_approver(me) == (other_hr, "hr_contact")
    assert reporting_line(me)["label"] == f"Unassigned, reports to HR: {other_hr.full_name}"
    PeopleSettings.objects.all().delete()
    assert effective_approver(me) == (None, "hr")
    leave = _leave(me)
    engine.assign(leave, timezone.now(), stage="manager")
    assert leave.approver is None and engine.can_act(leave, users["hr"])


def test_escalation_from_the_hr_contact_goes_to_any_hr(users, team, make_user):
    me = _no_manager(team)
    me.hr_contact = users["hr"]
    me.save(update_fields=["hr_contact"])
    leave = _leave(me)
    engine.assign(leave, timezone.now() - timedelta(days=5), stage="manager")
    assert engine.escalate_due(timezone.now()) == 1
    leave.refresh_from_db()
    other_hr = make_user(Role.HR)
    assert leave.escalated and leave.approver is None and engine.can_act(leave, other_hr)


def test_hr_contact_is_never_the_employee_themself(users, team):
    hr_emp = team["hr"]
    hr_emp.hr_contact = users["hr"]
    hr_emp.save(update_fields=["hr_contact"])
    assert hr_contact(hr_emp) is None


def test_regularisation_goes_to_the_hr_contact_without_a_manager(users, team):
    me = _no_manager(team)
    me.hr_contact = users["hr"]
    me.save(update_fields=["hr_contact"])
    response = as_user(me.user).post(
        "/api/attendance/regularisations",
        {
            "date": last_working_day().isoformat(),
            "check_in": "09:35",
            "check_out": "18:40",
            "mode": "office",
            "reason": "Forgot to check out",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    reg = Regularisation.objects.get()
    assert reg.approver == users["hr"]
    decide = as_user(users["hr"]).post(
        f"/api/attendance/regularisations/{reg.id}/decide", {"decision": "approve"}, format="json"
    )
    assert decide.status_code == 200, decide.data


def test_regularisation_still_goes_to_the_manager(team):
    reg = Regularisation(employee=team["me"], date=date(2026, 1, 5), check_in=time(9), check_out=time(18))
    assert effective_approver(team["me"])[0] == team["boss"].user
    assert reg.employee.manager == team["boss"]


# ---------------------------------------------------------------- payroll preparation
def test_hr_prepares_payroll_for_people_without_a_manager(users, team):
    from payroll import services

    me = _no_manager(team)
    assert services.can_manage(users["hr"], me)
    assert not services.can_manage(users["hr"], team["junior"])  # has a manager: theirs to prepare
    assert not services.can_manage(users["hr"], team["hr"])  # never their own pay
    assert not services.can_manage(team["boss"].user, me)
    today = timezone.localdate()
    month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    runs = services.runs_for(users["hr"], month, today)
    orphan = [r for r in runs if r.manager_id is None]
    assert orphan and services.can_manage_run(users["hr"], orphan[0])
    team_ids = {row["id"] for row in services.team_pay(users["hr"])}
    assert str(me.id) in team_ids and str(team["junior"].id) not in team_ids


def test_hr_cannot_approve_a_run_they_prepared(users, team, make_user):
    from rest_framework.exceptions import ValidationError

    from payroll import services
    from payroll.models import PayrollRun

    run = PayrollRun.objects.create(
        month=date(2026, 10, 1), manager=None, status="submitted", submitted_by=users["hr"]
    )
    with pytest.raises(ValidationError):
        services.hr_decide(run, users["hr"], approve=True)


# ---------------------------------------------------------------- Complete onboarding
def test_hr_may_skip_the_reporting_manager_at_complete_onboarding(users, team, make_job, pdf_bytes):
    from tests.test_onboarding_documents import complete, resolve_all

    application = _joining(users, make_job, pdf_bytes)
    resolve_all(application)
    response = complete(users["hr"], application, manager_id=None)
    assert response.status_code == 201, response.data
    emp = Employee.objects.get(user=users["candidate"])
    assert emp.manager is None and emp.hr_contact == users["hr"]
    assert effective_approver(emp) == (users["hr"], "hr_contact")


def test_hr_may_choose_the_suggested_manager(users, team, make_job, pdf_bytes):
    from tests.test_onboarding_documents import complete, resolve_all

    application = _joining(users, make_job, pdf_bytes)
    resolve_all(application)
    detail = as_user(users["hr"]).get(f"/api/hr/pipeline/{application.id}")
    assert detail.status_code == 200
    assert detail.data["default_manager"]["id"] == str(users["manager"].id)
    response = complete(users["hr"], application, manager_id=str(users["manager"].id))
    assert response.status_code == 201
    assert Employee.objects.get(user=users["candidate"]).manager.user == users["manager"]


def _joining(users, make_job, pdf_bytes):
    from applications.models import ApplicationStatus as S
    from applications.services import apply_to_job
    from hr import documents
    from interviews.timeutil import today_ist
    from offers.models import Offer, OfferStatus

    job = make_job(title="Platform Engineer")
    application = apply_to_job(candidate=users["candidate"], job=job, filename="cv.pdf", data=pdf_bytes)
    application.status = S.ONBOARDING
    application.save(update_fields=["status"])
    offer = Offer(
        application=application,
        status=OfferStatus.ACCEPTED,
        created_by=users["hr"],
        responded_at=timezone.now(),
        expires_on=today_ist(timezone.now()) + timedelta(days=5),
    )
    offer.data = {
        "designation": "Platform Engineer",
        "joining_date": (today_ist(timezone.now()) + timedelta(days=21)).isoformat(),
        "reporting_manager_id": str(users["manager"].id),
        "fixed_pay": 2400000,
    }
    offer.save()
    documents.start_onboarding(application)
    return application


# ---------------------------------------------------------------- pickers
def test_picker_lists_the_right_role_and_states(users, make_user, team):
    pending = make_user(Role.MANAGER, password=None, name="Pending Manager")
    gone = make_user(Role.MANAGER, name="Gone Manager")
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    response = as_user(users["recruiter"]).get("/api/people/picker?role=manager")
    assert response.status_code == 200
    rows = {r["name"]: r for r in response.data["results"]}
    assert rows[users["manager"].full_name]["selectable"] is True
    assert (
        rows["Pending Manager"]["selectable"] is False
        and rows["Pending Manager"]["status"] == "invite_pending"
    )
    assert "Gone Manager" not in rows
    assert all(r["role"] == "manager" for r in rows.values())
    # Active people come before pending invites.
    names = [r["name"] for r in response.data["results"]]
    assert names.index("Pending Manager") == len(names) - 1
    # As soon as the invite is accepted (a password is set), the person is selectable.
    pending.set_password("Sturdy-Pass-2026")
    pending.save(update_fields=["password"])
    again = {r["name"]: r for r in picker("manager")}
    assert again["Pending Manager"]["selectable"] is True


def test_picker_kinds(users, team):
    assert {r["role"] for r in picker("hr")} == {"hr"}
    assert {r["role"] for r in picker("recruiter")} == {"recruiter"}
    response = as_user(users["hr"]).get("/api/people/picker?role=everyone")
    assert response.status_code == 400


@pytest.mark.parametrize("role", ["manager", "employee", "candidate"])
def test_picker_is_for_staff_who_fill_forms(users, role):
    assert as_user(users[role]).get("/api/people/picker?role=manager").status_code == 403


def test_users_list_filters_and_columns(users, team, make_employee):
    junior = team["junior"]
    _no_manager(team)
    response = as_user(users["admin"]).get("/api/users?unassigned=1")
    ids = {r["id"] for r in response.data["results"]}
    assert str(team["me"].user_id) in ids and str(junior.user_id) not in ids
    row = next(r for r in response.data["results"] if r["id"] == str(team["me"].user_id))
    assert row["status"] == "active" and row["reporting"]["via"] in ("hr_contact", "hr")
    assert row["can_have_manager"] is True
    boss_row = as_user(users["admin"]).get(f"/api/users?q={team['boss'].user.email}").data["results"][0]
    assert boss_row["can_have_manager"] is False


def test_admin_dashboard_counts_unassigned_employees(users, team):
    _no_manager(team)
    data = as_user(users["admin"]).get("/api/dashboard/home").json()
    item = next(n for n in data["needs"] if n["kind"] == "unassigned_employees")
    assert item["meta"]["count"] == unassigned_employees().count() >= 1
    assert str(team["me"].user_id) in {e["id"] for e in item["meta"]["employees"]}


def test_default_hr_contact_setting(users, make_user):
    client = as_user(users["admin"])
    assert (
        client.put(
            "/api/people/settings", {"default_hr_contact": str(users["recruiter"].id)}, format="json"
        ).status_code
        == 400
    )
    response = client.put("/api/people/settings", {"default_hr_contact": str(users["hr"].id)}, format="json")
    assert response.status_code == 200 and response.data["default_hr_contact"]["id"] == str(users["hr"].id)
    assert AuditLog.objects.filter(action="people.default_hr_contact").exists()
    assert as_user(users["hr"]).get("/api/people/settings").status_code == 403


# ---------------------------------------------------------------- the job form
def test_job_form_people_fields(users, team, org, make_user):
    hr_client, rec_client = as_user(users["hr"]), as_user(users["recruiter"])
    other_recruiter = make_user(Role.RECRUITER)
    pending_manager = make_user(Role.MANAGER, password=None)
    base = {
        "title": "Data Engineer",
        "department": str(org["department"].id),
        "location": str(org["location"].id),
        "level": str(org["level"].id),
        "description": "Build pipelines. " * 10,
    }
    created = rec_client.post("/api/jobs", base, format="json")
    assert created.status_code == 201, created.data
    assert created.data["recruiter"]["id"] == str(users["recruiter"].id)  # defaults to the creator
    job_id = created.data["id"]
    # A recruiter cannot hand their job to someone else; HR can.
    assert (
        rec_client.patch(
            f"/api/jobs/{job_id}", {"recruiter": str(other_recruiter.id)}, format="json"
        ).status_code
        == 400
    )
    assert (
        rec_client.patch(
            f"/api/jobs/{job_id}", {"hiring_manager": str(pending_manager.id)}, format="json"
        ).status_code
        == 400
    )
    ok = rec_client.patch(
        f"/api/jobs/{job_id}",
        {
            "hr_contact": str(users["hr"].id),
            "hiring_manager": str(users["manager"].id),
            "interview_panel": [str(users["manager"].id)],
        },
        format="json",
    )
    assert ok.status_code == 200, ok.data
    assert ok.data["hr_contact"]["id"] == str(users["hr"].id)
    assert [p["id"] for p in ok.data["interview_panel"]] == [str(users["manager"].id)]
    assert (
        rec_client.patch(
            f"/api/jobs/{job_id}", {"hr_contact": str(users["recruiter"].id)}, format="json"
        ).status_code
        == 400
    )
    assert (
        rec_client.patch(
            f"/api/jobs/{job_id}", {"interview_panel": [str(users["candidate"].id)]}, format="json"
        ).status_code
        == 400
    )
    moved = hr_client.patch(f"/api/jobs/{job_id}", {"recruiter": str(other_recruiter.id)}, format="json")
    assert moved.status_code == 200 and moved.data["recruiter"]["id"] == str(other_recruiter.id)


# ---------------------------------------------------------------- seed_demo
def test_seed_demo_leaves_some_demo_employees_without_a_manager(team, make_employee, make_user, users):
    from seeding import demo_data as D
    from seeding.complete import UNASSIGNED, seed_unassigned

    hr = make_user(Role.HR, email=f"hr@{D.DEMO_DOMAIN}")
    for local in UNASSIGNED:
        make_employee(make_user(Role.EMPLOYEE, email=f"{local}@{D.DEMO_DOMAIN}"), manager=team["boss"])
    assert seed_unassigned()["unassigned"] == len(UNASSIGNED)
    emps = Employee.objects.filter(user__email__in=[f"{u}@{D.DEMO_DOMAIN}" for u in UNASSIGNED])
    assert all(e.manager is None and e.hr_contact == hr for e in emps)
    # An admin later assigns one: a re-run of seed_demo does not undo it.
    first = emps.first()
    assign(users["admin"], [first.user], team["boss"].user)
    seed_unassigned()
    first.refresh_from_db()
    assert first.manager == team["boss"]
    # Real (non-demo) people are never touched.
    assert team["me"].manager == team["boss"]


def test_migration_rule_managers_report_to_nobody():
    """The data migration's rule, checked on the live schema: no manager-role employee has a manager."""
    assert not Employee.objects.filter(user__role=Role.MANAGER, manager__isnull=False).exists()
