"""D-191: Apply with HIRA reads the resume the candidate gives it.

Before this, the checklist preferred whatever was saved on the profile (an older resume, or demo data), so
every new resume showed the same phone, city and education; and the reader split "KL University, Vijayawada
2023 - 2027" into a college called "Vijayawada 2023", missed "CGPA: 8.71" and never read the city.
"""

import itertools
from decimal import Decimal

import pytest

from accounts.models import Role
from accounts.prefill import dumps, prefill_from_resume
from ai.evals import apply_runner
from applications import hira_apply
from applications.models import ApplyChat
from applications.resume import inspect_resume
from seeding.docgen import make_pdf

from .conftest import PASSWORD

STUDENT = [
    "AKHIL KUMAR",
    "Vijayawada, Andhra Pradesh | +91 98765 43210 | akhil.k@example.com",
    "linkedin.com/in/akhil-k | github.com/akhilk",
    "EDUCATION",
    "KL University, Vijayawada    2023 - 2027",
    "B.Tech in Computer Science and Engineering    CGPA: 8.71",
    "Sri Chaitanya Junior College, Vijayawada    2021 - 2023",
    "Intermediate (MPC)    94.4%",
    "Narayana High School, Guntur    2021",
    "SSC    100%",
    "EXPERIENCE",
    "AIML Intern, Edunet Foundation    Aug 2025 - Sep 2025",
    "- Built an image classifier",
    "SKILLS",
    "Python, Django, React, SQL",
]
ONE_LINE = [
    "Priya S",
    "Hyderabad | 9123456789",
    "EDUCATION",
    "B.Tech CSE, Vardhaman College of Engineering, 2022-2026, CGPA 8.2/10",
    "Class XII, Narayana Junior College, 2022, 91.5%",
    "Class X, DPS Hyderabad, 2020, 93%",
    "SKILLS",
    "Java, Spring",
]
DEGREE_OWN_LINE = [
    "Sana",
    "Chennai, Tamil Nadu",
    "EDUCATION",
    "Bachelor of Technology (ECE)",
    "SRM Institute of Science and Technology",
    "2020 - 2024 | CGPA 9.1",
]
FROM_STYLE = [
    "Neha",
    "Location: Pune",
    "EDUCATION",
    "B.Tech from Pune Institute of Computer Technology (2019-2023) with 8.4 CGPA",
    "12th - Fergusson College - 88%",
]


def read(lines):
    _kind, text = inspect_resume(make_pdf(lines))  # the same PDF text extraction as a real upload
    return prefill_from_resume(text, [])


def first_degree(fill):
    return next(r for r in fill["education"] if r["level"] == "degree")


# ---------------------------------------------------------------- the reader
def test_two_lines_per_entry_the_usual_student_layout():
    fill = read(STUDENT)
    assert fill["phone"] == "+91 98765 43210"
    assert fill["city"] == "Vijayawada"
    degree = first_degree(fill)
    assert degree["college"] == "KL University"  # not "Vijayawada 2023"
    assert degree["qualification"] == "B.Tech in Computer Science and Engineering"
    assert degree["branch"] == "Computer Science and Engineering"
    assert (degree["year"], degree["score"], degree["score_type"]) == ("2027", "8.71", "cgpa")
    assert (fill["twelfth_percentage"], fill["tenth_percentage"]) == ("94.4", "100")
    twelfth = next(r for r in fill["education"] if r["level"] == "twelfth")
    assert (twelfth["college"], twelfth["qualification"]) == (
        "Sri Chaitanya Junior College",
        "Intermediate (MPC)",
    )
    assert fill["experience"][0]["title"] == "AIML Intern"
    assert fill["linkedin_url"] == "https://linkedin.com/in/akhil-k"


@pytest.mark.parametrize(
    "lines, college, branch, year, score, city",
    [
        (
            ONE_LINE,
            "Vardhaman College of Engineering",
            "Computer Science and Engineering",
            "2026",
            "8.2",
            "Hyderabad",
        ),
        (
            DEGREE_OWN_LINE,
            "SRM Institute of Science and Technology",
            "Electronics and Communication Engineering",
            "2024",
            "9.1",
            "Chennai",
        ),
        (FROM_STYLE, "Pune Institute of Computer Technology", "", "2023", "8.4", "Pune"),
        (apply_runner.RESUMES["fresher"], "Lakeview Institute of Technology", "", "2025", "8.7", ""),
        (apply_runner.RESUMES["experienced"], "Riverside Engineering College", "", "2021", "72", ""),
    ],
)
def test_other_layouts(lines, college, branch, year, score, city):
    fill = read(lines)
    degree = first_degree(fill)
    assert (degree["college"], degree["branch"], degree["year"], degree["score"]) == (
        college,
        branch,
        year,
        score,
    )
    assert fill["city"] == city


