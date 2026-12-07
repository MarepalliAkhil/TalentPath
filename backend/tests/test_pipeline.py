"""Prompt 2 pipeline (D-88): stage order, who moves which stage, confirm=true, audit, emails, bell
and live updates for every transition."""

import pytest

from applications.models import ApplicationNote
from applications.services import apply_to_job, move_application
from core.models import AuditLog
from notifications.models import EmailOutbox, Notification

ACTIVE = ["applied", "shortlisted", "assignment", "technical", "selected", "hr_round", "offer", "onboarding"]


@pytest.fixture
def pushes(monkeypatch):
    sent = []
    monkeypatch.setattr(
        "applications.services.push_realtime", lambda user_id, payload: sent.append((str(user_id), payload))
    )
    return sent


def status(client, app, to, confirm=True, **extra):
    body = {"status": to, **extra}
    if confirm is not False:
        body["confirm"] = confirm
    return client.post(f"/api/applications/{app.id}/status", body, format="json")


def test_order_is_enforced_and_nothing_is_skipped(client_for, application):
    client = client_for("recruiter")
    for target in ("technical", "selected", "hr_round", "hired", "applied"):
        assert status(client, application, target).status_code in (400, 403), target
    assert status(client, application, "withdrawn").status_code == 400  # candidate only
    assert status(client, application, "shortlisted").status_code == 200
    assert status(client, application, "applied").status_code == 400  # no going back
    assert status(client, application, "technical").status_code == 400  # Assignment comes first


def test_every_move_needs_an_explicit_confirm(client_for, application):
    client = client_for("recruiter")
    resp = status(client, application, "shortlisted", confirm=False)
    assert resp.status_code == 400 and "confirm" in resp.data
    application.refresh_from_db()
    assert application.status == "applied"
    assert status(client, application, "shortlisted", confirm="false").status_code == 400
    assert status(client, application, "shortlisted").status_code == 200


def test_stages_with_their_own_button_are_refused_on_the_generic_move(client_for, application):
    client = client_for("recruiter")
    status(client, application, "shortlisted")
    resp = status(client, application, "assignment")
    assert resp.status_code == 400 and "Send assignment" in str(resp.data)


def test_recruiter_controls_until_selected_and_hr_after(client_for, application, users, to_hr_round):
    recruiter, hr, manager = client_for("recruiter"), client_for("hr"), client_for("manager")
    assert status(hr, application, "shortlisted").status_code == 403  # the job's recruiter moves early stages
    assert status(manager, application, "shortlisted").status_code == 403  # policy: managers never move
    assert status(recruiter, application, "shortlisted").status_code == 200
    to_hr_round(application)
    application.refresh_from_db()
    assert application.status == "hr_round"
    assert status(recruiter, application, "rejected", reason="other").status_code == 403  # HR's stage now
    assert status(hr, application, "rejected", reason="interview_outcome").status_code == 200


def _send(client, application, **window):
    from datetime import timedelta

    from django.utils import timezone

    tomorrow = (timezone.now() + timedelta(days=1)).date().isoformat()
    body = {"date": tomorrow, "start": "10:00", "end": "18:00", "confirm": True, **window}
    return client.post(f"/api/applications/{application.id}/assignment/send", body, format="json")


def _take(application, *, answers=None):
    """Open the window now and take the assignment through the public link endpoints."""
    from datetime import timedelta

    from django.utils import timezone
    from rest_framework.test import APIClient

    from assessments import services as assessments
    from assessments.models import AssignmentAttempt

    attempt = AssignmentAttempt.objects.get(application=application)
    AssignmentAttempt.objects.filter(pk=attempt.pk).update(window_start=timezone.now() - timedelta(minutes=1))
    token = assessments.issue_link(attempt)
    anon = APIClient()
    started = anon.post(f"/api/assignment/{token}/start", {"confirm": True}, format="json")
    assert started.status_code == 200, started.data
    key = started.data["key"]
    answers = answers or {q["id"]: q["answer"][0] for q in attempt.questions if q["kind"] == "mcq"}
    done = anon.post(
        f"/api/assignment/{token}/submit", {"answers": answers}, format="json", HTTP_X_ATTEMPT_KEY=key
    )
    assert done.status_code == 200 and done.data["state"] == "submitted"


