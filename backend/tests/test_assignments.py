"""Assignment round (Prompt 2, D-89 to D-91): templates, send with a window, signed single-use link,
timer and automatic submission, one attempt, scoring, keyword marking with the recruiter's override,
the analysis numbers, integrity signals and privacy between candidates."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from applications.services import apply_to_job, move_application
from assessments import services
from assessments.models import AssignmentAttempt, AssignmentTemplate, JobAssignment
from core.models import AuditLog
from hira.models import HiraActivity
from notifications.models import EmailOutbox

pytestmark = pytest.mark.django_db


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def configured(open_job):
    template = AssignmentTemplate.objects.get(slug="sql-data")
    JobAssignment.objects.create(job=open_job, template=template, duration_minutes=30, pass_percent=60)
    return open_job


@pytest.fixture
def shortlisted(application, configured):
    move_application(application, "shortlisted", application.job.created_by, silent=True)
    return application


def send(client, app, **window):
    tomorrow = (timezone.now() + timedelta(days=1)).date().isoformat()
    body = {"date": tomorrow, "start": "10:00", "end": "18:00", "confirm": True, **window}
    return client.post(f"/api/applications/{app.id}/assignment/send", body, format="json")


def open_now(attempt, minutes_left=600):
    now = timezone.now()
    AssignmentAttempt.objects.filter(pk=attempt.pk).update(
        window_start=now - timedelta(minutes=1), window_end=now + timedelta(minutes=minutes_left)
    )
    attempt.refresh_from_db()
    return attempt


def link(attempt):
    return f"/api/assignment/{services.issue_link(attempt)}"


ANSWERS = {  # sql-data: q1 HAVING, q2 LEFT JOIN, q3 COUNT/SUM/AVG, q4 no salary, q5 unique non-null
    "q1": 1,
    "q2": 2,
    "q3": [0, 2, 3],
    "q4": 0,  # wrong
    "q5": 1,
    "q6": "An index makes reads faster but costs storage.",  # 3 of 4 keywords: faster, read, storage
    "q7": "SELECT d.name, COUNT(*) FROM departments d JOIN employees e ON e.department_id = d.id "
    "GROUP BY d.name ORDER BY 2 DESC",
}


# ---------------------------------------------------------------- templates and config
def test_templates_are_seeded_with_5_to_10_questions_and_answers_only_for_staff(client_for):
    data = client_for("recruiter").get("/api/assignment-templates").data["results"]
    assert {t["kind"] for t in data} >= {"aptitude", "coding", "sql", "domain"}
    for template in data:
        assert 5 <= template["question_count"] <= 10
        kinds = {q["kind"] for q in template["questions"]}
        assert {"mcq", "short"} <= kinds or {"mcq", "msq"} <= kinds
    assert client_for("candidate").get("/api/assignment-templates").status_code == 403
    assert client_for("manager").get("/api/assignment-templates").status_code == 403


def test_job_config_pass_mark_and_scope(client_for, open_job, make_job, make_user):
    template = AssignmentTemplate.objects.get(slug="coding-concepts")
    url = f"/api/jobs/{open_job.id}/assignment"
    recruiter = client_for("recruiter")
    assert (
        recruiter.put(url, {"template_id": str(template.id), "pass_percent": 0}, format="json").status_code
        == 400
    )
    ok = recruiter.put(url, {"template_id": str(template.id), "pass_percent": 70}, format="json")
    assert ok.status_code == 200 and ok.data["config"]["pass_percent"] == 70
    assert client_for("manager").get(url).data["config"]["template"]["slug"] == "coding-concepts"
    assert client_for("manager").put(url, {"template_id": str(template.id)}, format="json").status_code == 403
    other = make_job(owner=make_user(Role.RECRUITER), title="Not yours")
    assert recruiter.get(f"/api/jobs/{other.id}/assignment").status_code == 404
    assert AuditLog.objects.filter(action="assignments.configured").exists()


# ---------------------------------------------------------------- sending
def test_send_moves_to_assignment_emails_the_window_and_logs_hira(client_for, shortlisted, users):
    recruiter = client_for("recruiter")
    unconfirmed = recruiter.post(f"/api/applications/{shortlisted.id}/assignment/send", {}, format="json")
    assert unconfirmed.status_code == 400 and "confirm" in unconfirmed.data
    assert send(recruiter, shortlisted, end="10:15").status_code == 400  # shorter than 30 minutes
    response = send(recruiter, shortlisted)
    assert response.status_code == 201, response.data
    shortlisted.refresh_from_db()
    assert shortlisted.status == "assignment"
    mail = EmailOutbox.objects.get(to_email=users["candidate"].email, kind="assignment_link")
    assert "Your assignment will be available on" in mail.body and "from 10:00 to 18:00" in mail.body
    assert "/assignment/" in mail.body  # the signed link is only in the email
    assert HiraActivity.objects.filter(action="assignment_sent", application=shortlisted).exists()
    assert send(recruiter, shortlisted).status_code == 400  # one attempt only


def test_only_the_jobs_recruiter_sends_and_never_before_shortlisting(
    client_for, application, configured, make_user
):
    assert send(client_for("recruiter"), application).status_code == 400  # still Applied
    move_application(application, "shortlisted", application.job.created_by, silent=True)
    assert send(client_for("hr"), application).status_code == 403  # not HR's job or stage
    assert send(client_for("manager"), application).status_code == 403
    assert send(client_for("candidate"), application).status_code == 403
    assert send(as_user(make_user(Role.RECRUITER)), application).status_code == 404


def test_without_a_template_the_job_cannot_send(client_for, application):
    move_application(application, "shortlisted", application.job.created_by, silent=True)
    response = send(client_for("recruiter"), application)
    assert response.status_code == 400 and "template" in str(response.data)


def test_the_template_can_be_picked_in_the_send_window(client_for, application):
    """No template on the job: the recruiter picks one in the Send assignment window; it becomes the job's."""
    move_application(application, "shortlisted", application.job.created_by, silent=True)
    template = AssignmentTemplate.objects.get(slug="sql-data")
    response = send(client_for("recruiter"), application, template_id=str(template.id))
    assert response.status_code == 201, response.data
    config = JobAssignment.objects.get(job=application.job)
    assert config.template == template and config.pass_percent == 60
    assert config.duration_minutes == template.duration_minutes
    attempt = AssignmentAttempt.objects.get(application=application)
    assert attempt.template == template


