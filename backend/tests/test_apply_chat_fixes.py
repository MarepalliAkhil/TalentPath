"""Apply with HIRA fixes (December 2026): the progress count and readable submit errors."""

import json

from rest_framework.test import APIClient

from accounts.models import Role
from accounts.services import create_user
from ai.evals import apply_runner
from applications import hira_apply
from applications.models import Application, ApplicationDraft, ApplyChat
from seeding.docgen import make_pdf

from .conftest import PASSWORD

ANS = {
    "personal.current_city": "vij",
    "personal.willing_to_relocate": "yes",
    "education.highest_qualification": "Bachelor's degree",
    "education.branch": "btech",
    "education.graduation_year": "2023",
    "education.score": "8.71",
    "education.tenth_percentage": "10",
    "education.twelfth_percentage": "94.4",
    "experience.status": "fresher",
    "compensation.current_ctc_lpa": "0",
    "compensation.expected_ctc_lpa": "400000",
    "compensation.notice_period": "immediate",
    "compensation.earliest_joining": "2026-12-18",
    "links.linkedin_url": "Skip",
    "links.github_url": "Skip",
    "links.portfolio_url": "Skip",
    "cover_letter": "Skip",
    "personal.date_of_birth": "2004-05-05",
    "education.college": "KL University",
    "experience.total_years": "0",
    "personal.phone": "+91 90639 46939",
}


SCREENING = {"answers.q1": "yes", "answers.q2": "3", "answers.q3": "yes"}


def _to_review(users):
    job = apply_runner.make_job(
        users["recruiter"],
        questions=[
            {
                "id": "q1",
                "text": "Can you work from our Chennai office five days a week?",
                "kind": "yes_no",
                "required": True,
            },
            {
                "id": "q2",
                "text": "How many years have you written production code professionally?",
                "kind": "number",
                "required": True,
            },
            {
                "id": "q3",
                "text": "Are you comfortable with a take-home assignment of about two hours?",
                "kind": "yes_no",
                "required": True,
            },
        ],
    )
    user = create_user(email="r@test.example", full_name="Akhil Test", role=Role.CANDIDATE, password=PASSWORD)
    chat, _ = hira_apply.open_chat(user, job)
    lines = [
        "Akhil Test",
        "+91 90639 46939",
        "EDUCATION",
        "B.Tech CSE, KL University, Vijayawada 2023, CGPA 8.7",
        "SKILLS",
        "Java, MySQL, Spring Boot",
    ]
    st = hira_apply.upload_resume(
        ApplyChat.objects.get(pk=chat.pk), user, job, "cv.pdf", make_pdf(lines), apply_runner._request(user)
    )

    def send(p):
        return hira_apply.handle(ApplyChat.objects.get(pk=chat.pk), user, job, p)

    for _ in range(80):
        if st.get("proposed"):
            st = send({"text": "yes"})
        elif st["stage"] == "checklist":
            st = send({"action": "confirm_all"})
        elif st["stage"] == "fields":
            key = st["asking"]["key"]
            st = send({"text": ANS.get(key) or SCREENING[key]})
        elif st["stage"] == "fit":
            st = send({"chip": "yes"})
        else:
            break
    return user, job, st, send


def test_progress_never_passes_the_total_after_a_change(users):
    user, job, st, send = _to_review(users)
    assert st["stage"] == "review"
    assert st["progress"]["done"] <= st["progress"]["total"]
    send({"action": "edit", "key": "education.graduation_year"})
    st = send({"text": "2027"})
    assert st["stage"] == "review"
    assert st["progress"]["done"] == st["progress"]["total"]


def test_a_refused_submit_names_the_answer_to_fix(users):
    user, job, st, send = _to_review(users)
    draft = ApplicationDraft.objects.get(candidate=user, job=job)
    data = json.loads(draft.data)
    data["education"]["tenth_percentage"] = "250"
    draft.data = json.dumps(data)
    draft.save()
    c = APIClient()
    c.force_authenticate(user)
    r = c.post(
        f"/api/apply-chat/jobs/{job.slug}/submit", {"info_true": True, "accept_terms": True}, format="json"
    )
    assert r.status_code == 400
    assert str(r.data["detail"][0]).startswith("10th percentage:"), r.data
    assert not Application.objects.filter(candidate=user, job=job).exists()