def test_preconditions_assignment_finished_and_feedback_complete(client_for, application, users):
    from assessments.models import AssignmentTemplate, JobAssignment

    client = client_for("recruiter")
    status(client, application, "shortlisted")
    JobAssignment.objects.create(job=application.job, template=AssignmentTemplate.objects.first())
    assert _send(client, application).status_code == 201
    resp = status(client, application, "technical")
    assert resp.status_code == 400 and "assignment is not finished" in str(resp.data)
    _take(application)
    assert status(client, application, "technical").status_code == 200
    resp = status(client, application, "selected")
    assert resp.status_code == 400 and "feedback" in str(resp.data)


def test_reject_needs_a_reason_and_the_reason_stays_internal(client_for, application, users):
    client = client_for("recruiter")
    assert status(client, application, "rejected").status_code == 400
    assert status(client, application, "rejected", reason="bad").status_code == 400
    ok = status(client, application, "rejected", reason="skills_gap", note="Needs more SQL depth")
    assert ok.status_code == 200 and ok.data["rejection_reason"] == "Required skills not shown"
    application.refresh_from_db()
    assert application.rejection_note == "Needs more SQL depth"
    candidate_view = client_for("candidate").get(f"/api/applications/{application.id}").data
    assert "skills_gap" not in str(candidate_view) and "SQL depth" not in str(candidate_view)
    assert candidate_view["status_label"] == "Not progressing"


def test_rejection_message_is_kind_short_and_suggests_jobs(application, users, make_job):
    other = make_job(title="Platform Engineer", required=("python",), nice=())
    move_application(application, "rejected", users["recruiter"], reason="stronger_fit")
    note = Notification.objects.filter(user=users["candidate"], kind="application_status").latest(
        "created_at"
    )
    assert "Thank you for applying" in note.body and other.title in note.body
    for word in ("score", "fit", "band", "reason", "stronger", "skills_gap", "%"):
        assert word not in note.body.lower()
    assert len(note.body) < 400
    assert EmailOutbox.objects.filter(to_email=users["candidate"].email, subject=note.title).exists()


@pytest.mark.parametrize("stage", ACTIVE)
def test_only_the_candidate_can_withdraw_at_every_active_stage(client_for, application, stage, users):
    from applications.models import Application

    Application.objects.filter(pk=application.pk).update(status=stage)
    assert client_for("recruiter").post(f"/api/applications/{application.id}/withdraw").status_code == 403
    assert client_for("hr").post(f"/api/applications/{application.id}/withdraw").status_code == 403
    assert client_for("candidate").post(f"/api/applications/{application.id}/withdraw").status_code == 200
    application.refresh_from_db()
    assert application.status == "withdrawn"


def test_employees_cannot_withdraw_after_joining(client_for, application):
    from applications.models import Application

    Application.objects.filter(pk=application.pk).update(status="hired")
    assert client_for("candidate").post(f"/api/applications/{application.id}/withdraw").status_code == 400


def test_role_scoping_on_board_and_moves(client_for, application, make_user, make_job, pdf_bytes):
    foreign = make_job(owner=make_user("recruiter"), manager=make_user("manager"), title="Elsewhere")
    foreign_app = apply_to_job(
        candidate=make_user("candidate"), job=foreign, filename="c.pdf", data=pdf_bytes
    )
    recruiter, manager, hr = client_for("recruiter"), client_for("manager"), client_for("hr")
    assert recruiter.get(f"/api/jobs/{application.job_id}/board").status_code == 200
    assert recruiter.get(f"/api/jobs/{foreign.id}/board").status_code == 404
    assert status(recruiter, foreign_app, "shortlisted").status_code == 404
    assert manager.get(f"/api/jobs/{application.job_id}/board").status_code == 200
    assert manager.get(f"/api/jobs/{foreign.id}/board").status_code == 404
    assert status(manager, application, "shortlisted").status_code == 403
    assert hr.get(f"/api/jobs/{foreign.id}/board").status_code == 200
    assert status(hr, foreign_app, "shortlisted").status_code == 403  # not HR's stage, not HR's job


