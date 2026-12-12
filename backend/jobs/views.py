from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response

from accounts.models import Role, User
from core.audit import audit
from core.demo import deny_demo
from core.utils import paginate
from core.views import PolicyAPIView
from org.taxonomy import resolve_skill

from .models import EmploymentType, Job, JobStatus, WorkMode
from .serializers import JobWriteSerializer, public_job_dict, staff_job_dict
from .services import change_status, editable_jobs, public_stats, unique_job_slug, visible_jobs


def _public_qs():
    return (
        Job.objects.public()
        .select_related("department", "location", "level", "company")
        .prefetch_related("required_skills", "nice_to_have_skills")
        .order_by("-published_at", "-created_at")
    )


class CareerJobListView(PolicyAPIView):
    policy_action = "careers.list"

    def get(self, request):
        qs = _public_qs()
        p = request.query_params
        q = p.get("q", "").strip()[:100]
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
        if p.get("department"):
            qs = qs.filter(department__slug=p["department"])
        if p.get("location"):
            qs = qs.filter(location__slug=p["location"])
        if p.get("company"):
            qs = qs.filter(company__slug=p["company"])
        if p.get("work_mode"):
            if p["work_mode"] not in WorkMode.values:
                return Response({"work_mode": "Unknown work mode."}, status=400)
            qs = qs.filter(work_mode=p["work_mode"])
        # UI Part 2 (D-156): read-only filters for the "Find your path" categories on the jobs page.
        if p.get("employment_type"):
            if p["employment_type"] not in EmploymentType.values:
                return Response({"employment_type": "Unknown employment type."}, status=400)
            qs = qs.filter(employment_type=p["employment_type"])
        if p.get("level"):
            names = [n.strip() for n in p["level"].split(",") if n.strip()][:6]
            qs = qs.filter(level__name__in=names)
        if p.get("skill"):
            skill = resolve_skill(p["skill"])
            if skill is None:
                qs = qs.none()
            else:
                qs = qs.filter(Q(required_skills=skill) | Q(nice_to_have_skills=skill)).distinct()
        return paginate(self, request, qs, public_job_dict)


class CareerStatsView(PolicyAPIView):
    """GET /api/public/stats (UI Part 2, D-156): live numbers for the home page ticker and the department
    strips. Counts only, read only, the same public jobs as the career site; no names or pay."""

    policy_action = "careers.stats"

    def get(self, request):
        return Response(public_stats())


class CareerJobDetailView(PolicyAPIView):
    policy_action = "careers.detail"

    def get(self, request, slug):
        job = get_object_or_404(_public_qs(), slug=slug)
        return Response(public_job_dict(job, detail=True))


# Editing any of these recomputes every fit score for the job.
SCORING_FIELDS = {"required_skills", "nice_to_have_skills", "description", "level"}


class StaffJobListView(PolicyAPIView):
    policy_actions = {"GET": "jobs.list", "POST": "jobs.create"}

    def get(self, request):
        qs = visible_jobs(request.user).prefetch_related("required_skills", "nice_to_have_skills")
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return paginate(self, request, qs.order_by("-created_at"), staff_job_dict)

    def post(self, request):
        serializer = JobWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        panel = v.pop("interview_panel", None)
        job = serializer.save(
            created_by=_recruiter_for(request.user, v.get("created_by")),
            status=JobStatus.DRAFT,
            slug=unique_job_slug(v["title"], v["location"].name),
        )
        if panel is not None:
            set_interview_panel(job, panel)
        audit(request, "jobs.create", target=job)
        return Response(staff_job_dict(visible_jobs(request.user).get(pk=job.pk)), status=201)


