"""D-167: interview pools follow the staff the job has today. A plan's saved pool is a snapshot taken
when the plan was built, so HR people and hiring managers added later were never offered a slot."""

import pytest
from django.contrib.auth.hashers import make_password

from accounts.models import Role
from interviews.models import InterviewPlan, InterviewRound, RoundStage
from interviews.slots import eligible_pool

pytestmark = pytest.mark.django_db


@pytest.fixture
def hr_round(plan_job, users):
    plan = InterviewPlan.objects.get(job=plan_job)
    round_ = InterviewRound.objects.create(
        plan=plan, order=3, name="HR round", duration_minutes=30, stage=RoundStage.HR
    )
    round_.pool.set([users["hr"]])
    return round_


def tech_round(job):
    return InterviewRound.objects.get(plan__job=job, name="Technical")


def test_an_hr_person_added_after_the_plan_was_built_gets_hr_round_slots(hr_round, users, make_user):
    newcomer = make_user(Role.HR, name="Akhil New HR")
    pool = eligible_pool(hr_round)
    assert users["hr"] in pool and newcomer in pool


def test_an_hr_invite_not_accepted_yet_and_a_deactivated_hr_person_are_left_out(hr_round, make_user):
    pending = make_user(Role.HR, name="Pending HR")
    pending.password = make_password(None)  # an unusable password: the invite is not accepted yet
    pending.save(update_fields=["password"])
    gone = make_user(Role.HR, name="Gone HR")
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    pool = eligible_pool(hr_round)
    assert pending not in pool and gone not in pool


def test_the_jobs_hr_contact_comes_first_in_the_hr_round(hr_round, plan_job, users, make_user):
    newcomer = make_user(Role.HR, name="Zed HR")
    plan_job.hr_contact = newcomer
    plan_job.save(update_fields=["hr_contact"])
    assert eligible_pool(hr_round)[0] == newcomer


def test_a_new_hiring_manager_set_on_the_job_joins_its_technical_rounds(
    plan_job, interviewers, users, make_user, client_for
):
    from interviews.models import InterviewerProfile

    InterviewerProfile.objects.filter(user=users["manager"]).delete()
    round_ = tech_round(plan_job)
    round_.pool.add(users["manager"])
    newcomer = make_user(Role.MANAGER, name="New Manager")
    assert newcomer not in eligible_pool(round_)
    response = client_for("hr").patch(
        f"/api/jobs/{plan_job.id}", {"hiring_manager": str(newcomer.id)}, format="json"
    )
    assert response.status_code == 200, response.content
    pool = eligible_pool(round_)
    assert newcomer in pool and users["manager"] not in pool
    assert all(p in pool for p in interviewers)


def test_a_chosen_technical_pool_is_not_widened_on_its_own(plan_job, users):
    # The job's hiring manager was left out of this pool on purpose: scheduling respects that.
    assert users["manager"] not in eligible_pool(tech_round(plan_job))


def test_hr_people_are_not_added_to_technical_rounds(plan_job, users, make_user):
    make_user(Role.HR, name="Another HR")
    assert users["hr"] not in eligible_pool(tech_round(plan_job))


def test_schedule_by_hand_lists_real_hr_and_managers_who_accepted_their_invite(users, make_user):
    """D-168: HR and managers created on the People page show up without an interviewer profile; pending
    invites do not."""
    from rest_framework.test import APIClient

    real_hr = make_user(Role.HR, name="Akhil Real HR")
    real_boss = make_user(Role.MANAGER, name="Akhil Real Manager")
    pending = make_user(Role.HR, name="Pending HR")
    pending.password = make_password(None)
    pending.save(update_fields=["password"])
    client = APIClient()
    client.force_authenticate(users["hr"])
    rows = client.get("/api/interviewers").data["results"]
    names = {r["name"]: r for r in rows}
    assert "Akhil Real HR" in names and names["Akhil Real HR"]["role"] == "hr"
    assert "Akhil Real Manager" in names
    assert "Pending HR" not in names
    assert real_boss.id and real_hr.id
