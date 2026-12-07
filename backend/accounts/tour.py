"""GET and POST /api/tour: HIRA's first-login tour, stored on the server per user and role (Prompt 4)."""

from rest_framework.response import Response

from core.views import PolicyAPIView

from .models import TourState, TourStatus

ACTIONS = {"complete": TourStatus.COMPLETED, "skip": TourStatus.SKIPPED}


def tour_dict(user) -> dict:
    state = TourState.objects.filter(user=user, role=user.role).first()
    return {
        "role": user.role,
        "status": state.status if state else "",
        "step": state.step if state else 0,
        "offer": state is None,  # show the tour once, on the first login in this role
    }


class TourView(PolicyAPIView):
    policy_action = "tour.state"

    def get(self, request):
        return Response(tour_dict(request.user))

    def post(self, request):
        action = str(request.data.get("action") or "")
        if action == "restart":
            TourState.objects.filter(user=request.user, role=request.user.role).delete()
            data = tour_dict(request.user)
            return Response({**data, "offer": True})
        if action not in ACTIONS:
            return Response({"action": "Use complete, skip or restart."}, status=400)
        try:
            step = max(0, min(20, int(request.data.get("step", 0))))
        except (TypeError, ValueError):
            step = 0
        TourState.objects.update_or_create(
            user=request.user, role=request.user.role, defaults={"status": ACTIONS[action], "step": step}
        )
        return Response(tour_dict(request.user))
