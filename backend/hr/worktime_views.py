"""GET /api/worktime and /api/worktime.csv: login and work time per person per day (Prompt 3)."""

import csv
import io
import uuid

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response

from core.audit import audit
from core.utils import IgnoreClientContentNegotiation
from core.views import PolicyAPIView
from interviews.timeutil import today_ist
from org.models import Department

from . import worktime


def _filtered(request):
    today = today_ist(timezone.now())
    start, end = worktime.parse_range(request.query_params, today)
    viewer = worktime.employee_of(request.user)
    people = worktime.people_in_scope(request.user, viewer)
    params = request.query_params
    for key, field in (("employee", "id"), ("department", "department_id")):
        value = params.get(key)
        if value:
            try:
                people = people.filter(**{field: uuid.UUID(value)})
            except ValueError:
                people = people.none()
    status = params.get("status", "")
    data = worktime.rows(people.order_by("user__full_name")[:300], start, end, status=status, today=today)
    return start, end, viewer, people, data


class WorkTimeView(PolicyAPIView):
    policy_action = "worktime.read"

    def get(self, request):
        start, end, viewer, people, data = _filtered(request)
        everyone = worktime.people_in_scope(request.user, viewer).order_by("user__full_name")
        return Response(
            {
                "from": start.isoformat(),
                "to": end.isoformat(),
                "scope": worktime.scope_label(request.user, viewer),
                "people": [{"id": str(e.id), "name": e.name, "code": e.code} for e in everyone[:300]],
                "departments": [
                    {"id": str(d.id), "name": d.name}
                    for d in Department.objects.filter(employees__in=everyone).distinct().order_by("name")
                ],
                "statuses": [{"value": s, "label": worktime.STATUS_LABELS[s]} for s in worktime.STATUSES]
                + [{"value": "late", "label": "Late"}, {"value": "early", "label": "Left early"}],
                "totals": worktime.totals(data),
                "rows": data[:1000],
                "truncated": len(data) > 1000,
            }
        )


class WorkTimeExportView(PolicyAPIView):
    policy_action = "worktime.read"
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request):
        start, end, _viewer, _people, data = _filtered(request)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([label for _key, label in worktime.CSV_COLUMNS])
        for row in data:
            writer.writerow(
                [
                    ("Yes" if row[key] else "No") if isinstance(row[key], bool) else (row[key] or "")
                    for key, _label in worktime.CSV_COLUMNS
                ]
            )
        audit(request, "worktime.exported", days=(end - start).days + 1, rows=len(data))
        response = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="talentpath-work-time-{start.isoformat()}-{end.isoformat()}.csv"'
        )
        response["Cache-Control"] = "no-store"
        return response
