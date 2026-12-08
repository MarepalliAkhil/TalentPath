"""Prompt 10 endpoints: HR's onboarding tracker and compliance flags, and questions for HR."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from core.confirm import require_confirm
from core.views import PolicyAPIView
from interviews.timeutil import today_ist

from . import compliance, tickets
from .models import HRTicket, TicketStatus


class ComplianceView(PolicyAPIView):
    """Rules, not AI: who is stuck in onboarding, and the compliance flags."""

    policy_action = "hr.compliance"

    def get(self, request):
        today = today_ist(timezone.now())
        flags = compliance.compliance_flags(today)
        return Response(
            {
                "today": today.isoformat(),
                "tracker": compliance.onboarding_tracker(today),
                "flags": flags,
                "labels": compliance.FLAG_LABELS,
                "counts": {k: sum(1 for f in flags if f["code"] == k) for k in compliance.FLAG_LABELS},
            }
        )


class MyTicketsView(PolicyAPIView):
    """My questions for HR; raise one (also what HIRA's confirmed card calls)."""

    policy_action = "hr.tickets"

    def get(self, request):
        rows = HRTicket.objects.filter(user=request.user).select_related("answered_by")[:50]
        return Response({"results": [tickets.ticket_dict(t) for t in rows]})

    def post(self, request):
        ticket = tickets.raise_ticket(request.user, str(request.data.get("question") or ""), request=request)
        return Response(tickets.ticket_dict(ticket), status=201)


class AllTicketsView(PolicyAPIView):
    policy_action = "hr.tickets_manage"

    def get(self, request):
        qs = HRTicket.objects.select_related("user", "answered_by")
        status = request.query_params.get("status")
        if status in TicketStatus.values:
            qs = qs.filter(status=status)
        return Response({"results": [tickets.ticket_dict(t, for_hr=True) for t in qs[:200]]})


class AnswerTicketView(PolicyAPIView):
    policy_action = "hr.tickets_manage"

    def post(self, request, pk):
        ticket = get_object_or_404(HRTicket.objects.select_related("user"), pk=pk)
        require_confirm(request)
        tickets.answer_ticket(ticket, request.user, str(request.data.get("answer") or ""), request=request)
        return Response(tickets.ticket_dict(ticket, for_hr=True))
