from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from applications.services import staff_visible_applications
from core.confirm import require_confirm
from core.views import PolicyAPIView
from jobs.services import visible_jobs

from . import services
from .models import AssignmentAttempt, AssignmentTemplate, JobAssignment


class AssignmentLinkThrottle(ScopedRateThrottle):
    scope = "schedule_link"


def _payload(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


class TemplateListView(PolicyAPIView):
    policy_action = "assignments.templates"

    def get(self, request):
        rows = [services.template_dict(t) for t in AssignmentTemplate.objects.filter(active=True)]
        return Response({"results": rows})


class JobAssignmentView(PolicyAPIView):
    """The job's assignment template, length and pass mark."""

    policy_actions = {"GET": "assignments.config_read", "PUT": "assignments.config_update"}

    def get(self, request, pk):
        job = get_object_or_404(visible_jobs(request.user, with_counts=False), pk=pk)
        config = JobAssignment.objects.select_related("template").filter(job=job).first()
        return Response(
            {
                "job": {"id": str(job.id), "title": job.title},
                "config": services.config_dict(config),
                "can_edit": request.user.role == "hr" or job.created_by_id == request.user.id,
                "results": services.results(job, request.user),
            }
        )

    def put(self, request, pk):
        job = get_object_or_404(visible_jobs(request.user, with_counts=False), pk=pk)
        if request.user.role != "hr" and job.created_by_id != request.user.id:
            raise Http404()
        config = services.save_config(job, request.user, _payload(request), request=request)
        return Response({"config": services.config_dict(config)})


class SendAssignmentView(PolicyAPIView):
    """One button: Send assignment (Shortlisted → Assignment), confirmed."""

    policy_action = "assignments.send"

    def post(self, request, pk):
        application = get_object_or_404(staff_visible_applications(request.user), pk=pk)
        services.ensure_controls(request.user, application)
        require_confirm(request)
        attempt = services.send(application, request.user, _payload(request), request=request)
        return Response(
            {
                "status": application.status,
                "window_label": services.candidate_block(application)["window_label"],
            },
            status=status.HTTP_201_CREATED if attempt else status.HTTP_200_OK,
        )


class AnalysisView(PolicyAPIView):
    policy_action = "assignments.read"

    def get(self, request, pk):
        application = get_object_or_404(staff_visible_applications(request.user), pk=pk)
        return Response(services.analysis(application, request.user))


class ReviewView(PolicyAPIView):
    """Marks for short and code answers (overrides the keyword marks)."""

    policy_action = "assignments.review"

    def post(self, request, pk):
        application = get_object_or_404(staff_visible_applications(request.user), pk=pk)
        services.ensure_controls(request.user, application)
        attempt = get_object_or_404(AssignmentAttempt, application=application)
        services.review(attempt, request.user, _payload(request).get("marks") or {}, request=request)
        return Response(services.analysis(application, request.user))


class TakeAssignmentView(PolicyAPIView):
    """The candidate's page behind the emailed link (no sign-in; signed, single use, windowed)."""

    policy_actions = {"GET": "assignments.take", "POST": "assignments.take"}
    throttle_classes = [AssignmentLinkThrottle]
    authentication_classes = []

    def _key(self, request) -> str:
        return request.headers.get("X-Attempt-Key", "")

    def get(self, request, token, action=None):
        if action is not None:
            raise Http404()
        attempt = services.resolve(token)
        return Response(services.take_payload(attempt, self._key(request)))

    def post(self, request, token, action=None):
        attempt = services.resolve(token)
        if action == "start":
            require_confirm(request)
            key = services.start(attempt, request=request)
            return Response({"key": key, **services.take_payload(attempt, key)})
        if action == "answers":
            services.save_answers(attempt, self._key(request), _payload(request))
        elif action == "submit":
            services.submit(attempt, self._key(request), _payload(request))
        else:
            raise Http404()
        attempt.refresh_from_db()
        return Response(services.take_payload(attempt, self._key(request)))
