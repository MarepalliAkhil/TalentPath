"""The date of birth on the application form: locked on the profile, empty or missing (HIRA apply bug,
"Date has wrong format" for a field the review card does not show)."""

import json

import pytest
from rest_framework.exceptions import ValidationError

from accounts.models import Profile, Role
from applications.form import validate_form

from .conftest import application_form

pytestmark = pytest.mark.django_db


def _form(dob):
    data = json.loads(application_form())
    data["personal"]["date_of_birth"] = dob
    return data


@pytest.fixture
def candidate(make_user):
    return make_user(Role.CANDIDATE, email="dob.cand@corp.test")


@pytest.mark.parametrize("sent", ["", "15/08/2004", None])
def test_a_locked_date_of_birth_comes_from_the_profile_whatever_the_draft_sends(candidate, make_job, sent):
    Profile.objects.filter(user=candidate).update(date_of_birth="2003-05-17")
    out = validate_form(_form(sent), user=candidate, job=make_job())
    assert out["personal"]["date_of_birth"] == "2003-05-17"


def test_an_empty_date_of_birth_without_a_profile_one_asks_for_it_not_wrong_format(candidate, make_job):
    with pytest.raises(ValidationError) as exc:
        validate_form(_form(""), user=candidate, job=make_job())
    assert "Enter your date of birth." in str(exc.value.detail)
    assert "wrong format" not in str(exc.value.detail)


def test_a_bad_date_of_birth_is_still_refused_when_none_is_on_the_profile(candidate, make_job):
    with pytest.raises(ValidationError) as exc:
        validate_form(_form("15/08/2004"), user=candidate, job=make_job())
    assert "date_of_birth" in str(exc.value.detail)