def test_board_shape(client_for, application):
    board = client_for("recruiter").get(f"/api/jobs/{application.job_id}/board").data
    assert [c["status"] for c in board["columns"]] == [*ACTIVE, "hired", "rejected", "withdrawn"]
    targets = {c["status"]: c["drop_target"] for c in board["columns"]}
    assert targets["shortlisted"] is True and targets["assignment"] is False and targets["hired"] is False
    assert board["transitions"]["applied"] == ["shortlisted", "rejected"]
    assert board["transitions"]["shortlisted"] == ["rejected"]  # Assignment has its own button
    assert {r["value"] for r in board["rejection_reasons"]} >= {"skills_gap", "other"}
    card = board["columns"][0]["cards"][0]
    assert card["allowed_transitions"] == ["shortlisted", "rejected"]
    assert [a["label"] for a in card["actions"]] == ["Shortlist", "Reject"]
    manager_card = (
        client_for("manager").get(f"/api/jobs/{application.job_id}/board").data["columns"][0]["cards"][0]
    )
    assert manager_card["allowed_transitions"] == [] and manager_card["actions"] == []


def test_every_move_is_audited_and_pushed_live(client_for, application, users, pushes):
    status(client_for("recruiter"), application, "shortlisted")
    entry = AuditLog.objects.get(action="applications.status", target_id=str(application.id))
    assert entry.meta == {"old": "applied", "new": "shortlisted"}
    recipients = {uid for uid, _ in pushes}
    assert {str(users["recruiter"].id), str(users["manager"].id), str(users["hr"].id)} <= recipients
    assert str(users["candidate"].id) not in recipients
    assert pushes[0][1] == {
        "type": "board",
        "event": "moved",
        "job": str(application.job_id),
        "application": str(application.id),
        "status": "shortlisted",
    }


