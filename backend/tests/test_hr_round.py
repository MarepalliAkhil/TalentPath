"""Technical interview and HR round (Prompt 2): HIRA schedules each stage from its own pool, the
existing clash rules keep every person to one thing at a time, HR records the outcome, real meeting
links replace the placeholder, and HIRA's briefing counts the new events."""

from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from applications.services import move_application
from hira import activity
from hira.models import HiraActivity
from hr import hr_round
from interviews import claims, coordinator
from interviews.models import Interview, InterviewPlan, InterviewRound, RoundStage, SlotStatus
from interviews.timeutil import IST, today_ist
from notifications.models import EmailOutbox

pytestmark = pytest.mark.django_db


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def hr_plan(plan_job, users):
    plan = InterviewPlan.objects.get(job=plan_job)
    round_ = InterviewRound.objects.create(
        plan=plan, order=3, name="HR round", duration_minutes=30, stage=RoundStage.HR
    )
    round_.pool.set([users["hr"]])
    return round_


@pytest.fixture
def at_hr(plan_job, hr_plan, users, apply_as, interviewers, to_hr_round):
    application = apply_as(users["candidate"], plan_job)
    return to_hr_round(application, interviewers=interviewers[:2])


def test_moving_to_hr_round_has_hira_offer_hr_slots(at_hr, users, hr_plan):
    interview = at_hr.interviews.get(round=hr_plan)
    assert interview.status == "pending"
    slots = list(interview.slots.filter(status=SlotStatus.OPEN))
    assert 3 <= len(slots) <= 5
    assert all(s.interviewer_ids == [str(users["hr"].id)] for s in slots)
    # the technical rounds are finished, nothing technical is still open
    assert not at_hr.interviews.filter(round__stage="technical", status__in=["pending", "scheduled"]).exists()


def test_technical_stage_uses_the_jobs_manager_and_tagged_interviewers(make_job, users, interviewers):
    job = make_job(title="Fresh Plan")
    technical = coordinator.get_plan(job).rounds.get(stage=RoundStage.TECHNICAL)
    assert {users["manager"], *interviewers} <= set(technical.pool.all())


def test_hr_round_slots_never_overlap_the_candidates_other_interview(at_hr, users, hr_plan, interviewers):
    """The candidate already has something booked: HIRA never offers that time for the HR round."""
    interview = at_hr.interviews.get(round=hr_plan)
    taken = interview.slots.filter(status=SlotStatus.OPEN).order_by("starts_at").first()
    coordinator.cancel(interview, reason="test")
    other_round = InterviewRound.objects.get(plan=hr_plan.plan, order=1)
    busy = Interview.objects.create(application=at_hr, round=other_round)
    with claims_people(busy, [str(interviewers[0].id)], taken.starts_at, taken.ends_at):
        fresh = Interview.objects.create(application=at_hr, round=hr_plan)
        coordinator.propose(fresh, silent=True)
        offered = list(fresh.slots.filter(status=SlotStatus.OPEN))
        assert offered and all(s.starts_at >= taken.ends_at or s.ends_at <= taken.starts_at for s in offered)


class claims_people:  # noqa: N801  (a tiny context manager for one booked claim)
    def __init__(self, interview, interviewer_ids, start, end):
        self.args = (interview, interviewer_ids, start, end)

    def __enter__(self):
        interview, ids, start, end = self.args
        coordinator._occupy(interview, start, end, ids, by="manual")
        return self

    def __exit__(self, *exc):
        claims.release(self.args[0])


def test_one_hr_person_cannot_hold_two_hr_rounds_at_once(
    at_hr, users, hr_plan, plan_job, apply_as, make_user, interviewers, to_hr_round
):
    from accounts.models import Role

    second = to_hr_round(apply_as(make_user(Role.CANDIDATE), plan_job), interviewers=interviewers[2:4])
    day = today_ist(timezone.now()) + timedelta(days=3)
    while day.isoweekday() > 5:
        day += timedelta(days=1)
    start = datetime.combine(day, time(11, 0), tzinfo=IST)
    hr = users["hr"]
    coordinator.schedule_manually(at_hr, hr_plan, start, [hr.id], hr)
    with pytest.raises(claims.SlotTaken):
        coordinator.schedule_manually(second, hr_plan, start + timedelta(minutes=15), [hr.id], hr)


def test_only_hr_schedules_the_hr_round_and_only_the_recruiter_the_technical(at_hr, users, client_for):
    assert client_for("recruiter").post(f"/api/applications/{at_hr.id}/interviews/propose").status_code == 403
    assert client_for("hr").post(f"/api/applications/{at_hr.id}/interviews/propose").status_code in (200, 400)


