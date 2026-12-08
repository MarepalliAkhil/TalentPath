"""HIRA AI endpoints (Prompt 8). Every one is a policy view; ownership is checked in the query."""

import json

from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.views import PolicyAPIView

from . import agents, control, orchestrator, tools
from .models import AICall, AIProposal, ProposalStatus


class StatusView(PolicyAPIView):
    """Whether the AI assistant is available to this person, and their consent state. Never a secret."""

    policy_action = "ai.status"

    def get(self, request):
        user = request.user if request.user.is_authenticated else None
        s = control.get_settings()
        agent_list = agents.allowed_agents(user) if user else []
        available = bool(
            user and s.enabled and control.provider_configured() and any(s.agents.get(a) for a in agent_list)
        )
        return Response(
            {
                "available": available,
                "agents": [a for a in agent_list if s.agents.get(a)] if available else [],
                "consent": control.consent_state(user) if user else None,
            }
        )


class EventStreamRenderer(BaseRenderer):
    """Lets a browser ask for `text/event-stream`; errors before the stream starts are sent as JSON text."""

    media_type = "text/event-stream"
    format = "sse"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return json.dumps(data, default=str).encode("utf-8")


class ChatView(PolicyAPIView):
    policy_action = "ai.chat"
    renderer_classes = [JSONRenderer, EventStreamRenderer]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hira"

    def post(self, request):
        message = str(request.data.get("message", "")).strip()
        if not message:
            return Response({"message": "Type a question."}, status=400)
        if len(message) > orchestrator.MAX_MESSAGE:
            return Response(
                {"message": f"Keep questions under {orchestrator.MAX_MESSAGE} characters."}, status=400
            )
        s = control.get_settings()
        if (
            s.enabled
            and control.provider_configured()
            and not control.consent_state(request.user)["accepted"]
        ):
            return Response(
                {"consent_required": True, "consent": control.consent_state(request.user)}, status=428
            )
        wants_stream = "text/event-stream" in request.headers.get("Accept", "")
        if not wants_stream:
            return Response(orchestrator.run(request.user, message, request))
        user = request.user

        def events():
            for event in orchestrator.turn(user, message, request):
                yield f"data: {json.dumps(event, default=str)}\n\n"

        response = StreamingHttpResponse(events(), content_type="text/event-stream")
        response["Cache-Control"] = "no-store"
        response["X-Accel-Buffering"] = "no"
        return response


class ConsentView(PolicyAPIView):
    policy_action = "ai.consent"

    def get(self, request):
        return Response(control.consent_state(request.user))

    def post(self, request):
        control.give_consent(request.user, request)
        return Response(control.consent_state(request.user), status=201)

    def delete(self, request):
        control.withdraw_consent(request.user, request)
        orchestrator.clear_memory(request.user)
        return Response(control.consent_state(request.user))


class MemoryView(PolicyAPIView):
    policy_action = "ai.memory"

    def get(self, request):
        turns = orchestrator.load_memory(request.user, 50)
        return Response({"messages": len(turns)})

    def delete(self, request):
        from core.audit import audit

        orchestrator.clear_memory(request.user)
        audit(request, "ai.memory_cleared", actor=request.user, target=request.user)
        return Response({"messages": 0})


class ProposalListView(PolicyAPIView):
    policy_action = "ai.proposals"

    def get(self, request):
        rows = AIProposal.objects.filter(user=request.user, status=ProposalStatus.PENDING)[:20]
        return Response({"results": [tools.proposal_dict(p) for p in rows]})


def _own_proposal(request, pk) -> AIProposal:
    return get_object_or_404(AIProposal, pk=pk, user=request.user)


class ProposalConfirmView(PolicyAPIView):
    policy_action = "ai.proposals"

    def post(self, request, pk):
        return Response(tools.confirm(_own_proposal(request, pk), request.user, request))


class ProposalCancelView(PolicyAPIView):
    policy_action = "ai.proposals"

    def post(self, request, pk):
        return Response(tools.cancel(_own_proposal(request, pk), request.user, request))


class SettingsView(PolicyAPIView):
    policy_actions = {"GET": "ai.settings", "PUT": "ai.settings"}

    def get(self, request):
        return Response(control.settings_dict(control.get_settings()))

    def put(self, request):
        if not isinstance(request.data, dict):
            return Response({"detail": "Send the settings as an object."}, status=400)
        s = control.update_settings(dict(request.data), request.user, request)
        return Response(control.settings_dict(s))


class UsageView(PolicyAPIView):
    """Counts and estimated spending for the admin. No prompts, no personal data."""

    policy_action = "ai.usage"

    def get(self, request):
        from datetime import timedelta

        from django.db.models import Count, Sum
        from django.utils import timezone

        since = timezone.now() - timedelta(days=30)
        qs = AICall.objects.filter(created_at__gte=since)
        by_outcome = dict(qs.values_list("outcome").annotate(n=Count("id")))
        by_agent = dict(qs.exclude(agent="").values_list("agent").annotate(n=Count("id")))
        tokens = qs.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
        recent = [
            {
                "at": c.created_at.isoformat(),
                "role": c.role,
                "agent": c.agent,
                "outcome": c.outcome,
                "tools": c.tools,
                "latency_ms": c.latency_ms,
                "cost_inr": str(c.cost_inr),
            }
            for c in qs[:20]
        ]
        return Response(
            {
                "days": 30,
                "turns": qs.count(),
                "by_outcome": by_outcome,
                "by_agent": by_agent,
                "input_tokens": tokens["i"] or 0,
                "output_tokens": tokens["o"] or 0,
                "month_spend_inr": str(control.month_spend()),
                "breaker_open": control.breaker_open(),
                "recent": recent,
            }
        )
