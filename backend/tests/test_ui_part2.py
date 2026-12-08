"""UI Part 2 (D-156): two read-only endpoints and two read-only filters for the new front-end sections."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from applications.models import Application, ApplicationEvent
from applications.models import ApplicationStatus as S
from jobs.models import EmploymentType, JobStatus
from org.models import JobLevel


@pytest.fixture
def jobs(make_job, org):
    intern_level = JobLevel.objects.create(name="Intern", rank=10)
    intern = make_job(title="Data Intern", department=org["department2"])
    intern.level = intern_level
    intern.employment_type = EmploymentType.INTERNSHIP
    intern.save()
    old = make_job(title="Old Opening")
    old.published_at = timezone.now() - timedelta(days=30)
    old.save()
    return {
        "backend": make_job(title="Backend Engineer"),
        "intern": intern,
        "old": old,
        "draft": make_job(title="Secret Draft", status=JobStatus.DRAFT),
        "closed": make_job(title="Old Closed", status=JobStatus.CLOSED),
    }


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def slugs(resp):
    return {j["slug"] for j in resp.data["results"]}


def test_public_stats_counts_only_public_jobs(client_for, jobs):
    data = client_for("anonymous").get("/api/public/stats").data
    assert data["open_roles"] == 3
    assert data["new_this_week"] == 2
    assert data["companies_hiring"] >= 1
    assert data["median_days_to_hire"] is None and data["hires_counted"] == 0
    depts = {d["name"]: d["open_roles"] for d in data["departments"]}
    assert depts == {"Engineering": 2, "Sales": 1}
    assert "Secret Draft" not in str(data)


def test_public_stats_median_days_to_hire(client_for, jobs, users):
    app = Application.objects.create(job=jobs["backend"], candidate=users["candidate"], status=S.HIRED)
    Application.objects.filter(pk=app.pk).update(created_at=timezone.now() - timedelta(days=20))
    event = ApplicationEvent.objects.create(application=app, from_status=S.ONBOARDING, to_status=S.HIRED)
    ApplicationEvent.objects.filter(pk=event.pk).update(created_at=timezone.now() - timedelta(days=4))
    data = client_for("anonymous").get("/api/public/stats").data
    assert data["hires_counted"] == 1
    assert data["median_days_to_hire"] == pytest.approx(16.0, abs=0.1)


@pytest.mark.parametrize(
    "query,expected",
    [
        ("employment_type=internship", {"intern"}),
        ("employment_type=full_time", {"backend", "old"}),
        ("level=Intern", {"intern"}),
        ("level=Intern,Senior", {"intern", "backend", "old"}),
        ("level=Nobody", set()),
    ],
)
def test_path_filters(client_for, jobs, query, expected):
    resp = client_for("anonymous").get(f"/api/public/jobs?{query}")
    assert resp.status_code == 200
    assert slugs(resp) == {jobs[k].slug for k in expected}


def test_unknown_employment_type_is_rejected(client_for, jobs):
    assert client_for("anonymous").get("/api/public/jobs?employment_type=gig").status_code == 400


@pytest.mark.django_db
def test_team_days_follow_the_team_scope(team):
    boss, me, hr, junior = team["boss"], team["me"], team["hr"], team["junior"]
    data = as_user(boss.user).get("/api/attendance/team/days").data
    names = {m["name"] for m in data["members"]}
    assert me.name in names and junior.name not in names and boss.name not in names
    mine = next(m for m in data["members"] if m["name"] == me.name)
    assert mine["today"] in {"checked_in", "remote", "on_leave", "off", "not_checked_in", "unknown"}
    assert all(set(d) == {"date", "status", "mode"} for d in mine["days"])
    assert as_user(me.user).get("/api/attendance/team/days").data["members"] == []
    everyone = as_user(hr.user).get("/api/attendance/team/days").data
    assert everyone["scope"] == "all" and len(everyone["members"]) >= 7


@pytest.mark.django_db
def test_team_days_month_must_be_valid(team):
    resp = as_user(team["boss"].user).get("/api/attendance/team/days?month=nope")
    assert resp.status_code == 400