def test_full_journey_audits_emails_and_bells_every_transition(
    client_for, application, users, run_round, make_employee, hr_locations, django_capture_on_commit_callbacks
):
    """Applied to Employee through the real endpoints: one audit row per stage change, and the
    candidate gets an email and a bell for each one."""
    from datetime import timedelta

    from django.utils import timezone

    from applications.models import ApplicationEvent
    from assessments.models import AssignmentTemplate, JobAssignment
    from hr.models import OnboardingDocument
    from interviews import coordinator
    from interviews.models import InterviewRound, RoundStage
    from offers.models import Offer

    make_employee(users["manager"], designation="Engineering Manager")
    recruiter, hr, candidate = client_for("recruiter"), client_for("hr"), client_for("candidate")
    JobAssignment.objects.create(
        job=application.job, template=AssignmentTemplate.objects.get(slug="sql-data")
    )
    assert status(recruiter, application, "shortlisted").status_code == 200
    assert _send(recruiter, application).status_code == 201
    _take(application)
    assert status(recruiter, application, "technical").status_code == 200
    for row in coordinator.round_status(application, RoundStage.TECHNICAL):
        for open_ in application.interviews.filter(round=row["round"], status__in=["pending", "scheduled"]):
            coordinator.cancel(open_, reason="test")
        run_round(
            application,
            row["round"],
            list(row["round"].pool.order_by("id"))[: row["round"].interviewers_needed],
        )
    assert status(recruiter, application, "selected").status_code == 200
    plan = coordinator.get_plan(application.job)
    hr_round_ = plan.rounds.get(stage=RoundStage.HR)
    assert isinstance(hr_round_, InterviewRound)
    assert status(hr, application, "hr_round").status_code == 200
    for open_ in application.interviews.filter(round=hr_round_, status__in=["pending", "scheduled"]):
        coordinator.cancel(open_, reason="test")
    run_round(application, hr_round_, [users["hr"]])
    outcome = {"outcome": "passed", "note": "Good fit", "confirm": True}
    assert (
        hr.post(f"/api/applications/{application.id}/hr-outcome", outcome, format="json").status_code == 200
    )
    today = timezone.localdate()
    draft = hr.post(
        f"/api/applications/{application.id}/offers",
        {
            "designation": "Backend Engineer",
            "reporting_manager_id": str(users["manager"].id),
            "joining_date": (today + timedelta(days=20)).isoformat(),
            "expires_on": (today + timedelta(days=7)).isoformat(),
            "fixed_pay": 1200000,
            "variable_pay": 100000,
        },
        format="json",
    )
    assert draft.status_code == 201, draft.data
    offer_id = draft.data["id"]
    assert hr.post(f"/api/offers/{offer_id}/submit").status_code == 200
    assert client_for("manager").post(f"/api/offers/{offer_id}/approve").status_code == 200
    assert hr.post(f"/api/offers/{offer_id}/approve").status_code == 200
    assert hr.post(f"/api/offers/{offer_id}/send").status_code == 400  # confirm=true required
    assert hr.post(f"/api/offers/{offer_id}/send", {"confirm": True}, format="json").status_code == 200
    accept = {"typed_name": users["candidate"].full_name}
    assert candidate.post(f"/api/offers/{offer_id}/accept", accept, format="json").status_code == 400
    ok = candidate.post(f"/api/offers/{offer_id}/accept", {**accept, "confirm": True}, format="json")
    assert ok.status_code == 200
    application.refresh_from_db()
    assert application.status == "onboarding"
    assert Offer.objects.get(pk=offer_id).status == "accepted"
    for doc in OnboardingDocument.objects.filter(application=application):
        OnboardingDocument.objects.filter(pk=doc.pk).update(status="approved")
    with django_capture_on_commit_callbacks(execute=True):
        done = hr.post(
            f"/api/applications/{application.id}/onboarding/complete", {"confirm": True}, format="json"
        )
    assert done.status_code == 201, done.data
    application.refresh_from_db()
    assert application.status == "hired"
    trail = list(ApplicationEvent.objects.filter(application=application).values_list("to_status", flat=True))
    assert trail == ["applied", *ACTIVE[1:], "hired"]
    audited = AuditLog.objects.filter(action="applications.status", target_id=str(application.id)).count()
    assert (
        audited >= len(ACTIVE) - 1
    )  # every stage change except the hire itself (audited as onboarding.hired)
    assert AuditLog.objects.filter(action="onboarding.hired").exists()
    emails = EmailOutbox.objects.filter(to_email=users["candidate"].email)
    kinds = set(emails.values_list("kind", flat=True))
    assert {
        "application_status",
        "assignment_link",
        "assignment_received",
        "offer_sent",
        "onboarding_request",
        "welcome",
    } <= kinds
    bells = Notification.objects.filter(user=users["candidate"]).count()
    assert bells >= len(ACTIVE) and emails.count() >= len(ACTIVE)


def test_managers_add_notes_and_votes_at_shortlisted_assignment_and_technical(client_for, application):
    manager = client_for("manager")
    url = f"/api/applications/{application.id}/notes"
    assert manager.post(url, {"body": "Looks good"}, format="json").status_code == 400  # still Applied
    move_application(application, "shortlisted", application.job.created_by)
    up = manager.post(url, {"body": "Strong projects", "vote": "up"}, format="json")
    assert up.status_code == 201 and up.data["vote"] == "up" and up.data["author_role"] == "manager"
    assert manager.post(url, {"vote": "sideways"}, format="json").status_code == 400
    assert manager.post(url, {}, format="json").status_code == 400
    recruiter = client_for("recruiter")
    assert recruiter.post(url, {"vote": "up"}, format="json").status_code == 400  # votes are the manager's
    assert recruiter.post(url, {"body": "Call scheduled"}, format="json").status_code == 201
    notes = recruiter.get(url).data
    assert [n["body"] for n in notes] == ["Strong projects", "Call scheduled"]
    assert AuditLog.objects.filter(action="applications.note").count() == 2
    assert client_for("candidate").get(url).status_code == 403