class StaffJobDetailView(PolicyAPIView):
    policy_actions = {"GET": "jobs.read", "PATCH": "jobs.update", "DELETE": "jobs.delete"}

    def get(self, request, pk):
        return Response(staff_job_dict(get_object_or_404(visible_jobs(request.user), pk=pk)))

    def patch(self, request, pk):
        job = get_object_or_404(editable_jobs(request.user), pk=pk)
        if job.status == JobStatus.CLOSED:
            return Response({"detail": "Reopen the job before editing it."}, status=400)
        serializer = JobWriteSerializer(job, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        panel = serializer.validated_data.pop("interview_panel", None)
        if "created_by" in serializer.validated_data:
            serializer.validated_data["created_by"] = _recruiter_for(
                request.user, serializer.validated_data["created_by"], current=job.created_by
            )
        old_manager = job.hiring_manager
        serializer.save()
        changed = set(serializer.validated_data)
        if panel is not None:
            set_interview_panel(job, panel)
            changed.add("interview_panel")
        elif "hiring_manager" in changed and job.hiring_manager_id != getattr(old_manager, "pk", None):
            swap_hiring_manager(job, old_manager, job.hiring_manager)
        if changed & SCORING_FIELDS:
            from matching.services import rescore_job

            rescore_job(job)
        audit(request, "jobs.update", target=job, fields=sorted(changed))
        return Response(staff_job_dict(visible_jobs(request.user).get(pk=job.pk)))

    def delete(self, request, pk):
        deny_demo(request.user, "delete jobs")
        job = get_object_or_404(editable_jobs(request.user), pk=pk)
        if job.status != JobStatus.DRAFT or job.applications.exists():
            return Response(
                {"detail": "Only draft jobs without applications can be deleted. Close it instead."},
                status=status.HTTP_409_CONFLICT,
            )
        audit(request, "jobs.delete", target=job, title=job.title)
        job.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class StaffJobStatusView(PolicyAPIView):
    policy_action = "jobs.status"

    def post(self, request, pk):
        job = get_object_or_404(editable_jobs(request.user), pk=pk)
        old = job.status
        change_status(job, str(request.data.get("status", "")))
        audit(request, "jobs.status", target=job, old=old, new=job.status)
        return Response(staff_job_dict(visible_jobs(request.user).get(pk=job.pk)))


def _recruiter_for(user, chosen, current=None):
    """D-165: the job's recruiter (its owner). Recruiters keep their own jobs; only HR may hand a job to
    another recruiter. Not chosen: the creator (or, on an edit, whoever has it now)."""
    from rest_framework.exceptions import ValidationError

    if chosen is None:
        return current or user
    if user.role != Role.HR and chosen.pk != (current or user).pk:
        raise ValidationError({"recruiter": "Only HR can hand a job to another recruiter."})
    return chosen


def swap_hiring_manager(job, old, new) -> None:
    """D-167: a job handed to another hiring manager hands them its technical interviews too: the new
    manager joins every technical round's pool and the previous manager leaves it (unless they are a
    tagged interviewer). Plans not built yet pick up the new manager when they are built."""
    from interviews.models import InterviewPlan

    plan = InterviewPlan.objects.filter(job=job).first()
    if plan is None:
        return
    keep_old = old is not None and hasattr(old, "interviewer_profile") and old.interviewer_profile.active
    for round_ in plan.rounds.filter(stage="technical"):
        if old is not None and not keep_old:
            round_.pool.remove(old)
        if new is not None:
            round_.pool.add(new)


def set_interview_panel(job, user_ids) -> None:
    """D-165: the job form's interview panel sets the pool of every technical round. Only active managers
    and tagged interviewers who accepted their invite can be chosen."""
    from rest_framework.exceptions import ValidationError

    from hr.people import accepted
    from interviews.coordinator import get_plan

    wanted = {str(u) for u in user_ids}
    people = list(
        accepted(User.objects.filter(Q(role=Role.MANAGER) | Q(interviewer_profile__active=True)))
        .exclude(role__in=[Role.CANDIDATE, Role.ADMIN])
        .filter(pk__in=wanted)
        .distinct()
    )
    if len(people) != len(wanted):
        raise ValidationError(
            {"interview_panel": "Choose active managers or tagged interviewers who accepted their invite."}
        )
    plan = get_plan(job)
    for round_ in plan.rounds.filter(stage="technical"):
        round_.pool.set(people)
        if people and round_.interviewers_needed > len(people):
            round_.interviewers_needed = len(people)
            round_.save(update_fields=["interviewers_needed"])