def test_outcome_only_after_the_hr_round_and_only_by_hr(at_hr, users, hr_plan, run_round):
    url = f"/api/applications/{at_hr.id}/hr-outcome"
    body = {"outcome": "passed", "confirm": True}
    assert as_user(users["hr"]).post(url, body, format="json").status_code == 400  # not held yet
    assert as_user(users["recruiter"]).post(url, body, format="json").status_code == 403
    for open_ in at_hr.interviews.filter(round=hr_plan, status__in=["pending", "scheduled"]):
        coordinator.cancel(open_, reason="test")
    run_round(at_hr, hr_plan, [users["hr"]])
    assert (
        as_user(users["hr"]).post(url, {"outcome": "maybe", "confirm": True}, format="json").status_code
        == 400
    )
    assert as_user(users["hr"]).post(url, {"outcome": "passed"}, format="json").status_code == 400  # confirm
    ok = as_user(users["hr"]).post(
        url, {"outcome": "not_passed", "note": "Notice period too long", "confirm": True}, format="json"
    )
    assert ok.status_code == 200
    at_hr.refresh_from_db()
    assert at_hr.hr_outcome == "not_passed" and at_hr.hr_outcome_by == users["hr"]
    offer = as_user(users["hr"]).post(f"/api/applications/{at_hr.id}/offers", {}, format="json")
    assert offer.status_code == 400  # no offer without a passed HR round


def test_record_outcome_service_guards_the_stage(application, users):
    with pytest.raises(Exception, match="HR round"):
        hr_round.record_outcome(application, users["hr"], outcome="passed")


def test_real_meeting_links_replace_the_placeholder(at_hr, users, hr_plan):
    interview = at_hr.interviews.get(round=hr_plan)
    slot = interview.slots.filter(status=SlotStatus.OPEN).order_by("starts_at").first()
    coordinator.confirm(interview, slot.id, silent=True)
    interview.refresh_from_db()
    assert coordinator.is_placeholder_link(interview.meeting_link)
    url = f"/api/interviews/{interview.id}/link"
    hr = as_user(users["hr"])
    assert (
        hr.post(url, {"meeting_link": "http://meet.google.com/abc-defg-hij"}, format="json").status_code
        == 400
    )
    assert hr.post(url, {"meeting_link": "https://evil.example/meet"}, format="json").status_code == 400
    assert (
        as_user(users["recruiter"])
        .post(url, {"meeting_link": "https://meet.google.com/abc"}, format="json")
        .status_code
        == 403
    )
    ok = hr.post(url, {"meeting_link": "https://meet.google.com/abc-defg-hij"}, format="json")
    assert ok.status_code == 200 and ok.data["meeting_link"] == "https://meet.google.com/abc-defg-hij"
    mail = EmailOutbox.objects.filter(to_email=users["candidate"].email, kind="interview_scheduled").latest(
        "created_at"
    )
    assert "meet.google.com/abc-defg-hij" in mail.body and "link added" in mail.subject
    teams = hr.post(url, {"meeting_link": "https://teams.microsoft.com/l/meetup-join/xyz"}, format="json")
    assert teams.status_code == 200


def test_hira_logs_hr_rounds_and_the_briefing_counts_the_new_events(at_hr, users, hr_plan):
    interview = at_hr.interviews.get(round=hr_plan)
    slot = interview.slots.filter(status=SlotStatus.OPEN).order_by("starts_at").first()
    coordinator.confirm(interview, slot.id, silent=True)
    assert HiraActivity.objects.filter(action="hr_round_scheduled", interview=interview).exists()
    activity.log("assignment_sent", application=at_hr)
    briefing = activity.briefing(users["hr"])
    assert "scheduled 1 HR round" in briefing["message"] and "sent 2 assignments" in briefing["message"]
    assert briefing["counts"]["hr_round_scheduled"] == 1


def test_short_answers_waiting_for_review_are_the_recruiters_needs_you(application, users):
    from tests.conftest import finish_assignment

    move_application(application, "shortlisted", users["recruiter"], silent=True)
    attempt = finish_assignment(application, percent_answers={"q7": "processes share memory"})
    assert attempt.status == "submitted"
    items = activity.needs_you(users["recruiter"])
    assert [i.action for i in items] == ["assignment_review"]
    assert "short-answer review" in activity.briefing(users["recruiter"])["message"]
    assert activity.needs_you(users["hr"]) == []