def test_school_scores_and_phone_without_country_code():
    fill = read(ONE_LINE)
    assert fill["phone"] == "+91 91234 56789"
    assert (fill["twelfth_percentage"], fill["tenth_percentage"]) == ("91.5", "93")


# ---------------------------------------------------------------- the chat uses the new resume
@pytest.fixture
def candidates(db):
    from accounts.services import create_user

    counter = itertools.count()

    def _make():
        return create_user(
            email=f"d191-{next(counter)}@test.example",
            full_name="Resume Reader",
            role=Role.CANDIDATE,
            password=PASSWORD,
        )

    return _make


@pytest.fixture
def job(make_job):
    return make_job(title="Forward Deployed Engineer")


def upload(user, job, lines):
    hira_apply.open_chat(user, job)
    chat = ApplyChat.objects.get(candidate=user, job=job)
    out = hira_apply.upload_resume(chat, user, job, "cv.pdf", make_pdf(lines), apply_runner._request(user))
    return {i["key"]: i["value"] for i in out["checklist"]}


def stale_profile(user):
    """What the profile held before, like the demo candidate: a different phone, city and college."""
    profile = user.profile
    profile.phone = "+91 55501 00000"
    profile.location_text = "Kochi"
    profile.education = dumps(
        [{"qualification": "B.Sc", "college": "Vijayawada 2023", "branch": "", "year": "2023", "score": ""}]
    )
    profile.experience = dumps(
        [{"title": "Analyst", "company": "Old Fictional Ltd", "start": "2019-01", "end": "2020-01"}]
    )
    profile.save()


def test_the_checklist_shows_the_uploaded_resume_not_the_old_profile(candidates, job):
    user = candidates()
    stale_profile(user)
    shown = upload(user, job, STUDENT)
    assert shown["personal.phone"] == "+91 98765 43210"
    assert shown["personal.current_city"] == "Vijayawada"
    assert shown["education.college"] == "KL University"
    assert shown["education.branch"] == "Computer Science and Engineering"
    assert shown["education.graduation_year"] == "2027"
    assert Decimal(shown["education.score"]) == Decimal("8.71")
    assert shown["education.highest_qualification"] == "Bachelor's degree"
    assert Decimal(shown["education.twelfth_percentage"]) == Decimal("94.4")
    assert Decimal(shown["education.tenth_percentage"]) == Decimal("100")
    assert shown["experience.status"] == "fresher"  # an internship only
    assert "experience.roles" not in shown


def test_a_different_resume_gives_a_different_checklist(candidates, job):
    user = candidates()
    first = upload(user, job, STUDENT)
    second = upload(user, job, ONE_LINE)
    assert first["education.college"] == "KL University"
    assert second["education.college"] == "Vardhaman College of Engineering"
    assert (first["personal.phone"], second["personal.phone"]) == ("+91 98765 43210", "+91 91234 56789")
    assert (first["personal.current_city"], second["personal.current_city"]) == ("Vijayawada", "Hyderabad")


def test_the_profile_only_fills_what_the_resume_does_not_say(candidates, job):
    user = candidates()
    stale_profile(user)
    shown = upload(
        user,
        job,
        ["Kiran Test", "EDUCATION", "B.Tech, Lakeview Institute of Technology, 2025", "SKILLS", "Python"],
    )
    assert shown["personal.phone"] == "+91 55501 00000"  # the resume has none
    assert shown["personal.current_city"] == "Kochi"
    assert shown["education.college"] == "Lakeview Institute of Technology"  # the resume has one


def test_real_experience_is_still_experienced(candidates, job):
    user = candidates()
    shown = upload(user, job, apply_runner.RESUMES["experienced"])
    assert shown["experience.status"] == "experienced"
    assert "Acme Fictional Pvt Ltd" in str(shown["experience.roles"])  # shown as text in the checklist
