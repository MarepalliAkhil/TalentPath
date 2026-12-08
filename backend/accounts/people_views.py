"""Person lifecycle endpoints (Prompt 8): exit, hiring record, HR grants to the recruiter-only part."""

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
