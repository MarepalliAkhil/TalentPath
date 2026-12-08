"""Performance and manager-insight endpoints (Prompt 11). Every view checks the person on top of the
policy: the employee, their direct manager or HR (performance); the manager's own direct reports only
(insights)."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from core.confirm import require_confirm
from core.views import PolicyAPIView
from hr.models import Employee
from interviews.timeutil import today_ist

from . import insights, services
from .models import Goal, ReviewCycle, ReviewStatus


def _today():
    return today_ist(timezone.now())


class OverviewView(PolicyAPIView):
    """GET /api/performance: cycles, my goals and review, my team's reviews and (HR) the approval queue."""

    policy_action = "performance.read"

    def get(self, request):
        user = request.user
        today = _today()
        cycles = list(ReviewCycle.objects.all()[:8])
        cycle_id = request.query_params.get("cycle")
        cycle = next((c for c in cycles if str(c.id) == cycle_id), None) or services.current_cycle(today)
        if cycle is None and cycles:
            cycle = cycles[0]
        me = services.employee_of(user)
        mine = None
        if me and cycle and me.manager_id:
            mine = services.review_dict(services.review_for(me, cycle), user)
        team = []
        if cycle:
            services.ensure_reviews(cycle)
            for review in services.reviews_visible(user, cycle).filter(employee__manager__user=user):
                team.append(_row(review))
        queue = []
        if services.is_hr(user):
            for review in (
                services.reviews_visible(user, None)
                .filter(status=ReviewStatus.MANAGER_DONE)
                .exclude(employee__user=user)
            ):
                queue.append(_row(review))
        return Response(
            {
                "cycles": [services.cycle_dict(c) for c in cycles],
                "cycle": services.cycle_dict(cycle) if cycle else None,
                "mine": mine,
                "team": team,
                "hr_queue": queue,
                "is_hr": services.is_hr(user),
            }
        )


def _row(review) -> dict:
    goals = list(Goal.objects.filter(employee=review.employee, cycle=review.cycle))
    weight = sum(g.weight for g in goals) or 1
    return {
        "id": str(review.id),
        "employee": {"id": str(review.employee_id), "name": review.employee.name},
        "cycle": review.cycle.name,
        "status": review.status,
        "status_label": review.get_status_display(),
        "goals": len(goals),
        "weights_total": sum(g.weight for g in goals),
        "progress": round(sum(g.progress * g.weight for g in goals) / weight) if goals else 0,
    }


class CycleView(PolicyAPIView):
    policy_action = "performance.cycles"

    def post(self, request):
        cycle = services.create_cycle(request.user, request.data, request=request)
        return Response(services.cycle_dict(cycle), status=201)


class GoalsView(PolicyAPIView):
    """POST /api/performance/goals {employee, cycle, title, measure, target, weight, due_on}."""

    policy_action = "performance.goals"

    def post(self, request):
        employee = get_object_or_404(
            Employee.objects.select_related("manager__user"), pk=request.data.get("employee")
        )
        cycle = get_object_or_404(ReviewCycle, pk=request.data.get("cycle"))
        goal = services.create_goal(request.user, employee, cycle, request.data, request=request)
        return Response(services.goal_dict(goal), status=201)


class GoalView(PolicyAPIView):
    policy_action = "performance.goals"

    def patch(self, request, pk):
        goal = get_object_or_404(Goal.objects.select_related("employee__manager__user", "cycle"), pk=pk)
        if not services.can_see(request.user, goal.employee):
            raise services.NotYours()
        goal = services.update_goal(request.user, goal, request.data, request=request)
        return Response(services.goal_dict(goal))


class SuggestGoalsView(PolicyAPIView):
    """POST /api/performance/goals/suggest {employee, focus}: SMART drafts, nothing saved."""

    policy_action = "performance.goals"

    def post(self, request):
        employee = get_object_or_404(
            Employee.objects.select_related("manager__user"), pk=request.data.get("employee")
        )
        return Response(services.suggest_goals(request.user, employee, str(request.data.get("focus") or "")))


class ReviewView(PolicyAPIView):
    policy_action = "performance.read"

    def get(self, request, pk):
        review = services.get_review(request.user, pk)
        return Response(services.review_dict(review, request.user))


class SelfReviewView(PolicyAPIView):
    policy_action = "performance.review"

    def post(self, request, pk):
        review = services.get_review(request.user, pk)
        services.submit_self_review(
            request.user, review, str(request.data.get("self_review") or ""), request=request
        )
        return Response(services.review_dict(review, request.user))


class ManagerReviewView(PolicyAPIView):
    """POST: the manager's ratings and comment (with confirm). PATCH: private notes only."""

    policy_action = "performance.review"

    def post(self, request, pk):
        review = services.get_review(request.user, pk)
        require_confirm(request)
        services.submit_manager_review(request.user, review, request.data, request=request)
        return Response(services.review_dict(review, request.user))

    def patch(self, request, pk):
        review = services.get_review(request.user, pk)
        services.save_manager_notes(
            request.user, review, str(request.data.get("notes") or ""), request=request
        )
        return Response(services.review_dict(review, request.user))


class DraftCommentView(PolicyAPIView):
    """POST: HIRA drafts the manager's comment. Never a rating; nothing is saved."""

    policy_action = "performance.review"

    def post(self, request, pk):
        review = services.get_review(request.user, pk)
        return Response(services.draft_manager_comment(request.user, review))


class HrDecisionView(PolicyAPIView):
    policy_action = "performance.calibrate"

    def post(self, request, pk):
        from rest_framework.exceptions import ValidationError

        review = services.get_review(request.user, pk)
        require_confirm(request)
        decision = request.data.get("decision")
        if decision not in ("approve", "return"):
            raise ValidationError({"decision": "Choose approve or return."})
        services.hr_decide(
            request.user,
            review,
            approve=decision == "approve",
            final_rating=request.data.get("final_rating"),
            note=str(request.data.get("note") or ""),
            request=request,
        )
        return Response(services.review_dict(review, request.user))


# ---------------------------------------------------------------- manager insights
class ReportsView(PolicyAPIView):
    """GET /api/insights/reports: the approved report list. POST {report, params}: run one over my
    direct reports."""

    policy_action = "insights.team"

    def get(self, request):
        return Response({"results": insights.catalogue()})

    def post(self, request):
        return Response(
            insights.run_report(
                request.user, str(request.data.get("report") or ""), request.data.get("params") or {}
            )
        )


class TeamWorkloadView(PolicyAPIView):
    policy_action = "insights.team"

    def get(self, request):
        return Response(
            {
                "results": insights.team_signals(request.user),
                "note": "Numbers with their usual range, never a judgement about a person. Nothing happens "
                "automatically; talk to the person if something looks off.",
            }
        )


class PendingView(PolicyAPIView):
    policy_action = "insights.team"

    def get(self, request):
        return Response(insights.pending_approvals(request.user))


class MyWorkloadView(PolicyAPIView):
    """GET /api/me/workload: my own workload signals (the same numbers my manager sees)."""

    policy_action = "insights.mine"

    def get(self, request):
        me = services.employee_of(request.user)
        return Response({"results": insights.signals(me) if me else []})
