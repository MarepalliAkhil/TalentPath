"""A delegated approver sits outside the employee's reporting line. Approving or rejecting must answer 200
with the decided request (it used to save the decision and then answer 500, because the request was re-read
through the approver-scoped lookup after it stopped naming them as approver)."""

from datetime import date

import pytest
from rest_framework.test import APIClient

from hr.models import LeaveRequest, LeaveStatus, LeaveType


def _delegated(team, users):
    junior = team["junior"]  # reports to `lead`, not to the manager user
    lt = LeaveType.objects.get(location=junior.location, code="casual")
    return LeaveRequest.objects.create(
        employee=junior,
        leave_type=lt,
        start=date(2030, 3, 4),
        end=date(2030, 3, 4),
        days=1,
        stage="manager",
        approver=users["manager"],
        delegated=True,
    )


@pytest.mark.django_db
def test_delegated_approver_can_approve(users, team):
    leave = _delegated(team, users)
    client = APIClient()
    client.force_authenticate(users["manager"])
    response = client.post(f"/api/leave/requests/{leave.id}/approve", {"note": ""}, format="json")
    assert response.status_code == 200, response.content
    assert response.json()["id"] == str(leave.id)
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.APPROVED


@pytest.mark.django_db
def test_delegated_approver_can_reject(users, team):
    leave = _delegated(team, users)
    client = APIClient()
    client.force_authenticate(users["manager"])
    response = client.post(
        f"/api/leave/requests/{leave.id}/reject", {"note": "Release week, please move it"}, format="json"
    )
    assert response.status_code == 200, response.content
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.REJECTED


@pytest.mark.django_db
def test_someone_else_still_cannot_decide(users, team, make_user):
    from accounts.models import Role

    leave = _delegated(team, users)
    client = APIClient()
    client.force_authenticate(make_user(Role.MANAGER))
    response = client.post(f"/api/leave/requests/{leave.id}/approve", {"note": ""}, format="json")
    assert response.status_code == 404
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.PENDING