def test_bulk_moves_with_confirmation_rules(client_for, open_job, make_user, pdf_bytes):
    apps = [
        apply_to_job(candidate=make_user("candidate"), job=open_job, filename="x.pdf", data=pdf_bytes)
        for _ in range(3)
    ]
    url = f"/api/jobs/{open_job.id}/applications/bulk-status"
    client = client_for("recruiter")
    ids = [str(a.id) for a in apps]
    yes = {"confirm": True}
    assert client.post(url, {"ids": ids, "status": "technical", **yes}, format="json").status_code == 400
    assert (
        client.post(url, {"ids": ids, "status": "rejected", **yes}, format="json").status_code == 400
    )  # reason
    assert (
        client.post(url, {"ids": ids[:2], "status": "shortlisted"}, format="json").status_code == 400
    )  # confirm
    ok = client.post(url, {"ids": ids[:2], "status": "shortlisted", **yes}, format="json")
    assert ok.status_code == 200 and ok.data["moved"] == 2
    # all or nothing: two are already Shortlisted, so moving all three to Shortlisted fails as a whole
    assert client.post(url, {"ids": ids, "status": "shortlisted", **yes}, format="json").status_code == 400
    apps[2].refresh_from_db()
    assert apps[2].status == "applied"
    rejected = client.post(
        url, {"ids": ids, "status": "rejected", "reason": "role_filled", **yes}, format="json"
    )
    assert rejected.status_code == 200 and rejected.data["moved"] == 3
    assert AuditLog.objects.filter(action="applications.status").count() == 5


def test_bulk_rejects_foreign_ids(client_for, open_job, application, make_job, make_user, pdf_bytes):
    other_job = make_job(title="Another Role")
    stranger = apply_to_job(candidate=make_user("candidate"), job=other_job, filename="y.pdf", data=pdf_bytes)
    url = f"/api/jobs/{open_job.id}/applications/bulk-status"
    body = {"ids": [str(application.id), str(stranger.id)], "status": "shortlisted", "confirm": True}
    assert client_for("recruiter").post(url, body, format="json").status_code == 400
    body = {"ids": [str(application.id)], "status": "shortlisted", "confirm": True}
    assert client_for("manager").post(url, body, format="json").status_code == 403


def test_selected_candidates_appear_for_hr(client_for, application, users, to_hr_round):
    to_hr_round(application)
    note = Notification.objects.filter(user=users["hr"], kind="sent_to_hr")
    # to_hr_round moves silently; a real "Selected, send to HR" click tells every HR person.
    assert note.count() == 0
    queue = client_for("hr").get("/api/hr/pipeline?stage=hr_round").data
    assert queue["counts"]["hr_round"] == 1 and queue["results"][0]["id"] == str(application.id)
    assert client_for("recruiter").get("/api/hr/pipeline").status_code == 403


def test_candidate_message_visible_to_recruiter_only(client_for, application, users):
    resp = client_for("candidate").post(
        "/api/hira/message",
        {"application": str(application.id), "message": "Is the role hybrid?"},
        format="json",
    )
    assert resp.status_code == 201
    note = ApplicationNote.objects.get(application=application)
    assert note.kind == "candidate_message"
    notes = client_for("recruiter").get(f"/api/applications/{application.id}/notes").data
    assert notes[0]["body"] == "Is the role hybrid?" and notes[0]["author_role"] == "candidate"
    assert notes[0]["author"].startswith("Candidate #")  # blind: no name
    alert = Notification.objects.get(user=users["recruiter"], kind="candidate_message")
    assert "Is the role hybrid?" not in alert.body
