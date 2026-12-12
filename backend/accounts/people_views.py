"""Person lifecycle endpoints (Prompt 8): exit, hiring record, HR grants to the recruiter-only part."""

import uuid
from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from core.confirm import require_confirm
from core.views import PolicyAPIView

from . import hiring_record, lifecycle
from .models import HiringRecordGrant, User


class PersonExitView(PolicyAPIView):
    policy_action = "people.exit"

    def post(self, request, pk):
        person = hiring_record.person_or_404(pk)
        require_confirm(request)
        try:
            exit_date = date.fromisoformat(str(request.data.get("exit_date") or ""))
        except ValueError:
            return Response({"exit_date": "Use a date like 2026-12-31."}, status=400)
        record = lifecycle.record_exit(
            person,
            exit_date=exit_date,
            reason=str(request.data.get("reason") or ""),
            actor=request.user,
            request=request,
        )
        return Response(
            {"lifecycle_status": person.lifecycle_status, "exit_date": record.exit_date.isoformat()},
            status=201,
        )


class HiringRecordView(PolicyAPIView):
    policy_action = "people.hiring_record"

    def get(self, request, pk):
        person = hiring_record.person_or_404(pk)
        return Response(hiring_record.read(request.user, person, request=request))


class HiringRecordGrantsView(PolicyAPIView):
    policy_action = "people.hiring_record_grant"

    def get(self, request, pk):
        person = hiring_record.person_or_404(pk)
        grants = (
            HiringRecordGrant.objects.filter(person=person).select_related("grantee").order_by("-created_at")
        )
        return Response({"results": [hiring_record.grant_dict(g) for g in grants]})

    def post(self, request, pk):
        person = hiring_record.person_or_404(pk)
        require_confirm(request)
        grantee = User.objects.filter(pk=str(request.data.get("grantee") or "") or None).first()
        if grantee is None:
            return Response({"grantee": "Choose a staff member."}, status=400)
        try:
            days = int(request.data.get("days") or 7)
        except (TypeError, ValueError):
            return Response({"days": "Choose a number of days."}, status=400)
        record = hiring_record.grant(
            person,
            grantee,
            actor=request.user,
            reason=str(request.data.get("reason") or ""),
            days=days,
            request=request,
        )
        return Response(hiring_record.grant_dict(record), status=201)


class HiringRecordGrantDetailView(PolicyAPIView):
    policy_action = "people.hiring_record_grant"

    def delete(self, request, pk, grant):
        record = get_object_or_404(HiringRecordGrant, pk=grant, person_id=pk)
        hiring_record.revoke(record, actor=request.user, request=request)
        return Response(status=204)


class AdminReportsView(PolicyAPIView):
    """Prompt 11: GET the approved admin report templates; POST {report, params} to run one (audited)."""

    policy_action = "admin.reports"

    def get(self, request):
        from . import admin_reports

        return Response({"results": admin_reports.catalogue()})

    def post(self, request):
        from core.audit import audit

        from . import admin_reports

        result = admin_reports.run(str(request.data.get("report") or ""), request.data.get("params") or {})
        audit(request, "admin.report_run", actor=request.user, report=result["report"], rows=result["count"])
        return Response(result)


# ---------------------------------------------------------------- D-165: reporting managers and pickers
class PeoplePickerView(PolicyAPIView):
    """GET /api/people/picker?role=manager&department=<id>&q=: users for a dropdown. Active people are
    selectable; invites not accepted yet come back with selectable=false; deactivated people never."""

    policy_action = "people.picker"

    def get(self, request):
        from hr.people import picker

        p = request.query_params
        return Response(
            {"results": picker(p.get("role", ""), department=p.get("department") or None, q=p.get("q", ""))}
        )


class AssignManagerView(PolicyAPIView):
    """POST /api/people/reporting-manager {users: [user ids], manager: user id or null, confirm: true}.
    Admin only: assign, change or (with null) remove the reporting manager of one or many people."""

    policy_action = "people.assign_manager"

    def post(self, request):
        from rest_framework.exceptions import ValidationError

        from hr.models import Employee
        from hr.people import assign_reporting_manager, reporting_line

        require_confirm(request)
        data = request.data if isinstance(request.data, dict) else {}
        ids = data.get("users")
        if not isinstance(ids, list) or not ids:
            raise ValidationError({"users": "Choose at least one person."})
        try:
            ids = [str(uuid.UUID(str(i))) for i in ids]
        except ValueError:
            raise ValidationError({"users": "Unknown person."}) from None
        employees = list(
            Employee.objects.select_related("user", "department", "location").filter(user_id__in=ids)
        )
        if len(employees) != len(set(ids)):
            raise ValidationError(
                {"users": "Everyone needs an employee record first (add their department)."}
            )
        manager = None
        if data.get("manager"):
            manager = User.objects.filter(pk=_uuid_or_none(data["manager"])).first()
            if manager is None:
                raise ValidationError({"manager": "Unknown manager."})
        changed = assign_reporting_manager(request, employees, manager)
        fresh = Employee.objects.select_related("user", "manager__user", "hr_contact").filter(
            pk__in=[e.pk for e in employees]
        )
        return Response(
            {
                "changed": len(changed),
                "results": [{"user": str(e.user_id), "reporting": reporting_line(e)} for e in fresh],
            }
        )


class PeopleSettingsView(PolicyAPIView):
    """GET/PUT /api/people/settings: the default HR contact (admin)."""

    policy_actions = {"GET": "people.settings", "PUT": "people.settings"}

    def _dict(self, row):
        person = row.default_hr_contact
        return {
            "default_hr_contact": {"id": str(person.id), "name": person.full_name} if person else None,
            "unassigned_employees": _unassigned_count(),
        }

    def get(self, request):
        from hr.people import settings_row

        return Response(self._dict(settings_row()))

    def put(self, request):
        from rest_framework.exceptions import ValidationError

        from hr.people import set_default_hr_contact

        data = request.data if isinstance(request.data, dict) else {}
        person = None
        if data.get("default_hr_contact"):
            person = User.objects.filter(pk=_uuid_or_none(data["default_hr_contact"])).first()
            if person is None:
                raise ValidationError({"default_hr_contact": "Unknown person."})
        return Response(self._dict(set_default_hr_contact(request, person)))


class ResendInviteView(PolicyAPIView):
    """POST /api/people/<id>/resend-invite {confirm: true}: a fresh set-password link for a pending invite
    (the link in an invite expires after STAFF_INVITE_MINUTES). Admin only, audited."""

    policy_action = "people.resend_invite"

    def post(self, request, pk):
        from .people import resend_invite

        person = get_object_or_404(User, pk=pk)
        require_confirm(request)
        resend_invite(request, person)
        return Response({"detail": f"A new invite was sent to {person.email}."})


def _uuid_or_none(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def _unassigned_count() -> int:
    from hr.people import unassigned_employees

    return unassigned_employees().count()