def test_a_bad_or_unknown_template_in_the_send_window_changes_nothing(client_for, application):
    move_application(application, "shortlisted", application.job.created_by, silent=True)
    for bad in ("not-a-uuid", "00000000-0000-0000-0000-000000000000"):
        response = send(client_for("recruiter"), application, template_id=bad)
        assert response.status_code == 400 and "template_id" in response.data
    assert not JobAssignment.objects.filter(job=application.job).exists()
    assert not AssignmentAttempt.objects.filter(application=application).exists()


def test_a_bad_window_does_not_change_the_jobs_template(client_for, shortlisted):
    other = AssignmentTemplate.objects.exclude(slug="sql-data").filter(active=True).first()
    yesterday = (timezone.now() - timedelta(days=1)).date().isoformat()
    response = send(client_for("recruiter"), shortlisted, template_id=str(other.id), date=yesterday)
    assert response.status_code == 400
    assert JobAssignment.objects.get(job=shortlisted.job).template.slug == "sql-data"


# ---------------------------------------------------------------- the link
def test_link_opens_only_inside_the_window(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = shortlisted.assignment_attempt
    anon = APIClient()
    page = anon.get(link(attempt)).data
    assert page["state"] == "before" and "questions" not in page
    assert anon.post(f"{link(attempt)}/start", {"confirm": True}, format="json").status_code == 400
    AssignmentAttempt.objects.filter(pk=attempt.pk).update(
        window_start=timezone.now() - timedelta(hours=3), window_end=timezone.now() - timedelta(minutes=1)
    )
    assert anon.get(link(attempt)).data["state"] == "missed"
    assert anon.post(f"{link(attempt)}/start", {"confirm": True}, format="json").status_code == 400


def test_tampered_links_are_refused(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    good = services.issue_link(shortlisted.assignment_attempt)
    assert APIClient().get(f"/api/assignment/{good[:-3]}xyz").status_code == 400


def test_the_link_is_single_use_and_one_attempt_only(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = open_now(shortlisted.assignment_attempt)
    first, second = APIClient(), APIClient()
    started = first.post(f"{link(attempt)}/start", {"confirm": True}, format="json")
    assert started.status_code == 200 and started.data["key"] and started.data["questions"]
    assert all("answer" not in q and "keywords" not in q for q in started.data["questions"])
    again = second.post(f"{link(attempt)}/start", {"confirm": True}, format="json")
    assert again.status_code == 409  # another browser cannot start a second attempt
    without_key = second.get(link(attempt)).data
    assert without_key["state"] == "in_progress" and "questions" not in without_key
    assert without_key["started_elsewhere"] is True
    assert second.post(f"{link(attempt)}/answers", {"answers": {"q1": 1}}, format="json").status_code == 409
    resumed = first.get(link(attempt), HTTP_X_ATTEMPT_KEY=started.data["key"]).data
    assert resumed["questions"] and resumed["deadline_at"]


def test_autosave_then_submit_scores_choices_and_keywords(client_for, shortlisted, users):
    send(client_for("recruiter"), shortlisted)
    attempt = open_now(shortlisted.assignment_attempt)
    anon = APIClient()
    key = anon.post(f"{link(attempt)}/start", {"confirm": True}, format="json").data["key"]
    h = {"HTTP_X_ATTEMPT_KEY": key}
    saved = anon.post(
        f"{link(attempt)}/answers",
        {"answers": {"q1": 1}, "time_spent": {"q1": 40}, "tab_switches": 2, "pastes": {"q7": 1}},
        format="json",
        **h,
    )
    assert saved.status_code == 200 and saved.data["answers"]["q1"] == 1
    assert (
        anon.post(f"{link(attempt)}/answers", {"answers": {"q1": 9}}, format="json", **h).status_code == 400
    )
    done = anon.post(
        f"{link(attempt)}/submit", {"answers": ANSWERS, "time_spent": {"q2": 30}}, format="json", **h
    )
    assert done.status_code == 200 and done.data["state"] == "submitted" and "questions" not in done.data
    attempt.refresh_from_db()
    marks = {k: Decimal(v) for k, v in attempt.auto_marks.items()}
    assert (
        marks["q1"] == 2 and marks["q2"] == 2 and marks["q3"] == 3 and marks["q4"] == 0 and marks["q5"] == 2
    )
    assert marks["q6"] == 3  # 3 of 4 keywords, of 4 marks, rounded down to halves
    assert marks["q7"] == 6  # select, join, group by, count, order by and desc: all six keywords
    assert attempt.tab_switches == 2 and attempt.paste_events == 1
    # Seconds per question can never exceed the time that has actually passed (here: almost none).
    assert set(attempt.time_spent) == {"q1", "q2"} and all(v <= 5 for v in attempt.time_spent.values())
    assert services.pending_review(attempt) == ["q6", "q7"]
    assert anon.post(f"{link(attempt)}/answers", {"answers": {"q1": 0}}, format="json", **h).data[
        "state"
    ] == ("submitted")
    assert HiraActivity.objects.filter(action="assignment_auto_scored", application=shortlisted).exists()
    assert HiraActivity.objects.filter(action="assignment_review", application=shortlisted).exists()
    assert EmailOutbox.objects.filter(to_email=users["recruiter"].email, kind="assignment_submitted").exists()


def test_time_runs_out_on_the_server_and_the_attempt_submits_itself(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = open_now(shortlisted.assignment_attempt)
    anon = APIClient()
    key = anon.post(f"{link(attempt)}/start", {"confirm": True}, format="json").data["key"]
    anon.post(f"{link(attempt)}/answers", {"answers": {"q1": 1}}, format="json", HTTP_X_ATTEMPT_KEY=key)
    attempt.refresh_from_db()
    assert attempt.deadline_at == attempt.started_at + timedelta(minutes=30)
    later = attempt.deadline_at + timedelta(minutes=2)
    services.save_answers(attempt, key, {"answers": {"q2": 2}}, now=later)  # too late: submitted as it stood
    attempt.refresh_from_db()
    assert attempt.status == "submitted" and attempt.auto_submitted is True
    assert attempt.submitted_at == attempt.deadline_at and "q2" not in services.load_answers(attempt)


def test_the_tick_submits_overdue_attempts_and_closes_unused_windows(
    client_for, shortlisted, open_job, make_user, pdf_bytes
):
    send(client_for("recruiter"), shortlisted)
    attempt = open_now(shortlisted.assignment_attempt)
    services.start(attempt)
    attempt.refresh_from_db()
    other = apply_to_job(candidate=make_user(Role.CANDIDATE), job=open_job, filename="b.pdf", data=pdf_bytes)
    move_application(other, "shortlisted", open_job.created_by, silent=True)
    send(client_for("recruiter"), other)
    unused = other.assignment_attempt
    assert services.tick(attempt.deadline_at + timedelta(minutes=1)) >= 1
    services.tick(unused.window_end + timedelta(minutes=1))
    attempt.refresh_from_db()
    unused.refresh_from_db()
    assert attempt.status == "submitted" and attempt.auto_submitted
    assert unused.status == "missed"


def test_deadline_never_passes_the_window_end(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = open_now(shortlisted.assignment_attempt, minutes_left=10)
    services.start(attempt)
    attempt.refresh_from_db()
    assert attempt.deadline_at == attempt.window_end


# ---------------------------------------------------------------- review, analysis and the stage move
def _submitted(app, answers):
    attempt = open_now(app.assignment_attempt)
    key = services.start(attempt)
    attempt.refresh_from_db()
    later = attempt.started_at + timedelta(minutes=10)
    services.submit(
        attempt, key, {"answers": answers, "time_spent": {"q1": 30, "q7": 400}, "tab_switches": 1}, now=later
    )
    attempt.refresh_from_db()
    return attempt


def test_review_overrides_keyword_marks_and_updates_the_total(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = _submitted(shortlisted, ANSWERS)
    before = attempt.percent
    url = f"/api/applications/{shortlisted.id}/assignment/review"
    recruiter = client_for("recruiter")
    assert recruiter.post(url, {"marks": {"q1": 2}}, format="json").status_code == 400  # not a short answer
    assert recruiter.post(url, {"marks": {"q6": 5}}, format="json").status_code == 400  # above the marks
    assert recruiter.post(url, {"marks": {"q6": 1.25}}, format="json").status_code == 400  # half steps
    assert client_for("manager").post(url, {"marks": {"q6": 4}}, format="json").status_code == 403
    ok = recruiter.post(url, {"marks": {"q6": 4, "q7": 6}}, format="json")
    assert ok.status_code == 200 and ok.data["pending_review"] == 0
    attempt.refresh_from_db()
    assert attempt.percent > before and attempt.review_marks["q6"]["marks"] == "4"
    assert AuditLog.objects.filter(action="assignments.reviewed").exists()


def test_analysis_numbers_rank_percentile_sections_and_signals(client_for, configured, make_user, pdf_bytes):
    """Three candidates on a fixture: the numbers are exact."""
    recruiter = client_for("recruiter")
    apps = []
    for n, answers in enumerate(
        [
            ANSWERS,  # strong
            {"q1": 1, "q2": 0, "q3": [0], "q4": 2, "q5": 0},  # q1 and q4 right: 4 marks
            {},  # nothing answered
        ]
    ):
        app = apply_to_job(
            candidate=make_user(Role.CANDIDATE, name=f"Cand {n}"),
            job=configured,
            filename="c.pdf",
            data=pdf_bytes,
        )
        move_application(app, "shortlisted", configured.created_by, silent=True)
        send(recruiter, app)
        _submitted(app, answers)
        apps.append(app)
    data = recruiter.get(f"/api/applications/{apps[1].id}/assignment").data
    assert data["score"] == 4.0 and data["max_score"] == 21.0 and data["percent"] == 19.0
    assert data["comparison"] == {"submitted": 3, "rank": 2, "percentile": 50.0}
    sections = {s["section"]: s for s in data["sections"]}
    assert sections["Querying"] == {"section": "Querying", "score": 4.0, "max": 7.0, "percent": 57.1}
    assert data["passed"] is False and data["pass_percent"] == 60
    assert data["signals"]["tab_switches"] == 1 and "not proof" in data["signals"]["note"]
    q7 = next(q for q in data["questions"] if q["id"] == "q7")
    assert q7["seconds"] == 400 and q7["answer_given"] is None
    top = recruiter.get(f"/api/applications/{apps[0].id}/assignment").data
    assert (
        top["comparison"]["rank"] == 1
        and top["comparison"]["percentile"] == 100.0
        and top["can_move"] is True
    )
    last = recruiter.get(f"/api/applications/{apps[2].id}/assignment").data
    assert last["percent"] == 0.0 and last["comparison"]["percentile"] == 0.0
    assert top["fit"] is not None  # the week 2 fit explanation sits beside it
    results = recruiter.get(f"/api/jobs/{configured.id}/assignment").data["results"]
    assert [r["application"] for r in results] == [str(a.id) for a in apps]  # best first


def test_candidates_never_see_scores_or_other_candidates(
    client_for, shortlisted, configured, make_user, pdf_bytes
):
    send(client_for("recruiter"), shortlisted)
    _submitted(shortlisted, ANSWERS)
    rival = apply_to_job(
        candidate=make_user(Role.CANDIDATE), job=configured, filename="r.pdf", data=pdf_bytes
    )
    move_application(rival, "shortlisted", configured.created_by, silent=True)
    send(client_for("recruiter"), rival)
    candidate = client_for("candidate")
    mine = candidate.get(f"/api/applications/{shortlisted.id}").data
    assert mine["assignment"]["state"] == "submitted" and "percent" not in str(mine["assignment"])
    assert candidate.get(f"/api/applications/{rival.id}").status_code == 404
    assert candidate.get(f"/api/applications/{shortlisted.id}/assignment").status_code == 403
    assert candidate.get(f"/api/jobs/{configured.id}/assignment").status_code == 403
    page = APIClient().get(link(shortlisted.assignment_attempt)).data
    assert "percent" not in page and "score" not in page and "answers" not in page


def test_answers_are_encrypted_at_rest(client_for, shortlisted):
    send(client_for("recruiter"), shortlisted)
    attempt = _submitted(shortlisted, ANSWERS)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT answers FROM assessments_assignmentattempt WHERE id = %s",
            [attempt.id.hex if connection.vendor == "sqlite" else attempt.id],
        )
        raw = cursor.fetchone()[0]
    assert raw.startswith("v1:") and "index" not in raw


def test_blind_analysis_redacts_text_answers(client_for, shortlisted, users):
    send(client_for("recruiter"), shortlisted)
    _submitted(
        shortlisted, {**ANSWERS, "q6": f"I am {users['candidate'].full_name}; an index makes reads faster."}
    )
    data = client_for("recruiter").get(f"/api/applications/{shortlisted.id}/assignment").data
    assert data["blind"] is True and data["candidate"].startswith("Candidate #")
    q6 = next(q for q in data["questions"] if q["id"] == "q6")
    assert users["candidate"].full_name not in q6["answer_given"]


def test_move_to_technical_only_after_the_assignment_is_finished(client_for, shortlisted):
    recruiter = client_for("recruiter")
    send(recruiter, shortlisted)
    url = f"/api/applications/{shortlisted.id}/status"
    assert recruiter.post(url, {"status": "technical", "confirm": True}, format="json").status_code == 400
    _submitted(shortlisted, ANSWERS)
    assert recruiter.post(url, {"status": "technical", "confirm": True}, format="json").status_code == 200
